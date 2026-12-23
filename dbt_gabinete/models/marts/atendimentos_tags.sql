{{ config(schema='atendimentos') }}
{#-
  Schema separado do cadastro de pessoas (ligação pelo id_contato).
  Tags do atendimento: 1 linha por (atendimento agrupado, ação, tag, data do serviço).

  Decisões do gabinete (25/11/2026):
  - Datas próximas do mesmo registro formam 1 atendimento (int_atendimentos__agrupados); cada data/serviço
    vira tag(s) desse atendimento, com a sua própria data (dt_tag / dt_limite_tag).
  - Ação/evento (Ação Social, Evento de Bairro, Ação Comunitária...) vira o GRUPO das tags do trecho, e as tags
    são só os detalhes: "AÇÃO SOCIAL (BRINQUEDOS E CESTAS)" -> grupo Ação Social; tags Brinquedos, Cesta básica.
    Ação sem nenhum detalhe: grupo = ação e nm_tag vazio.
    Mais de uma ação no mesmo trecho: vale a primeira da lista de prioridade abaixo.
  Colunas técnicas (para a carga): nm_acao = ação do trecho (vazio se não houver);
  nm_tag_cadastro = nome da tag no cadastro de tags (a própria ação, quando não há detalhe).
-#}
{% set prioridade = ['Evento de Bairro', 'Ação Comunitária', 'Ação Social', 'Ação Liderança A', 'Ação Liderança B',
                     'Demanda Liderança C', 'Confraternização / Esporte'] %}
{% set str = dbt.type_string() %}
with trechos as (
    select
        t.id_atendimento                    as id_trecho,
        a.id_atendimento_grupo              as id_atendimento,
        t.id_registro,
        s.dt_texto_corrigida                as dt_tag,
        s.dt_abertura_atendimento,
        t.nm_grupo_tag,
        t.nm_tag,
        t.fl_generica,
        t.qt_mencoes
    from {{ ref('int_atendimentos__tags') }} t
    join {{ ref('int_atendimentos__agrupados') }} a on a.id_atendimento = t.id_atendimento
    join {{ ref('int_atendimentos__segmentos') }} s on s.id_atendimento = t.id_atendimento
),

acoes as (
    select id_trecho, nm_tag as nm_acao
    from (
        select
            id_trecho,
            nm_tag,
            row_number() over (partition by id_trecho order by
                case nm_tag {% for p in prioridade %}when '{{ p }}' then {{ loop.index }} {% endfor %}else 99 end, nm_tag) as nr
        from trechos
        where nm_grupo_tag = 'Evento / Ação'
    ) x
    where nr = 1
),

detalhes as (
    select
        t.id_trecho, t.id_atendimento, t.id_registro, t.dt_tag, t.dt_abertura_atendimento,
        coalesce(ac.nm_acao, t.nm_grupo_tag) as nm_grupo_tag,
        t.nm_tag,
        ac.nm_acao,
        t.nm_tag                             as nm_tag_cadastro,
        t.fl_generica,
        t.qt_mencoes
    from trechos t
    left join acoes ac on ac.id_trecho = t.id_trecho
    where t.nm_grupo_tag <> 'Evento / Ação'
),

so_acao as (
    select
        t.id_trecho, t.id_atendimento, t.id_registro, t.dt_tag, t.dt_abertura_atendimento,
        ac.nm_acao                           as nm_grupo_tag,
        cast(null as {{ str }})              as nm_tag,
        ac.nm_acao,
        ac.nm_acao                           as nm_tag_cadastro,
        false                                as fl_generica,
        t.qt_mencoes
    from acoes ac
    join trechos t on t.id_trecho = ac.id_trecho and t.nm_tag = ac.nm_acao
    where ac.id_trecho not in (select id_trecho from detalhes)
),

juntas as (
    select * from detalhes
    union all
    select * from so_acao
),

-- a mesma tag, na mesma data e ação, em trechos diferentes do mesmo atendimento = 1 linha
tags as (
    select
        id_atendimento, id_registro, dt_tag, dt_abertura_atendimento, nm_grupo_tag, nm_tag, nm_acao, nm_tag_cadastro,
        bool_and(fl_generica) as fl_generica,
        sum(qt_mencoes)       as qt_mencoes
    from juntas
    group by 1, 2, 3, 4, 5, 6, 7, 8
)

select
    {{ gerar_id('T', "t.id_atendimento || '|' || t.nm_tag_cadastro || '|' || coalesce(t.nm_acao, '') || '|' || coalesce(cast(t.dt_tag as " ~ str ~ "), 'sem data')") }} as id_atendimento_tag,
    t.id_atendimento,
    g.id_contato,
    t.id_registro,
    t.dt_abertura_atendimento,
    t.dt_tag,
    case when t.dt_tag > t.dt_abertura_atendimento then t.dt_tag end as dt_limite_tag,
    t.nm_grupo_tag,
    t.nm_tag,
    t.nm_acao,
    t.nm_tag_cadastro,
    t.fl_generica                                         as fl_tag_generica,
    t.qt_mencoes
from tags t
join {{ ref('int_contatos__grupos') }} g using (id_registro)
