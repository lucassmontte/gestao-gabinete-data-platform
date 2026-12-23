-- Próxima rodada de limpeza de bairros: grafias que ainda podem ser a mesma coisa.
-- Pares já decididos pelo gabinete ficam em seeds/pares_revisados.csv e não aparecem de novo.
-- Rodar: dbt compile -s analise_bairros  e executar o SQL de target/compiled/... (ou ver a aba "Bairros semelhantes" do Excel)
with b as (select * from {{ ref('int_bairros__canonicos') }}),
revisados as (select ds_chave_a, ds_chave_b from {{ ref('pares_revisados') }} where tp_par = 'bairro')
select
    a.nm_bairro                                       as nm_bairro_a,
    a.qt_registros                                    as qt_a,
    c.nm_bairro                                       as nm_bairro_b,
    c.qt_registros                                    as qt_b,
    round({{ similaridade('a.ds_bairro_chave', 'c.ds_bairro_chave') }}, 2) as nr_similaridade
from b a
join b c on a.ds_bairro_chave < c.ds_bairro_chave
where ({{ similaridade('a.ds_bairro_chave', 'c.ds_bairro_chave') }} >= 0.70
   or a.ds_bairro_chave like '%' || c.ds_bairro_chave || '%'
   or c.ds_bairro_chave like '%' || a.ds_bairro_chave || '%')
  and not exists (
      select 1 from revisados r
      where (r.ds_chave_a = a.ds_bairro_chave and r.ds_chave_b = c.ds_bairro_chave)
         or (r.ds_chave_a = c.ds_bairro_chave and r.ds_chave_b = a.ds_bairro_chave))
order by nr_similaridade desc
