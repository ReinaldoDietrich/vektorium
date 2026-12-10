"""
Deploy V3.0.6 — Copia TODOS os arquivos do projeto para produção.
Executar com terminal ELEVADO:  python backend/scripts/deploy_v306.py
"""
import shutil, os, sys

_INSTALL = r"C:\Program Files\Vektorium\resources"
_SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_EXCLUIR = {"venv", "node_modules", ".git", "__pycache__", "Documentos de Criação",
            "unpacked_exemplo", "unpacked_template", ".claude"}

_PASTAS = ["backend", "frontend", "electron", "dados"]


def main():
    total = 0
    erros = 0
    for pasta in _PASTAS:
        src_pasta = os.path.join(_SRC, pasta)
        if not os.path.isdir(src_pasta):
            print(f" SKIP  Pasta não encontrada: {src_pasta}")
            continue
        for raiz, dirs, arquivos in os.walk(src_pasta):
            dirs[:] = [d for d in dirs if d not in _EXCLUIR]
            for arq in arquivos:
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
    print(f"\n  {total} arquivo(s) copiado(s).")
    if erros:
        print(f"  {erros} erro(s) encontrado(s)!")
        sys.exit(1)
    else:
        print("  Deploy V3.0.6 concluído com sucesso.")


if __name__ == "__main__":
    main()
