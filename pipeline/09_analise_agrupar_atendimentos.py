"""
ANÁLISE (não altera o warehouse): agrupar atendimentos do mesmo registro cujas datas são próximas.

Proposta do gabinete (25/11/2026), a partir dos exemplos R000000000001 e R000000000002:
  - datas próximas no mesmo registro = 1 atendimento (grupo); cada data/serviço vira uma tag desse atendimento,
    com a sua própria data;
  - datas distantes (ex.: junho e setembro) = atendimentos diferentes.
Critério de "próximo": janela de N dias contada da PRIMEIRA data do grupo (padrão 30). Uma data fora da janela
abre um novo grupo. Atendimento sem data no texto fica sozinho no seu grupo.

Saída: exports/agrupamento_atendimentos_<data_hora>.xlsx  (local - tem texto de saúde, não publicar)
Uso:   .venv\\Scripts\\python pipeline\\09_analise_agrupar_atendimentos.py [--janela 30]
"""
import argparse
import importlib.util
import os

import duckdb
import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(RAIZ, "warehouse", "gabinete.duckdb")
_spec = importlib.util.spec_from_file_location("exp", os.path.join(RAIZ, "pipeline", "03_exportar_pontos_atencao.py"))
exp = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(exp)
EXEMPLOS = ["R000000000001", "R000000000002"]
# Ação/evento vira o grupo das tags do atendimento (decisão do gabinete, 25/11/2026):
#   "AÇÃO SOCIAL 12/2025 (BRINQUEDOS E CESTAS)" -> grupo Ação Social; tags Brinquedos, Cesta básica
#   "Evento de bairro, 10/05 - curso corte e costura" -> grupo Evento de Bairro; tag Curso - Corte e costura
# Ação sem nenhum detalhe: grupo = nome da ação e tag em branco. "UMS/UBS FÁTIMA" sem outro serviço:
# grupo Saúde - Consulta e tag em branco (na base a tag fica "Atendimento em UBS/UMS"). Mais de uma ação no trecho: vale a primeira desta lista.
GRUPO_ACAO = "Evento / Ação"
PRIORIDADE_ACAO = ["Evento de Bairro", "Ação Comunitária", "Ação Social", "Ação Liderança A", "Ação Liderança B",
                   "Demanda Liderança C", "Confraternização / Esporte"]


def acao_como_grupo(tags):
    ev = tags[tags.nm_grupo_tag == GRUPO_ACAO].copy()
    ev["_p"] = ev.nm_tag.map({t: i for i, t in enumerate(PRIORIDADE_ACAO)}).fillna(99)
    acao = ev.sort_values("_p").drop_duplicates("id_atendimento").set_index("id_atendimento").nm_tag
    det = tags[tags.nm_grupo_tag != GRUPO_ACAO].copy()
    det["nm_grupo_tag"] = det.id_atendimento.map(acao).fillna(det.nm_grupo_tag)
    sem_det = acao[~acao.index.isin(det.id_atendimento)]
    so_acao = pd.DataFrame({"id_atendimento": sem_det.index, "nm_grupo_tag": sem_det.values,
                            "nm_tag": None})
    det.loc[det.nm_tag == "Atendimento em UBS/UMS", "nm_tag"] = None
    return pd.concat([det, so_acao], ignore_index=True)


def data_corrigida(a):
    d = a["dt_data_texto"]
    if pd.isna(d):
        return pd.NaT
    d = pd.Timestamp(d)
    return d.replace(year=2026) if a["fl_ano_corrigido"] else d


def agrupar(atend, janela):
    """Devolve a série nr_grupo (por registro), na ordem das datas."""
    grupos = pd.Series(index=atend.index, dtype="Int64")
    for _, a in atend.groupby("id_registro", sort=False):
        n, inicio = 0, None
        for i, d in a.sort_values(["dt_texto", "nr_atendimento"], na_position="last")["dt_texto"].items():
            if pd.isna(d) or inicio is None or (d - inicio).days > janela:
                n += 1
                inicio = d if pd.notna(d) else None
            grupos[i] = n
    return grupos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--janela", type=int, default=30)
    a = ap.parse_args()
    con = duckdb.connect(DB, read_only=True)
    atend = con.execute("""
        select id_registro, id_contato, nr_atendimento, id_atendimento, ds_data_original, dt_data_texto,
               fl_ano_corrigido, dt_abertura_atendimento, ds_texto_atendimento
        from main_atendimentos.atendimentos order by id_registro, nr_atendimento""").df()
    tags = con.execute("""select id_atendimento, nm_grupo_tag, nm_tag
                          from main_atendimentos.atendimentos_tags""").df()
    tags = acao_como_grupo(tags)
    atend["dt_texto"] = atend.apply(data_corrigida, axis=1)

    # comparação de janelas (todos os registros)
    comparacao = [{"criterio": "hoje (cada data = 1 atendimento)", "qt_atendimentos": len(atend),
                   "qt_registros_afetados": 0}]
    for j in (7, 15, 30, 45, 60):
        g = agrupar(atend, j)
        qt = atend.assign(g=g).groupby(["id_registro", "g"]).ngroups
        afet = atend.assign(g=g).groupby("id_registro")["g"].nunique()
        tot = atend.groupby("id_registro").size()
        comparacao.append({"criterio": f"janela de {j} dias" + ("  <- usada nesta análise" if j == a.janela else ""),
                           "qt_atendimentos": qt, "qt_registros_afetados": int((afet < tot).sum())})
    comparacao = pd.DataFrame(comparacao)

    atend["nr_grupo"] = agrupar(atend, a.janela)
    atend["dt_limite_tag"] = atend.apply(
        lambda x: x["dt_texto"] if pd.notna(x["dt_texto"]) and x["dt_texto"] > pd.Timestamp(x["dt_abertura_atendimento"]) else pd.NaT, axis=1)
    multi = atend.groupby("id_registro")["nr_atendimento"].transform("count") > 1
    base = atend[multi].copy()

    # tags do atendimento: 1 linha por (grupo, data/trecho, tag) - a data de cada serviço fica na tag
    tg = base.merge(tags, on="id_atendimento", how="left")
    tags_atend = tg[["id_registro", "nr_grupo", "nr_atendimento", "ds_data_original", "dt_texto", "dt_limite_tag",
                     "nm_grupo_tag", "nm_tag", "ds_texto_atendimento"]].rename(columns={
        "nr_atendimento": "nr_atendimento_atual", "dt_texto": "dt_tag", "ds_texto_atendimento": "ds_trecho"})
    tags_atend = tags_atend.sort_values(["id_registro", "nr_grupo", "dt_tag", "nr_atendimento_atual", "nm_grupo_tag"])

    # atendimentos agrupados: 1 linha por grupo
    def junta(s):
        return "; ".join(dict.fromkeys(v for v in s if isinstance(v, str)))
    grp = (tg.groupby(["id_registro", "nr_grupo"])
             .agg(id_contato=("id_contato", "first"),
                  dt_abertura_atendimento=("dt_abertura_atendimento", "first"),
                  dt_primeira_data=("dt_texto", "min"), dt_ultima_data=("dt_texto", "max"),
                  qt_datas=("nr_atendimento", "nunique"),
                  ds_datas=("ds_data_original", junta),
                  ds_atendimentos_atuais=("nr_atendimento", lambda s: ", ".join(map(str, sorted(set(s))))),
                  ds_grupos_tags_atendimento=("nm_grupo_tag", junta), ds_tags_atendimento=("nm_tag", junta),
                  qt_tags=("nm_tag", lambda s: s.notna().sum()))
             .reset_index())
    grp["dt_limite_atendimento"] = grp.apply(
        lambda x: x["dt_ultima_data"] if pd.notna(x["dt_ultima_data"]) and x["dt_ultima_data"] > pd.Timestamp(x["dt_abertura_atendimento"]) else pd.NaT, axis=1)
    textos = base.sort_values("nr_atendimento").groupby(["id_registro", "nr_grupo"])["ds_texto_atendimento"].agg(" / ".join)
    grp = grp.merge(textos.rename("ds_texto_atendimento").reset_index(), on=["id_registro", "nr_grupo"])
    grp = grp[["id_registro", "id_contato", "nr_grupo", "dt_abertura_atendimento", "dt_primeira_data", "dt_ultima_data",
               "dt_limite_atendimento", "qt_datas", "ds_datas", "ds_atendimentos_atuais", "ds_grupos_tags_atendimento",
               "ds_tags_atendimento", "qt_tags", "ds_texto_atendimento"]]

    obs = con.execute("select id_registro, ds_observacoes from main_marts.registros_legado").df()
    exemplos_g = grp[grp.id_registro.isin(EXEMPLOS)]
    exemplos_t = tags_atend[tags_atend.id_registro.isin(EXEMPLOS)]
    exemplos_o = obs[obs.id_registro.isin(EXEMPLOS)]

    reg_antes = base.groupby("id_registro").size()
    reg_depois = grp.groupby("id_registro").size()
    resumo = pd.DataFrame({"indicador": [
        "Registros com mais de 1 atendimento hoje", "Atendimentos desses registros hoje",
        "Atendimentos desses registros depois de agrupar", "Registros que tiveram atendimentos agrupados",
        "Registros que viraram 1 atendimento só", "Linhas de tag (cada tag com a sua data)"],
        "qt": [len(reg_antes), int(reg_antes.sum()), len(grp), int((reg_depois < reg_antes).sum()),
               int((reg_depois == 1).sum()), len(tags_atend)]})

    leia_me = pd.DataFrame({"Aba": ["Resumo", "Exemplos", "Atendimentos agrupados", "Tags do atendimento"], "Conteúdo": [
        "Números antes/depois e comparação de janelas (7, 15, 30, 45, 60 dias)",
        "Os 2 registros usados como base (R000000000001 e R000000000002)",
        "1 linha por atendimento NOVO (grupo de datas próximas do mesmo registro). Colunas amarelas para decisão.",
        "1 linha por tag do atendimento novo, cada uma com a data do seu serviço (dt_tag) e o trecho de origem"]})
    regras = pd.DataFrame({"Regras desta análise": [
        f"Datas do mesmo registro dentro de {a.janela} dias da primeira data do grupo = 1 atendimento.",
        "Data fora da janela abre um novo atendimento. Atendimento sem data no texto fica sozinho.",
        "Cada data/serviço vira tag(s) do atendimento, com a sua própria data (dt_tag).",
        "Abertura = Data de lançamento. Limite do atendimento = última data do grupo, se for depois do lançamento.",
        "Limite da tag (dt_limite_tag) = data do serviço, se for depois do lançamento.",
        "Ação/evento (Ação Social, Evento de Bairro, Ação Comunitária...) vira o GRUPO das tags do atendimento; as tags "
        "são só os detalhes (ex.: Ação Social -> Brinquedos, Cesta básica; Ação Social -> Kit colchão).",
        "Só registros com mais de 1 atendimento hoje (os demais não mudam).",
        "Esta é uma análise: nada foi alterado na base."]})

    caminho = os.path.join(RAIZ, "exports", f"agrupamento_atendimentos_{pd.Timestamp.now():%Y%m%d_%H%M}.xlsx")
    datas = ("dt_abertura_atendimento", "dt_primeira_data", "dt_ultima_data", "dt_limite_atendimento", "dt_tag", "dt_limite_tag")

    def fmt(ws, df, cab):
        cols = list(df.columns)
        for c in datas:
            if c in cols:
                for r in range(cab + 1, cab + 1 + len(df)):
                    ws.cell(row=r, column=cols.index(c) + 1).number_format = "DD/MM/YYYY"

    with pd.ExcelWriter(caminho, engine="openpyxl") as xw:
        leia_me.to_excel(xw, sheet_name="Leia-me", index=False)
        regras.to_excel(xw, sheet_name="Leia-me", index=False, startrow=len(leia_me) + 2)
        ws = xw.sheets["Leia-me"]
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 100, 100
        exp.escrever(xw, "Resumo", resumo)
        comparacao.to_excel(xw, sheet_name="Resumo", index=False, startrow=len(resumo) + 3)
        xw.sheets["Resumo"].column_dimensions["A"].width = 50
        exp.escrever(xw, "Exemplos", exemplos_o, larguras={"ds_observacoes": 120})
        exemplos_g.to_excel(xw, sheet_name="Exemplos", index=False, startrow=len(exemplos_o) + 3)
        exemplos_t.to_excel(xw, sheet_name="Exemplos", index=False, startrow=len(exemplos_o) + len(exemplos_g) + 6)
        ws = exp.escrever(xw, "Atendimentos agrupados", grp, decisao=True, grupo="id_registro",
                          larguras={"ds_texto_atendimento": 80, "ds_tags_atendimento": 45, "ds_grupos_tags_atendimento": 35})
        fmt(ws, grp, 1)
        ws = exp.escrever(xw, "Tags do atendimento", tags_atend, grupo="id_registro", larguras={"ds_trecho": 70})
        fmt(ws, tags_atend, 1)
    print(f"OK -> {caminho}")
    print(resumo.to_string(index=False)); print(comparacao.to_string(index=False))
    print(exemplos_g[["id_registro", "nr_grupo", "ds_datas", "ds_tags_atendimento", "dt_limite_atendimento"]].to_string(index=False))


if __name__ == "__main__":
    main()
