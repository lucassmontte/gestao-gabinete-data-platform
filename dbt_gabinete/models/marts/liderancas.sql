{#- 1 linha por liderança padronizada, ligada ao cadastro do contato que é a liderança (quando existe). -#}
with grafias as (
    select * from {{ ref('int_liderancas__canonicas') }}
),

liderancas as (
    select
        {{ gerar_id('L', chave_texto('nm_lideranca')) }}               as id_lideranca,
        nm_lideranca,
        {{ chave_texto('nm_lideranca') }}                              as nm_lideranca_busca,
        nm_lideranca like '(%'                                         as fl_categoria_especial,
        {{ concatenar('ds_valor_original', ' | ', 'ds_valor_original') }} as ds_grafias_encontradas,
        count(*)                                                       as qt_grafias,
        max(ds_status_de_para)                                         as ds_status_de_para
    from grafias
    group by 1, 2, 3, 4
),

contatos_lideranca as (
    select id_contato, nm_contato_busca from {{ ref('int_contatos__consolidados') }} where fl_lideranca
),

-- liga pelo nome padronizado ou por qualquer grafia original
vinculo_cadastro as (
    select l.id_lideranca, min(c.id_contato) as id_contato_lideranca
    from liderancas l
    join grafias g on {{ gerar_id('L', chave_texto('g.nm_lideranca')) }} = l.id_lideranca
    join contatos_lideranca c on c.nm_contato_busca in (l.nm_lideranca_busca, g.ds_chave)
    group by 1
),

vinculados as (
    select id_lideranca_vinculada as id_lideranca, count(*) as qt_contatos_vinculados
    from {{ ref('int_contatos__consolidados') }}
    where id_lideranca_vinculada is not null
    group by 1
)

select
    l.id_lideranca,
    l.nm_lideranca,
    l.fl_categoria_especial,
    v.id_contato_lideranca,
    coalesce(q.qt_contatos_vinculados, 0) as qt_contatos_vinculados,
    l.qt_grafias,
    l.ds_grafias_encontradas,
    l.ds_status_de_para
from liderancas l
left join vinculo_cadastro v on v.id_lideranca = l.id_lideranca
left join vinculados q on q.id_lideranca = l.id_lideranca
