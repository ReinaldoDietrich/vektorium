# -*- coding: utf-8 -*-
"""Deploy SE-239: copia TODOS os arquivos de desenvolvimento para produção."""
import shutil, os

ORIGEM = r"B:\Documentos Programas\App Carga Térmica"
DESTINO = r"C:\Program Files\Vektorium\resources"

PASTAS = ["backend", "frontend", "dados", "electron", "docs", "scripts", "database",
          "mockups", "python-embed", "uploads", "vektorium_online", "Documentos"]

ARQUIVOS = [
    "CLAUDE.md", "BUILD.ps1", "Dockerfile", "README.md",
    "fly.toml", "iniciar_app.py", "main.js",
    "requirements.txt", "requirements-calc.txt", "requirements-electron.txt",
    "converter_fotos_base64.py", "push_local_para_flyio.py",
    "sync_flyio_para_local.py", "rodar_servidor_teste_alpha.py",
    "workspace.py", "check_defaults.py",
    ".gitignore", ".dockerignore", ".env",
    "Iniciar Carga Térmica.vbs",
    "_copy_result.txt", "_copy_to_pf.ps1", "_restore_pf.ps1",
]

EXCLUIR = {"__pycache__", ".pyc"}

def ignorar(diretorio, conteudo):
    return {item for item in conteudo
            if item in EXCLUIR or item.endswith(".pyc")}

contagem = 0
for pasta in PASTAS:
    src = os.path.join(ORIGEM, pasta)
    dst = os.path.join(DESTINO, pasta)
    if not os.path.isdir(src):
        print(f"  [SKIP] {pasta}/ (nao existe)")
        continue
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=ignorar)
    n = sum(len(files) for _, _, files in os.walk(dst))
    contagem += n
    print(f"  [OK] {pasta}/ ({n} arquivos)")

for arq in ARQUIVOS:
    src = os.path.join(ORIGEM, arq)
    dst = os.path.join(DESTINO, arq)
    if not os.path.isfile(src):
        continue
    shutil.copy2(src, dst)
    contagem += 1
    print(f"  [OK] {arq}")

print(f"\nDeploy concluido: {contagem} arquivos copiados para {DESTINO}")
