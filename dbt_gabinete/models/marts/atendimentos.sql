{{ config(schema='atendimentos') }}
{#-
  Schema separado do cadastro de pessoas: aqui só ficam dados do atendimento. A pessoa é ligada pelo id_contato
  (schema marts, tabela contatos).
  1 linha por atendimento AGRUPADO (decisão do gabinete, 25/11/2026): datas do mesmo registro até 30 dias da
  primeira data do grupo formam 1 atendimento (int_atendimentos__agrupados). O id é o do trecho mais antigo.
  dt_abertura_atendimento = data de lançamento do legado.
  dt_limite_atendimento   = última data do grupo, só quando for depois do lançamento (senão vazia).
  As tags (com a data de cada serviço) ficam em atendimentos_tags.
-#}
with trechos as (
    select
        a.id_atendimento_grupo as id_atendimento,
        a.nr_grupo,
        a.nr_ordem,
        s.id_registro,
        s.nr_atendimento       as nr_trecho,
        s.dt_abertura_atendimento,
        s.dt_texto_corrigida,
        s.fl_ano_corrigido,
        s.ds_data_original,
        s.ds_texto_atendimento,
        -- precisão da data mais recente do grupo
        first_value(s.cd_precisao_data) over (partition by a.id_atendimento_grupo
            order by case when s.dt_texto_corrigida is null then 1 else 0 end, s.dt_texto_corrigida desc, a.nr_ordem) as cd_precisao_ultima
    from {{ ref('int_atendimentos__agrupados') }} a
    join {{ ref('int_atendimentos__segmentos') }} s on s.id_atendimento = a.id_atendimento
),

atendimentos as (
    select
        id_atendimento,
        id_registro,
        min(nr_grupo)                                          as nr_grupo,
        min(dt_abertura_atendimento)                           as dt_abertura_atendimento,
        min(dt_texto_corrigida)                                as dt_primeira_data,
        max(dt_texto_corrigida)                                as dt_ultima_data,
        bool_or(fl_ano_corrigido)                              as fl_ano_corrigido,
        min(cd_precisao_ultima)                                as cd_precisao_data,
        {{ concatenar('ds_data_original', '; ', 'nr_ordem') }} as ds_data_original,
        count(*)                                               as qt_datas,
        {{ concatenar('ds_texto_atendimento', ' / ', 'nr_trecho') }} as ds_texto_atendimento
    from trechos
    group by 1, 2
),

grupos as (
    select id_atendimento, {{ concatenar('nm_grupo_tag', '; ', 'nm_grupo_tag') }} as ds_grupos_tags_atendimento
    from (select distinct id_atendimento, nm_grupo_tag from {{ ref('atendimentos_tags') }}) d
    group by 1
),

tags as (
    select
        id_atendimento,
        {{ concatenar('nm_tag', '; ', 'nm_tag') }} as ds_tags_atendimento,
        count(*)                                    as qt_tags
    from (select distinct id_atendimento, nm_tag from {{ ref('atendimentos_tags') }} where nm_tag is not null) d
    group by 1
)

select
    a.id_atendimento,
    g.id_contato,
    a.id_registro,
    row_number() over (partition by a.id_registro order by a.nr_grupo)     as nr_atendimento,
    count(*) over (partition by a.id_registro)                            as qt_atendimentos_registro,
    a.dt_abertura_atendimento,
    case when a.dt_ultima_data > a.dt_abertura_atendimento then a.dt_ultima_data end as dt_limite_atendimento,
    a.dt_primeira_data,
    a.dt_ultima_data,
    a.fl_ano_corrigido,
    coalesce(a.cd_precisao_data, 'sem_data')                              as cd_precisao_data,
    a.ds_data_original,
    a.qt_datas,
    a.ds_texto_atendimento,
    gr.ds_grupos_tags_atendimento,
    t.ds_tags_atendimento,
    coalesce(t.qt_tags, 0)                                                as qt_tags
from atendimentos a
join {{ ref('int_contatos__grupos') }} g using (id_registro)
left join tags t using (id_atendimento)
left join grupos gr using (id_atendimento)
