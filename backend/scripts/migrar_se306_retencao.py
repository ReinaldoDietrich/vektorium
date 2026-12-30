"""SE-306: Adiciona coluna percentual_retencao na tabela condicao_pagamento_projeto.
Retenção = % do valor total retido para a última parcela da condição de pagamento."""
import sqlite3
import sys
import os

def migrar(db_path: str):
    if not os.path.exists(db_path):
        print(f"Banco não encontrado: {db_path}")
        sys.exit(1)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(condicao_pagamento_projeto)")
    colunas = {r[1] for r in cur.fetchall()}
    if "percentual_retencao" in colunas:
        print("Coluna percentual_retencao já existe — nada a fazer.")
        conn.close()
        return
    cur.execute("ALTER TABLE condicao_pagamento_projeto ADD COLUMN percentual_retencao REAL DEFAULT 0")
    conn.commit()
    print("Coluna percentual_retencao adicionada com sucesso.")
    conn.close()

if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "..", "database", "carga_termica.db")
    migrar(db)
