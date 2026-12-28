# -*- coding: utf-8 -*-
"""Restaura pot_resistencia_degelo_w, motores_total_w em forcador_modelos
e degelo_w, motores_w em forcador_eletricos a partir dos SQLs de seed originais.

SO atualiza campos que estejam NULL -- nunca sobrescreve dados existentes.

Uso:
  python restaurar_potencias_seed.py <caminho_do_banco.db>              # executa
  python restaurar_potencias_seed.py <caminho_do_banco.db> --dry-run    # apenas lista
"""
import sqlite3, sys, os, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


def _carregar_seed_em_memoria(seed_modelos_path, seed_eletricos_path):
    """Executa os INSERTs do seed num banco SQLite em memoria para leitura segura."""
    mem = sqlite3.connect(":memory:")
    cur = mem.cursor()
    cur.execute("""CREATE TABLE forcador_modelos (
        id INTEGER PRIMARY KEY, linha_id INTEGER, modelo TEXT, fpi REAL,
        num_ventiladores INTEGER, diametro_ventilador_mm REAL, tipo_degelo TEXT,
        carga_gas_kg REAL, pot_resistencia_degelo_w REAL, vazao_ar_m3h REAL,
        dt_referencia_c REAL, pdl_referencia_m REAL, flecha_ar_m REAL,
        altura_max_instalacao_m REAL, coletores_por_forcador INTEGER,
        nomenclatura_compra TEXT, descricao_comercial TEXT, imagem_path TEXT)""")
    cur.execute("""CREATE TABLE forcador_eletricos (
        id INTEGER PRIMARY KEY, modelo_id INTEGER, tensao TEXT,
        degelo_w REAL, degelo_a REAL, motores_w REAL, motores_a REAL)""")
    with open(seed_modelos_path, encoding="utf-8") as f:
        sql = f.read()
    for stmt in sql.split(";\n"):
        stmt = stmt.strip()
        if stmt.upper().startswith("INSERT"):
            try:
                cur.execute(stmt)
            except Exception:
                pass
    with open(seed_eletricos_path, encoding="utf-8") as f:
        sql = f.read()
    for stmt in sql.split(";\n"):
        stmt = stmt.strip()
        if stmt.upper().startswith("INSERT"):
            try:
                cur.execute(stmt)
            except Exception:
                pass
    mem.commit()
    return mem


def restaurar(db_path, dry_run=False):
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    seed_modelos = os.path.join(base_dir, "vektorium_online", "2_dados_41_forcador_modelos.sql")
    seed_eletricos = os.path.join(base_dir, "vektorium_online", "2_dados_48_forcador_eletricos.sql")

    if not os.path.exists(seed_modelos):
        print(f"ERRO: arquivo seed nao encontrado: {seed_modelos}")
        return
    if not os.path.exists(seed_eletricos):
        print(f"ERRO: arquivo seed nao encontrado: {seed_eletricos}")
        return

    mem = _carregar_seed_em_memoria(seed_modelos, seed_eletricos)
    mem_cur = mem.cursor()

    seed_mod_count = mem_cur.execute("SELECT COUNT(*) FROM forcador_modelos").fetchone()[0]
    seed_elet_count = mem_cur.execute("SELECT COUNT(*) FROM forcador_eletricos").fetchone()[0]
    print(f"Seed carregado: {seed_mod_count} modelos, {seed_elet_count} eletricos")

    pot_por_modelo = {}
    for row in mem_cur.execute("SELECT id, pot_resistencia_degelo_w FROM forcador_modelos WHERE pot_resistencia_degelo_w IS NOT NULL"):
        pot_por_modelo[row[0]] = row[1]

    motores_w_por_modelo = {}
    for row in mem_cur.execute("SELECT modelo_id, motores_w FROM forcador_eletricos WHERE motores_w IS NOT NULL"):
        mid, mw = row
        if mid not in motores_w_por_modelo:
            motores_w_por_modelo[mid] = mw

    seed_elet = {}
    for row in mem_cur.execute("SELECT id, modelo_id, tensao, degelo_w, motores_w FROM forcador_eletricos"):
        seed_elet[row[0]] = {"modelo_id": row[1], "tensao": row[2], "degelo_w": row[3], "motores_w": row[4]}

    mem.close()

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    print("=" * 60)
    print("RESTAURACAO DE POTENCIAS A PARTIR DO SEED")
    print("=" * 60)
    if dry_run:
        print("*** MODO DRY-RUN -- nenhuma alteracao sera feita ***\n")

    alt_modelos = 0
    cur.execute("SELECT id, modelo, pot_resistencia_degelo_w, motores_total_w FROM forcador_modelos")
    for row in cur.fetchall():
        mid, nome, pot_deg, mot_w = row
        alteracoes = []
        if pot_deg is None and mid in pot_por_modelo:
            alteracoes.append(f"pot_resistencia_degelo_w: NULL -> {pot_por_modelo[mid]}")
            if not dry_run:
                cur.execute("UPDATE forcador_modelos SET pot_resistencia_degelo_w = ? WHERE id = ?",
                            (pot_por_modelo[mid], mid))
        if mot_w is None and mid in motores_w_por_modelo:
            alteracoes.append(f"motores_total_w: NULL -> {motores_w_por_modelo[mid]}")
            if not dry_run:
                cur.execute("UPDATE forcador_modelos SET motores_total_w = ? WHERE id = ?",
                            (motores_w_por_modelo[mid], mid))
        if alteracoes:
            alt_modelos += 1
            print(f"  Modelo id={mid} ({nome}): {', '.join(alteracoes)}")

    alt_elet = 0
    cur.execute("SELECT id, modelo_id, tensao, degelo_w, motores_w FROM forcador_eletricos")
    for row in cur.fetchall():
        eid, mid, tensao, dw, mw = row
        if eid not in seed_elet:
            continue
        seed = seed_elet[eid]
        alteracoes = []
        if dw is None and seed["degelo_w"] is not None:
            alteracoes.append(f"degelo_w: NULL -> {seed['degelo_w']}")
            if not dry_run:
                cur.execute("UPDATE forcador_eletricos SET degelo_w = ? WHERE id = ?",
                            (seed["degelo_w"], eid))
        if mw is None and seed["motores_w"] is not None:
            alteracoes.append(f"motores_w: NULL -> {seed['motores_w']}")
            if not dry_run:
                cur.execute("UPDATE forcador_eletricos SET motores_w = ? WHERE id = ?",
                            (seed["motores_w"], eid))
        if alteracoes:
            alt_elet += 1
            print(f"  Eletrico id={eid} (modelo_id={mid}, {tensao}): {', '.join(alteracoes)}")

    if not dry_run:
        conn.commit()
    conn.close()

    print(f"\n{'[DRY-RUN] ' if dry_run else ''}Modelos alterados: {alt_modelos}")
    print(f"{'[DRY-RUN] ' if dry_run else ''}Registros eletricos alterados: {alt_elet}")
    if not dry_run and (alt_modelos or alt_elet):
        print("Restauracao concluida.")
    elif not alt_modelos and not alt_elet:
        print("Nenhum campo NULL encontrado -- dados ja estao preenchidos.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python restaurar_potencias_seed.py <caminho_do_banco.db> [--dry-run]")
        sys.exit(1)
    dry = "--dry-run" in sys.argv
    restaurar(sys.argv[1], dry_run=dry)
