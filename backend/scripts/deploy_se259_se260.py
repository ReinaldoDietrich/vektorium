# -*- coding: utf-8 -*-
"""Deploy SE-258-FIX (CSS tela21) + SE-259 (válvula composição) + SE-260 (campo_sistema no seed).
Copia arquivos alterados para C:\Program Files\Vektorium\resources\."""
import shutil, os

_SRC = r"B:\Documentos Programas\App Carga Térmica"
_DST = r"C:\Program Files\Vektorium\resources"

_ARQUIVOS = [
    # SE-258 FIX — CSS tela21 sem-projeto
    ("frontend/css/sidebar.css", "frontend/css/sidebar.css"),
    # SE-259 — válvula na composição de preço
    ("backend/routers/compilacao_geral.py", "backend/routers/compilacao_geral.py"),
    ("backend/routers/tela10.py", "backend/routers/tela10.py"),
    ("backend/composicao_preco.py", "backend/composicao_preco.py"),
    # SE-260 — campo_sistema no seed
    ("backend/seed.py", "backend/seed.py"),
    ("backend/scripts/migrar_campos_sistema.py", "backend/scripts/migrar_campos_sistema.py"),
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


if __name__ == "__main__":
    main()
