{#- Histórico: 1 linha por registro do sistema antigo, ligado à pessoa unificada (id_contato). -#}
with tags as (
    select id_registro,
           {{ concatenar('nm_tag', '; ', 'nm_grupo_tag, nm_tag') }} as ds_tags,
           count(*) as qt_tags
    from (select distinct id_registro, nm_grupo_tag, nm_tag from {{ ref('int_atendimentos__tags') }}) d
    group by 1
),

atendimentos as (
    select id_registro, count(distinct id_atendimento_grupo) as qt_atendimentos
    from {{ ref('int_atendimentos__agrupados') }}
    group by 1
)

select
    p.id_registro,
    g.id_contato,
    g.qt_registros_grupo > 1                      as fl_registro_unificado,
    p.dt_lancamento,
    p.nm_contato_original,
    p.ds_observacoes,
    t.ds_tags,
    coalesce(t.qt_tags, 0)                        as qt_tags,
    coalesce(a.qt_atendimentos, 0)                as qt_atendimentos,
    l.nm_lideranca                                as nm_lideranca_vinculada,
    p.nm_lideranca_vinculada_original,
    p.nm_arquivo_origem,
    p.nr_linha_origem
from {{ ref('int_contatos__padronizados') }} p
join {{ ref('int_contatos__grupos') }} g using (id_registro)
left join tags t using (id_registro)
left join atendimentos a using (id_registro)
left join {{ ref('int_liderancas__canonicas') }} l on l.ds_valor_original = p.nm_lideranca_vinculada_original
