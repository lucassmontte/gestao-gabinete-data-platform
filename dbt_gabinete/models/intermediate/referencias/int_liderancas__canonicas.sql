{#-
  1 linha por grafia de liderança encontrada no campo "Ligação Com Liderança",
  com a liderança padronizada (de-para em seeds/de_para_liderancas.csv).
-#}
with grafias as (
    select
        nm_lideranca_vinculada_original as ds_valor_original,
        {{ chave_texto('nm_lideranca_vinculada_original') }} as ds_chave,
        count(*) as qt_registros
    from {{ ref('int_contatos__padronizados') }}
    where nm_lideranca_vinculada_original is not null
    group by 1, 2
),

de_para as (
    select
        {{ chave_texto('ds_valor_original') }} as ds_chave,
        nm_lideranca_canonica,
        ds_status
    from {{ ref('de_para_liderancas') }}
)

select
    g.ds_valor_original,
    g.ds_chave,
    coalesce(
        dp.nm_lideranca_canonica,
        case when g.ds_valor_original = upper(g.ds_valor_original) or g.ds_valor_original = lower(g.ds_valor_original)
             then {{ nome_proprio('g.ds_valor_original') }} else g.ds_valor_original end
    )                                                   as nm_lideranca,
    dp.ds_status                                        as ds_status_de_para,
    g.qt_registros
from grafias g
left join de_para dp on dp.ds_chave = g.ds_chave
