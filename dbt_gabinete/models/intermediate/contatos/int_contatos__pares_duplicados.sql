{#-
  Pares de registros candidatos a serem a mesma pessoa, com a decisão (fl_unificar) e o motivo.
  Conflito = CPFs válidos diferentes OU datas de nascimento diferentes.

  Regra A: mesmo CPF (qualquer) e (nome semelhante OU mesma data de nascimento)
  Regra B: mesmo nome normalizado (2+ palavras) e sem conflito; nascimentos com até 31 dias de
           diferença contam como erro de digitação (decisão do gabinete, 21/11/2026)
  Regra C: mesmo telefone + mesma data de nascimento + similaridade de nome >=
           var(similaridade_minima_nome_telefone_nascimento) e sem CPFs válidos diferentes
           (nomes abreviados ou com erro de digitação: "Ana Paula Sousa" x "Ana Paola Sousa Lima")

  Decisão manual: seeds/pares_registros_revisados.csv prevalece sobre as regras (unificar / manter_separado).
  Par revisado não volta para conferência.

  "Nome semelhante" = similaridade de Levenshtein >= var(similaridade_minima_nome)
                      OU mesmo primeiro nome + (mesmo último nome OU todas as palavras de um contidas no outro)
                         ("Jose Lima" x "Jose Carlos dos Santos Lima";
                          "Maria Clara Souza" x "Maria Clara Souza dos Reis")
-#}
with r as (
    select id_registro, nm_contato_busca, qt_palavras_nome, ds_primeiro_nome, ds_ultimo_nome,
           nr_cpf, fl_cpf_valido, dt_nascimento
    from {{ ref('int_contatos__padronizados') }}
),

tel as (
    select distinct id_registro, nr_telefone_e164
    from {{ ref('int_contatos__telefones') }}
    where nr_telefone_e164 is not null
),

candidatos as (
    select a.id_registro as id_registro_a, b.id_registro as id_registro_b, 'A' as cd_regra
    from r a join r b on a.nr_cpf = b.nr_cpf and a.id_registro < b.id_registro

    union all
    select a.id_registro, b.id_registro, 'B'
    from r a join r b on a.nm_contato_busca = b.nm_contato_busca and a.id_registro < b.id_registro
    where a.qt_palavras_nome >= 2

    union all
    select distinct ta.id_registro, tb.id_registro, 'C'
    from tel ta
    join tel tb on ta.nr_telefone_e164 = tb.nr_telefone_e164 and ta.id_registro < tb.id_registro
    join r a on a.id_registro = ta.id_registro
    join r b on b.id_registro = tb.id_registro
    where a.dt_nascimento = b.dt_nascimento
),

avaliados as (
    select
        c.id_registro_a,
        c.id_registro_b,
        c.cd_regra,
        {{ similaridade('a.nm_contato_busca', 'b.nm_contato_busca') }} as nr_similaridade_nome,
        (a.ds_primeiro_nome = b.ds_primeiro_nome and least(a.qt_palavras_nome, b.qt_palavras_nome) >= 2
         and (a.ds_ultimo_nome = b.ds_ultimo_nome
              or {{ palavras_contidas('a.nm_contato_busca', 'b.nm_contato_busca') }}
              or {{ palavras_contidas('b.nm_contato_busca', 'a.nm_contato_busca') }}))  as fl_primeiro_ultimo_iguais,
        coalesce(a.dt_nascimento = b.dt_nascimento, false)             as fl_mesmo_nascimento,
        coalesce(abs({{ dias_entre('a.dt_nascimento', 'b.dt_nascimento') }}) <= 31, false) as fl_nascimento_proximo,
        coalesce(a.fl_cpf_valido and b.fl_cpf_valido and a.nr_cpf <> b.nr_cpf, false) as fl_conflito_cpf,
        (a.fl_cpf_valido and b.fl_cpf_valido and a.nr_cpf <> b.nr_cpf)
          or coalesce(a.dt_nascimento <> b.dt_nascimento, false)       as fl_conflito
    from candidatos c
    join r a on a.id_registro = c.id_registro_a
    join r b on b.id_registro = c.id_registro_b
),

decididos as (
    select
        *,
        (nr_similaridade_nome >= {{ var('similaridade_minima_nome') }} or fl_primeiro_ultimo_iguais) as fl_nome_semelhante
    from avaliados
),

por_regra as (
    select
        *,
        case
            when cd_regra = 'A' then fl_nome_semelhante or fl_mesmo_nascimento
            when cd_regra = 'B' then not fl_conflito_cpf and (fl_nascimento_proximo or not fl_conflito)
            when cd_regra = 'C' then not fl_conflito_cpf
                                 and (fl_nome_semelhante or nr_similaridade_nome >= {{ var('similaridade_minima_nome_telefone_nascimento') }})
        end as fl_unificar_regra,
        case
            when cd_regra = 'A' and not (fl_nome_semelhante or fl_mesmo_nascimento) then 'cpf_compartilhado'
            when cd_regra = 'B' and (fl_conflito_cpf or not fl_nascimento_proximo) and fl_conflito then 'homonimo_nao_unificado'
        end as cd_ponto_atencao
    from decididos
),

agregados as (
select
    id_registro_a,
    id_registro_b,
    {{ concatenar('cd_regra', ',', 'cd_regra') }}                          as cd_regras,
    max(nr_similaridade_nome)                                             as nr_similaridade_nome,
    max(case when fl_primeiro_ultimo_iguais then 1 else 0 end) = 1        as fl_primeiro_ultimo_iguais,
    max(case when fl_mesmo_nascimento then 1 else 0 end) = 1              as fl_mesmo_nascimento,
    max(case when fl_conflito then 1 else 0 end) = 1                      as fl_conflito,
    max(case when fl_unificar_regra then 1 else 0 end) = 1                as fl_unificar,
    case when max(case when fl_unificar_regra then 1 else 0 end) = 0
         then max(cd_ponto_atencao) end                                   as cd_ponto_atencao
from por_regra
group by 1, 2
),

revisados as (
    select
        case when id_registro_a < id_registro_b then id_registro_a else id_registro_b end as id_registro_a,
        case when id_registro_a < id_registro_b then id_registro_b else id_registro_a end as id_registro_b,
        cd_decisao,
        ds_motivo
    from {{ ref('pares_registros_revisados') }}
)

select
    g.id_registro_a,
    g.id_registro_b,
    g.cd_regras,
    g.nr_similaridade_nome,
    g.fl_primeiro_ultimo_iguais,
    g.fl_mesmo_nascimento,
    g.fl_conflito,
    g.fl_unificar                                                         as fl_unificar_regra,
    coalesce(r.cd_decisao = 'unificar', g.fl_unificar)                    as fl_unificar,
    r.cd_decisao is not null                                              as fl_revisado,
    r.cd_decisao,
    r.ds_motivo                                                           as ds_motivo_revisao,
    case when not coalesce(r.cd_decisao = 'unificar', g.fl_unificar) then g.cd_ponto_atencao end as cd_ponto_atencao
from agregados g
left join revisados r
       on r.id_registro_a = g.id_registro_a
      and r.id_registro_b = g.id_registro_b
