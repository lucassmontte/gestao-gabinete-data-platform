{#-
  1 linha por telefone encontrado em cada registro (formato longo).
  Fontes: Telefones (posição 1), Telefone Fixo (posição 2) e telefone digitado no campo Email (posição 3).
  Normaliza para E.164 (+55 DDD número).
  Celular antigo com 8 dígitos (tp_telefone = celular_8_digitos) recebe o 9 na frente (decisão de 21/11/2026):
  (91) 9000-0000 -> +5591990000000. Telefone com quantidade de dígitos inválida não é carregado.
-#}
with stg as (
    select
        id_registro,
        {{ somente_digitos('ds_telefone_whatsapp_original') }}   as ds_tel1,
        {{ somente_digitos('ds_telefone_secundario_original') }} as ds_tel2,
        case when {{ regex_contem('ds_email', '^[0-9]{10,11}$') }} then ds_email end as ds_tel3,
        ds_telefone_whatsapp_original                             as ds_orig1,
        ds_telefone_secundario_original                           as ds_orig2,
        ds_email                                                  as ds_orig3
    from {{ ref('stg_legado__contatos') }}
),

empilhado as (
    {% for n in [1, 2, 3] %}
    select
        id_registro,
        {{ n }} as nr_posicao,
        ds_orig{{ n }} as ds_telefone_original,
        case
            when ds_tel{{ n }} like '55%' and length(ds_tel{{ n }}) in (12, 13) then substr(ds_tel{{ n }}, 3)
            when length(ds_tel{{ n }}) = 9 and ds_tel{{ n }} like '9%' then '91' || ds_tel{{ n }}
            else ds_tel{{ n }}
        end as ds_nacional
    from stg
    where ds_tel{{ n }} is not null
    {{ 'union all' if not loop.last }}
    {% endfor %}
),

classificado as (
    select
        id_registro,
        nr_posicao,
        ds_telefone_original,
        case
            when length(ds_nacional) = 11 and substr(ds_nacional, 3, 1) = '9'                  then 'celular'
            when length(ds_nacional) = 10 and substr(ds_nacional, 3, 1) in ('2', '3', '4', '5') then 'fixo'
            when length(ds_nacional) = 10                                                       then 'celular_8_digitos'
            else 'invalido'
        end as tp_telefone,
        ds_nacional
    from empilhado
)

select
    id_registro,
    nr_posicao,
    tp_telefone,
    case
        when tp_telefone = 'celular_8_digitos' then '+55' || substr(ds_nacional, 1, 2) || '9' || substr(ds_nacional, 3)
        when tp_telefone <> 'invalido' then '+55' || ds_nacional
    end as nr_telefone_e164,
    ds_telefone_original
from classificado
