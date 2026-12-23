"""Deploy fix: adicionar #tela21.active nas regras CSS do sem-projeto."""
import shutil, os

SRC = r"B:\Documentos Programas\App Carga Térmica"
DST = r"C:\Program Files\Vektorium\resources"

ARQUIVOS = [
    r"frontend\css\sidebar.css",
]

ok = 0
for rel in ARQUIVOS:
    s = os.path.join(SRC, rel)
    d = os.path.join(DST, rel)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    shutil.copy2(s, d)
    ok += 1
    print(f"  OK  {rel}")

print(f"\n{ok} arquivo(s) copiado(s).")
