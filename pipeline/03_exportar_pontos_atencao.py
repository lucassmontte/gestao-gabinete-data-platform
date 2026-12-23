"""
ETAPA 3 - Exporta o Excel de análise dos pontos de atenção a partir do warehouse (DuckDB).

Saída: exports/pontos_atencao.xlsx
       exports/marts/*.csv  (cópia dos marts, para conferência/consumo do dev)

Pré-requisito: dbt build e dbt compile já executados (pipeline/rodar_tudo.py faz tudo).
"""
import os
import sys

import duckdb
import pandas as pd
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(RAIZ, "warehouse", "gabinete.duckdb")
COMPILADOS = os.path.join(RAIZ, "dbt_gabinete", "target", "compiled", "gabinete", "analyses")
SAIDA = os.path.join(RAIZ, "exports")

AZUL = PatternFill("solid", fgColor="1F3864")
CINZA_GRUPO = PatternFill("solid", fgColor="EEF2F7")
AMARELO_DECISAO = PatternFill("solid", fgColor="FFF8E1")
SEVERIDADE = {"1-Alta": "F8CBAD", "2-Média": "FCE4D6", "3-Baixa": "FFF2CC", "4-Info": "EDEDED"}
BORDA = Border(bottom=Side(style="thin", color="D9D9D9"))
# Abas já conferidas e resolvidas pelo gabinete: não são mais geradas (as decisões ficam nos seeds do dbt).
# Para voltar a ver uma delas, basta tirá-la desta lista.
# Obrigatórios ausentes: os atendentes completam o cadastro no novo sistema (decisão de 21/11/2026)
ABAS_RESOLVIDAS = {"Bairros", "Lideranças", "Tags", "Obrigatórios ausentes"}
# Tipos de ponto de atenção já resolvidos (continuam no mart pontos_atencao para auditoria, mas saem do Excel):
#   obrigatorio_ausente -> os atendentes completam no novo sistema
#   telefone_invalido   -> telefone descartado | telefone_8_digitos -> 9 acrescentado | nome_com_digito -> número removido
TIPOS_RESOLVIDOS = ("obrigatorio_ausente", "telefone_invalido", "telefone_8_digitos", "nome_com_digito")
DECISOES = '"Corrigir,Manter como está,Desfazer unificação,Confirmar unificação,Ignorar,Em análise"'


def q(con, sql):
    return con.execute(sql).df()


def analise(con, nome):
    caminho = os.path.join(COMPILADOS, f"{nome}.sql")
    if not os.path.exists(caminho):
        return pd.DataFrame({"aviso": [f"rode 'dbt compile' para gerar {nome}"]})
    with open(caminho, encoding="utf-8") as f:
        return q(con, f.read())


def escrever(xw, nome, df, larguras=None, decisao=False, grupo=None, severidade=None, nota=None):
    if decisao:
        for c in ("ds_decisao", "nm_responsavel", "ds_comentario"):
            if c not in df.columns:
                df[c] = None
    inicio = 2 if nota else 0
    df.to_excel(xw, sheet_name=nome, index=False, startrow=inicio)
    ws = xw.sheets[nome]
    if nota:
        ws.cell(row=1, column=1, value=nota).font = Font(italic=True, color="595959")
    cab = inicio + 1
    for i, col in enumerate(df.columns, 1):
        cel = ws.cell(row=cab, column=i)
        cel.fill, cel.font = AZUL, Font(bold=True, color="FFFFFF")
        cel.alignment = Alignment(vertical="center", wrap_text=True)
        amostra = df[col].head(300).map(lambda v: 0 if v is None or (isinstance(v, float) and v != v) else len(str(v)))
        largura = (larguras or {}).get(col) or min(max(len(str(col)), int(amostra.quantile(0.9)) if len(amostra) else 10) + 2, 60)
        ws.column_dimensions[get_column_letter(i)].width = largura
    ws.freeze_panes = ws.cell(row=cab + 1, column=1)
    if len(df):
        ultima = get_column_letter(len(df.columns))
        ws.auto_filter.ref = f"A{cab}:{ultima}{cab + len(df)}"
    longas = {c for c in df.columns if df[c].map(lambda v: len(str(v)) if isinstance(v, str) else 0).max() > 60}
    cols = list(df.columns)
    for r in range(cab + 1, cab + 1 + len(df)):
        for c in longas:
            ws.cell(row=r, column=cols.index(c) + 1).alignment = Alignment(wrap_text=True, vertical="top")
    # cor alternada por grupo (ex.: mesma pessoa em várias linhas)
    if grupo and grupo in cols:
        anterior, alterna = None, False
        for r in range(cab + 1, cab + 1 + len(df)):
            v = ws.cell(row=r, column=cols.index(grupo) + 1).value
            if v != anterior:
                alterna, anterior = not alterna, v
            if alterna:
                for c in range(1, len(cols) + 1):
                    ws.cell(row=r, column=c).fill = CINZA_GRUPO
    # severidade colorida
    if severidade and severidade in cols and len(df):
        letra = get_column_letter(cols.index(severidade) + 1)
        faixa = f"A{cab + 1}:{get_column_letter(len(cols))}{cab + len(df)}"
        for sev, cor in SEVERIDADE.items():
            ws.conditional_formatting.add(faixa, FormulaRule(formula=[f'${letra}{cab + 1}="{sev}"'],
                                                             fill=PatternFill("solid", fgColor=cor)))
    # colunas de decisão em amarelo + lista suspensa
    if decisao and len(df):
        dv = DataValidation(type="list", formula1=DECISOES, allow_blank=True)
        ws.add_data_validation(dv)
        for c in ("ds_decisao", "nm_responsavel", "ds_comentario"):
            i = cols.index(c) + 1
            ws.column_dimensions[get_column_letter(i)].width = 24
            for r in range(cab + 1, cab + 1 + len(df)):
                ws.cell(row=r, column=i).fill = AMARELO_DECISAO
        letra = get_column_letter(cols.index("ds_decisao") + 1)
        dv.add(f"{letra}{cab + 1}:{letra}{cab + len(df)}")
    return ws


def main():
    if not os.path.exists(DB):
        sys.exit("warehouse não encontrado - rode o dbt build antes")
    con = duckdb.connect(DB, read_only=True)
    os.makedirs(os.path.join(SAIDA, "marts"), exist_ok=True)

    M, I, C, A = "main_marts", "main_intermediate", "main_config", "main_atendimentos"

    resumo = q(con, f"""
        select cd_severidade, cd_tipo, ds_tipo, count(*) as qt_ocorrencias,
               count(distinct id_contato) as qt_contatos, any_value(ds_acao_sugerida) as ds_acao_sugerida
        from {M}.pontos_atencao where cd_tipo not in {TIPOS_RESOLVIDOS + ('',)}
        group by 1, 2, 3 order by 1, 4 desc""")
    numeros = q(con, f"""
        select 'Registros no legado' as indicador, (select count(*) from {M}.registros_legado) as valor
        union all select 'Pessoas únicas (contatos)', (select count(*) from {M}.contatos)
        union all select 'Registros unificados (duplicados)', (select count(*) from {M}.registros_legado) - (select count(*) from {M}.contatos)
        union all select 'Pessoas com CPF válido', (select count(nr_cpf) from {M}.contatos)
        union all select 'Pessoas com telefone', (select count(nr_telefone_whatsapp) from {M}.contatos)
        union all select 'Pessoas com ao menos 1 tag', (select count(ds_tags_contato) from {M}.contatos)
        union all select 'Atendimentos identificados (1 por data no texto)', (select count(*) from {A}.atendimentos)
        union all select 'Atendimentos com data limite', (select count(dt_limite_atendimento) from {A}.atendimentos)
        union all select 'Registros com mais de 1 atendimento', (select count(*) from {M}.registros_legado where qt_atendimentos > 1)
        union all select 'Linhas de tag (atendimento x tag)', (select count(*) from {A}.atendimentos_tags)
        union all select 'Tags distintas encontradas', (select count(distinct nm_tag) from {A}.atendimentos_tags)
        union all select 'Lideranças padronizadas', (select count(*) from {M}.liderancas)
        union all select 'Bairros padronizados', (select count(*) from {I}.int_bairros__canonicos)
        union all select 'Pontos de atenção (total)', (select count(*) from {M}.pontos_atencao)""")

    completude = q(con, f"""
        select d.nr_ordem, d.nm_coluna_modelo_dev, d.nm_coluna_padrao, d.tp_dado, d.fl_obrigatorio
        from {C}.dicionario_colunas d order by d.nr_ordem""")
    contatos = q(con, f"select * from {M}.contatos")
    completude["qt_preenchidos"] = [int(contatos[c].notna().sum()) for c in completude.nm_coluna_padrao]
    completude["pc_preenchido"] = (completude.qt_preenchidos / len(contatos)).round(3)
    completude["qt_vazios"] = len(contatos) - completude.qt_preenchidos

    pontos = q(con, f"""
        select * exclude (ds_decisao, nm_responsavel) from {M}.pontos_atencao
        where cd_tipo not in {TIPOS_RESOLVIDOS}
        order by cd_severidade, cd_tipo, nm_contato""")

    unificacoes = q(con, f"""
        with alvo as (
            select id_contato from {M}.pontos_atencao
            where cd_tipo in ('conferir_unificacao', 'nascimentos_divergentes', 'multiplos_cpfs_validos')
            group by 1
        )
        select c.id_contato, c.nm_contato as nm_contato_unificado, r.id_registro,
               p.nm_contato_original, p.ds_cpf_original, p.ds_data_nascimento_original,
               p.ds_telefone_whatsapp_original, p.ds_bairro_original, r.dt_lancamento,
               r.nm_lideranca_vinculada, r.ds_observacoes, r.nm_arquivo_origem, r.nr_linha_origem
        from alvo a
        join {M}.contatos c using (id_contato)
        join {M}.registros_legado r using (id_contato)
        join {I}.int_contatos__padronizados p using (id_registro)
        order by c.nm_contato, r.dt_lancamento""")

    pares = q(con, f"""
        select d.cd_regras, d.fl_unificar, d.cd_ponto_atencao, round(d.nr_similaridade_nome, 2) as nr_similaridade_nome,
               d.fl_primeiro_ultimo_iguais, d.fl_mesmo_nascimento, d.fl_conflito,
               a.nm_contato_original as nm_registro_a, b.nm_contato_original as nm_registro_b,
               a.ds_cpf_original as cpf_a, b.ds_cpf_original as cpf_b,
               a.dt_nascimento as nasc_a, b.dt_nascimento as nasc_b,
               a.ds_telefone_whatsapp_original as tel_a, b.ds_telefone_whatsapp_original as tel_b,
               d.id_registro_a, d.id_registro_b
        from {I}.int_contatos__pares_duplicados d
        join {I}.int_contatos__padronizados a on a.id_registro = d.id_registro_a
        join {I}.int_contatos__padronizados b on b.id_registro = d.id_registro_b
        where not d.fl_revisado
        order by d.fl_unificar, d.cd_ponto_atencao nulls last, d.nr_similaridade_nome""")

    cpf_inv = q(con, f"""
        select p.nm_contato, p.ds_valor_original as ds_cpf_original,
               'dígito verificador não confere: algum número foi digitado errado' as ds_motivo, c.nr_telefone_whatsapp, c.nm_lideranca_vinculada,
               c.nm_bairro, p.nm_arquivo_origem, p.nr_linha_origem, c.id_contato
        from {M}.pontos_atencao p join {M}.contatos c using (id_contato)
        where p.cd_tipo = 'cpf_invalido' order by c.nm_lideranca_vinculada, p.nm_contato""")

    obrig = q(con, f"""
        select id_contato, nm_contato, nm_lideranca_vinculada, nr_telefone_whatsapp,
               case when nr_cep is null then 'X' end as falta_cep,
               case when nr_endereco is null then 'X' end as falta_numero,
               case when nm_bairro is null then 'X' end as falta_bairro,
               case when nm_cidade is null then 'X' end as falta_cidade,
               case when sg_uf is null then 'X' end as falta_uf,
               nm_logradouro, nm_bairro, nm_cidade
        from {M}.contatos
        where not fl_lideranca and (nr_cep is null or nr_endereco is null or nm_bairro is null or nm_cidade is null or sg_uf is null)
        order by nm_lideranca_vinculada, nm_contato""")

    bairros = q(con, f"""
        select nm_bairro, nm_bairro_grafia_acentuada, nm_distrito, qt_registros, qt_grafias_originais, ds_grafias_originais
        from {I}.int_bairros__canonicos order by qt_registros desc""")
    bairros_sim = analise(con, "analise_bairros")
    liderancas = q(con, f"select * from {M}.liderancas order by qt_contatos_vinculados desc")
    lid_sim = analise(con, "analise_liderancas")

    tags = q(con, f"""
        select r.nm_grupo_tag, r.nm_tag, r.fl_generica,
               count(distinct t.id_registro) as qt_registros, count(distinct t.id_contato) as qt_contatos,
               coalesce(sum(t.qt_mencoes), 0) as qt_mencoes, r.ds_regex, r.ds_regex_requer, r.ds_regex_exclusao
        from (select nm_grupo_tag, nm_tag, bool_and(fl_generica) fl_generica, string_agg(ds_regex, ' | ') ds_regex, string_agg(ds_regex_requer, ' | ') ds_regex_requer, string_agg(ds_regex_exclusao, ' | ') ds_regex_exclusao from {C}.regras_tags group by 1, 2) r left join {A}.atendimentos_tags t on t.nm_tag = r.nm_tag
        group by all order by qt_registros desc""")
    tags_por_registro = q(con, f"""
        select qt_atendimentos, count(*) as qt_registros from {M}.registros_legado
        where ds_observacoes is not null group by 1 order by 1""")
    multi = q(con, f"""
        select a.id_registro, a.nr_atendimento, a.dt_abertura_atendimento, a.dt_limite_atendimento, a.cd_precisao_data, a.ds_data_original,
               a.ds_texto_atendimento, a.ds_grupos_tags_atendimento, a.ds_tags_atendimento, r.ds_observacoes as ds_observacoes_completa
        from {A}.atendimentos a join {M}.registros_legado r using (id_registro)
        where a.qt_atendimentos_registro > 1
        order by a.qt_atendimentos_registro desc, a.id_registro, a.nr_atendimento""")
    sem_tag = q(con, f"""
        select ds_valor_original as ds_observacoes, count(*) as qt_registros
        from {M}.pontos_atencao where cd_tipo = 'observacao_sem_tag' group by 1 order by 2 desc""")
    dicionario = q(con, f"select * from {C}.dicionario_colunas order by nr_ordem")

    leia_me = pd.DataFrame({"Aba": [
        "Resumo", "Completude", "Pontos de atenção", "Unificações a conferir", "Pares duplicidade",
        "CPF inválido", "Obrigatórios ausentes", "Bairros", "Bairros semelhantes", "Lideranças",
        "Lideranças semelhantes", "Tags", "Tags - multi atendimento", "Observações sem tag", "Dicionário colunas"],
        "Conteúdo": [
        "Totais da base e quantidade de pontos de atenção por tipo/severidade, com a ação sugerida",
        "Preenchimento de cada uma das 32 colunas do modelo do novo sistema (* = obrigatório)",
        "Lista completa de problemas (exceto obrigatórios ausentes, que têm aba própria). Preencha as colunas amarelas",
        "Registros que foram unificados numa mesma pessoa mas têm nomes/datas diferentes. Cada pessoa em um bloco de cor",
        "Todos os pares avaliados pela deduplicação: regra (A/B/C), similaridade e decisão. Use para calibrar as regras",
        "CPFs com dígito verificador inválido, ordenados por liderança (para a liderança confirmar com o cidadão)",
        "Contatos sem os campos obrigatórios do novo sistema (CEP, número, bairro, cidade, UF)",
        "Bairro padronizado (gravado sem acento, em maiúsculas) x todas as grafias encontradas no legado",
        "Pares de bairros parecidos que AINDA podem ser o mesmo (insumo para a próxima rodada de limpeza)",
        "Lideranças padronizadas, grafias encontradas e quantidade de contatos vinculados",
        "Pares de lideranças parecidas que podem ser a mesma pessoa (insumo para a próxima rodada)",
        "Cada regra de tag, quantos registros/contatos/menções ela identificou e o padrão usado",
        "Registros com vários atendimentos no mesmo texto: cada data vira um atendimento, com o trecho e as tags daquela data",
        "Textos que nenhuma regra reconheceu (candidatos a novas regras de tag)",
        "De-para: coluna do legado -> nome do modelo do dev -> nome padronizado"]})
    # abas de conferência só aparecem quando há pendência nova (o que foi revisado fica nos seeds)
    pendentes = {"Unificações a conferir": len(unificacoes), "Pares duplicidade": len(pares),
                 "Bairros semelhantes": len(bairros_sim), "Lideranças semelhantes": len(lid_sim),
                 "Observações sem tag": len(sem_tag)}
    manter = [a not in ABAS_RESOLVIDAS and pendentes.get(a, 1) > 0 for a in leia_me["Aba"]]
    gerar = set(leia_me["Aba"][manter])
    leia_me = leia_me[manter].reset_index(drop=True)
    convencao = pd.DataFrame({"Prefixo": ["id_", "nm_", "ds_", "dt_", "nr_", "cd_", "sg_", "fl_", "qt_", "tp_"],
                              "Significado": ["identificador", "nome", "descrição / texto livre", "data", "número",
                                              "código", "sigla", "flag verdadeiro/falso", "quantidade", "tipo"]})
    severidades = pd.DataFrame({"Severidade": list(SEVERIDADE),
                                "Significado": ["impede o uso confiável do cadastro - resolver antes da carga",
                                                "dado errado ou ausente que afeta contato/identificação",
                                                "melhoria de qualidade - resolver no próximo atendimento",
                                                "correção já feita automaticamente - só registro"]})

    caminho = os.path.join(SAIDA, "pontos_atencao.xlsx")
    try:
        open(caminho, "ab").close()
    except PermissionError:  # arquivo aberto no Excel
        caminho = os.path.join(SAIDA, f"pontos_atencao_{pd.Timestamp.now():%Y%m%d_%H%M}.xlsx")
        print(f"pontos_atencao.xlsx está aberto - salvando em {os.path.basename(caminho)}")
    with pd.ExcelWriter(caminho, engine="openpyxl") as xw:
        leia_me.to_excel(xw, sheet_name="Leia-me", index=False)
        convencao.to_excel(xw, sheet_name="Leia-me", index=False, startrow=len(leia_me) + 2)
        severidades.to_excel(xw, sheet_name="Leia-me", index=False, startrow=len(leia_me) + len(convencao) + 4)
        ws = xw.sheets["Leia-me"]
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 110
        for r in (1, len(leia_me) + 3, len(leia_me) + len(convencao) + 5):
            for c in (1, 2):
                ws.cell(row=r, column=c).fill, ws.cell(row=r, column=c).font = AZUL, Font(bold=True, color="FFFFFF")

        numeros.to_excel(xw, sheet_name="Resumo", index=False)
        resumo.to_excel(xw, sheet_name="Resumo", index=False, startrow=len(numeros) + 2)
        ws = xw.sheets["Resumo"]
        for col, w in zip("ABCDEF", (36, 28, 58, 15, 13, 80)):
            ws.column_dimensions[col].width = w
        for r in (1, len(numeros) + 3):
            for c in range(1, 7 if r > 1 else 3):
                ws.cell(row=r, column=c).fill, ws.cell(row=r, column=c).font = AZUL, Font(bold=True, color="FFFFFF")
        for r in range(len(numeros) + 4, len(numeros) + 4 + len(resumo)):
            sev = ws.cell(row=r, column=1).value
            for c in range(1, 7):
                ws.cell(row=r, column=c).fill = PatternFill("solid", fgColor=SEVERIDADE.get(sev, "FFFFFF"))

        ws = escrever(xw, "Completude", completude)
        for r in range(2, len(completude) + 2):
            ws.cell(row=r, column=completude.columns.get_loc("pc_preenchido") + 1).number_format = "0.0%"

        escrever(xw, "Pontos de atenção", pontos, severidade="cd_severidade", decisao=True,
                 larguras={"ds_valor_original": 50, "ds_detalhe": 50, "ds_acao_sugerida": 45})
        if "Unificações a conferir" in gerar:
            escrever(xw, "Unificações a conferir", unificacoes, grupo="id_contato", decisao=True,
                     larguras={"ds_observacoes": 60},
                     nota="Cada bloco de cor = 1 pessoa unificada. Decisão: 'Confirmar unificação' ou 'Desfazer unificação'.")
        if "Pares duplicidade" in gerar:
            escrever(xw, "Pares duplicidade", pares, decisao=True,
                     nota="Só pares ainda não revisados. Regras: A = mesmo CPF | B = mesmo nome | C = mesmo telefone + nascimento.")
        escrever(xw, "CPF inválido", cpf_inv, decisao=True,
                 nota="Os 2 últimos dígitos do CPF são calculados a partir dos 9 primeiros (regra da Receita). "
                      "Aqui o cálculo não bate: houve erro de digitação. Confirme o CPF com o cidadão.")
        if "Obrigatórios ausentes" in gerar:
            escrever(xw, "Obrigatórios ausentes", obrig)
        if "Bairros" in gerar:
            escrever(xw, "Bairros", bairros, larguras={"ds_grafias_originais": 70})
        if "Bairros semelhantes" in gerar:
            escrever(xw, "Bairros semelhantes", bairros_sim, decisao=True,
                     nota="Só pares novos. Se forem o mesmo bairro, acrescente a linha em dbt_gabinete/seeds/de_para_bairros.csv.")
        if "Lideranças" in gerar:
            escrever(xw, "Lideranças", liderancas, larguras={"ds_grafias_encontradas": 60})
        if "Lideranças semelhantes" in gerar:
            escrever(xw, "Lideranças semelhantes", lid_sim, decisao=True,
                     nota="Só pares novos. Se forem a mesma pessoa, acrescente a linha em dbt_gabinete/seeds/de_para_liderancas.csv.")
        if "Tags" in gerar:
            escrever(xw, "Tags", tags)
        ws = escrever(xw, "Tags - multi atendimento", multi, grupo="id_registro",
                      larguras={"ds_texto_atendimento": 60, "ds_grupos_tags_atendimento": 30, "ds_tags_atendimento": 40, "ds_observacoes_completa": 70,
                                "dt_abertura_atendimento": 13, "dt_limite_atendimento": 13, "cd_precisao_data": 16, "ds_data_original": 14},
                      nota="Cada bloco de cor = 1 registro. Cada linha = 1 atendimento (o texto antes de cada data). "
                           "cd_precisao_data: dia | mes (só mês/ano escrito) | dia_ano_inferido (dd/mm sem ano) | sem_data")
        for r in range(4, len(multi) + 4):
            for c in (3, 4):
                ws.cell(row=r, column=c).number_format = "DD/MM/YYYY"
        tags_por_registro.to_excel(xw, sheet_name="Tags - multi atendimento", index=False,
                                   startrow=2, startcol=len(multi.columns) + 1)
        for c in (len(multi.columns) + 2, len(multi.columns) + 3):
            ws.cell(row=3, column=c).fill, ws.cell(row=3, column=c).font = AZUL, Font(bold=True, color="FFFFFF")
            ws.column_dimensions[get_column_letter(c)].width = 16
        if "Observações sem tag" in gerar:
            escrever(xw, "Observações sem tag", sem_tag, decisao=True, larguras={"ds_observacoes": 90})
        escrever(xw, "Dicionário colunas", dicionario)

    for esquema, t in ((M, "contatos"), (M, "liderancas"), (M, "registros_legado"), (M, "pontos_atencao"),
                       (A, "atendimentos"), (A, "atendimentos_tags")):
        q(con, f"select * from {esquema}.{t}").to_csv(os.path.join(SAIDA, "marts", f"{t}.csv"), index=False, encoding="utf-8")
    print(f"OK -> {caminho}")
    print(resumo[["cd_severidade", "cd_tipo", "qt_ocorrencias"]].to_string(index=False))
    exportar_atendimentos(con, A, C)


def exportar_atendimentos(con, A, C):
    """Arquivo completo dos atendimentos (schema atendimentos), sem dados cadastrais da pessoa."""
    atend = q(con, f"""
        select id_atendimento, id_contato, id_registro, nr_atendimento, qt_atendimentos_registro,
               dt_abertura_atendimento, dt_limite_atendimento, qt_datas, ds_data_original, fl_ano_corrigido,
               ds_texto_atendimento, ds_grupos_tags_atendimento, ds_tags_atendimento, qt_tags
        from {A}.atendimentos order by id_registro, nr_atendimento""")
    tags = q(con, f"""
        select t.id_atendimento_tag, t.id_atendimento, t.id_contato, t.id_registro, a.nr_atendimento,
               t.dt_abertura_atendimento, t.dt_tag, t.dt_limite_tag, t.nm_grupo_tag, t.nm_tag, t.qt_mencoes
        from {A}.atendimentos_tags t join {A}.atendimentos a using (id_atendimento)
        order by t.id_registro, a.nr_atendimento, t.dt_tag, t.nm_grupo_tag, t.nm_tag""")
    por_tag = q(con, f"""
        select nm_grupo_tag, nm_tag, count(*) as qt_atendimentos, count(distinct id_contato) as qt_contatos,
               min(dt_abertura_atendimento) as dt_primeira_abertura, max(dt_abertura_atendimento) as dt_ultima_abertura
        from {A}.atendimentos_tags group by 1, 2 order by 1, 3 desc""")
    por_grupo = q(con, f"""
        select nm_grupo_tag, count(distinct id_atendimento) as qt_atendimentos, count(distinct id_contato) as qt_contatos
        from {A}.atendimentos_tags group by 1 order by 2 desc""")
    por_mes = q(con, f"""
        select strftime(dt_abertura_atendimento, '%Y-%m') as ds_mes, count(*) as qt_atendimentos,
               count(dt_limite_atendimento) as qt_com_data_limite
        from {A}.atendimentos group by 1 order by 1""")
    leia_me = pd.DataFrame({"Aba": ["Atendimentos", "Atendimentos x tags", "Por grupo", "Por tag", "Por mês"],
        "Conteúdo": [
            "1 linha por atendimento: datas do mesmo registro até 30 dias da primeira data = 1 atendimento (tabela atendimentos)",
            "1 linha por tag do atendimento, cada uma com a data do seu serviço (tabela atendimentos_tags)",
            "Atendimentos e pessoas por grupo de tag (Pet, Saúde - Consulta, Saúde - Exame...)",
            "Atendimentos e pessoas por tag, com primeira e última abertura",
            "Atendimentos por mês de abertura (data de lançamento)"]})
    nota = pd.DataFrame({"Observação": [
        "Sem dados cadastrais: a pessoa é identificada só pelo id_contato (cadastro fica no schema marts, tabela contatos).",
        "dt_abertura_atendimento = data de lançamento do legado. dt_limite_atendimento = última data do atendimento, só quando é depois do lançamento; senão fica vazia.",
        "dt_tag = data do serviço escrita no texto; dt_limite_tag = essa data só quando é depois do lançamento.",
        "Ação/evento (Ação Social, Evento de Bairro...) é o grupo das tags; as tags são os detalhes. Ação sem detalhe: tag vazia.",
        "ds_texto_atendimento pode citar nomes de lideranças/locais, porque é o texto livre do legado."]})
    caminho = os.path.join(SAIDA, "atendimentos_completo.xlsx")
    try:
        open(caminho, "ab").close()
    except PermissionError:
        caminho = os.path.join(SAIDA, f"atendimentos_completo_{pd.Timestamp.now():%Y%m%d_%H%M}.xlsx")
    with pd.ExcelWriter(caminho, engine="openpyxl") as xw:
        leia_me.to_excel(xw, sheet_name="Leia-me", index=False)
        nota.to_excel(xw, sheet_name="Leia-me", index=False, startrow=len(leia_me) + 2)
        ws = xw.sheets["Leia-me"]
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 110, 90
        for r in (1, len(leia_me) + 3):
            for c in (1, 2) if r == 1 else (1,):
                ws.cell(row=r, column=c).fill, ws.cell(row=r, column=c).font = AZUL, Font(bold=True, color="FFFFFF")
        ws = escrever(xw, "Atendimentos", atend, grupo="id_registro",
                      larguras={"ds_texto_atendimento": 70, "ds_grupos_tags_atendimento": 35, "ds_tags_atendimento": 45})
        for col in ("dt_abertura_atendimento", "dt_limite_atendimento"):
            i = atend.columns.get_loc(col) + 1
            for r in range(2, len(atend) + 2):
                ws.cell(row=r, column=i).number_format = "DD/MM/YYYY"
        ws = escrever(xw, "Atendimentos x tags", tags, grupo="id_atendimento")
        for col in ("dt_abertura_atendimento", "dt_tag", "dt_limite_tag"):
            i = tags.columns.get_loc(col) + 1
            for r in range(2, len(tags) + 2):
                ws.cell(row=r, column=i).number_format = "DD/MM/YYYY"
        escrever(xw, "Por grupo", por_grupo)
        escrever(xw, "Por tag", por_tag, grupo="nm_grupo_tag")
        escrever(xw, "Por mês", por_mes)
    print(f"OK -> {caminho}  ({len(atend)} atendimentos, {len(tags)} linhas de tag)")


if __name__ == "__main__":
    main()
