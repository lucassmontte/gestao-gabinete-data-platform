{#-
  Funções com sintaxe diferente entre DuckDB (dev local) e BigQuery (prod).
  default__  = DuckDB   |   bigquery__ = BigQuery
  Padrões de regex são escritos uma vez só (sintaxe RE2, usada pelos dois bancos).
-#}

{# ----------------------------------------------------------------- regex #}
{% macro regex_replace(col, padrao, troca) %}{{ return(adapter.dispatch('regex_replace')(col, padrao, troca)) }}{% endmacro %}
{% macro default__regex_replace(col, padrao, troca) %}regexp_replace({{ col }}, '{{ padrao }}', '{{ troca }}', 'g'){% endmacro %}
{% macro bigquery__regex_replace(col, padrao, troca) %}regexp_replace({{ col }}, r'{{ padrao }}', r'{{ troca }}'){% endmacro %}

{# Quebra um texto por um separador: gera s.nr_segmento (1, 2, ...) e s.ds_segmento. Usar como cláusula de join. #}
{% macro explodir_texto(col, sep) %}{{ return(adapter.dispatch('explodir_texto')(col, sep)) }}{% endmacro %}
{% macro default__explodir_texto(col, sep) -%}
cross join lateral (
    select unnest(string_split({{ col }}, '{{ sep }}')) as ds_segmento,
           unnest(generate_series(1, len(string_split({{ col }}, '{{ sep }}')))) as nr_segmento
) s
{%- endmacro %}
{% macro bigquery__explodir_texto(col, sep) -%}
cross join unnest(array(
    select as struct seg as ds_segmento, off + 1 as nr_segmento
    from unnest(split({{ col }}, '{{ sep }}')) as seg with offset as off
)) as s
{%- endmacro %}

{% macro regex_extract(col, padrao) %}{{ return(adapter.dispatch('regex_extract')(col, padrao)) }}{% endmacro %}
{# padrao deve ter exatamente 1 grupo de captura #}
{% macro default__regex_extract(col, padrao) %}nullif(regexp_extract({{ col }}, '{{ padrao }}', 1), ''){% endmacro %}
{% macro bigquery__regex_extract(col, padrao) %}regexp_extract({{ col }}, r'{{ padrao }}'){% endmacro %}

{% macro regex_contem(col, padrao_literal) %}{{ return(adapter.dispatch('regex_contem')(col, padrao_literal)) }}{% endmacro %}
{% macro default__regex_contem(col, padrao_literal) %}regexp_matches({{ col }}, '{{ padrao_literal }}'){% endmacro %}
{% macro bigquery__regex_contem(col, padrao_literal) %}regexp_contains({{ col }}, r'{{ padrao_literal }}'){% endmacro %}

{# padrão vindo de uma COLUNA (seed de regras) #}
{% macro regex_contem_col(col, col_padrao) %}{{ return(adapter.dispatch('regex_contem_col')(col, col_padrao)) }}{% endmacro %}
{% macro default__regex_contem_col(col, col_padrao) %}regexp_matches({{ col }}, {{ col_padrao }}){% endmacro %}
{% macro bigquery__regex_contem_col(col, col_padrao) %}regexp_contains({{ col }}, {{ col_padrao }}){% endmacro %}

{% macro regex_contar_col(col, col_padrao) %}{{ return(adapter.dispatch('regex_contar_col')(col, col_padrao)) }}{% endmacro %}
{% macro default__regex_contar_col(col, col_padrao) %}len(regexp_extract_all({{ col }}, {{ col_padrao }})){% endmacro %}
{% macro bigquery__regex_contar_col(col, col_padrao) %}array_length(regexp_extract_all({{ col }}, {{ col_padrao }})){% endmacro %}

{# ----------------------------------------------------------------- texto #}
{% macro remover_acentos(col) %}{{ return(adapter.dispatch('remover_acentos')(col)) }}{% endmacro %}
{% macro default__remover_acentos(col) %}strip_accents({{ col }}){% endmacro %}
{% macro bigquery__remover_acentos(col) %}regexp_replace(normalize({{ col }}, NFD), r'\p{M}', ''){% endmacro %}

{# Nome próprio pt-BR: "MARIA DA SILVA" -> "Maria da Silva" #}
{% macro nome_proprio(col) %}{{ return(adapter.dispatch('nome_proprio')(col)) }}{% endmacro %}
{% macro default__nome_proprio(col) -%}
array_to_string(list_transform(string_split(lower({{ col }}), ' '),
  lambda w: case when w in ('da','de','do','das','dos','e','di','du') then w
                 else upper(left(w, 1)) || substr(w, 2) end), ' ')
{%- endmacro %}
{% macro bigquery__nome_proprio(col) -%}
(select string_agg(case when w in ('da','de','do','das','dos','e','di','du') then w
                        else concat(upper(substr(w, 1, 1)), substr(w, 2)) end, ' ' order by o)
   from unnest(split(lower({{ col }}), ' ')) as w with offset as o)
{%- endmacro %}

{% macro qt_palavras(col) %}{{ return(adapter.dispatch('qt_palavras')(col)) }}{% endmacro %}
{% macro default__qt_palavras(col) %}len(string_split({{ col }}, ' ')){% endmacro %}
{% macro bigquery__qt_palavras(col) %}array_length(split({{ col }}, ' ')){% endmacro %}

{% macro similaridade(a, b) %}{{ return(adapter.dispatch('similaridade')(a, b)) }}{% endmacro %}
{% macro default__similaridade(a, b) %}(1.0 - levenshtein({{ a }}, {{ b }}) / greatest(length({{ a }}), length({{ b }}))::double){% endmacro %}
{% macro bigquery__similaridade(a, b) %}(1.0 - edit_distance({{ a }}, {{ b }}) / cast(greatest(length({{ a }}), length({{ b }})) as float64)){% endmacro %}

{# true se todas as palavras de a aparecem em b #}
{% macro palavras_contidas(a, b) %}{{ return(adapter.dispatch('palavras_contidas')(a, b)) }}{% endmacro %}
{% macro default__palavras_contidas(a, b) %}list_has_all(string_split({{ b }}, ' '), string_split({{ a }}, ' ')){% endmacro %}
{% macro bigquery__palavras_contidas(a, b) %}(select logical_and(p in unnest(split({{ b }}, ' '))) from unnest(split({{ a }}, ' ')) as p){% endmacro %}

{# ----------------------------------------------------------------- tipos / datas #}
{% macro para_data(col, formato) %}{{ return(adapter.dispatch('para_data')(col, formato)) }}{% endmacro %}
{% macro default__para_data(col, formato) %}cast(try_strptime({{ col }}, '{{ formato }}') as date){% endmacro %}
{% macro bigquery__para_data(col, formato) %}safe.parse_date('{{ formato }}', {{ col }}){% endmacro %}

{% macro para_decimal(col) %}{{ return(adapter.dispatch('para_decimal')(col)) }}{% endmacro %}
{% macro default__para_decimal(col) %}try_cast({{ col }} as double){% endmacro %}
{% macro bigquery__para_decimal(col) %}safe_cast({{ col }} as float64){% endmacro %}

{% macro para_inteiro(col) %}{{ return(adapter.dispatch('para_inteiro')(col)) }}{% endmacro %}
{% macro default__para_inteiro(col) %}try_cast({{ col }} as integer){% endmacro %}
{% macro bigquery__para_inteiro(col) %}safe_cast({{ col }} as int64){% endmacro %}

{% macro dias_entre(inicio, fim) %}{{ return(adapter.dispatch('dias_entre')(inicio, fim)) }}{% endmacro %}
{% macro default__dias_entre(inicio, fim) %}date_diff('day', {{ inicio }}, {{ fim }}){% endmacro %}
{% macro bigquery__dias_entre(inicio, fim) %}date_diff({{ fim }}, {{ inicio }}, day){% endmacro %}

{% macro data_referencia() %}
  {%- if var('data_referencia') -%} date '{{ var("data_referencia") }}' {%- else -%} current_date {%- endif -%}
{% endmacro %}

{% macro ano(col) %}extract(year from {{ col }}){% endmacro %}

{% macro modulo(a, b) %}{{ return(adapter.dispatch('modulo')(a, b)) }}{% endmacro %}
{% macro default__modulo(a, b) %}(({{ a }}) % ({{ b }})){% endmacro %}
{% macro bigquery__modulo(a, b) %}mod({{ a }}, {{ b }}){% endmacro %}

{% macro gerar_id(prefixo, expr) %}{{ return(adapter.dispatch('gerar_id')(prefixo, expr)) }}{% endmacro %}
{% macro default__gerar_id(prefixo, expr) %}('{{ prefixo }}' || left(md5({{ expr }}), 12)){% endmacro %}
{% macro bigquery__gerar_id(prefixo, expr) %}concat('{{ prefixo }}', left(to_hex(md5({{ expr }})), 12)){% endmacro %}

{# ----------------------------------------------------------------- agregações #}
{# valor não nulo mais recente dentro do grupo #}
{% macro mais_recente(col, ordem) %}{{ return(adapter.dispatch('mais_recente')(col, ordem)) }}{% endmacro %}
{% macro default__mais_recente(col, ordem) %}first({{ col }} order by {{ ordem }} desc nulls last) filter (where {{ col }} is not null){% endmacro %}
{% macro bigquery__mais_recente(col, ordem) %}array_agg({{ col }} ignore nulls order by {{ ordem }} desc limit 1)[safe_offset(0)]{% endmacro %}

{% macro concatenar(col, sep, ordem) %}{{ return(adapter.dispatch('concatenar')(col, sep, ordem)) }}{% endmacro %}
{% macro default__concatenar(col, sep, ordem) %}string_agg({{ col }}, '{{ sep }}' order by {{ ordem }}){% endmacro %}
{% macro bigquery__concatenar(col, sep, ordem) %}string_agg({{ col }}, '{{ sep }}' order by {{ ordem }}){% endmacro %}
