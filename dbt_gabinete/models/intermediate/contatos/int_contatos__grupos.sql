{#-
  Atribui um id_contato a cada registro: registros ligados (direta ou indiretamente) por pares
  com fl_unificar = true formam a mesma pessoa (componentes conexos).
  Técnica: propagação do menor rótulo, var(iteracoes_agrupamento) vezes.
  O teste tests/assert_grupos_convergiram.sql garante que as iterações bastaram.
-#}
with arestas as (
    select id_registro_a as id_origem, id_registro_b as id_destino
    from {{ ref('int_contatos__pares_duplicados') }} where fl_unificar
    union all
    select id_registro_b, id_registro_a
    from {{ ref('int_contatos__pares_duplicados') }} where fl_unificar
),

rotulo_0 as (
    select id_registro, id_registro as ds_rotulo
    from {{ ref('int_contatos__padronizados') }}
)

{% for i in range(1, var('iteracoes_agrupamento') + 1) %}
, rotulo_{{ i }} as (
    select
        r.id_registro,
        least(r.ds_rotulo, coalesce(min(v.ds_rotulo), r.ds_rotulo)) as ds_rotulo
    from rotulo_{{ i - 1 }} r
    left join arestas a on a.id_origem = r.id_registro
    left join rotulo_{{ i - 1 }} v on v.id_registro = a.id_destino
    group by r.id_registro, r.ds_rotulo
)
{% endfor %}

select
    id_registro,
    {{ gerar_id('C', 'ds_rotulo') }} as id_contato,
    count(*) over (partition by ds_rotulo) as qt_registros_grupo
from rotulo_{{ var('iteracoes_agrupamento') }}
