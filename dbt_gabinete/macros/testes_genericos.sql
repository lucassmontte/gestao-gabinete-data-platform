{# Combinação de colunas única (equivalente ao dbt_utils.unique_combination_of_columns, sem pacote externo) #}
{% test dbt_utils_like_unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as qt
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}

{# CPF preenchido precisa ter dígito verificador válido #}
{% test cpf_valido(model, column_name) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null and not {{ cpf_valido(column_name) }}
{% endtest %}

{# Telefone no formato E.164 brasileiro #}
{% test telefone_e164(model, column_name) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null and not {{ regex_contem(column_name, '^\\+55[0-9]{10,11}$') }}
{% endtest %}
