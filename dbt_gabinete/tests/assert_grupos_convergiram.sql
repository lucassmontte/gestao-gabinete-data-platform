-- Falha se algum par marcado para unificar terminou em pessoas (id_contato) diferentes:
-- significa que var('iteracoes_agrupamento') precisa ser aumentada.
select d.id_registro_a, d.id_registro_b
from {{ ref('int_contatos__pares_duplicados') }} d
join {{ ref('int_contatos__grupos') }} a on a.id_registro = d.id_registro_a
join {{ ref('int_contatos__grupos') }} b on b.id_registro = d.id_registro_b
where d.fl_unificar and a.id_contato <> b.id_contato
