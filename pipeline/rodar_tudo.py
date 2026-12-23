"""
Roda o pipeline completo em ambiente local (DuckDB):
  1. extrai os .xlsx do legado para landing/contatos_legado.csv
  2. dbt seed + dbt build (staging -> intermediate -> marts + testes)
  3. dbt compile (gera as consultas de análise)
  4. exporta exports/pontos_atencao.xlsx

Uso:  .venv\\Scripts\\python pipeline\\rodar_tudo.py
"""
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
DBT = os.path.join(os.path.dirname(PY), "dbt.exe" if os.name == "nt" else "dbt")
PROJETO_DBT = os.path.join(RAIZ, "dbt_gabinete")


def rodar(cmd, cwd=RAIZ):
    print("\n>>", " ".join(cmd))
    r = subprocess.run(cmd, cwd=cwd)
    if r.returncode != 0:
        sys.exit(f"falhou: {' '.join(cmd)}")


os.makedirs(os.path.join(RAIZ, "warehouse"), exist_ok=True)
rodar([PY, os.path.join(RAIZ, "pipeline", "01_extrair_legado.py")])
rodar([DBT, "seed", "--full-refresh"], cwd=PROJETO_DBT)
rodar([DBT, "build", "--exclude", "resource_type:seed"], cwd=PROJETO_DBT)
rodar([DBT, "compile", "--select", "resource_type:analysis", "--quiet"], cwd=PROJETO_DBT)
rodar([PY, os.path.join(RAIZ, "pipeline", "03_exportar_pontos_atencao.py")])
