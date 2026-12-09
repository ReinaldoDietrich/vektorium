"""
Script de deploy: SE-229 — Modo "Outros" Fabricante Compressor Rack
Executa como administrador: python backend/scripts/deploy_se229.py
"""
import shutil
import os
import sys
import subprocess

SRC = r"B:\Documentos Programas\App Carga Térmica"
DST = r"C:\Program Files\Vektorium\resources"

arquivos = [
    "backend/composicao_preco.py",
    "backend/consumo/calculo_consumo.py",
    "backend/id_comercial.py",
    "backend/models.py",
    "backend/proposta/gerador.py",
    "backend/routers/catalogos.py",
    "backend/routers/compilacao.py",
    "backend/routers/compilacao_geral.py",
    "backend/routers/composicao_preco.py",
    "backend/routers/rack_paralelo.py",
    "backend/scripts/migrar_campos_sistema.py",
    "backend/seed.py",
    "frontend/index.html",
    "frontend/js/main.js",
    "frontend/js/tela1.js",
    "frontend/js/tela11.js",
    "frontend/js/tela17.js",
]

# --- PASSO 1: Copiar arquivos ---
print(f"\n=== COPIANDO ARQUIVOS SE-229 ===")
erros = 0
for rel in arquivos:
    src_path = os.path.join(SRC, rel)
    dst_path = os.path.join(DST, rel)
    try:
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        shutil.copy2(src_path, dst_path)
        print(f"  OK: {rel}")
    except Exception as e:
        print(f"  ERRO: {rel} - {e}")
        erros += 1

if erros > 0:
    print(f"\n{erros} ERRO(S) na copia. Verifica acima. Abortando migracao.")
    sys.exit(1)

print(f"\n  {len(arquivos)} arquivos copiados.")

# --- PASSO 2: Rodar migrar_campos_sistema no contexto da instalacao ---
print(f"\n=== MIGRANDO CAMPOS SISTEMA (T618-T628) ===")
env = os.environ.copy()
env["PYTHONPATH"] = DST
result = subprocess.run(
    [sys.executable, "-m", "backend.scripts.migrar_campos_sistema"],
    cwd=DST, env=env, capture_output=True, text=True
)
print(result.stdout)
if result.stderr:
    print(result.stderr)
if result.returncode != 0:
    print("  ERRO na migracao de campos!")
else:
    print("  Migracao OK.")

print(f"\n=== CONCLUIDO === Fecha e reabre o app.")
