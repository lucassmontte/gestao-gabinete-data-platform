{#-
  1 linha por bairro (chave sem acento). nm_bairro = ds_bairro_chave (decisão do gabinete);
  nm_bairro_grafia_acentuada fica só como referência. Define também o distrito predominante.
  Grafia: a do de-para (seeds/de_para_bairros.csv); senão a grafia mais frequente, preferindo
  as com acento e caixa mista ("São José" ganha de "SÃO JOZÉ").
-#}
with registros as (
    select * from {{ ref('int_contatos__padronizados') }}
    where ds_bairro_chave is not null
),

grafias as (
    select
        ds_bairro_chave,
        coalesce(nm_bairro_forcado, nm_bairro_exibicao) as nm_grafia,
        sum(case
                when nm_bairro_forcado is not null then 1000
                when nm_bairro_exibicao = upper(nm_bairro_exibicao)
                  or nm_bairro_exibicao = lower(nm_bairro_exibicao) then 1
                else 10
            end) as nr_pontuacao,
        count(*) as qt_registros
    from registros
    group by 1, 2
),

grafia_escolhida as (
    select
        ds_bairro_chave,
        nm_grafia,
        row_number() over (partition by ds_bairro_chave order by nr_pontuacao desc, qt_registros desc, nm_grafia) as nr_rank
    from grafias
),

distritos as (
    select
        ds_bairro_chave,
        nm_distrito_informado,
        row_number() over (partition by ds_bairro_chave order by count(*) desc, nm_distrito_informado) as nr_rank
    from registros
    where nm_distrito_informado is not null
    group by 1, 2
),

grafias_originais as (
    select
        ds_bairro_chave,
        count(distinct ds_bairro_original) as qt_grafias_originais,
        {{ concatenar('ds_bairro_original', ' | ', 'ds_bairro_original') }} as ds_grafias_originais
    from (select distinct ds_bairro_chave, ds_bairro_original from registros where ds_bairro_original is not null) g
    group by 1
)

select
    g.ds_bairro_chave,
    -- decisão do gabinete (21/11/2026): o bairro gravado é a própria chave (maiúscula, sem acento)
    g.ds_bairro_chave                                                as nm_bairro,
    case when g.nm_grafia = upper(g.nm_grafia) or g.nm_grafia = lower(g.nm_grafia)
         then {{ nome_proprio('g.nm_grafia') }} else g.nm_grafia end as nm_bairro_grafia_acentuada,
    d.nm_distrito_informado                                          as nm_distrito,
    o.qt_grafias_originais,
    o.ds_grafias_originais,
    (select count(*) from registros r where r.ds_bairro_chave = g.ds_bairro_chave) as qt_registros
from grafia_escolhida g
left join distritos d on d.ds_bairro_chave = g.ds_bairro_chave and d.nr_rank = 1
left join grafias_originais o on o.ds_bairro_chave = g.ds_bairro_chave
where g.nr_rank = 1
