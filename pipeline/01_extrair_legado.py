"""
ETAPA 1 - Extração (landing / raw)

Lê todas as planilhas exportadas do sistema antigo (REGISTRO_CONTATOS/*.xlsx) e grava UM arquivo
bruto em landing/contatos_legado.csv, SEM alterar nenhum valor (tudo como texto).

Só os nomes dos cabeçalhos são convertidos para snake_case sem acento, porque o BigQuery e o dbt
exigem identificadores simples. A correspondência fica documentada em
dbt_gabinete/seeds/dicionario_colunas.csv.

No GCP, esse CSV é o arquivo que vai para o bucket do Cloud Storage e é carregado na tabela
raw.contatos_legado.
"""
import glob
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone

import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRADA = os.path.join(RAIZ, "REGISTRO_CONTATOS")
SAIDA = os.path.join(RAIZ, "landing", "contatos_legado.csv")


def snake(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "n"


def main():
    arquivos = sorted(glob.glob(os.path.join(ENTRADA, "*.xlsx")))
    if not arquivos:
        sys.exit(f"Nenhum .xlsx em {ENTRADA}")
    frames, cabecalho = [], None
    for f in arquivos:
        df = pd.read_excel(f, dtype=str, keep_default_na=False)
        if cabecalho is None:
            cabecalho = list(df.columns)
        elif list(df.columns) != cabecalho:
            sys.exit(f"Layout diferente em {os.path.basename(f)}: {list(df.columns)}")
        df.columns = [snake(c) for c in df.columns]
        df.insert(0, "nr_linha_origem", range(2, len(df) + 2))  # linha no Excel (1 = cabeçalho)
        df.insert(0, "nm_arquivo_origem", os.path.basename(f))
        frames.append(df)
    bruto = pd.concat(frames, ignore_index=True)
    bruto["dt_extracao"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(os.path.dirname(SAIDA), exist_ok=True)
    bruto.to_csv(SAIDA, index=False, encoding="utf-8")
    # schema da tabela raw no BigQuery: tudo STRING (a tipagem acontece no dbt staging)
    with open(os.path.join(os.path.dirname(SAIDA), "schema_raw_contatos_legado.json"), "w", encoding="utf-8") as f:
        json.dump([{"name": c, "type": "STRING", "mode": "NULLABLE"} for c in bruto.columns], f, indent=2)
    print(f"{len(arquivos)} arquivos | {len(bruto)} linhas | {len(bruto.columns)} colunas -> {SAIDA}")


if __name__ == "__main__":
    main()
