"""Deploy SE-267-FIX-01: Corrigir CSS welcome screen para Tela 22."""
import shutil, os, tempfile

SRC = r'B:\Documentos Programas\App Carga Térmica\frontend\css\sidebar.css'
DST = r'C:\Program Files\Vektorium\resources\frontend\css\sidebar.css'

tmp = os.path.join(tempfile.gettempdir(), 'vk_deploy_fix01')
os.makedirs(tmp, exist_ok=True)
tmp_file = os.path.join(tmp, 'sidebar.css')
shutil.copy2(SRC, tmp_file)
shutil.copy2(tmp_file, DST)
print('OK:', DST)
