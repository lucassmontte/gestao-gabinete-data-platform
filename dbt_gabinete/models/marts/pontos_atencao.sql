{#-
  Fila de saneamento: 1 linha por problema encontrado.
  Tipos, severidade e ação sugerida em seeds/tipos_ponto_atencao.csv.
-#}
{% set str = dbt.type_string() %}

with p as (
    select p.*, g.id_contato
    from {{ ref('int_contatos__padronizados') }} p
    join {{ ref('int_contatos__grupos') }} g using (id_registro)
),

c as (select * from {{ ref('int_contatos__consolidados') }}),

-- pessoas com alguma unificação ainda não revisada pelo gabinete (seeds/pares_registros_revisados.csv)
unificacoes_pendentes as (
    select distinct g.id_contato
    from {{ ref('int_contatos__pares_duplicados') }} d
    join {{ ref('int_contatos__grupos') }} g on g.id_registro = d.id_registro_a
    where d.fl_unificar and not d.fl_revisado
),

tags_por_registro as (
    select distinct id_registro from {{ ref('int_atendimentos__tags') }}
),

-- ------------------------------------------------------------------ nível registro
por_registro as (
    select 'cpf_invalido' as cd_tipo, id_contato, id_registro, nm_contato, 'nr_cpf' as nm_campo,
           ds_cpf_original as ds_valor_original, 'dígito verificador não confere' as ds_detalhe,
           cast(null as {{ str }}) as id_registro_relacionado, nm_arquivo_origem, nr_linha_origem
    from p where fl_cpf_invalido

    union all
    select 'nascimento_invalido', id_contato, id_registro, nm_contato, 'dt_nascimento',
           ds_data_nascimento_original, 'ano anterior a 1900 - data descartada', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_nascimento_invalido

    union all
    select 'nascimento_suspeito', id_contato, id_registro, nm_contato, 'dt_nascimento',
           ds_data_nascimento_original, 'idade acima de 100 anos', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_nascimento_suspeito

    union all
    select case when t.tp_telefone = 'invalido' then 'telefone_invalido' else 'telefone_8_digitos' end,
           p.id_contato, p.id_registro, p.nm_contato,
           case t.nr_posicao when 1 then 'nr_telefone_whatsapp' when 2 then 'nr_telefone_secundario' else 'ds_email' end,
           t.ds_telefone_original,
           case when t.tp_telefone = 'invalido' then 'quantidade de dígitos inválida - telefone não carregado'
                else '9º dígito acrescentado: ' || t.nr_telefone_e164 end,
           null, p.nm_arquivo_origem, p.nr_linha_origem
    from {{ ref('int_contatos__telefones') }} t
    join p using (id_registro)
    where t.tp_telefone in ('invalido', 'celular_8_digitos')

    union all
    select 'nome_incompleto', id_contato, id_registro, nm_contato, 'nm_contato',
           nm_contato_original, 'nome com uma única palavra', null, nm_arquivo_origem, nr_linha_origem
    from p where qt_palavras_nome = 1 and not fl_lideranca

    union all
    select 'nome_com_digito', id_contato, id_registro, nm_contato, 'nm_contato',
           nm_contato_original, 'dígito removido do nome', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_nome_com_digito

    union all
    select 'coordenada_fora_regiao', id_contato, id_registro, nm_contato, 'nr_latitude / nr_longitude',
           cast(nr_latitude_original as {{ str }}) || ', ' || cast(nr_longitude_original as {{ str }}),
           'fora da região atendida - descartada', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_coordenada_fora_regiao

    union all
    select 'dado_em_campo_errado', id_contato, id_registro, nm_contato, 'ds_email',
           ds_email_original, 'telefone estava no campo Email - movido para telefone', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_telefone_no_email

    union all
    select 'dado_em_campo_errado', id_contato, id_registro, nm_contato, 'nr_zona_eleitoral',
           ds_zona_original, 'bairro estava no campo Zona - movido para bairro', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_bairro_na_zona

    union all
    select 'dado_em_campo_errado', id_contato, id_registro, nm_contato, 'ds_x_twitter',
           ds_twitter_original, 'texto de atendimento estava no campo Twitter - movido para observações', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_observacao_no_twitter

    union all
    select 'cidade_inferida_cep', id_contato, id_registro, nm_contato, 'nm_cidade',
           nr_cep, 'cidade vazia - preenchida como Belém pelo CEP 66xxx', null, nm_arquivo_origem, nr_linha_origem
    from p where fl_cidade_inferida_cep

    union all
    select 'observacao_sem_tag', id_contato, id_registro, nm_contato, 'ds_observacoes',
           ds_observacoes, 'nenhuma regra de tag reconheceu o texto', null, nm_arquivo_origem, nr_linha_origem
    from p
    where ds_observacoes is not null
      and id_registro not in (select id_registro from tags_por_registro)

    union all
    select 'data_atendimento_suspeita', p.id_contato, p.id_registro, p.nm_contato, 'dt_limite_atendimento',
           a.ds_data_original,
           case when a.dt_data_texto is null then 'data inexistente no calendário - atendimento ficou sem data limite'
                else 'data lida como ' || cast(a.dt_data_texto as {{ str }}) || ', ano corrigido para 2026; '
                     || case when a.dt_limite_atendimento is null then 'antes do lançamento - sem data limite'
                             else 'data limite ' || cast(a.dt_limite_atendimento as {{ str }}) end
                     || ' - trecho: ' || a.ds_texto_atendimento end,
           null, p.nm_arquivo_origem, p.nr_linha_origem
    from {{ ref('int_atendimentos__segmentos') }} a
    join p using (id_registro)
    where a.ds_data_original is not null
      and (a.dt_data_texto is null or a.fl_ano_corrigido)
),

-- ------------------------------------------------------------------ nível par de registros
por_par as (
    select
        d.cd_ponto_atencao as cd_tipo,
        a.id_contato, a.id_registro, a.nm_contato,
        case when d.cd_ponto_atencao = 'cpf_compartilhado' then 'nr_cpf' else 'nm_contato' end,
        a.nm_contato_original || ' x ' || b.nm_contato_original,
        'relacionado: ' || b.nm_contato_original
            || ' | CPF ' || coalesce(a.ds_cpf_original, '-') || ' x ' || coalesce(b.ds_cpf_original, '-')
            || ' | nasc. ' || coalesce(cast(a.dt_nascimento as {{ str }}), '-') || ' x ' || coalesce(cast(b.dt_nascimento as {{ str }}), '-'),
        b.id_registro,
        a.nm_arquivo_origem, a.nr_linha_origem
    from {{ ref('int_contatos__pares_duplicados') }} d
    join p a on a.id_registro = d.id_registro_a
    join p b on b.id_registro = d.id_registro_b
    where d.cd_ponto_atencao is not null
      -- homônimo já revisado (mantido separado) sai da fila; CPF compartilhado continua até corrigir o CPF
      and (not d.fl_revisado or d.cd_ponto_atencao = 'cpf_compartilhado')
),

-- ------------------------------------------------------------------ nível pessoa
por_contato as (
    select 'conferir_unificacao' as cd_tipo, id_contato, cast(null as {{ str }}) as id_registro, nm_contato,
           'nm_contato' as nm_campo, ds_grafias_nome as ds_valor_original,
           cast(qt_registros_legado as {{ str }}) || ' registros unificados por CPF/telefone/nascimento' as ds_detalhe,
           cast(null as {{ str }}) as id_registro_relacionado,
           cast(null as {{ str }}) as nm_arquivo_origem, cast(null as integer) as nr_linha_origem
    from c where qt_grafias_nome > 1 and id_contato in (select id_contato from unificacoes_pendentes)

    union all
    select 'nascimentos_divergentes', id_contato, null, nm_contato, 'dt_nascimento', ds_datas_nascimento,
           'registros unificados com datas diferentes - mantida a mais recente', null, null, null
    from c where qt_datas_nascimento > 1 and id_contato in (select id_contato from unificacoes_pendentes)

    union all
    select 'multiplos_cpfs_validos', id_contato, null, nm_contato, 'nr_cpf', null,
           cast(qt_cpfs_validos as {{ str }}) || ' CPFs válidos diferentes', null, null, null
    from c where qt_cpfs_validos > 1

    union all
    select 'sem_contato', id_contato, null, nm_contato, 'nr_telefone_whatsapp / nr_cpf', null,
           'sem telefone e sem CPF', null, null, null
    from c where nr_telefone_whatsapp is null and nr_cpf is null and not fl_lideranca

    union all
    select 'obrigatorio_ausente', id_contato, null, nm_contato,
           trim(
               case when nr_cep is null then 'nr_cep ' else '' end ||
               case when nr_endereco is null then 'nr_endereco ' else '' end ||
               case when nm_bairro is null then 'nm_bairro ' else '' end ||
               case when nm_cidade is null then 'nm_cidade ' else '' end ||
               case when sg_uf is null then 'sg_uf' else '' end
           ),
           null, 'campos marcados com * no modelo do novo sistema', null, null, null
    from c
    where (nr_cep is null or nr_endereco is null or nm_bairro is null or nm_cidade is null or sg_uf is null)
      and not fl_lideranca
),

-- ------------------------------------------------------------------ nível liderança
por_lideranca as (
    select 'lideranca_sugerida_validar' as cd_tipo, cast(null as {{ str }}) as id_contato, cast(null as {{ str }}) as id_registro,
           nm_lideranca as nm_contato, 'nm_lideranca_vinculada' as nm_campo, ds_grafias_encontradas as ds_valor_original,
           ds_status_de_para as ds_detalhe, cast(null as {{ str }}) as id_registro_relacionado,
           cast(null as {{ str }}) as nm_arquivo_origem, cast(null as integer) as nr_linha_origem
    from {{ ref('liderancas') }} where ds_status_de_para like 'sugerido%'

    union all
    select 'lideranca_sem_cadastro', null, null, nm_lideranca, 'id_contato_lideranca', ds_grafias_encontradas,
           cast(qt_contatos_vinculados as {{ str }}) || ' contatos vinculados', null, null, null
    from {{ ref('liderancas') }} where id_contato_lideranca is null and not fl_categoria_especial
),

todos as (
    select * from por_registro
    union all select * from por_par
    union all select * from por_contato
    union all select * from por_lideranca
)

select
    {{ gerar_id('A', "t.cd_tipo || '|' || coalesce(t.id_registro, '') || '|' || coalesce(t.id_contato, '') || '|' || coalesce(t.nm_campo, '') || '|' || coalesce(t.id_registro_relacionado, '') || '|' || coalesce(t.nm_contato, '')") }} as id_ponto_atencao,
    tp.cd_severidade,
    t.cd_tipo,
    tp.ds_tipo,
    t.id_contato,
    t.id_registro,
    t.nm_contato,
    t.nm_campo,
    t.ds_valor_original,
    t.ds_detalhe,
    tp.ds_acao_sugerida,
    t.id_registro_relacionado,
    t.nm_arquivo_origem,
    t.nr_linha_origem,
    cast(null as {{ str }}) as ds_decisao,
    cast(null as {{ str }}) as nm_responsavel
from todos t
left join {{ ref('tipos_ponto_atencao') }} tp on tp.cd_tipo = t.cd_tipo
