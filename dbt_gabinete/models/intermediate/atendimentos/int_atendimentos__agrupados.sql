{#-
  Agrupa as datas do mesmo registro em atendimentos (decisão do gabinete, 25/11/2026).
  Base: exemplos R000000000001 (23 a 26/03 = 1 atendimento) e R000000000002 (junho e setembro = 2 atendimentos).

  1 linha por trecho com data (id_atendimento de int_atendimentos__segmentos), com o grupo a que pertence.
  Regra: em ordem de data, um trecho entra no grupo atual se a sua data estiver até N dias da PRIMEIRA data
  do grupo (var janela_agrupamento_dias = 30); senão abre um grupo novo. Trecho sem data fica sozinho.
  id_atendimento_grupo = id do trecho mais antigo do grupo -> o atendimento agrupado mantém o id que já
  existia na nuvem para esse trecho.
-#}
{% set janela = var('janela_agrupamento_dias', 30) %}
with recursive base as (
    select
        id_atendimento,
        id_registro,
        nr_atendimento,
        dt_texto_corrigida as dt,
        row_number() over (partition by id_registro
                           order by case when dt_texto_corrigida is null then 1 else 0 end, dt_texto_corrigida, nr_atendimento) as nr_ordem
    from {{ ref('int_atendimentos__segmentos') }}
),

grupos as (
    select id_atendimento, id_registro, nr_ordem, dt, 1 as nr_grupo, dt as dt_inicio_grupo
    from base
    where nr_ordem = 1

    union all

    select
        b.id_atendimento,
        b.id_registro,
        b.nr_ordem,
        b.dt,
        case when b.dt is null or g.dt_inicio_grupo is null
                  or {{ dbt.datediff('g.dt_inicio_grupo', 'b.dt', 'day') }} > {{ janela }}
             then g.nr_grupo + 1 else g.nr_grupo end,
        case when b.dt is null or g.dt_inicio_grupo is null
                  or {{ dbt.datediff('g.dt_inicio_grupo', 'b.dt', 'day') }} > {{ janela }}
             then b.dt else g.dt_inicio_grupo end
    from grupos g
    join base b on b.id_registro = g.id_registro and b.nr_ordem = g.nr_ordem + 1
)

select
    id_atendimento,
    id_registro,
    nr_ordem,
    nr_grupo,
    first_value(id_atendimento) over (partition by id_registro, nr_grupo order by nr_ordem) as id_atendimento_grupo
from grupos
