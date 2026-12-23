"""
ETAPA 4 - Carga inicial (migração) do warehouse local (DuckDB) para o Cloud SQL PostgreSQL.

Uso:
  .venv\\Scripts\\python pipeline\\04_carregar_cloudsql.py --projeto projeto-homolog
  .venv\\Scripts\\python pipeline\\04_carregar_cloudsql.py --projeto projeto-homolog --recriar   (apaga e recarrega)

- Autentica com o login do gcloud (Application Default Credentials). Nenhuma chave em arquivo.
- A senha do usuário postgres é lida do Secret Manager (segredo cloudsql-<instancia>-postgres).
- Conexão pelo Cloud SQL Python Connector (TLS + autorização IAM); a instância não precisa de rede liberada.
- Recusa rodar se as tabelas já tiverem dados, a menos que use --recriar. ATENÇÃO: depois do go-live
  NÃO use --recriar em produção - os dados do sistema passam a ser a fonte da verdade.
"""
import argparse
import csv
import io
import os
import subprocess
import sys

import duckdb
from google.cloud.sql.connector import Connector

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_LOCAL = os.path.join(RAIZ, "warehouse", "gabinete.duckdb")
SQL = os.path.join(RAIZ, "pipeline", "sql")
GCLOUD = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Cloud SDK", "google-cloud-sdk", "bin", "gcloud.cmd")
if not os.path.exists(GCLOUD):
    GCLOUD = "gcloud"

M, A, C, I = "main_marts", "main_atendimentos", "main_config", "main_intermediate"

# destino -> (colunas, consulta no DuckDB). Ordem = ordem de carga.
CARGAS = {
    "referencia.tags": (
        ["nm_grupo_tag", "nm_tag"],
        f"select distinct nm_grupo_tag, nm_tag from {C}.regras_tags order by nm_grupo_tag, nm_tag"),
    "referencia.bairros": (
        ["nm_bairro", "nm_bairro_exibicao", "nm_distrito"],
        f"select nm_bairro, nm_bairro_grafia_acentuada, nm_distrito from {I}.int_bairros__canonicos"),
    "cadastro.liderancas": (
        ["id_lideranca", "nm_lideranca", "fl_categoria_especial", "id_contato_lideranca", "cd_origem"],
        f"select id_lideranca, nm_lideranca, fl_categoria_especial, id_contato_lideranca, 'legado' from {M}.liderancas"),
    "cadastro.contatos": (
        ["id_contato", "nm_contato", "ds_email", "dt_nascimento", "nm_mae", "nr_cpf", "cd_sexo", "ds_observacoes",
         "fl_lideranca", "nm_lideranca_vinculada", "cd_nivel_apoio", "ds_comunidades", "nr_telefone_whatsapp",
         "nr_telefone_secundario", "dt_lancamento", "nr_titulo_eleitor", "nr_zona_eleitoral", "nr_secao_eleitoral",
         "ds_tags_contato", "nm_local_votacao", "nr_cep", "nm_logradouro", "nr_endereco", "ds_complemento",
         "nm_bairro", "nm_cidade", "sg_uf", "nr_latitude", "nr_longitude", "ds_x_twitter", "ds_facebook",
         "ds_instagram", "ds_linkedin", "id_lideranca_vinculada", "nm_apelido", "nm_distrito",
         "ds_telefones_adicionais", "nr_cpf_pendente", "cd_motivo_cpf_pendente", "cd_origem"],
        None),  # preenchido abaixo (mesmas colunas + 'legado')
    "atendimentos.atendimentos": (
        ["id_atendimento", "id_contato", "dt_atendimento", "cd_precisao_data",
         "ds_texto_atendimento", "id_registro_legado", "nr_atendimento_legado", "ds_data_original",
         "dt_lancamento_legado", "cd_origem"],
        f"""select id_atendimento, id_contato, dt_abertura_atendimento, cd_precisao_data,
                   ds_texto_atendimento, id_registro, nr_atendimento,
                   case when length(ds_data_original) > 40 then left(ds_data_original, 39) || '…' else ds_data_original end,
                   dt_abertura_atendimento, 'legado'
            from {A}.atendimentos"""),
    # 1 linha por (atendimento, tag) - restrição uq_atend_tag; mesma tag em 2 datas: fica a mais recente
    "atendimentos.atendimentos_tags": (
        ["id_atendimento_tag", "id_atendimento", "nm_tag", "qt_mencoes", "cd_origem"],
        f"""select min(id_atendimento_tag), id_atendimento, nm_tag_cadastro, sum(qt_mencoes), 'legado'
            from {A}.atendimentos_tags group by id_atendimento, nm_tag_cadastro"""),
}
_cols = CARGAS["cadastro.contatos"][0]
CARGAS["cadastro.contatos"] = (_cols, f"select {', '.join(_cols[:-1])}, 'legado' from {M}.contatos")


def gcloud(*args, entrada=None):
    r = subprocess.run([GCLOUD, *args], input=entrada, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"gcloud falhou: {' '.join(args[:3])}...\n{r.stderr.strip()}")
    return r.stdout.strip()


def csv_de(linhas):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for linha in linhas:
        w.writerow(["\\N" if v is None else ("t" if v is True else "f" if v is False else v) for v in linha])
    buf.seek(0)
    return io.BytesIO(buf.getvalue().encode("utf-8"))


def comandos(sql):
    """Divide um script em comandos (por ';' no fim da linha), respeitando corpos de função entre $$."""
    atual, dentro, saida = [], False, []
    for linha in sql.splitlines():
        if linha.strip().startswith("--") and not dentro:
            continue
        atual.append(linha)
        if linha.count("$$") % 2:
            dentro = not dentro
        if not dentro and linha.rstrip().endswith(";"):
            cmd = "\n".join(atual).strip().rstrip(";")
            if cmd:
                saida.append(cmd)
            atual = []
    if "\n".join(atual).strip():
        saida.append("\n".join(atual).strip())
    return saida


def executar_arquivo(cur, caminho):
    with open(caminho, encoding="utf-8") as f:
        for cmd in comandos(f.read()):
            cur.execute(cmd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--projeto", required=True)
    ap.add_argument("--regiao", default="southamerica-east1")
    ap.add_argument("--instancia", default="gabinete-pg")
    ap.add_argument("--banco", default="gabinete")
    ap.add_argument("--recriar", action="store_true", help="apaga os schemas e recarrega tudo")
    a = ap.parse_args()

    senha = gcloud("secrets", "versions", "access", "latest", f"--secret=cloudsql-{a.instancia}-postgres",
                   f"--project={a.projeto}")
    local = duckdb.connect(DB_LOCAL, read_only=True)
    conector = Connector()
    pg = conector.connect(f"{a.projeto}:{a.regiao}:{a.instancia}", "pg8000",
                          user="postgres", password=senha, db=a.banco)
    pg.autocommit = False
    cur = pg.cursor()
    try:
        cur.execute("select count(*) from information_schema.tables where table_schema in ('cadastro','atendimentos','referencia')")
        existe = cur.fetchone()[0] > 0
        if existe and not a.recriar:
            cur.execute("select count(*) from cadastro.contatos")
            if cur.fetchone()[0] > 0:
                sys.exit("As tabelas já têm dados. Use --recriar para apagar e recarregar (nunca em produção após o go-live).")
        if a.recriar:
            for s in ("atendimentos", "cadastro", "referencia"):
                cur.execute(f"drop schema if exists {s} cascade")
        if a.recriar or not existe:
            executar_arquivo(cur, os.path.join(SQL, "ddl_postgres.sql"))

        for destino, (colunas, consulta) in CARGAS.items():
            linhas = local.execute(consulta).fetchall()
            if destino == "atendimentos.atendimentos_tags":
                # troca nm_tag por id_tag via tabela temporária
                cur.execute("create temp table tmp_tags (id_atendimento_tag varchar, id_atendimento varchar, "
                            "nm_tag varchar, qt_mencoes smallint, cd_origem varchar) on commit drop")
                cur.execute("copy tmp_tags from stdin with (format csv, null '\\N')", stream=csv_de(linhas))
                cur.execute("""insert into atendimentos.atendimentos_tags (id_atendimento_tag, id_atendimento, id_tag, qt_mencoes, cd_origem)
                               select t.id_atendimento_tag, t.id_atendimento, r.id_tag, t.qt_mencoes, t.cd_origem
                               from tmp_tags t join referencia.tags r using (nm_tag)""")
            else:
                cur.execute(f"copy {destino} ({', '.join(colunas)}) from stdin with (format csv, null '\\N')",
                            stream=csv_de(linhas))
            print(f"  {destino:<32} {len(linhas):>6} linhas")

        executar_arquivo(cur, os.path.join(SQL, "ddl_postgres_constraints.sql"))
        # LGPD depois da carga: o histórico de alterações começa vazio (a carga do legado não entra nele)
        executar_arquivo(cur, os.path.join(SQL, "lgpd_postgres.sql"))
        pg.commit()
        print("  regras de LGPD aplicadas. Depois rode pipeline/sql/permissoes_postgres.sql (usuários precisam existir)")
    except BaseException:
        pg.rollback()
        raise
    finally:
        pass

    # conferência: destino x warehouse local
    print("\nConferência (nuvem x local):")
    ok = True
    for destino, (_, consulta) in CARGAS.items():
        cur.execute(f"select count(*) from {destino}")
        nuvem = cur.fetchone()[0]
        local_qt = local.execute(f"select count(*) from ({consulta})").fetchone()[0]
        ok &= nuvem == local_qt
        print(f"  {destino:<32} nuvem={nuvem:>6}  local={local_qt:>6}  {'OK' if nuvem == local_qt else 'DIVERGE'}")
    cur.execute("select count(*) from atendimentos.vw_atendimentos")
    print(f"  view atendimentos.vw_atendimentos  {cur.fetchone()[0]} linhas")
    pg.close()
    conector.close()
    sys.exit(0 if ok else "Contagens divergentes - verifique.")


if __name__ == "__main__":
    main()
