# -*- coding: utf-8 -*-
"""SE-258 — Deploy: copia arquivos novos/alterados do Painel Comercial para o app instalado.

Uso:
  python backend/scripts/deploy_se258.py

Copia os arquivos novos e editados da SE-258 para C:\\Program Files\\Vektorium\\resources\\
"""

import os
import sys
import shutil

_INSTALL_DIR = r"C:\Program Files\Vektorium\resources"
_SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_ARQUIVOS = [
    # Novos
    ("backend\\painel_comercial_manager.py", "backend\\painel_comercial_manager.py"),
    ("backend\\routers\\painel_comercial.py", "backend\\routers\\painel_comercial.py"),
    ("frontend\\js\\tela21_painel.js", "frontend\\js\\tela21_painel.js"),
    # Editados
    ("backend\\main.py", "backend\\main.py"),
    ("backend\\routers\\proposta_comercial.py", "backend\\routers\\proposta_comercial.py"),
    ("frontend\\index.html", "frontend\\index.html"),
    ("frontend\\js\\sidebar.js", "frontend\\js\\sidebar.js"),
    ("frontend\\js\\tela20_admin.js", "frontend\\js\\tela20_admin.js"),
    ("frontend\\css\\style.css", "frontend\\css\\style.css"),
]


def main():
    if not os.path.isdir(_INSTALL_DIR):
        print(f"ERRO: diretório de instalação não encontrado: {_INSTALL_DIR}")
        sys.exit(1)

    for src_rel, dst_rel in _ARQUIVOS:
        src = os.path.join(_SRC, src_rel)
        dst = os.path.join(_INSTALL_DIR, dst_rel)

        if not os.path.isfile(src):
            print(f"  AVISO: fonte não encontrada: {src}")
            continue

        dst_dir = os.path.dirname(dst)
        os.makedirs(dst_dir, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"  OK: {dst_rel}")

    print("\nDeploy SE-258 concluído.")


if __name__ == "__main__":
    main()
