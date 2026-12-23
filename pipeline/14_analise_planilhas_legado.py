"""
Análise dos dados mínimos nas planilhas ORIGINAIS do sistema legado (REGISTRO_CONTATOS/, uma por letra do nome).

Para o cliente ver, na própria planilha que ele conhece, quantos dados faltam ou vieram errados.
Saída: exports/analise_legado_por_letra/
  - "Letra X - <arquivo original>.xlsx": cópia da planilha com a aba "Análise" na frente; a aba original fica
    como está (nenhum valor alterado). Os arquivos de REGISTRO_CONTATOS/ não são tocados.
  - "00 - Resumo geral.xlsx": todas as letras juntas.
Arquivos locais: têm dados pessoais (não publicar).

Campos mínimos (definidos pelo cliente; Complemento não é mínimo): Nome, Data de Nascimento, Nome da Mãe, CPF,
Ligação Com Liderança, Telefones, CEP, Logradouro, Nº, Bairro, Cidade, Estado.
  Faltando  = vazio ou marcador do sistema antigo ("- - -", "-", "(__) _____-____" ...).
  Com erro  = preenchido, mas inválido: CPF (11 dígitos e dígitos verificadores), data de nascimento (data que
              não existe, antes de 1900, no futuro ou mais de 120 anos), Telefones (nenhum número com DDD +
              8/9 dígitos), CEP (diferente de 8 dígitos), Nome (com números).
  Telefones: vale o número da coluna "Telefones" ou, se ela estiver vazia, o da coluna "Telefone Fixo" (a migração
             aproveitou os dois); quem tem telefone só no "Telefone Fixo" aparece numa linha à parte.
  Completo  = todos os campos mínimos preenchidos e sem erro.
Uso:  .venv\\Scripts\\python pipeline\\14_analise_planilhas_legado.py
"""
import glob
import os
import re
import unicodedata
from datetime import date

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRADA = os.path.join(RAIZ, "REGISTRO_CONTATOS")
SAIDA = os.path.join(RAIZ, "exports", "analise_legado_por_letra")
NULOS = {"", "- - -", "'", "(__) _____-____", "-", "--", "none", "nan"}
CAMPOS = ["Nome", "Data de Nascimento", "Nome da Mãe", "CPF", "Ligação Com Liderança", "Telefones", "CEP",
          "Logradouro", "Nº", "Bairro", "Cidade", "Estado"]
REGRA_ERRO = {
    "Nome": "tem números no nome",
    "Data de Nascimento": "data que não existe, antes de 1900, no futuro ou mais de 120 anos",
    "CPF": "não tem 11 dígitos ou os dígitos verificadores não batem",
    "Telefones": "nenhum número com DDD + 8 ou 9 dígitos (vale também o da coluna Telefone Fixo)",
    "CEP": "não tem 8 dígitos",
}
AZUL = PatternFill("solid", fgColor="1F3864")
CINZA = PatternFill("solid", fgColor="EEF2F7")
VERDE = PatternFill("solid", fgColor="E2EFDA")
LARANJA = PatternFill("solid", fgColor="FCE4D6")
VERMELHO = PatternFill("solid", fgColor="F8CBAD")
HOJE = date.today()


def vazio(v):
    return v is None or str(v).strip().lower() in NULOS


def digitos(v):
    return re.sub(r"\D", "", str(v))


def cpf_valido(v):
    d = digitos(v)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(d[n]):
            return False
    return True


def data_valida(v):
    if isinstance(v, (pd.Timestamp,)) or hasattr(v, "year"):
        dt = v.date() if hasattr(v, "date") else v
    else:
        s = str(v).strip()[:10]
        dt = None
        for f in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                dt = pd.to_datetime(s, format=f).date(); break
            except (ValueError, TypeError):
                pass
        if dt is None:
            return False
    return 1900 <= dt.year and dt <= HOJE and (HOJE.year - dt.year) <= 120


def telefone_valido(v):
    for parte in re.split(r"[,;/|]| e ", str(v)):
        d = digitos(parte)
        if d.startswith("55") and len(d) in (12, 13):
            d = d[2:]
        if len(d) in (10, 11):
            return True
    return False


VALIDA = {
    "Nome": lambda v: not re.search(r"\d", str(v)),
    "Data de Nascimento": data_valida,
    "CPF": cpf_valido,
    "Telefones": telefone_valido,
    "CEP": lambda v: len(digitos(v)) == 8,
}


def situacao(df):
    """Para cada linha e campo: 'ok', 'faltando' ou 'erro'."""
    s = pd.DataFrame(index=df.index)
    for c in CAMPOS:
        col = df[c] if c in df.columns else pd.Series([None] * len(df), index=df.index)
        if c == "Telefones":  # vazio em "Telefones" -> usa o "Telefone Fixo"
            col = col.where(~col.map(vazio), df["Telefone Fixo"])
        s[c] = col.map(lambda v: "faltando" if vazio(v) else ("ok" if VALIDA.get(c, lambda _: True)(v) else "erro"))
    return s


def letra_de(df):
    ini = df["Nome"].astype(str).str.strip().str[:1].map(
        lambda c: unicodedata.normalize("NFKD", c).encode("ascii", "ignore").decode().upper())
    return ini.mode().iloc[0] if len(ini) else "?"


def numeros(df, s, cpfs_repetidos):
    n = len(df)
    completo = int((s == "ok").all(axis=1).sum())
    cpf_d = df["CPF"].map(lambda v: None if vazio(v) else digitos(v))
    return {
        "Contatos na planilha": n,
        "Cadastro completo (todos os campos mínimos certos)": completo,
        "Cadastro incompleto ou com erro": n - completo,
        "   ...com algum campo faltando": int((s == "faltando").any(axis=1).sum()),
        "   ...com algum campo preenchido com erro": int((s == "erro").any(axis=1).sum()),
        "CPF inválido (preenchido, mas errado)": int((s["CPF"] == "erro").sum()),
        "CPF repetido em mais de um contato": int(cpf_d.isin(cpfs_repetidos).sum()),
        "Sem ligação com liderança": int((s["Ligação Com Liderança"] == "faltando").sum()),
        "Telefone digitado só na coluna \"Telefone Fixo\"": int((df["Telefones"].map(vazio) & ~df["Telefone Fixo"].map(vazio)).sum()),
    }


def por_campo(s):
    n = len(s)
    linhas = []
    for c in CAMPOS:
        ok, f, e = (int((s[c] == k).sum()) for k in ("ok", "faltando", "erro"))
        linhas.append([c, ok, f, e, (f + e) / n if n else 0, REGRA_ERRO.get(c, "—")])
    return linhas


def escrever_analise(ws, titulo, subtitulo, ind, campos, extra=None):
    ws.sheet_view.showGridLines = False
    ws["A1"] = titulo; ws["A1"].font = Font(bold=True, size=14, color="1F3864")
    ws["A2"] = subtitulo; ws["A2"].font = Font(italic=True, color="595959")
    r = 4
    for col, txt in enumerate(["Indicador", "Qtd", "% do total"], 1):
        c = ws.cell(row=r, column=col, value=txt); c.fill, c.font = AZUL, Font(bold=True, color="FFFFFF")
    total = ind["Contatos na planilha"]
    for k, v in ind.items():
        r += 1
        ws.cell(row=r, column=1, value=k)
        ws.cell(row=r, column=2, value=v)
        if k != "Contatos na planilha":
            p = ws.cell(row=r, column=3, value=(v / total) if total else 0); p.number_format = "0.0%"
        cor = VERDE if k.startswith("Cadastro completo") else (VERMELHO if k.startswith("Cadastro incompleto") else None)
        if cor:
            for col in (1, 2, 3):
                ws.cell(row=r, column=col).fill = cor
                ws.cell(row=r, column=col).font = Font(bold=True)
    r += 2
    cab = ["Campo mínimo", "Certo", "Faltando", "Preenchido com erro", "% com problema", "O que conta como erro"]
    for col, txt in enumerate(cab, 1):
        c = ws.cell(row=r, column=col, value=txt); c.fill, c.font = AZUL, Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for i, linha in enumerate(campos):
        r += 1
        for col, v in enumerate(linha, 1):
            c = ws.cell(row=r, column=col, value=v)
            if i % 2:
                c.fill = CINZA
        ws.cell(row=r, column=5).number_format = "0.0%"
        if linha[3]:
            ws.cell(row=r, column=4).fill = LARANJA
    if extra is not None:
        r += 2
        for col, txt in enumerate(extra.columns, 1):
            c = ws.cell(row=r, column=col, value=txt); c.fill, c.font = AZUL, Font(bold=True, color="FFFFFF")
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for i, linha in enumerate(extra.itertuples(index=False)):
            r += 1
            for col, v in enumerate(linha, 1):
                c = ws.cell(row=r, column=col, value=v)
                if isinstance(v, float) and 0 <= v <= 1 and extra.columns[col - 1].startswith("%"):
                    c.number_format = "0.0%"
                if i % 2:
                    c.fill = CINZA
    r += 2
    notas = [
        "Campos mínimos definidos pelo cliente. Faltando = campo vazio ou com \"- - -\" no sistema anterior.",
        "Preenchido com erro = o campo tem valor, mas ele não é válido (regra na última coluna da tabela acima).",
        "Esta análise não altera nenhum dado: a aba seguinte é a planilha original, exatamente como foi exportada.",
    ]
    for t in notas:
        ws.cell(row=r, column=1, value=t).font = Font(italic=True, color="595959"); r += 1
    for col, w in zip("ABCDEF", (52, 10, 12, 20, 15, 62)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A4"


def main():
    os.makedirs(SAIDA, exist_ok=True)
    arquivos = sorted(glob.glob(os.path.join(ENTRADA, "*.xlsx")))
    dados = {}
    for f in arquivos:
        df = pd.read_excel(f, dtype=object, keep_default_na=False)
        dados[f] = df
    todos = pd.concat(dados.values(), ignore_index=True)
    cpf_todos = todos["CPF"].map(lambda v: None if vazio(v) else digitos(v))
    cont = cpf_todos[cpf_todos.map(lambda d: d is not None and cpf_valido(d))].value_counts()
    cpfs_repetidos = set(cont[cont > 1].index)
    hoje = pd.Timestamp.now().strftime("%d/%m/%Y")

    geral = []
    for f, df in dados.items():
        nome = os.path.basename(f)
        letra = letra_de(df)
        s = situacao(df)
        ind = numeros(df, s, cpfs_repetidos)
        wb = openpyxl.load_workbook(f)
        ws = wb.create_sheet("Análise", 0)
        escrever_analise(ws, f"Análise dos dados mínimos — contatos com a letra {letra}",
                         f"Planilha original: {nome} (exportada do sistema anterior). Análise de {hoje}.",
                         ind, por_campo(s))
        wb.active = 0
        destino = os.path.join(SAIDA, f"Letra {letra} - {nome}")
        wb.save(destino)
        geral.append({"Letra": letra, "Contatos": ind["Contatos na planilha"],
                      "Completos": ind["Cadastro completo (todos os campos mínimos certos)"],
                      "Incompletos ou com erro": ind["Cadastro incompleto ou com erro"],
                      "% incompleto ou com erro": ind["Cadastro incompleto ou com erro"] / ind["Contatos na planilha"],
                      "CPF inválido": ind["CPF inválido (preenchido, mas errado)"],
                      "Sem liderança": ind["Sem ligação com liderança"], "Arquivo original": nome})
        print(f"  {letra}: {ind['Contatos na planilha']:>4} contatos | completos {ind['Cadastro completo (todos os campos mínimos certos)']:>3}")

    st = situacao(todos)
    ind = numeros(todos, st, cpfs_repetidos)
    tab = pd.DataFrame(geral).sort_values("Letra")
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = "Análise"
    escrever_analise(ws, "Análise dos dados mínimos — todas as planilhas do sistema anterior",
                     f"{len(arquivos)} planilhas (uma por letra do nome), pasta REGISTRO_CONTATOS. Análise de {hoje}.",
                     ind, por_campo(st), extra=tab)
    ws.column_dimensions["G"].width, ws.column_dimensions["H"].width = 14, 22
    wb.save(os.path.join(SAIDA, "00 - Resumo geral.xlsx"))
    print(f"\nOK -> {SAIDA}")
    for k, v in ind.items():
        print(f"  {k:<55} {v}")
    for linha in por_campo(st):
        print(f"  {linha[0]:<24} certo {linha[1]:>5} | faltando {linha[2]:>5} | erro {linha[3]:>4}")


if __name__ == "__main__":
    main()
