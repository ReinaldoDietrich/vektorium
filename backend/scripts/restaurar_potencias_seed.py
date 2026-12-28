# -*- coding: utf-8 -*-
"""Restaura pot_resistencia_degelo_w, motores_total_w em forcador_modelos
e degelo_w, motores_w em forcador_eletricos a partir dos SQLs de seed originais.

SÓ atualiza campos que estejam NULL — nunca sobrescreve dados existentes.

Uso:
  python restaurar_potencias_seed.py <caminho_do_banco.db>              # executa
  python restaurar_potencias_seed.py <caminho_do_banco.db> --dry-run    # apenas lista
"""
import sqlite3, sys, os, re

def _extrair_seed_modelos(sql_path):
    """Extrai (id, pot_resistencia_degelo_w) do SQL de seed de forcador_modelos."""
    dados = {}
    with open(sql_path, encoding="utf-8") as f:
        for line in f:
            m = re.search(r"VALUES\s*\((\d+),\s*\d+,\s*'[^']*',\s*[\d.]+,\s*\d+,\s*[\d.]+,\s*'[^']*',\s*[\d.]+,\s*([\d.]+)", line)
            if m:
                modelo_id = int(m.group(1))
                pot_deg_w = float(m.group(2))
                dados[modelo_id] = pot_deg_w
    return dados

def _extrair_seed_eletricos(sql_path):
    """Extrai (id, modelo_id, tensao, degelo_w, degelo_a, motores_w, motores_a) do SQL de seed."""
    dados = []
    with open(sql_path, encoding="utf-8") as f:
        for line in f:
            m = re.search(r"VALUES\s*\((\d+),\s*(\d+),\s*'([^']*)',\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)\)", line)
            if m:
                dados.append({
                    "id": int(m.group(1)),
                    "modelo_id": int(m.group(2)),
                    "tensao": m.group(3),
                    "degelo_w": float(m.group(4)),
                    "degelo_a": float(m.group(5)),
                    "motores_w": float(m.group(6)),
                    "motores_a": float(m.group(7)),
                })
    return dados

def restaurar(db_path, dry_run=False):
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    seed_modelos = os.path.join(base_dir, "vektorium_online", "2_dados_41_forcador_modelos.sql")
    seed_eletricos = os.path.join(base_dir, "vektorium_online", "2_dados_48_forcador_eletricos.sql")

    if not os.path.exists(seed_modelos):
        print(f"ERRO: arquivo seed não encontrado: {seed_modelos}")
        return
    if not os.path.exists(seed_eletricos):
        print(f"ERRO: arquivo seed não encontrado: {seed_eletricos}")
        return

    pot_por_modelo = _extrair_seed_modelos(seed_modelos)
    elet_seed = _extrair_seed_eletricos(seed_eletricos)

    motores_w_por_modelo = {}
    for e in elet_seed:
        mid = e["modelo_id"]
        if mid not in motores_w_por_modelo:
            motores_w_por_modelo[mid] = e["motores_w"]

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    print("=" * 60)
    print("RESTAURAÇÃO DE POTÊNCIAS A PARTIR DO SEED")
    print("=" * 60)
    if dry_run:
        print("*** MODO DRY-RUN — nenhuma alteração será feita ***\n")

    alt_modelos = 0
    cur.execute("SELECT id, modelo, pot_resistencia_degelo_w, motores_total_w FROM forcador_modelos")
    for row in cur.fetchall():
        mid, nome, pot_deg, mot_w = row
        alteracoes = []
        if pot_deg is None and mid in pot_por_modelo:
            alteracoes.append(f"pot_resistencia_degelo_w: NULL → {pot_por_modelo[mid]}")
            if not dry_run:
                cur.execute("UPDATE forcador_modelos SET pot_resistencia_degelo_w = ? WHERE id = ?",
                            (pot_por_modelo[mid], mid))
        if mot_w is None and mid in motores_w_por_modelo:
            alteracoes.append(f"motores_total_w: NULL → {motores_w_por_modelo[mid]}")
            if not dry_run:
                cur.execute("UPDATE forcador_modelos SET motores_total_w = ? WHERE id = ?",
                            (motores_w_por_modelo[mid], mid))
        if alteracoes:
            alt_modelos += 1
            print(f"  Modelo id={mid} ({nome}): {', '.join(alteracoes)}")

    alt_elet = 0
    seed_por_id = {e["id"]: e for e in elet_seed}
    cur.execute("SELECT id, modelo_id, tensao, degelo_w, motores_w FROM forcador_eletricos")
    for row in cur.fetchall():
        eid, mid, tensao, dw, mw = row
        if eid not in seed_por_id:
            continue
        seed = seed_por_id[eid]
        alteracoes = []
        if dw is None and seed["degelo_w"] is not None:
            alteracoes.append(f"degelo_w: NULL → {seed['degelo_w']}")
            if not dry_run:
                cur.execute("UPDATE forcador_eletricos SET degelo_w = ? WHERE id = ?",
                            (seed["degelo_w"], eid))
        if mw is None and seed["motores_w"] is not None:
            alteracoes.append(f"motores_w: NULL → {seed['motores_w']}")
            if not dry_run:
                cur.execute("UPDATE forcador_eletricos SET motores_w = ? WHERE id = ?",
                            (seed["motores_w"], eid))
        if alteracoes:
            alt_elet += 1
            print(f"  Elétrico id={eid} (modelo_id={mid}, {tensao}): {', '.join(alteracoes)}")

    if not dry_run:
        conn.commit()
    conn.close()

    print(f"\n{'[DRY-RUN] ' if dry_run else ''}Modelos alterados: {alt_modelos}")
    print(f"{'[DRY-RUN] ' if dry_run else ''}Registros elétricos alterados: {alt_elet}")
    if not dry_run and (alt_modelos or alt_elet):
        print("Restauração concluída.")
    elif not alt_modelos and not alt_elet:
        print("Nenhum campo NULL encontrado — dados já estão preenchidos.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python restaurar_potencias_seed.py <caminho_do_banco.db> [--dry-run]")
        sys.exit(1)
    dry = "--dry-run" in sys.argv
    restaurar(sys.argv[1], dry_run=dry)
