# -*- coding: utf-8 -*-
"""
Deploy COMPLETO — Copia TODOS os arquivos do projeto para produção.
Executar com terminal ELEVADO:  python backend/scripts/deploy_full.py
"""
import shutil, os, sys

_INSTALL = r"C:\Program Files\Vektorium\resources"
_SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_EXCLUIR_DIRS = {
    "venv", "node_modules", ".git", "__pycache__", "Documentos de Criação",
    "unpacked_exemplo", "unpacked_template", ".claude", "mockups", "docs",
    "Instalação EXE", "A - Backup Banco de Dados", "Documentos",
    "vektorium_online", "database", "python-embed", "_reversao_pre_tela_b_2026-07-07",
    "_tmp_proposta",
}

_EXCLUIR_ARQUIVOS = {
    "carga_termica.db", "fly.toml", "Dockerfile", "CLAUDE.md",
    "push_local_para_flyio.py", "sync_flyio_para_local.py",
    "rodar_servidor_teste_alpha.py", "converter_fotos_base64.py",
    "check_defaults.py", "workspace.py", "BUILD.ps1",
    "_copy_result.txt", "_copy_to_pf.ps1", "_restore_pf.ps1",
}

_PASTAS = ["backend", "frontend", "electron", "dados"]

_RAIZ = ["iniciar_app.py", "main.js", "requirements.txt",
         "requirements-calc.txt", "requirements-electron.txt",
         "Iniciar Carga Térmica.vbs"]


def main():
    if not os.path.isdir(_SRC):
        print(f"ERRO: pasta de desenvolvimento não encontrada: {_SRC}")
        sys.exit(1)

    total = 0
    erros = 0

    for pasta in _PASTAS:
        src_pasta = os.path.join(_SRC, pasta)
        if not os.path.isdir(src_pasta):
            print(f" SKIP  Pasta não encontrada: {src_pasta}")
            continue
        for raiz, dirs, arquivos in os.walk(src_pasta):
            dirs[:] = [d for d in dirs if d not in _EXCLUIR_DIRS]
            for arq in arquivos:
                if arq in _EXCLUIR_ARQUIVOS or arq.endswith(".pyc"):
                    continue
                src = os.path.join(raiz, arq)
                rel = os.path.relpath(src, _SRC)
                dst = os.path.join(_INSTALL, rel)
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
                    total += 1
                except Exception as e:
                    print(f" ERRO  {rel}: {e}")
                    erros += 1

    for arq in _RAIZ:
        src = os.path.join(_SRC, arq)
        if not os.path.isfile(src):
            print(f" SKIP  Arquivo raiz não encontrado: {arq}")
            continue
        dst = os.path.join(_INSTALL, arq)
        try:
            shutil.copy2(src, dst)
            total += 1
        except Exception as e:
            print(f" ERRO  {arq}: {e}")
            erros += 1

    # --- Banco de dados master (usado pelo EXE para sync de catálogos) ---
    db_src = os.path.join(_SRC, "database", "carga_termica.db")
    db_dst = os.path.join(_INSTALL, "database", "carga_termica.db")
    if os.path.isfile(db_src):
        os.makedirs(os.path.dirname(db_dst), exist_ok=True)
        shutil.copy2(db_src, db_dst)
        total += 1
        print(f"  DB   database/carga_termica.db copiado para resources/database/")
    else:
        print(f" WARN  Banco de dados não encontrado: {db_src}")

    print(f"\n  {total} arquivo(s) copiado(s) para {_INSTALL}")
    if erros:
        print(f"  {erros} erro(s) encontrado(s)!")
        sys.exit(1)
    else:
        print("  Deploy COMPLETO concluído com sucesso.")


if __name__ == "__main__":
    main()
