{#-
  1 linha por registro legado, com limpeza e validação campo a campo.
  Cada correção ou problema vira uma coluna fl_* (usada depois em pontos_atencao).
-#}
with stg as (
    select * from {{ ref('stg_legado__contatos') }}
),

ufs as (select * from {{ ref('ufs') }}),
de_para_bairros as (select * from {{ ref('de_para_bairros') }}),

-- Nome: separa apelido entre parênteses e remove dígitos
nomes as (
    select
        id_registro,
        {{ regex_extract('nm_contato', '\\(([^)]*)\\)') }} as nm_apelido_bruto,
        trim({{ regex_replace(regex_replace(regex_replace('nm_contato', '\\([^)]*\\)', ''), '[0-9]', ''), ' +', ' ') }}) as nm_contato_sem_apelido,
        {{ regex_contem('nm_contato', '[0-9]') }} as fl_nome_com_digito
    from stg
),

-- Campos fora do lugar no legado
corrigidos as (
    select
        s.*,
        n.nm_apelido_bruto,
        n.nm_contato_sem_apelido,
        coalesce(n.fl_nome_com_digito, false) as fl_nome_com_digito,
        -- telefone digitado no campo Email
        case when {{ regex_contem('s.ds_email', '^[0-9]{10,11}$') }} then s.ds_email end      as ds_telefone_no_email,
        -- bairro digitado no campo Zona (zona eleitoral é numérica)
        case when s.nr_zona_eleitoral is not null
              and not {{ regex_contem('s.nr_zona_eleitoral', '^[0-9]+$') }} then s.nr_zona_eleitoral end as ds_bairro_na_zona,
        -- texto de atendimento digitado no campo Twitter
        case when s.ds_x_twitter is not null and length(s.ds_x_twitter) > 40 then s.ds_x_twitter end as ds_observacao_no_twitter
    from stg s
    left join nomes n using (id_registro)
),

base as (
    select
        c.*,
        {{ somente_digitos('c.ds_cpf_original') }}                         as nr_cpf_digitos,
        {{ somente_digitos('c.ds_cep_original') }}                         as ds_cep_digitos,
        coalesce(c.nm_bairro, c.ds_bairro_na_zona)                         as ds_bairro_bruto
    from corrigidos c
),

-- Bairro: "Vila Verde (Distrito Norte)" -> bairro "Vila Verde" + distrito "Distrito Norte"
bairros as (
    select
        id_registro,
        {{ chave_texto(regex_extract('ds_bairro_bruto', '\\(([^)]*)\\)')) }} as ds_parenteses_chave,
        trim({{ regex_replace(regex_replace('ds_bairro_bruto', '\\([^)]*\\)', ''), ' - .*$', '') }}) as nm_bairro_exibicao
    from base
),

bairros_chave as (
    select
        b.*,
        {{ chave_texto('b.nm_bairro_exibicao') }} as ds_bairro_chave_original
    from bairros b
),

bairros_final as (
    select
        bc.id_registro,
        bc.nm_bairro_exibicao,
        bc.ds_bairro_chave_original,
        dp.nm_bairro_canonico                                       as nm_bairro_forcado,
        dp.ds_chave_original is not null                            as fl_bairro_de_para,
        case when dp.ds_chave_original is not null
             then {{ chave_texto('dp.nm_bairro_canonico') }}
             else bc.ds_bairro_chave_original end                   as ds_bairro_chave,
        case
            when bc.ds_parenteses_chave = 'DISTRITO NORTE'  or bc.ds_bairro_chave_original in ('DISTRITO NORTE', 'DIST NORTE') then 'Distrito Norte'
            when bc.ds_parenteses_chave = 'DISTRITO ILHA'   or bc.ds_bairro_chave_original = 'DISTRITO ILHA'               then 'Distrito Ilha'
            when bc.ds_parenteses_chave = 'DISTRITO PRAIA' or bc.ds_bairro_chave_original = 'DISTRITO PRAIA'             then 'Distrito Praia'
        end                                                         as nm_distrito_informado,
        coalesce(nullif(dp.nm_cidade_forcada, ''),
                 case when bc.ds_parenteses_chave = 'CIDADE VIZINHA' then 'Cidade Vizinha' end) as nm_cidade_forcada
    from bairros_chave bc
    left join de_para_bairros dp on dp.ds_chave_original = bc.ds_bairro_chave_original
),

telefones_flags as (
    select
        id_registro,
        max(case when tp_telefone = 'invalido' then 1 else 0 end) = 1           as fl_telefone_invalido,
        max(case when tp_telefone = 'celular_8_digitos' then 1 else 0 end) = 1  as fl_telefone_8_digitos
    from {{ ref('int_contatos__telefones') }}
    group by id_registro
),

final as (
    select
        b.id_registro,

        -- identificação
        {{ nome_proprio('b.nm_contato_sem_apelido') }}                     as nm_contato,
        {{ chave_texto('b.nm_contato_sem_apelido') }}                      as nm_contato_busca,
        {{ nome_proprio('trim(b.nm_apelido_bruto)') }}                     as nm_apelido,
        case when {{ regex_contem('b.ds_email', '@') }} then lower(b.ds_email) end as ds_email,
        case when {{ ano('b.dt_nascimento') }} >= 1900
              and b.dt_nascimento <= {{ data_referencia() }} then b.dt_nascimento end as dt_nascimento,
        {{ nome_proprio('b.nm_mae') }}                                     as nm_mae,
        b.nr_cpf_digitos                                                   as nr_cpf,
        {{ cpf_valido('b.nr_cpf_digitos') }}                               as fl_cpf_valido,
        case when b.cd_sexo in ('F', 'M') then b.cd_sexo end               as cd_sexo,

        -- observações / atendimentos
        case when b.ds_observacao_no_twitter is not null
             then coalesce(b.ds_observacoes || ' | ', '') || b.ds_observacao_no_twitter
             else b.ds_observacoes end                                     as ds_observacoes,

        -- liderança e apoio
        b.fl_lideranca,
        b.nm_lideranca_vinculada                                           as nm_lideranca_vinculada_original,
        {{ para_inteiro(regex_extract('b.ds_nivel_apoio', 'N[ií]vel ([0-9])')) }} as cd_nivel_apoio,
        {{ regex_extract('b.ds_nivel_apoio', ' - (.*)$') }}                as ds_nivel_apoio,

        -- colunas vazias no legado, mantidas para o novo sistema
        b.ds_comunidades,
        b.nr_titulo_eleitor,
        case when b.ds_bairro_na_zona is null then b.nr_zona_eleitoral end as nr_zona_eleitoral,
        b.nr_secao_eleitoral,
        b.ds_tags_contato                                                  as ds_tags_contato_legado,
        b.nm_local_votacao,
        case when b.ds_observacao_no_twitter is null then b.ds_x_twitter end as ds_x_twitter,
        b.ds_facebook,
        b.ds_instagram,
        b.ds_linkedin,

        -- endereço
        case when length(b.ds_cep_digitos) = 8 then b.ds_cep_digitos end  as nr_cep,
        b.nm_logradouro,
        b.nr_endereco,
        b.ds_complemento,
        bf.nm_bairro_exibicao,
        bf.nm_bairro_forcado,
        bf.ds_bairro_chave,
        bf.nm_distrito_informado,
        coalesce(bf.nm_cidade_forcada, b.nm_cidade,
                 case when b.ds_cep_digitos like '00%' then 'Cidade Exemplo' end)  as nm_cidade,
        coalesce(u.sg_uf,
                 case when coalesce(bf.nm_cidade_forcada, b.nm_cidade) in ('Cidade Exemplo', 'Cidade Vizinha', 'Cidade Próxima')
                        or b.ds_cep_digitos like '00%' then 'SP' end)      as sg_uf,
        case when b.nm_cidade is null and bf.nm_cidade_forcada is null
              and b.ds_cep_digitos like '00%' then true else false end     as fl_cidade_inferida_cep,

        -- coordenadas: descarta fora da região atendida
        case when b.nr_latitude between {{ var('regiao_lat_min') }} and {{ var('regiao_lat_max') }}
              and b.nr_longitude between {{ var('regiao_lon_min') }} and {{ var('regiao_lon_max') }}
             then true else false end                                      as fl_coordenada_valida,

        b.nr_latitude                                                      as nr_latitude_original,
        b.nr_longitude                                                     as nr_longitude_original,

        b.dt_lancamento,

        -- flags de qualidade
        b.nr_cpf_digitos is not null and not {{ cpf_valido('b.nr_cpf_digitos') }} as fl_cpf_invalido,
        b.dt_nascimento is not null and {{ ano('b.dt_nascimento') }} < 1900        as fl_nascimento_invalido,
        b.dt_nascimento is not null and {{ ano('b.dt_nascimento') }} >= 1900
            and {{ dias_entre('b.dt_nascimento', data_referencia()) }} / 365.25 > 100 as fl_nascimento_suspeito,
        b.fl_nome_com_digito,
        coalesce(tf.fl_telefone_invalido, false)                           as fl_telefone_invalido,
        coalesce(tf.fl_telefone_8_digitos, false)                          as fl_telefone_8_digitos,
        b.ds_telefone_no_email is not null                                 as fl_telefone_no_email,
        b.ds_bairro_na_zona is not null                                    as fl_bairro_na_zona,
        b.ds_observacao_no_twitter is not null                             as fl_observacao_no_twitter,

        -- valores originais para auditoria
        b.ds_cpf_original,
        b.ds_data_nascimento_original,
        b.ds_telefone_whatsapp_original,
        b.ds_telefone_secundario_original,
        b.ds_email                                                         as ds_email_original,
        b.nr_zona_eleitoral                                                as ds_zona_original,
        b.ds_x_twitter                                                     as ds_twitter_original,
        b.nm_bairro                                                        as ds_bairro_original,
        b.nm_contato                                                       as nm_contato_original,

        b.nm_arquivo_origem,
        b.nr_linha_origem
    from base b
    left join bairros_final bf using (id_registro)
    left join telefones_flags tf using (id_registro)
    left join ufs u on u.nm_estado = b.nm_estado
)

select
    *,
    {{ qt_palavras('nm_contato_busca') }}                    as qt_palavras_nome,
    {{ regex_extract('nm_contato_busca', '^([^ ]+)') }}      as ds_primeiro_nome,
    {{ regex_extract('nm_contato_busca', '([^ ]+)$') }}      as ds_ultimo_nome,
    case when fl_coordenada_valida then nr_latitude_original end  as nr_latitude,
    case when fl_coordenada_valida then nr_longitude_original end as nr_longitude,
    nr_latitude_original is not null and not fl_coordenada_valida as fl_coordenada_fora_regiao
from final
