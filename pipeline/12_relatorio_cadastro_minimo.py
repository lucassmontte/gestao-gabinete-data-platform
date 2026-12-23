"""
Relatório do cadastro mínimo (pedido do cliente, 26/11/2026), lido da base nova no GCP (só leitura).

Campos mínimos (marcados em amarelo pelo cliente na planilha do sistema legado):
  Nome, Data de Nascimento, Nome da Mãe, CPF, Ligação com Liderança, Telefones, CEP, Logradouro, Nº,
  Bairro, Cidade, Estado. O Complemento não é mínimo e não aparece no relatório (pedido do cliente, 26/11/2026).
CPF que estava inválido (ou repetido em outra pessoa) na migração conta como faltando e é sinalizado.

Saída: exports/cadastro_minimo_<data_hora>.xlsx (arquivo local - tem dados pessoais, não publicar)
  Resumo | Cadastro incompleto | Cadastro completo | Sem liderança
Uso:  .venv\\Scripts\\python pipeline\\12_relatorio_cadastro_minimo.py
"""
import importlib.util
import os
import subprocess

import pandas as pd
from google.cloud.sql.connector import Connector
from openpyxl.styles import PatternFill

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
_spec = importlib.util.spec_from_file_location("exp", os.path.join(AQUI, "03_exportar_pontos_atencao.py"))
exp = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(exp)
G = os.path.join(os.environ["LOCALAPPDATA"], "Google", "Cloud SDK", "google-cloud-sdk", "bin", "gcloud.cmd")
LARANJA = PatternFill("solid", fgColor="FCE4D6")

# coluna da tela -> (coluna no banco, nome como na planilha do sistema legado)
CAMPOS = [
    ("nm_contato", "Nome"), ("dt_nascimento", "Data de Nascimento"), ("nm_mae", "Nome da Mãe"), ("nr_cpf", "CPF"),
    ("nm_lideranca_vinculada", "Ligação Com Liderança"), ("nr_telefone_whatsapp", "Telefones"), ("nr_cep", "CEP"),
    ("nm_logradouro", "Logradouro"), ("nr_endereco", "Nº"), ("nm_bairro", "Bairro"),
    ("nm_cidade", "Cidade"), ("sg_uf", "Estado"),
]


def fmt_cpf(v):
    return f"{v[:3]}.{v[3:6]}.{v[6:9]}-{v[9:]}" if isinstance(v, str) and len(v) == 11 else v


def fmt_tel(v):
    if not isinstance(v, str):
        return v
    d = v[3:] if v.startswith("+55") else v
    return f"({d[:2]}) {d[2:-4]}-{d[-4:]}" if len(d) in (10, 11) else v


def fmt_cep(v):
    return f"{v[:5]}-{v[5:]}" if isinstance(v, str) and len(v) == 8 else v


def main():
    os.environ.pop("CURL_CA_BUNDLE", None)  # variável do instalador do PostgreSQL quebra o TLS do conector
    senha = subprocess.run([G, "secrets", "versions", "access", "latest", "--secret=cloudsql-gabinete-pg-postgres",
                            "--project=projeto-homolog"], capture_output=True, text=True).stdout.strip()
    con = Connector()
    pg = con.connect("projeto-homolog:southamerica-east1:gabinete-pg", "pg8000", user="postgres", password=senha, db="gabinete")
    cur = pg.cursor()
    cur.execute("set transaction read only")
    cur.execute(f"""
        select c.id_contato, {', '.join('c.' + b for b, _ in CAMPOS)}, c.nr_cpf_pendente, c.cd_motivo_cpf_pendente,
               c.fl_lideranca, c.cd_origem
        from cadastro.contatos c
        left join cadastro.contatos_complemento cc using (id_contato)
        where cc.dt_exclusao is null
        order by c.nm_contato""")
    cols = ["id_contato"] + [n for _, n in CAMPOS] + ["CPF informado", "motivo_cpf", "É liderança?", "Origem"]
    df = pd.DataFrame(cur.fetchall(), columns=cols)
    pg.rollback(); pg.close(); con.close()

    nomes = [n for _, n in CAMPOS]
    minimos = nomes
    vazio = lambda s: s.isna() | s.astype(str).str.strip().isin(["", "None"])
    faltando = pd.DataFrame({n: vazio(df[n]) for n in minimos})
    df["Situação do CPF"] = df.motivo_cpf.map({"cpf_invalido": "CPF INVÁLIDO",
                                               "cpf_compartilhado": "CPF REPETIDO EM OUTRA PESSOA"}).fillna(
        df["CPF"].notna().map({True: "ok", False: "não informado"}))
    df["Campos faltando"] = faltando.apply(lambda r: ", ".join(
        f"{n} ({df.at[r.name, 'Situação do CPF'].lower()})" if n == "CPF" and df.at[r.name, "motivo_cpf"] else n
        for n in minimos if r[n]), axis=1)
    df["Qtd faltando"] = faltando.sum(axis=1)

    # formatação de leitura
    df["CPF"] = df["CPF"].map(fmt_cpf)
    df["CPF informado"] = df["CPF informado"].map(fmt_cpf)
    df["Telefones"] = df["Telefones"].map(fmt_tel)
    df["CEP"] = df["CEP"].map(fmt_cep)
    df["É liderança?"] = df["É liderança?"].map({True: "Sim", False: "Não"})
    df["Origem"] = df["Origem"].map({"legado": "Sistema legado", "sistema": "Novo sistema"})

    saida = ["Qtd faltando", "Campos faltando", "Situação do CPF"] + nomes[:4] + ["CPF informado"] + nomes[4:] + \
            ["É liderança?", "Origem", "id_contato"]
    incompleto = df[df["Qtd faltando"] > 0].sort_values(["Qtd faltando", "Nome"], ascending=[False, True])[saida]
    completo = df[df["Qtd faltando"] == 0][[c for c in saida if c not in ("Qtd faltando", "Campos faltando", "CPF informado")]]
    sem_lid = df[vazio(df["Ligação Com Liderança"])][["Situação do CPF", "Qtd faltando", "Campos faltando"] + nomes +
                                                     ["CPF informado", "É liderança?", "Origem", "id_contato"]]

    n = len(df)
    resumo = pd.DataFrame({"Indicador": [
        "Pessoas na base nova (GCP)",
        "Cadastro completo (todos os campos mínimos)",
        "Cadastro incompleto (falta pelo menos 1 campo)",
        "CPF inválido (sinalizado na migração)",
        "CPF repetido em outra pessoa",
        "Sem ligação com liderança",
    ], "Qtd": [n, len(completo), len(incompleto),
               int((df.motivo_cpf == "cpf_invalido").sum()), int((df.motivo_cpf == "cpf_compartilhado").sum()), len(sem_lid)]})
    por_campo = pd.DataFrame({"Campo mínimo": minimos, "Pessoas sem o campo": [int(faltando[c].sum()) for c in minimos]})
    por_campo["% da base"] = (por_campo["Pessoas sem o campo"] / n).round(3)

    caminho = os.path.join(RAIZ, "exports", f"cadastro_minimo_{pd.Timestamp.now():%Y%m%d_%H%M}.xlsx")
    with pd.ExcelWriter(caminho, engine="openpyxl") as xw:
        exp.escrever(xw, "Resumo", resumo, larguras={"Indicador": 60})
        por_campo.to_excel(xw, sheet_name="Resumo", index=False, startrow=len(resumo) + 3)
        ws = xw.sheets["Resumo"]
        for r in range(len(resumo) + 5, len(resumo) + 5 + len(por_campo)):
            ws.cell(row=r, column=3).number_format = "0.0%"
        ws.cell(row=len(resumo) + 3, column=1,
                value="Campos mínimos definidos pelo cliente. CPF inválido/repetido conta como faltando. Fonte: base nova (GCP), "
                      f"{pd.Timestamp.now():%d/%m/%Y %H:%M}.")
        for nome, d, nota in (
            ("Cadastro incompleto", incompleto, "Pessoas com pelo menos 1 campo mínimo faltando. Linhas em laranja = CPF inválido "
                                                "ou repetido (o valor que estava no sistema legado está em 'CPF informado')."),
            ("Cadastro completo", completo, "Pessoas com todos os campos mínimos preenchidos e CPF válido."),
            ("Sem liderança", sem_lid, "Pessoas sem 'Ligação Com Liderança'. Linhas em laranja = CPF inválido ou repetido."),
        ):
            d = d.copy()
            ws = exp.escrever(xw, nome, d, nota=nota,
                              larguras={"Campos faltando": 45, "Nome": 35, "Nome da Mãe": 30, "Logradouro": 30})
            cs = list(d.columns)
            if "Data de Nascimento" in cs:
                i = cs.index("Data de Nascimento") + 1
                for r in range(4, len(d) + 4):
                    ws.cell(row=r, column=i).number_format = "DD/MM/YYYY"
            i = cs.index("Situação do CPF") + 1
            for r in range(4, len(d) + 4):
                if str(ws.cell(row=r, column=i).value).startswith("CPF "):
                    for c in range(1, len(cs) + 1):
                        ws.cell(row=r, column=c).fill = LARANJA
    print(f"OK -> {caminho}")
    print(resumo.to_string(index=False))
    print(por_campo.to_string(index=False))


if __name__ == "__main__":
    main()
