-- Todo registro do legado precisa chegar ao mart de histórico, e toda pessoa precisa ter ao menos 1 registro.
select 'registro_perdido' as problema, s.id_registro as id
from {{ ref('stg_legado__contatos') }} s
left join {{ ref('registros_legado') }} r using (id_registro)
where r.id_registro is null

union all

select 'contato_sem_registro', c.id_contato
from {{ ref('contatos') }} c
left join {{ ref('registros_legado') }} r using (id_contato)
where r.id_contato is null
