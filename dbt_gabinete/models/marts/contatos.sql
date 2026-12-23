{#-
  CADASTRO PRINCIPAL: 1 linha por pessoa.
  As 32 primeiras colunas seguem o modelo do novo sistema (contatos-modelo-nomes-colunas.xlsx),
  na mesma ordem, com nomes no padrão de prefixos (ver seeds/dicionario_colunas.csv).
  As colunas seguintes são de apoio/governança.
-#}
with pontos as (
    select id_contato,
           {{ concatenar('cd_tipo', '; ', 'cd_tipo') }} as ds_pontos_atencao,
           count(*) as qt_pontos_atencao
    from (select distinct id_contato, cd_tipo from {{ ref('pontos_atencao') }}
          where id_contato is not null and cd_severidade <> '4-Info') x
    group by 1
),

-- CPF válido usado por mais de uma pessoa fica retido até a decisão (não pode ser chave única)
cpfs_repetidos as (
    select nr_cpf
    from {{ ref('int_contatos__consolidados') }}
    where nr_cpf is not null
    group by 1
    having count(*) > 1
)

select
    c.id_contato,
    -- ===== modelo do novo sistema (32 colunas) =====
    c.nm_contato,
    c.ds_email,
    c.dt_nascimento,
    c.nm_mae,
    case when r.nr_cpf is null then c.nr_cpf end    as nr_cpf,
    c.cd_sexo,
    c.ds_observacoes,
    c.fl_lideranca,
    c.nm_lideranca_vinculada,
    c.cd_nivel_apoio,
    c.ds_comunidades,
    c.nr_telefone_whatsapp,
    c.nr_telefone_secundario,
    c.dt_lancamento,
    c.nr_titulo_eleitor,
    c.nr_zona_eleitoral,
    c.nr_secao_eleitoral,
    c.ds_tags_contato,
    c.nm_local_votacao,
    c.nr_cep,
    c.nm_logradouro,
    c.nr_endereco,
    c.ds_complemento,
    c.nm_bairro,
    c.nm_cidade,
    c.sg_uf,
    c.nr_latitude,
    c.nr_longitude,
    c.ds_x_twitter,
    c.ds_facebook,
    c.ds_instagram,
    c.ds_linkedin,
    -- ===== apoio / governança =====
    c.id_lideranca_vinculada,
    c.ds_nivel_apoio,
    c.nm_contato_busca,
    c.nm_apelido,
    c.nm_distrito,
    c.nr_idade,
    case
        when c.nr_idade is null then null
        when c.nr_idade <= 15 then '00-15'
        when c.nr_idade <= 24 then '16-24'
        when c.nr_idade <= 34 then '25-34'
        when c.nr_idade <= 44 then '35-44'
        when c.nr_idade <= 59 then '45-59'
        when c.nr_idade <= 74 then '60-74'
        else '75+'
    end                                              as ds_faixa_etaria,
    coalesce(r.nr_cpf, c.nr_cpf_original_invalido)  as nr_cpf_pendente,
    case when r.nr_cpf is not null then 'cpf_compartilhado'
         when c.nr_cpf_original_invalido is not null then 'cpf_invalido' end as cd_motivo_cpf_pendente,
    c.ds_telefones_adicionais,
    c.fl_telefone_principal_celular,
    c.qt_telefones,
    c.ds_grupos_tags,
    c.qt_tags_distintas,
    c.qt_mencoes_atendimento,
    c.dt_ultimo_lancamento,
    c.qt_registros_legado,
    coalesce(pa.qt_pontos_atencao, 0)                as qt_pontos_atencao,
    pa.ds_pontos_atencao,
    c.ds_origem_registros
from {{ ref('int_contatos__consolidados') }} c
left join pontos pa on pa.id_contato = c.id_contato
left join cpfs_repetidos r on r.nr_cpf = c.nr_cpf
