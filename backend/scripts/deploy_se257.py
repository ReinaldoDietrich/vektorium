# -*- coding: utf-8 -*-
"""SE-257: Adiciona coluna aplica_comissao nas tabelas fator_venda e fator_venda_projeto.
DEFAULT 1 (True) preserva comportamento existente — comissão aplicada em todos os fatores."""
import sqlite3
import sys
import os
import shutil
from datetime import datetime

def migrar(db_path: str):
    if not os.path.exists(db_path):
        print(f"ERRO: banco não encontrado: {db_path}")
        sys.exit(1)

    bkp = db_path + f".bkp_se257_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(db_path, bkp)
    print(f"Backup do banco: {bkp}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    for tabela in ("fator_venda", "fator_venda_projeto"):
        cols = [row[1] for row in cur.execute(f"PRAGMA table_info({tabela})").fetchall()]
        if "aplica_comissao" in cols:
            print(f"  {tabela}: coluna aplica_comissao já existe — pulando.")
        else:
            cur.execute(f"ALTER TABLE {tabela} ADD COLUMN aplica_comissao BOOLEAN DEFAULT 1")
            print(f"  {tabela}: coluna aplica_comissao adicionada (DEFAULT 1).")

    conn.commit()
    conn.close()
    print("Migração SE-257 concluída.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python deploy_se257.py <caminho_do_banco.db>")
        sys.exit(1)
    migrar(sys.argv[1])
