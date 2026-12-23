{# Valores que o sistema antigo usava para "vazio" #}
{% macro nulo_legado(col) -%}
case when trim({{ col }}) in ('- - -', '', '''', '(__) _____-____', '-', '--') then null
     else trim({{ regex_replace(col, '\\s+', ' ') }}) end
{%- endmacro %}

{# Chave de comparação: sem acento, maiúsculo, só letras/números, espaços simples #}
{% macro chave_texto(col) -%}
nullif(trim({{ regex_replace(regex_replace('upper(' ~ remover_acentos(col) ~ ')', '[^A-Z0-9 ]', ' '), ' +', ' ') }}), '')
{%- endmacro %}

{% macro somente_digitos(col) -%}
nullif({{ regex_replace(col, '[^0-9]', '') }}, '')
{%- endmacro %}

{# CPF válido: 11 dígitos, não repetidos, dígitos verificadores corretos #}
{% macro cpf_valido(c) -%}
(case
  when {{ c }} is null or length({{ c }}) <> 11 then false
  when {{ c }} = repeat(substr({{ c }}, 1, 1), 11) then false
  else {{ modulo(modulo('(' ~ cpf_soma(c, 9) ~ ') * 10', 11), 10) }} = cast(substr({{ c }}, 10, 1) as integer)
   and {{ modulo(modulo('(' ~ cpf_soma(c, 10) ~ ') * 10', 11), 10) }} = cast(substr({{ c }}, 11, 1) as integer)
end)
{%- endmacro %}
{% macro cpf_soma(c, n) -%}
{%- for i in range(1, n + 1) -%}
cast(substr({{ c }}, {{ i }}, 1) as integer) * {{ n + 2 - i }}{{ ' + ' if not loop.last }}
{%- endfor -%}
{%- endmacro %}
