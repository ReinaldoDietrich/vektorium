"""SE-282: Adicionar colunas fpi e pdl_referencia_m à tabela forcador_linhas
e copiar do primeiro modelo de cada linha."""
import sqlite3, os, sys
from pathlib import Path

_APPDATA = os.environ.get("VEKTORIUM_APPDATA")
if _APPDATA:
    DB = Path(_APPDATA) / "database" / "carga_termica.db"
else:
    DB = Path(__file__).resolve().parent.parent.parent / "database" / "carga_termica.db"

if not DB.is_file():
    print(f"ERRO: banco não encontrado em {DB}")
    sys.exit(1)

conn = sqlite3.connect(DB)
cur = conn.cursor()

colunas_existentes = {row[1] for row in cur.execute("PRAGMA table_info(forcador_linhas)")}

alteracoes = []
if "fpi" not in colunas_existentes:
    cur.execute("ALTER TABLE forcador_linhas ADD COLUMN fpi INTEGER")
    alteracoes.append("fpi INTEGER")
if "pdl_referencia_m" not in colunas_existentes:
    cur.execute("ALTER TABLE forcador_linhas ADD COLUMN pdl_referencia_m REAL")
    alteracoes.append("pdl_referencia_m REAL")

if alteracoes:
    print(f"Colunas adicionadas: {', '.join(alteracoes)}")
else:
    print("Colunas já existem — pulando ALTER TABLE.")

linhas = cur.execute("SELECT id FROM forcador_linhas").fetchall()
atualizadas = 0
for (linha_id,) in linhas:
    modelo = cur.execute(
        "SELECT fpi, pdl_referencia_m FROM forcador_modelos WHERE linha_id = ? ORDER BY id LIMIT 1",
        (linha_id,)
    ).fetchone()
    if modelo:
        fpi_val, pdl_val = modelo
        cur.execute(
            "UPDATE forcador_linhas SET fpi = COALESCE(fpi, ?), pdl_referencia_m = COALESCE(pdl_referencia_m, ?) WHERE id = ?",
            (fpi_val, pdl_val, linha_id)
        )
        if cur.rowcount:
            atualizadas += 1

conn.commit()
conn.close()
print(f"Migração concluída: {atualizadas} linhas atualizadas de {len(linhas)} total.")
