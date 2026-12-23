{#-
  STAGING: 1 linha por registro do sistema antigo.
  Somente: renomear para o padrão novo, transformar "- - -" em nulo, aparar espaços e converter tipos.
  Nenhuma regra de negócio aqui (isso fica na camada intermediate).
-#}
with fonte as (
    select * from {{ source('legado', 'contatos_legado') }}
),

renomeado as (
    select
        {{ gerar_id('R', "nm_arquivo_origem || '|' || nr_linha_origem") }}   as id_registro,
        {{ nulo_legado('nome') }}                     as nm_contato,
        {{ nulo_legado('email') }}                    as ds_email,
        {{ nulo_legado('data_de_nascimento') }}       as ds_data_nascimento_original,
        {{ nulo_legado('nome_da_mae') }}              as nm_mae,
        {{ nulo_legado('cpf') }}                      as ds_cpf_original,
        {{ nulo_legado('sexo') }}                     as cd_sexo,
        {{ nulo_legado('descricao') }}                as ds_observacoes,
        {{ nulo_legado('e_lideranca') }}              as ds_e_lideranca_original,
        {{ nulo_legado('ligacao_com_lideranca') }}    as nm_lideranca_vinculada,
        {{ nulo_legado('nivel') }}                    as ds_nivel_apoio,
        {{ nulo_legado('comunidades') }}              as ds_comunidades,
        {{ nulo_legado('telefones') }}                as ds_telefone_whatsapp_original,
        {{ nulo_legado('telefone_fixo') }}            as ds_telefone_secundario_original,
        {{ nulo_legado('data_de_lancamento') }}       as ds_data_lancamento_original,
        {{ nulo_legado('titulo_de_eleitor') }}        as nr_titulo_eleitor,
        {{ nulo_legado('zona') }}                     as nr_zona_eleitoral,
        {{ nulo_legado('secao') }}                    as nr_secao_eleitoral,
        {{ nulo_legado('tags_do_contato') }}          as ds_tags_contato,
        {{ nulo_legado('local_de_votacao') }}         as nm_local_votacao,
        {{ nulo_legado('cep') }}                      as ds_cep_original,
        {{ nulo_legado('logradouro') }}               as nm_logradouro,
        {{ nulo_legado('no') }}                       as nr_endereco,
        {{ nulo_legado('complemento') }}              as ds_complemento,
        {{ nulo_legado('bairro') }}                   as nm_bairro,
        {{ nulo_legado('cidade') }}                   as nm_cidade,
        {{ nulo_legado('estado') }}                   as nm_estado,
        {{ nulo_legado('latitude') }}                 as ds_latitude_original,
        {{ nulo_legado('longitude') }}                as ds_longitude_original,
        {{ nulo_legado('twitter') }}                  as ds_x_twitter,
        {{ nulo_legado('facebook') }}                 as ds_facebook,
        {{ nulo_legado('instagram') }}                as ds_instagram,
        {{ nulo_legado('linkedin') }}                 as ds_linkedin,
        nm_arquivo_origem,
        {{ para_inteiro('nr_linha_origem') }}         as nr_linha_origem,
        dt_extracao
    from fonte
)

select
    *,
    {{ para_data('ds_data_nascimento_original', '%Y-%m-%d') }}  as dt_nascimento,
    {{ para_data('ds_data_lancamento_original', '%d/%m/%Y') }}  as dt_lancamento,
    coalesce(ds_e_lideranca_original = 'Sim', false)           as fl_lideranca,
    {{ para_decimal('ds_latitude_original') }}                  as nr_latitude,
    {{ para_decimal('ds_longitude_original') }}                 as nr_longitude
from renomeado
