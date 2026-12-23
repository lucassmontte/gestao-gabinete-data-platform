"""
Aplica no banco gabinete (GCP) um arquivo SQL enviado pelo dev, numa transação só.

Uso (na pasta do projeto):
  .venv\\Scripts\\python pipeline\\13_aplicar_sql_dev.py <arquivo.sql> --sha256 <hash do LEIA>            -> ENSAIO (rollback)
  .venv\\Scripts\\python pipeline\\13_aplicar_sql_dev.py <arquivo.sql> --sha256 <hash do LEIA> --aplicar  -> grava

- Confere o SHA-256 do arquivo com o informado pelo dev antes de conectar.
- Roda como postgres (dono das tabelas), como o LEIA do dev pede. O "begin;"/"commit;" do arquivo é tirado
  e a transação é controlada aqui: no ensaio tudo é desfeito no fim.
- Mostra os NOTICE do banco (é onde os arquivos do dev confirmam a própria conferência).
Aplicados: 05_modelos_ficha_cadastro.sql e 06_perfil_assistente_oficios_e_nivel_6.sql (26/11/2026).
Para desfazer o 06: rode este script com 06_desfazer_perfil_assistente_oficios_e_nivel_6.sql
(SHA-256 120405ce12d6616734788cdd2da974956eab9c94799a5be947245ce16d2b7e33).
"""
import argparse
import hashlib
import importlib.util
import os
import re
import sys

from google.cloud.sql.connector import Connector

AQUI = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("carga", os.path.join(AQUI, "04_carregar_cloudsql.py"))
carga = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(carga)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arquivo")
    ap.add_argument("--sha256", required=True)
    ap.add_argument("--projeto", default="projeto-homolog")
    ap.add_argument("--instancia", default="gabinete-pg")
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    os.environ.pop("CURL_CA_BUNDLE", None)  # variável do instalador do PostgreSQL quebra o TLS do conector

    bruto = open(a.arquivo, "rb").read()
    h = hashlib.sha256(bruto).hexdigest()
    if h != a.sha256.lower():
        sys.exit(f"PARADO: SHA-256 diferente do informado.\n  arquivo:  {h}\n  esperado: {a.sha256}")
    sql = bruto.decode("utf-8")
    sql = re.sub(r"(?im)^\s*(begin|commit)\s*;\s*$", "", sql)

    senha = carga.gcloud("secrets", "versions", "access", "latest", f"--secret=cloudsql-{a.instancia}-postgres",
                         f"--project={a.projeto}")
    con = Connector()
    pg = con.connect(f"{a.projeto}:southamerica-east1:{a.instancia}", "pg8000", user="postgres", password=senha, db="gabinete")
    pg.autocommit = False
    cur = pg.cursor()
    try:
        cmds = carga.comandos(sql)
        for c in cmds:
            cur.execute(c)
        print(f"{'APLICANDO' if a.aplicar else 'ENSAIO (nada fica gravado)'}: {os.path.basename(a.arquivo)} "
              f"({len(cmds)} comandos, SHA-256 conferido)")
        for n in pg.notices:
            print("  NOTICE:", n.get(b"M", n).decode() if isinstance(n.get(b"M"), bytes) else n)
        if a.aplicar:
            pg.commit(); print("  GRAVADO.")
        else:
            pg.rollback(); print("  desfeito (ensaio). Para gravar: --aplicar")
    except BaseException:
        pg.rollback()
        print("  nada foi gravado (rollback).")
        raise
    finally:
        pg.close(); con.close()


if __name__ == "__main__":
    main()
