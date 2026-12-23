-- Próxima rodada de limpeza de lideranças: nomes parecidos ou contidos um no outro.
-- Pares já decididos pelo gabinete ficam em seeds/pares_revisados.csv e não aparecem de novo.
with l as (
    select *, {{ chave_texto('nm_lideranca') }} as ds_chave
    from {{ ref('liderancas') }} where not fl_categoria_especial
),
revisados as (select ds_chave_a, ds_chave_b from {{ ref('pares_revisados') }} where tp_par = 'lideranca')
select
    a.nm_lideranca                                    as nm_lideranca_a,
    a.qt_contatos_vinculados                          as qt_a,
    b.nm_lideranca                                    as nm_lideranca_b,
    b.qt_contatos_vinculados                          as qt_b,
    round({{ similaridade('a.ds_chave', 'b.ds_chave') }}, 2) as nr_similaridade
from l a
join l b on a.id_lideranca < b.id_lideranca
where ({{ similaridade('a.ds_chave', 'b.ds_chave') }} >= 0.6
   or {{ regex_extract('a.ds_chave', '^([^ ]+)') }} = {{ regex_extract('b.ds_chave', '^([^ ]+)') }}
   or {{ regex_extract('a.ds_chave', '([^ ]+)$') }} = {{ regex_extract('b.ds_chave', '([^ ]+)$') }})
  and not exists (
      select 1 from revisados r
      where (r.ds_chave_a = a.ds_chave and r.ds_chave_b = b.ds_chave)
         or (r.ds_chave_a = b.ds_chave and r.ds_chave_b = a.ds_chave))
order by nr_similaridade desc
