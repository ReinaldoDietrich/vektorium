"""Migração SE-278: adiciona degelo_nucleo_qty, degelo_bandeja_qty, motores_total_w
em forcador_modelos (ModeloForcador)."""
import sqlite3, sys, os

def migrar(db_path):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(forcador_modelos)")
    cols = {r[1] for r in cur.fetchall()}
    alteracoes = []
    if "degelo_nucleo_qty" not in cols:
        cur.execute("ALTER TABLE forcador_modelos ADD COLUMN degelo_nucleo_qty INTEGER")
        alteracoes.append("degelo_nucleo_qty")
    if "degelo_bandeja_qty" not in cols:
        cur.execute("ALTER TABLE forcador_modelos ADD COLUMN degelo_bandeja_qty INTEGER")
        alteracoes.append("degelo_bandeja_qty")
    if "motores_total_w" not in cols:
        cur.execute("ALTER TABLE forcador_modelos ADD COLUMN motores_total_w REAL")
        alteracoes.append("motores_total_w")
    conn.commit()
    conn.close()
    if alteracoes:
        print(f"Colunas adicionadas: {', '.join(alteracoes)}")
    else:
        print("Todas as colunas já existem.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python migrar_se278.py <caminho_do_banco.db>")
        sys.exit(1)
    migrar(sys.argv[1])
