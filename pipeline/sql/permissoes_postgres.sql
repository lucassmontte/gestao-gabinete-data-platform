-- Permissões de acesso aos dados (rodar como postgres depois do DDL, da carga e do lgpd_postgres.sql).
--
-- Papéis (sem login; os usuários recebem os papéis):
--   papel_sistema   -> lê, inclui, altera e apaga REGISTROS; não cria/altera/apaga TABELAS;
--                      executa as funções de LGPD; NÃO vê nem altera o histórico de auditoria.
--   papel_relatorio -> só as views mascaradas do schema relatorios (sem nome, telefone, CPF completo e texto de saúde)
--   papel_auditor   -> lê o histórico de alterações e os pedidos de titulares
--
-- Usuários:
--   app_gabinete                -> papel_sistema (back-end do sistema)
--   analista@exemplo.com   -> papel_sistema + papel_relatorio + papel_auditor (login Google / IAM)
--   postgres                    -> administrador, reservado para estrutura e migrações

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'papel_sistema') then create role papel_sistema nologin; end if;
    if not exists (select 1 from pg_roles where rolname = 'papel_relatorio') then create role papel_relatorio nologin; end if;
    if not exists (select 1 from pg_roles where rolname = 'papel_auditor') then create role papel_auditor nologin; end if;
end $$;

-- papel_sistema
grant usage on schema cadastro, atendimentos, referencia, lgpd to papel_sistema;
grant select, insert, update, delete on all tables in schema cadastro, atendimentos, referencia to papel_sistema;
grant usage, select on all sequences in schema cadastro, atendimentos, referencia to papel_sistema;
grant select on lgpd.solicitacoes_titular to papel_sistema;
grant execute on function lgpd.exportar_titular(text, text, text) to papel_sistema;
grant execute on function lgpd.eliminar_titular(text, text, text, text) to papel_sistema;
alter default privileges for role postgres in schema cadastro, atendimentos, referencia
    grant select, insert, update, delete on tables to papel_sistema;
alter default privileges for role postgres in schema cadastro, atendimentos, referencia
    grant usage, select on sequences to papel_sistema;

-- papel_relatorio
grant usage on schema relatorios to papel_relatorio;
grant select on all tables in schema relatorios to papel_relatorio;
alter default privileges for role postgres in schema relatorios grant select on tables to papel_relatorio;

-- papel_auditor
grant usage on schema auditoria, lgpd to papel_auditor;
grant select on auditoria.historico_alteracoes, lgpd.solicitacoes_titular to papel_auditor;

-- usuários
grant papel_sistema to app_gabinete;
grant papel_sistema, papel_relatorio, papel_auditor to "analista@exemplo.com";

-- proteção: consulta presa não segura conexão para sempre
alter role app_gabinete set statement_timeout = '30s';
