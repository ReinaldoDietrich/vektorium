# -*- coding: utf-8 -*-
"""Deploy SE-261 — Correção do cálculo de degelo a gás quente.
Copia arquivos alterados para C:\Program Files\Vektorium\resources\."""
import shutil, os

_SRC = r"B:\Documentos Programas\App Carga Térmica"
_DST = r"C:\Program Files\Vektorium\resources"

_ARQUIVOS = [
    ("backend/calculos/degelo.py", "backend/calculos/degelo.py"),
    ("backend/calc_service.py", "backend/calc_service.py"),
    ("backend/seed.py", "backend/seed.py"),
    ("frontend/js/componentes.js", "frontend/js/componentes.js"),
]


def main():
    ok, falhas = 0, []
    for rel_src, rel_dst in _ARQUIVOS:
        src = os.path.join(_SRC, rel_src)
        dst = os.path.join(_DST, rel_dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            shutil.copy2(src, dst)
            print(f"  OK  {rel_dst}")
            ok += 1
        except Exception as e:
            print(f"FALHA {rel_dst}: {e}")
            falhas.append(rel_dst)
    print(f"\n{ok} copiados, {len(falhas)} falhas.")
    if falhas:
        print("Falhas:", ", ".join(falhas))
    print("\nReinicie o aplicativo para aplicar.")
    print("IMPORTANTE: Após reiniciar, vá em Configurações Globais e confirme os 3 novos campos:")
    print("  - tempo_degelo_gas_quente_min = 5")
    print("  - fator_cubico_serpentina_pct = 60")
    print("  - densidade_gelo_kgm3 = 300")


if __name__ == "__main__":
    main()
