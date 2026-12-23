{#-
  Atendimentos de cada registro: 1 linha por (id_registro, atendimento).
  O texto de observações é dividido pelas datas, porque cada data marca um atendimento diferente.

  Regra (decisão do gabinete, 21/11/2026): o que está escrito ANTES de uma data pertence àquela data.
    "CONSULTA UROLOGISTA EM 04/02/26. CONSULTA CARDIOLOGISTA EM 02/02/26"
       -> [04/02/26] consulta urologista | [02/02/26] consulta cardiologista
  Ajustes para os padrões de escrita do legado:
    1. Parênteses logo depois da data ficam com ela:  "DIA DA MULHER 08/03/2026 (OCULOS)"
    2. Data seguida de traço depois de vírgula abre o atendimento (o serviço vem depois):
       "Evento de bairro, Liderança X, 10/05 - clinico"
    3. Trecho sem data se junta ao atendimento seguinte (ou ao anterior, se for o último).
    4. Trechos do mesmo registro com a mesma data formam um único atendimento.
    5. Se o trecho tiver mais de uma data, vale a última.

  Datas reconhecidas: dd/mm/aa, dd/mm/aaaa, mm/aaaa, mm/aa, dd/mm (ano inferido) e "Agosto- 2026".
  cd_precisao_data: dia | mes | dia_ano_inferido | sem_data

  Datas do atendimento (decisão do gabinete, 25/11/2026):
    dt_abertura_atendimento = data de lançamento da planilha original (sempre preenchida).
    dt_limite_atendimento   = data escrita no texto, SÓ quando for depois do lançamento (agendamento).
                              Antes ou no mesmo dia do lançamento, ou sem data no texto: fica vazia.
    Ano fora de 2025-2026 é erro de digitação de 2026 (o legado só tem 2025 e 2026), ex.: 01/2006,
    02/1026, 18/04/269 -> fl_ano_corrigido. O texto como veio continua em ds_data_original.
    dt_data_texto = data lida no texto, sem correção; é a base do id_atendimento (não mudar, para
    manter os ids já carregados na nuvem).
-#}
{% set d_num = '\\b(?:[0-9]{1,2}/[0-9]{4}|[0-9]{1,2}/[0-9]{1,2}(?:/[0-9]{2,4})?)\\b' %}
{% set meses = 'JANEIRO|FEVEREIRO|MAR[CÇ]O|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO' %}
{% set d_mes = '\\b(?:' ~ meses ~ ')[^A-Z0-9]{0,5}(?:DE[^A-Z0-9]{1,3})?[0-9]{4}\\b' %}
{% set d_qualquer = '(?:' ~ d_num ~ '|' ~ d_mes ~ ')' %}
{% set str = dbt.type_string() %}

with registros as (
    select
        id_registro,
        dt_lancamento,
        ds_observacoes as ds_texto
    from {{ ref('int_contatos__padronizados') }}
    where ds_observacoes is not null
),

-- marca o fim de cada atendimento com §
marcados as (
    select
        id_registro,
        dt_lancamento,
        {{ regex_replace(
              regex_replace('ds_texto', '(?i)(' ~ d_qualquer ~ ')([ ]*\\([^)]*\\))?', '\\1\\2§'),
              '(?i),[ ]*(' ~ d_num ~ ')§([ ]*-[ ])', ', §\\1\\2') }} as ds_marcado
    from registros
),

segmentos as (
    select
        m.id_registro,
        m.dt_lancamento,
        s.nr_segmento,
        trim({{ regex_replace('s.ds_segmento', '^[^A-Za-z0-9(À-ÿ]+', '') }}) as ds_segmento,
        -- última data do trecho (a que não começa no meio de outro número)
        {{ regex_extract('s.ds_segmento', '(?i)^.*(?:^|[^0-9/])(' ~ d_qualquer ~ ')') }} as ds_data_original
    from marcados m
    {{ explodir_texto('m.ds_marcado', '§') }}
),

-- descarta trechos vazios ou só com pontuação
validos as (
    select * from segmentos where {{ chave_texto('ds_segmento') }} is not null
),

-- partes da data (sobre a data sem acento e em maiúsculas)
data_chave as (
    select *, upper({{ remover_acentos('ds_data_original') }}) as ds_data_chave from validos
),

partes as (
    select
        *,
        {{ para_inteiro(regex_extract('ds_data_chave', '^([0-9]+)/')) }}                  as nr_p1,
        {{ regex_extract('ds_data_chave', '^[0-9]+/([0-9]+)') }}                           as ds_p2,
        {{ para_inteiro(regex_extract('ds_data_chave', '^[0-9]+/([0-9]+)')) }}            as nr_p2,
        {{ regex_extract('ds_data_chave', '^[0-9]+/[0-9]+/([0-9]+)$') }}                   as ds_p3,
        {{ regex_extract('ds_data_chave', '^(' ~ meses | replace('[CÇ]', 'C') ~ ')') }}                           as nm_mes,
        {{ para_inteiro(regex_extract('ds_data_chave', '([0-9]{4})$')) }}                 as nr_ano_4
    from data_chave
),

componentes as (
    select
        *,
        case
            when nm_mes is not null then 1
            when ds_p3 is not null then nr_p1
            when length(ds_p2) = 4 or (nr_p2 > 12 and nr_p1 <= 12) then 1
            when nr_p1 is not null then nr_p1
        end as nr_dia,
        case
            when nm_mes is not null then
                case nm_mes when 'JANEIRO' then 1 when 'FEVEREIRO' then 2 when 'MARCO' then 3 when 'ABRIL' then 4
                            when 'MAIO' then 5 when 'JUNHO' then 6 when 'JULHO' then 7 when 'AGOSTO' then 8
                            when 'SETEMBRO' then 9 when 'OUTUBRO' then 10 when 'NOVEMBRO' then 11 else 12 end
            when ds_p3 is not null then nr_p2
            when length(ds_p2) = 4 or (nr_p2 > 12 and nr_p1 <= 12) then nr_p1
            when nr_p1 is not null then nr_p2
        end as nr_mes,
        case
            when nm_mes is not null then nr_ano_4
            when ds_p3 is not null then
                case when length(ds_p3) = 4 then {{ para_inteiro('ds_p3') }}
                     else 2000 + {{ modulo(para_inteiro('ds_p3'), 100) }} end
            when length(ds_p2) = 4 then nr_p2
            when nr_p2 > 12 and nr_p1 <= 12 then 2000 + nr_p2
        end as nr_ano_explicito,
        case
            when ds_data_original is null then 'sem_data'
            when nm_mes is not null or length(ds_p2) = 4 or (ds_p3 is null and nr_p2 > 12 and nr_p1 <= 12) then 'mes'
            when ds_p3 is not null then 'dia'
            else 'dia_ano_inferido'
        end as cd_precisao_data
    from partes
),

-- dd/mm sem ano: usa o ano mais recente (2020-2030) escrito no próprio registro; senão, o ano do lançamento
ano_inferido as (
    select
        *,
        coalesce(
            nr_ano_explicito,
            max(case when nr_ano_explicito between 2020 and 2030 then nr_ano_explicito end) over (partition by id_registro),
            {{ ano('dt_lancamento') }}
        ) as nr_ano
    from componentes
),

datas as (
    select
        *,
        {{ para_data(
             "cast(nr_ano as " ~ str ~ ") || '-' || lpad(cast(nr_mes as " ~ str ~ "), 2, '0') || '-' || lpad(cast(nr_dia as " ~ str ~ "), 2, '0')",
             '%Y-%m-%d') }} as dt_atendimento,
        {{ para_data(
             "cast(case when nr_ano between 2025 and 2026 then nr_ano else 2026 end as " ~ str ~ ") || '-' || lpad(cast(nr_mes as " ~ str ~ "), 2, '0') || '-' || lpad(cast(nr_dia as " ~ str ~ "), 2, '0')",
             '%Y-%m-%d') }} as dt_texto_corrigida,
        nr_ano not between 2025 and 2026 as fl_ano_corrigido
    from ano_inferido
),

-- cada trecho é ancorado num trecho com data: o próximo; se não houver, o anterior
ancorados as (
    select
        *,
        coalesce(
            min(case when ds_data_original is not null then nr_segmento end)
                over (partition by id_registro order by nr_segmento rows between current row and unbounded following),
            max(case when ds_data_original is not null then nr_segmento end)
                over (partition by id_registro order by nr_segmento rows between unbounded preceding and current row)
        ) as nr_segmento_ancora
    from datas
),

com_data_ancora as (
    select
        a.id_registro,
        a.nr_segmento,
        a.ds_segmento,
        d.ds_data_original,
        d.dt_atendimento,
        d.dt_texto_corrigida,
        coalesce(d.fl_ano_corrigido, false) as fl_ano_corrigido,
        coalesce(d.cd_precisao_data, 'sem_data') as cd_precisao_data,
        -- mesma data no mesmo registro = mesmo atendimento
        coalesce(cast(d.dt_atendimento as {{ str }}), d.ds_data_original, 'sem data') as ds_chave_atendimento
    from ancorados a
    left join datas d
           on d.id_registro = a.id_registro
          and d.nr_segmento = a.nr_segmento_ancora
),

atendimentos as (
    select
        id_registro,
        ds_chave_atendimento,
        min(nr_segmento)                                         as nr_primeiro_segmento,
        count(*)                                                 as qt_trechos,
        max(dt_atendimento)                                      as dt_atendimento,
        max(dt_texto_corrigida)                                  as dt_texto_corrigida,
        bool_or(fl_ano_corrigido)                                as fl_ano_corrigido,
        max(cd_precisao_data)                                    as cd_precisao_data,
        max(ds_data_original)                                    as ds_data_original,
        {{ concatenar('ds_segmento', ' ', 'nr_segmento') }}     as ds_texto_atendimento
    from com_data_ancora
    group by 1, 2
)

select
    {{ gerar_id('A', "a.id_registro || '|' || a.ds_chave_atendimento") }} as id_atendimento,
    a.id_registro,
    row_number() over (partition by a.id_registro order by a.nr_primeiro_segmento) as nr_atendimento,
    count(*) over (partition by a.id_registro)                                      as qt_atendimentos_registro,
    r.dt_lancamento                                                                  as dt_abertura_atendimento,
    case when a.dt_texto_corrigida > r.dt_lancamento then a.dt_texto_corrigida end  as dt_limite_atendimento,
    a.dt_atendimento                                                                 as dt_data_texto,
    a.dt_texto_corrigida,
    a.fl_ano_corrigido,
    cd_precisao_data,
    ds_data_original,
    qt_trechos,
    ds_texto_atendimento
from atendimentos a
join (select distinct id_registro, dt_lancamento from registros) r on r.id_registro = a.id_registro
