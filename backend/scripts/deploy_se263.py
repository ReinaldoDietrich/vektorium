# -*- coding: utf-8 -*-
"""SE-263: Restaurar produção — copiar backend/scripts/ e projetos.py corrigido para Program Files."""
import os
import shutil
import subprocess
import sys

_BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_INSTALL_DIR = r"C:\Program Files\Vektorium\resources"
_TEMP = r"C:\Temp\vk_deploy_se263"

_COPIAS = [
    (os.path.join(_BASE, "backend", "scripts"),
     os.path.join(_TEMP, "backend", "scripts")),
    (os.path.join(_BASE, "backend", "routers", "projetos.py"),
     os.path.join(_TEMP, "backend", "routers", "projetos.py")),
]


def main():
    if os.path.exists(_TEMP):
        shutil.rmtree(_TEMP)

    for src, dst in _COPIAS:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(src, dst)
    print(f"Arquivos preparados em {_TEMP}")

    script_path = r"C:\Temp\vk_deploy_se263.ps1"
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        f"$src = '{_TEMP}'\n"
        f"$dst = '{_INSTALL_DIR}'\n"
        "\n"
        "$scriptsDir = Join-Path $dst 'backend\\scripts'\n"
        "if (Test-Path $scriptsDir) { Remove-Item $scriptsDir -Recurse -Force }\n"
        "$s = Join-Path $src 'backend\\scripts'\n"
        "Copy-Item $s $scriptsDir -Recurse -Force\n"
        "\n"
        "$s2 = Join-Path $src 'backend\\routers\\projetos.py'\n"
        "$d2 = Join-Path $dst 'backend\\routers\\projetos.py'\n"
        "Copy-Item $s2 $d2 -Force\n"
        "\n"
        "Remove-Item $src -Recurse -Force\n"
    )
    with open(script_path, "w", encoding="utf-8-sig") as f:
        f.write(script)

    print("Solicitando elevação UAC...")
    result = subprocess.run(
        [
            "powershell", "-NoProfile", "-Command",
            f"Start-Process powershell -Verb RunAs -Wait "
            f"-ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','{script_path}'"
        ],
        capture_output=True, text=True, timeout=60
    )

    ok = os.path.isdir(os.path.join(_INSTALL_DIR, "backend", "scripts"))
    if ok:
        print("Deploy SE-263 concluído com sucesso.")
        print(f"  backend/scripts/ copiado para {_INSTALL_DIR}\\backend\\scripts\\")
        print(f"  projetos.py atualizado em {_INSTALL_DIR}\\backend\\routers\\")
    else:
        print("ERRO: backend/scripts/ não encontrado em Program Files após deploy.")
        sys.exit(1)

    for f in [script_path]:
        try:
            os.remove(f)
        except Exception:
            pass


if __name__ == "__main__":
    main()
