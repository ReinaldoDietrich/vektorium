"""SE-209: adicionar coluna 'default' ao catalogo_comercial e marcar todos os itens
existentes como default=1 (itens do master, carregados com o EXE)."""
import sys
import sqlite3

if len(sys.argv) < 2:
    print("Uso: python migrar_catalogo_comercial_default.py <caminho_banco.db>")
    sys.exit(1)

db_path = sys.argv[1]
conn = sqlite3.connect(db_path)
cur = conn.cursor()

cols = [r[1] for r in cur.execute("PRAGMA table_info(catalogo_comercial)").fetchall()]
if "default" in cols:
    print("Coluna 'default' já existe em catalogo_comercial — pulando ADD COLUMN.")
else:
    cur.execute('ALTER TABLE catalogo_comercial ADD COLUMN "default" BOOLEAN DEFAULT 0')
    print("Coluna 'default' adicionada.")

cur.execute('UPDATE catalogo_comercial SET "default" = 1')
n = cur.rowcount
conn.commit()
conn.close()
print(f"{n} item(ns) marcado(s) como default=1.")
