{#-
  1 linha por pessoa (id_contato), consolidando os registros unificados.
  Regras de escolha:
    nome         -> o mais completo (mais palavras); empate = mais recente
    CPF          -> o CPF válido (se houver exatamente 1); senão nulo e o original vai para nr_cpf_original_invalido
    endereço     -> bloco inteiro do registro mais completo (CEP > logradouro > bairro), depois o mais recente
    telefones    -> todos os distintos; principal = celular do registro mais recente
    demais campos-> valor não nulo mais recente
    observações  -> todas as distintas, em ordem cronológica
-#}
with reg as (
    select
        p.*,
        g.id_contato,
        b.nm_bairro                                         as nm_bairro_canonico,
        b.nm_distrito                                       as nm_distrito_bairro,
        l.nm_lideranca,
        {{ gerar_id('L', chave_texto('l.nm_lideranca')) }}  as id_lideranca
    from {{ ref('int_contatos__padronizados') }} p
    join {{ ref('int_contatos__grupos') }} g using (id_registro)
    left join {{ ref('int_bairros__canonicos') }} b on b.ds_bairro_chave = p.ds_bairro_chave
    left join {{ ref('int_liderancas__canonicas') }} l on l.ds_valor_original = p.nm_lideranca_vinculada_original
),

nome as (
    select
        id_contato, nm_contato, nm_contato_busca,
        row_number() over (partition by id_contato order by qt_palavras_nome desc, dt_lancamento desc, id_registro) as nr_rank
    from reg
),

endereco as (
    select
        id_contato, nr_cep, nm_logradouro, nr_endereco, ds_complemento,
        nm_bairro_canonico as nm_bairro,
        coalesce(nm_distrito_informado, nm_distrito_bairro) as nm_distrito,
        nm_cidade, sg_uf, nr_latitude, nr_longitude,
        row_number() over (
            partition by id_contato
            order by case when nr_cep is not null then 0 else 1 end,
                     case when nm_logradouro is not null then 0 else 1 end,
                     case when nm_bairro_canonico is not null then 0 else 1 end,
                     dt_lancamento desc, id_registro
        ) as nr_rank
    from reg
),

documentos as (
    select
        id_contato,
        count(distinct case when fl_cpf_valido then nr_cpf end)  as qt_cpfs_validos,
        max(case when fl_cpf_valido then nr_cpf end)             as nr_cpf_valido,
        min(case when not fl_cpf_valido then nr_cpf end)         as nr_cpf_invalido,
        count(distinct dt_nascimento)                            as qt_datas_nascimento,
        count(distinct nm_contato_busca)                         as qt_grafias_nome,
        {{ concatenar('nm_contato_original', ' | ', 'nm_contato_original') }} as ds_grafias_nome,
        {{ concatenar("cast(dt_nascimento as " ~ dbt.type_string() ~ ")", ' | ', 'dt_nascimento') }} as ds_datas_nascimento
    from reg
    group by 1
),

telefones as (
    select
        g.id_contato,
        t.nr_telefone_e164,
        max(case when t.tp_telefone in ('celular', 'celular_8_digitos') then 1 else 0 end) as fl_celular,
        max(p.dt_lancamento)                                       as dt_mais_recente,
        min(t.nr_posicao)                                          as nr_posicao
    from {{ ref('int_contatos__telefones') }} t
    join {{ ref('int_contatos__grupos') }} g using (id_registro)
    join {{ ref('int_contatos__padronizados') }} p using (id_registro)
    where t.nr_telefone_e164 is not null
    group by 1, 2
),

telefones_rank as (
    select
        *,
        row_number() over (partition by id_contato
                           order by fl_celular desc, dt_mais_recente desc, nr_posicao, nr_telefone_e164) as nr_rank
    from telefones
),

telefones_pivot as (
    select
        id_contato,
        max(case when nr_rank = 1 then nr_telefone_e164 end)            as nr_telefone_whatsapp,
        max(case when nr_rank = 1 then fl_celular end) = 1              as fl_telefone_principal_celular,
        max(case when nr_rank = 2 then nr_telefone_e164 end)            as nr_telefone_secundario,
        {{ concatenar("case when nr_rank > 2 then nr_telefone_e164 end", '; ', 'nr_rank') }} as ds_telefones_adicionais,
        count(*)                                                        as qt_telefones
    from telefones_rank
    group by 1
),

observacoes as (
    select
        id_contato,
        {{ concatenar('ds_observacoes', ' || ', 'dt_primeira') }} as ds_observacoes
    from (
        select id_contato, ds_observacoes, min(dt_lancamento) as dt_primeira
        from reg where ds_observacoes is not null
        group by 1, 2
    ) o
    group by 1
),

tags as (
    select
        id_contato,
        {{ concatenar('nm_tag', '; ', 'nm_grupo_tag, nm_tag') }} as ds_tags_contato,
        count(*)                                                as qt_tags_distintas,
        sum(qt_mencoes)                                         as qt_mencoes_atendimento
    from (
        select g.id_contato, t.nm_grupo_tag, t.nm_tag, sum(t.qt_mencoes) as qt_mencoes
        from {{ ref('int_atendimentos__tags') }} t
        join {{ ref('int_contatos__grupos') }} g using (id_registro)
        group by 1, 2, 3
    ) x
    group by 1
),

grupos_tags as (
    select id_contato, {{ concatenar('nm_grupo_tag', '; ', 'nm_grupo_tag') }} as ds_grupos_tags
    from (
        select distinct g.id_contato, t.nm_grupo_tag
        from {{ ref('int_atendimentos__tags') }} t
        join {{ ref('int_contatos__grupos') }} g using (id_registro)
    ) x
    group by 1
),

demais as (
    select
        id_contato,
        {{ mais_recente('nm_apelido', 'dt_lancamento') }}          as nm_apelido,
        {{ mais_recente('ds_email', 'dt_lancamento') }}            as ds_email,
        {{ mais_recente('dt_nascimento', 'dt_lancamento') }}       as dt_nascimento,
        {{ mais_recente('nm_mae', 'dt_lancamento') }}              as nm_mae,
        {{ mais_recente('cd_sexo', 'dt_lancamento') }}             as cd_sexo,
        max(case when fl_lideranca then 1 else 0 end) = 1          as fl_lideranca,
        {{ mais_recente('id_lideranca', 'dt_lancamento') }}        as id_lideranca_vinculada,
        {{ mais_recente('nm_lideranca', 'dt_lancamento') }}        as nm_lideranca_vinculada,
        max(cd_nivel_apoio)                                        as cd_nivel_apoio,
        {{ mais_recente('ds_nivel_apoio', 'cd_nivel_apoio') }}     as ds_nivel_apoio,
        {{ mais_recente('ds_comunidades', 'dt_lancamento') }}      as ds_comunidades,
        {{ mais_recente('nr_titulo_eleitor', 'dt_lancamento') }}   as nr_titulo_eleitor,
        {{ mais_recente('nr_zona_eleitoral', 'dt_lancamento') }}   as nr_zona_eleitoral,
        {{ mais_recente('nr_secao_eleitoral', 'dt_lancamento') }}  as nr_secao_eleitoral,
        {{ mais_recente('nm_local_votacao', 'dt_lancamento') }}    as nm_local_votacao,
        {{ mais_recente('ds_x_twitter', 'dt_lancamento') }}        as ds_x_twitter,
        {{ mais_recente('ds_facebook', 'dt_lancamento') }}         as ds_facebook,
        {{ mais_recente('ds_instagram', 'dt_lancamento') }}        as ds_instagram,
        {{ mais_recente('ds_linkedin', 'dt_lancamento') }}         as ds_linkedin,
        min(dt_lancamento)                                         as dt_lancamento,
        max(dt_lancamento)                                         as dt_ultimo_lancamento,
        count(*)                                                   as qt_registros_legado,
        {{ concatenar("nm_arquivo_origem || ':' || cast(nr_linha_origem as " ~ dbt.type_string() ~ ")", '; ', 'nm_arquivo_origem, nr_linha_origem') }} as ds_origem_registros
    from reg
    group by 1
)

select
    d.id_contato,
    n.nm_contato,
    n.nm_contato_busca,
    d.nm_apelido,
    d.ds_email,
    d.dt_nascimento,
    cast(floor({{ dias_entre('d.dt_nascimento', data_referencia()) }} / 365.25) as integer) as nr_idade,
    d.nm_mae,
    case when doc.qt_cpfs_validos = 1 then doc.nr_cpf_valido end                as nr_cpf,
    case when doc.qt_cpfs_validos = 0 then doc.nr_cpf_invalido end              as nr_cpf_original_invalido,
    d.cd_sexo,
    o.ds_observacoes,
    d.fl_lideranca,
    d.id_lideranca_vinculada,
    d.nm_lideranca_vinculada,
    d.cd_nivel_apoio,
    d.ds_nivel_apoio,
    d.ds_comunidades,
    t.nr_telefone_whatsapp,
    t.nr_telefone_secundario,
    t.ds_telefones_adicionais,
    coalesce(t.fl_telefone_principal_celular, false)                            as fl_telefone_principal_celular,
    coalesce(t.qt_telefones, 0)                                                 as qt_telefones,
    d.dt_lancamento,
    d.dt_ultimo_lancamento,
    d.nr_titulo_eleitor,
    d.nr_zona_eleitoral,
    d.nr_secao_eleitoral,
    tg.ds_tags_contato,
    gt.ds_grupos_tags,
    coalesce(tg.qt_tags_distintas, 0)                                           as qt_tags_distintas,
    coalesce(tg.qt_mencoes_atendimento, 0)                                      as qt_mencoes_atendimento,
    d.nm_local_votacao,
    e.nr_cep,
    e.nm_logradouro,
    e.nr_endereco,
    e.ds_complemento,
    e.nm_bairro,
    e.nm_distrito,
    e.nm_cidade,
    e.sg_uf,
    e.nr_latitude,
    e.nr_longitude,
    d.ds_x_twitter,
    d.ds_facebook,
    d.ds_instagram,
    d.ds_linkedin,
    d.qt_registros_legado,
    doc.qt_cpfs_validos,
    doc.qt_grafias_nome,
    doc.ds_grafias_nome,
    doc.qt_datas_nascimento,
    doc.ds_datas_nascimento,
    d.ds_origem_registros
from demais d
join nome n           on n.id_contato = d.id_contato and n.nr_rank = 1
join endereco e       on e.id_contato = d.id_contato and e.nr_rank = 1
join documentos doc   on doc.id_contato = d.id_contato
left join telefones_pivot t on t.id_contato = d.id_contato
left join observacoes o     on o.id_contato = d.id_contato
left join tags tg           on tg.id_contato = d.id_contato
left join grupos_tags gt    on gt.id_contato = d.id_contato
