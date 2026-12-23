-- =====================================================================================================
-- Regras de LGPD no banco (rodar como postgres, DEPOIS da carga e das constraints).
-- Idempotente: pode rodar de novo sem duplicar nada.
--
--   5. Campos de consentimento / base legal em cadastro.contatos
--   1. Histórico de alterações (auditoria.historico_alteracoes), alimentado por trigger
--   3. Views mascaradas para relatórios (schema relatorios)
--   4. Direitos do titular: lgpd.exportar_titular() e lgpd.eliminar_titular()
--   (2. pgAudit é ligado por flag da instância + "create extension pgaudit")
--
-- O back-end informa o atendente em cada transação:
--     select set_config('app.usuario', '<login do atendente>', true);
-- =====================================================================================================

-- ------------------------------------------------------------------ 5. consentimento / base legal
alter table cadastro.contatos add column if not exists cd_base_legal varchar(40);
alter table cadastro.contatos add column if not exists dt_consentimento timestamptz;
alter table cadastro.contatos add column if not exists ds_canal_consentimento varchar(60);
alter table cadastro.contatos add column if not exists dt_revogacao_consentimento timestamptz;

alter table cadastro.contatos drop constraint if exists ck_contatos_base_legal;
alter table cadastro.contatos add constraint ck_contatos_base_legal check (cd_base_legal in (
    'consentimento', 'obrigacao_legal', 'politica_publica', 'protecao_vida', 'tutela_saude',
    'legitimo_interesse', 'nao_informada'));

comment on column cadastro.contatos.cd_base_legal is
    'Base legal do tratamento (LGPD art. 7º/11). Legado = nao_informada até a Câmara definir';
comment on column cadastro.contatos.ds_canal_consentimento is 'Onde o consentimento foi dado: presencial, site, whatsapp...';

update cadastro.contatos set cd_base_legal = 'nao_informada'
where cd_origem = 'legado' and cd_base_legal is null;

-- ------------------------------------------------------------------ 1. histórico de alterações
create schema if not exists auditoria;

create table if not exists auditoria.historico_alteracoes (
    id_evento           bigint generated always as identity primary key,
    dt_evento           timestamptz  not null default now(),
    nm_tabela           varchar(80)  not null,
    cd_operacao         char(1)      not null,           -- I inclusão | U alteração | D exclusão
    id_registro         varchar(40)  not null,
    id_contato          varchar(40),                      -- titular afetado (para atender pedidos LGPD)
    ds_usuario_sistema  varchar(150),                     -- atendente informado pelo back-end (app.usuario)
    ds_usuario_banco    varchar(150) not null default session_user,
    js_antes            jsonb,                            -- em alterações, só os campos que mudaram
    js_depois           jsonb
);
create index if not exists ix_hist_contato on auditoria.historico_alteracoes (id_contato);
create index if not exists ix_hist_registro on auditoria.historico_alteracoes (nm_tabela, id_registro);
create index if not exists ix_hist_data on auditoria.historico_alteracoes (dt_evento);

create or replace function auditoria.fn_registrar_alteracao() returns trigger
language plpgsql security definer set search_path = pg_catalog, public as $$
declare
    v_antes   jsonb;
    v_depois  jsonb;
    v_linha   jsonb;
    v_contato text;
begin
    if tg_op <> 'INSERT' then v_antes := to_jsonb(old) - 'dt_atualizacao'; end if;
    if tg_op <> 'DELETE' then v_depois := to_jsonb(new) - 'dt_atualizacao'; end if;
    v_linha := coalesce(v_depois, v_antes);

    if tg_op = 'UPDATE' then
        select jsonb_object_agg(a.key, a.value) into v_antes
          from jsonb_each(to_jsonb(old) - 'dt_atualizacao') a
         where a.value is distinct from (to_jsonb(new) -> a.key);
        if v_antes is null then return null; end if;          -- nada mudou de fato
        select jsonb_object_agg(d.key, d.value) into v_depois
          from jsonb_each(to_jsonb(new) - 'dt_atualizacao') d
         where d.value is distinct from (to_jsonb(old) -> d.key);
    end if;

    v_contato := coalesce(v_linha ->> 'id_contato', v_linha ->> 'id_contato_lideranca');
    if v_contato is null and v_linha ? 'id_atendimento' then
        select a.id_contato into v_contato from atendimentos.atendimentos a
         where a.id_atendimento = v_linha ->> 'id_atendimento';
    end if;

    insert into auditoria.historico_alteracoes
        (nm_tabela, cd_operacao, id_registro, id_contato, ds_usuario_sistema, js_antes, js_depois)
    values
        (tg_table_schema || '.' || tg_table_name, left(tg_op, 1), v_linha ->> tg_argv[0], v_contato,
         nullif(current_setting('app.usuario', true), ''), v_antes, v_depois);
    return null;
end $$;

drop trigger if exists tg_auditoria on cadastro.contatos;
create trigger tg_auditoria after insert or update or delete on cadastro.contatos
    for each row execute function auditoria.fn_registrar_alteracao('id_contato');
drop trigger if exists tg_auditoria on cadastro.liderancas;
create trigger tg_auditoria after insert or update or delete on cadastro.liderancas
    for each row execute function auditoria.fn_registrar_alteracao('id_lideranca');
drop trigger if exists tg_auditoria on atendimentos.atendimentos;
create trigger tg_auditoria after insert or update or delete on atendimentos.atendimentos
    for each row execute function auditoria.fn_registrar_alteracao('id_atendimento');
drop trigger if exists tg_auditoria on atendimentos.atendimentos_tags;
create trigger tg_auditoria after insert or update or delete on atendimentos.atendimentos_tags
    for each row execute function auditoria.fn_registrar_alteracao('id_atendimento_tag');

-- ------------------------------------------------------------------ 3. views mascaradas (relatórios)
create schema if not exists relatorios;

create or replace view relatorios.vw_contatos as
select
    c.id_contato,
    c.cd_sexo,
    case
        when c.dt_nascimento is null then 'não informada'
        when date_part('year', age(c.dt_nascimento)) < 18 then '0-17'
        when date_part('year', age(c.dt_nascimento)) < 30 then '18-29'
        when date_part('year', age(c.dt_nascimento)) < 45 then '30-44'
        when date_part('year', age(c.dt_nascimento)) < 60 then '45-59'
        else '60+'
    end                                                             as ds_faixa_etaria,
    case when c.nr_cpf is not null
         then '***.***.' || substr(c.nr_cpf, 7, 3) || '-' || substr(c.nr_cpf, 10, 2) end as nr_cpf_mascarado,
    c.nr_telefone_whatsapp is not null                              as fl_tem_telefone,
    c.nm_bairro, c.nm_distrito, c.nm_cidade, c.sg_uf,
    c.fl_lideranca, c.id_lideranca_vinculada, c.nm_lideranca_vinculada,
    c.cd_base_legal, c.cd_origem, c.dt_lancamento, c.dt_criacao
from cadastro.contatos c;

-- sem o texto livre do atendimento (pode conter detalhes de saúde)
create or replace view relatorios.vw_atendimentos as
select a.id_atendimento, a.id_contato, a.dt_atendimento, a.cd_precisao_data, a.cd_origem,
       a.ds_grupos_tags_atendimento, a.ds_tags_atendimento, a.qt_tags
from atendimentos.vw_atendimentos a;

create or replace view relatorios.vw_atendimentos_tags as
select a.id_atendimento, a.id_contato, a.dt_atendimento, t.nm_grupo_tag, t.nm_tag
from atendimentos.atendimentos a
join atendimentos.atendimentos_tags at on at.id_atendimento = a.id_atendimento
join referencia.tags t on t.id_tag = at.id_tag;

-- ------------------------------------------------------------------ 4. direitos do titular
create schema if not exists lgpd;

create table if not exists lgpd.solicitacoes_titular (
    id_solicitacao      bigint generated always as identity primary key,
    nr_protocolo        varchar(40)  not null,
    cd_tipo             varchar(20)  not null check (cd_tipo in ('acesso', 'eliminacao')),
    id_contato          varchar(40)  not null,      -- identificador interno; nenhum dado pessoal fica aqui
    dt_solicitacao      timestamptz  not null default now(),
    ds_responsavel      varchar(150) not null,
    ds_usuario_banco    varchar(150) not null default session_user,
    qt_atendimentos     integer,
    ds_observacao       text
);

-- Acesso / portabilidade (art. 18, II e V): devolve tudo sobre a pessoa em JSON e registra o pedido
create or replace function lgpd.exportar_titular(p_id_contato text, p_protocolo text, p_responsavel text)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public as $$
declare v jsonb; v_qt integer;
begin
    if coalesce(trim(p_protocolo), '') = '' or coalesce(trim(p_responsavel), '') = '' then
        raise exception 'Informe o protocolo e o responsável pelo atendimento do pedido';
    end if;
    select count(*) into v_qt from atendimentos.atendimentos where id_contato = p_id_contato;
    select jsonb_build_object(
               'dt_geracao', now(),
               'nr_protocolo', p_protocolo,
               'contato', to_jsonb(c),
               'atendimentos', coalesce((select jsonb_agg(to_jsonb(a) order by a.dt_atendimento nulls first)
                                           from atendimentos.vw_atendimentos a
                                          where a.id_contato = c.id_contato), '[]'::jsonb))
      into v
      from cadastro.contatos c where c.id_contato = p_id_contato;
    if v is null then raise exception 'Contato % não encontrado', p_id_contato; end if;
    insert into lgpd.solicitacoes_titular (nr_protocolo, cd_tipo, id_contato, ds_responsavel, qt_atendimentos)
    values (p_protocolo, 'acesso', p_id_contato, p_responsavel, v_qt);
    return v;
end $$;

-- Eliminação (art. 18, VI): apaga a pessoa, os atendimentos, as tags e o histórico de alterações dela.
-- Fica só o registro do pedido (protocolo, data, responsável), sem dado pessoal.
create or replace function lgpd.eliminar_titular(p_id_contato text, p_protocolo text, p_responsavel text,
                                                 p_observacao text default null)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public as $$
declare v_atends text[]; v_qt integer; v_hist integer;
begin
    if coalesce(trim(p_protocolo), '') = '' or coalesce(trim(p_responsavel), '') = '' then
        raise exception 'Informe o protocolo e o responsável pelo atendimento do pedido';
    end if;
    if not exists (select 1 from cadastro.contatos where id_contato = p_id_contato) then
        raise exception 'Contato % não encontrado', p_id_contato;
    end if;
    select coalesce(array_agg(id_atendimento), '{}') into v_atends
      from atendimentos.atendimentos where id_contato = p_id_contato;
    v_qt := cardinality(v_atends);

    delete from atendimentos.atendimentos where id_contato = p_id_contato;   -- tags vão junto (cascade)
    delete from cadastro.contatos where id_contato = p_id_contato;            -- vínculo de liderança vira nulo

    delete from auditoria.historico_alteracoes
     where id_contato = p_id_contato
        or id_registro = p_id_contato
        or id_registro = any (v_atends)
        or js_antes ->> 'id_atendimento' = any (v_atends)
        or js_depois ->> 'id_atendimento' = any (v_atends);
    get diagnostics v_hist = row_count;

    insert into lgpd.solicitacoes_titular (nr_protocolo, cd_tipo, id_contato, ds_responsavel, qt_atendimentos, ds_observacao)
    values (p_protocolo, 'eliminacao', p_id_contato, p_responsavel, v_qt, p_observacao);
    return jsonb_build_object('id_contato', p_id_contato, 'qt_atendimentos_eliminados', v_qt,
                              'qt_historico_eliminado', v_hist, 'nr_protocolo', p_protocolo);
end $$;

-- funções só executam por quem recebeu permissão (o padrão do Postgres é liberar para todos)
revoke all on function lgpd.exportar_titular(text, text, text) from public;
revoke all on function lgpd.eliminar_titular(text, text, text, text) from public;
revoke all on function auditoria.fn_registrar_alteracao() from public;
