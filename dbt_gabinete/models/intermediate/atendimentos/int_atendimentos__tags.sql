{#-
  Tags de atendimento: 1 linha por (id_registro, atendimento, tag).
  O texto de observações já vem dividido por data em int_atendimentos__segmentos; cada atendimento
  recebe as tags encontradas no próprio trecho, com as datas daquele atendimento (abertura e limite).
  qt_mencoes = quantas vezes a regra aparece no trecho.

  Regras em seeds/regras_tags.csv (nm_grupo_tag + nm_tag validados pelo gabinete em 21/11/2026):
    ds_regex          -> padrão que identifica a tag (no texto sem acento e em maiúsculas)
    ds_regex_requer   -> só vale se o trecho também tiver este padrão (ex.: Pet - Vacinação exige PET)
    ds_regex_exclusao -> não vale se o trecho tiver este padrão (ex.: Vacinação humana exclui PET)
    fl_generica       -> tag genérica; é descartada se uma tag específica do mesmo grupo for encontrada
                         no mesmo atendimento
    fl_somente_sem_tag -> só vale para o ATENDIMENTO em que nenhuma outra regra encontrou tag
                          (por atendimento desde 25/11/2026; antes era por registro)
                          (ex.: "ACAO LIDERANCA A" sozinho; decisão do gabinete, 21/11/2026)
    ds_grupos_prevalecem -> a tag é descartada se o MESMO atendimento tiver outra tag de um grupo que case
                          com este padrão. Ex.: "Atendimento hospitalar" sai quando há exame/consulta/procedimento,
                          porque o hospital é só o local ("COLONOSCOPIA 14/09/26 HOSPITAL JEAN BITAR" = 1 tag).
                          Decisão do gabinete, 25/11/2026.
-#}
with textos as (
    select
        id_atendimento,
        id_registro,
        nr_atendimento,
        dt_abertura_atendimento,
        dt_limite_atendimento,
        cd_precisao_data,
        {{ chave_texto('ds_texto_atendimento') }} as ds_texto
    from {{ ref('int_atendimentos__segmentos') }}
),

regras as (select * from {{ ref('regras_tags') }}),

encontradas as (
    select
        t.id_atendimento,
        t.id_registro,
        t.nr_atendimento,
        t.dt_abertura_atendimento,
        t.dt_limite_atendimento,
        t.cd_precisao_data,
        r.nm_grupo_tag,
        r.nm_tag,
        r.fl_generica,
        r.fl_somente_sem_tag,
        r.ds_grupos_prevalecem,
        {{ regex_contar_col('t.ds_texto', 'r.ds_regex') }} as qt_mencoes
    from textos t
    cross join regras r
    where t.ds_texto is not null
      and {{ regex_contem_col('t.ds_texto', 'r.ds_regex') }}
      and (r.ds_regex_requer is null or {{ regex_contem_col('t.ds_texto', 'r.ds_regex_requer') }})
      and (r.ds_regex_exclusao is null or not {{ regex_contem_col('t.ds_texto', 'r.ds_regex_exclusao') }})
),

-- registros em que alguma regra normal encontrou tag: as regras "somente sem tag" não valem para eles
atendimentos_com_tag as (
    select distinct id_atendimento from encontradas where not fl_somente_sem_tag
),

filtradas as (
    select e.*
    from encontradas e
    where not e.fl_somente_sem_tag
       or e.id_atendimento not in (select id_atendimento from atendimentos_com_tag)
),

com_especifica as (
    select
        *,
        max(case when not fl_generica then 1 else 0 end)
            over (partition by id_atendimento, nm_grupo_tag) = 1 as fl_grupo_tem_especifica
    from filtradas
),

-- tags que ficam depois de descartar as genéricas do mesmo grupo
mantidas as (
    select * from com_especifica where not (fl_generica and fl_grupo_tem_especifica)
),

-- descarta a tag quando outra tag do mesmo atendimento é de um grupo que prevalece sobre ela
sem_redundancia as (
    select m.*
    from mantidas m
    where m.ds_grupos_prevalecem is null
       or not exists (
            select 1 from mantidas o
            where o.id_atendimento = m.id_atendimento
              and o.nm_tag <> m.nm_tag
              and {{ regex_contem_col('o.nm_grupo_tag', 'm.ds_grupos_prevalecem') }})
)

-- uma tag pode ter mais de uma regra (ex.: USG normal + grafias erradas só para atendimento sem tag)
select
    id_atendimento,
    id_registro,
    nr_atendimento,
    dt_abertura_atendimento,
    dt_limite_atendimento,
    cd_precisao_data,
    nm_grupo_tag,
    nm_tag,
    bool_and(fl_generica) as fl_generica,
    sum(qt_mencoes)       as qt_mencoes
from sem_redundancia
group by 1, 2, 3, 4, 5, 6, 7, 8
