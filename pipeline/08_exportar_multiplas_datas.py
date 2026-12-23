"""
Excel de análise: registros do legado cujo texto de observações (coluna Descrição) tem MAIS DE UMA data.

Saída: exports/multiplas_datas_<data_hora>.xlsx (arquivo local - tem dados pessoais, não publicar)
  - Registros:    1 linha por registro, com a análise das datas + TODAS as colunas da planilha original
  - Atendimentos: 1 linha por atendimento gerado desses registros (abertura, limite, trecho, tags)
  - Resumo:       quantidade de registros por situação

Pré-requisito: pipeline/rodar_tudo.py já executado (usa o warehouse local e o landing CSV).
Uso:  .venv\\Scripts\\python pipeline\\08_exportar_multiplas_datas.py
"""
import glob
import importlib.util
import os
import re

import duckdb
import openpyxl
import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(RAIZ, "warehouse", "gabinete.duckdb")
LANDING = os.path.join(RAIZ, "landing", "contatos_legado.csv")
_spec = importlib.util.spec_from_file_location("exp", os.path.join(RAIZ, "pipeline", "03_exportar_pontos_atencao.py"))
exp = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(exp)
_spec = importlib.util.spec_from_file_location("ext", os.path.join(RAIZ, "pipeline", "01_extrair_legado.py"))
ext = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(ext)

# mesmo padrão de datas de int_atendimentos__segmentos.sql
MESES = "JANEIRO|FEVEREIRO|MAR[CÇ]O|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO"
D_NUM = r"\b(?:[0-9]{1,2}/[0-9]{4}|[0-9]{1,2}/[0-9]{1,2}(?:/[0-9]{2,4})?)\b"
D_MES = r"\b(?:" + MESES + r")[^A-Z0-9]{0,5}(?:DE[^A-Z0-9]{1,3})?[0-9]{4}\b"
DATA = re.compile(f"(?:{D_NUM}|{D_MES})", re.IGNORECASE)


def chave(d):
    return re.sub(r"\s+", " ", d.upper())


def main():
    con = duckdb.connect(DB, read_only=True)
    # nomes de coluna como estão na planilha original
    primeira = sorted(glob.glob(os.path.join(RAIZ, "REGISTRO_CONTATOS", "*.xlsx")))[0]
    ws = openpyxl.load_workbook(primeira, read_only=True).active
    originais = [c for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    nomes = {ext.snake(c): c for c in originais}

    bruto = pd.read_csv(LANDING, dtype=str, keep_default_na=False)
    ids = con.execute("""select id_registro, nm_arquivo_origem, cast(nr_linha_origem as varchar) nr_linha_origem,
                                ds_observacoes, dt_lancamento
                         from main_marts.registros_legado""").df()
    base = ids.merge(bruto, on=["nm_arquivo_origem", "nr_linha_origem"], how="left")
    base["datas"] = base["ds_observacoes"].fillna("").map(lambda t: DATA.findall(t))
    base = base[base["datas"].map(len) > 1].copy()

    atend = con.execute("""
        select id_registro, nr_atendimento, ds_data_original, dt_data_texto, fl_ano_corrigido,
               dt_abertura_atendimento, dt_limite_atendimento, cd_precisao_data,
               ds_texto_atendimento, ds_grupos_tags_atendimento, ds_tags_atendimento
        from main_atendimentos.atendimentos order by id_registro, nr_atendimento""").df()
    atend = atend[atend["id_registro"].isin(base["id_registro"])].copy()

    def situacao_data(a):
        if pd.isna(a.ds_data_original):
            return "sem data no trecho"
        if pd.isna(a.dt_data_texto):
            return "data inexistente no calendário"
        txt = "ano corrigido para 2026; " if a.fl_ano_corrigido else ""
        if pd.notna(a.dt_limite_atendimento):
            return txt + "depois do lançamento -> data limite"
        return txt + "antes ou no dia do lançamento -> sem data limite"
    atend["ds_situacao_data"] = [situacao_data(a) for a in atend.itertuples()]

    linhas = []
    for r in base.itertuples():
        a = atend[atend["id_registro"] == r.id_registro]
        no_texto = [chave(d) for d in r.datas]
        usadas = {chave(d) for d in a["ds_data_original"].dropna()}
        descartadas = [d for d in dict.fromkeys(no_texto) if d not in usadas]
        repetidas = len(no_texto) - len(set(no_texto))
        sit = []
        if descartadas:
            sit.append("data descartada (mais de uma data no mesmo trecho: vale a última)")
        if repetidas:
            sit.append("mesma data repetida (vira 1 atendimento)")
        if not sit:
            sit.append("cada data virou um atendimento")
        resultado = " | ".join(
            f"{x.nr_atendimento}) {x.ds_data_original or 'sem data'} -> "
            + (f"limite {x.dt_limite_atendimento:%d/%m/%Y}" if pd.notna(x.dt_limite_atendimento) else "sem limite")
            for x in a.itertuples())
        linhas.append({
            "id_registro": r.id_registro,
            "dt_lancamento": r.dt_lancamento,
            "qt_datas_no_texto": len(no_texto),
            "qt_datas_distintas": len(set(no_texto)),
            "ds_datas_no_texto": " | ".join(r.datas),
            "qt_atendimentos_gerados": len(a),
            "qt_com_data_limite": int(a["dt_limite_atendimento"].notna().sum()),
            "ds_datas_descartadas": " | ".join(descartadas) or None,
            "ds_situacao": "; ".join(sit),
            "ds_resultado_atendimentos": resultado,
            **{nomes.get(c, c): getattr(r, c) for c in ["nm_arquivo_origem", "nr_linha_origem"]},
            **{nomes[c]: base.loc[r.Index, c] for c in nomes},
        })
    reg = pd.DataFrame(linhas).sort_values(["ds_situacao", "qt_datas_no_texto"], ascending=[True, False])
    reg = reg.rename(columns={"nm_arquivo_origem": "Planilha de origem", "nr_linha_origem": "Linha na planilha"})
    ordem = reg["id_registro"].tolist()
    atend["_o"] = atend["id_registro"].map({k: i for i, k in enumerate(ordem)})
    atend = atend.sort_values(["_o", "nr_atendimento"]).drop(columns="_o")

    resumo = (reg.groupby("ds_situacao").agg(qt_registros=("id_registro", "count"),
                                             qt_datas_no_texto=("qt_datas_no_texto", "sum"),
                                             qt_atendimentos=("qt_atendimentos_gerados", "sum"),
                                             qt_com_data_limite=("qt_com_data_limite", "sum"))
              .reset_index().sort_values("qt_registros", ascending=False))
    resumo.loc[len(resumo)] = ["TOTAL", *resumo.iloc[:, 1:].sum()]
    sit_atend = atend.groupby("ds_situacao_data").size().reset_index(name="qt_atendimentos")

    leia_me = pd.DataFrame({"Aba": ["Resumo", "Registros", "Atendimentos"], "Conteúdo": [
        "Quantidade de registros por situação, e atendimentos por situação da data",
        "1 linha por registro com mais de uma data no texto. Primeiro a análise; depois TODAS as colunas da "
        "planilha original (com os nomes originais). Colunas amarelas para sua decisão.",
        "1 linha por atendimento gerado desses registros (cada bloco de cor = 1 registro)"]})
    regras = pd.DataFrame({"Regras aplicadas hoje": [
        "Cada data do texto marca um atendimento; o texto ANTES da data pertence a ela.",
        "Trechos do mesmo registro com a mesma data viram um único atendimento.",
        "Se um trecho tiver mais de uma data colada (sem texto entre elas), vale a última - a outra é 'descartada'.",
        "Data de abertura = Data de lançamento da planilha original.",
        "Data limite = data do texto só quando for DEPOIS do lançamento; antes ou no mesmo dia fica em branco.",
        "Ano fora de 2025-2026 é tratado como 2026 (ex.: 01/2006 -> 01/2026)."]})

    caminho = os.path.join(RAIZ, "exports", f"multiplas_datas_{pd.Timestamp.now():%Y%m%d_%H%M}.xlsx")
    with pd.ExcelWriter(caminho, engine="openpyxl") as xw:
        leia_me.to_excel(xw, sheet_name="Leia-me", index=False)
        regras.to_excel(xw, sheet_name="Leia-me", index=False, startrow=len(leia_me) + 2)
        ws = xw.sheets["Leia-me"]
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 100, 110
        exp.escrever(xw, "Resumo", resumo)
        sit_atend.to_excel(xw, sheet_name="Resumo", index=False, startrow=len(resumo) + 3)
        ws = exp.escrever(xw, "Registros", reg, decisao=True, grupo="id_registro",
                          larguras={"ds_datas_no_texto": 40, "ds_resultado_atendimentos": 60, "ds_situacao": 40,
                                    "Descrição": 80},
                          nota="Registros cujo texto de observações tem mais de uma data. Análise primeiro; "
                               "depois todas as colunas da planilha original.")
        for rr in range(4, len(reg) + 4):
            ws.cell(row=rr, column=2).number_format = "DD/MM/YYYY"
        ws = exp.escrever(xw, "Atendimentos", atend, grupo="id_registro",
                          larguras={"ds_texto_atendimento": 70, "ds_tags_atendimento": 40, "ds_situacao_data": 45})
        cols = list(atend.columns)
        for c in ("dt_data_texto", "dt_abertura_atendimento", "dt_limite_atendimento"):
            for rr in range(2, len(atend) + 2):
                ws.cell(row=rr, column=cols.index(c) + 1).number_format = "DD/MM/YYYY"
    print(f"OK -> {caminho}  ({len(reg)} registros, {len(atend)} atendimentos)")
    print(resumo.to_string(index=False))
    print(sit_atend.to_string(index=False))


if __name__ == "__main__":
    main()
