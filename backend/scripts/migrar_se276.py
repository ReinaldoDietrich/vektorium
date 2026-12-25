"""SE-276: Adicionar 5 colunas novas para o formato de importação/exportação reformulado.
4 colunas em forcador_linhas + 1 em forcador_fisicos. Todas nullable, sem impacto em dados existentes."""
import sqlite3
import sys
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "carga_termica.db")

ALTERACOES = [
    ("forcador_linhas", "tipo_motor_ventilador", "TEXT"),
    ("forcador_linhas", "tipo_perfil", "TEXT"),
    ("forcador_linhas", "operacao_sugerida", "TEXT"),
    ("forcador_linhas", "tipo_degelo_linha", "TEXT"),
    ("forcador_fisicos", "linha_gas_quente", "TEXT"),
]


def migrar(db_path):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    for tabela, coluna, tipo in ALTERACOES:
        cur.execute(f"PRAGMA table_info({tabela})")
        existentes = {row[1] for row in cur.fetchall()}
        if coluna in existentes:
            print(f"  JA EXISTE: {tabela}.{coluna}")
            continue
        cur.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
        print(f"  ADICIONADA: {tabela}.{coluna} ({tipo})")
    conn.commit()
    conn.close()
    print("Migracao SE-276 concluida.")


if __name__ == "__main__":
    caminho = sys.argv[1] if len(sys.argv) > 1 else DB_PATH
    if not os.path.exists(caminho):
        print(f"ERRO: banco nao encontrado em {caminho}")
        sys.exit(1)
    print(f"Migrando: {caminho}")
    migrar(caminho)
