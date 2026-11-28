# Construye dist\GrabadorIA\GrabadorIA.exe (portable). No necesita permisos de administrador:
# basta con Python 3.11+ instalado "solo para mi usuario" (o desde Microsoft Store).
$ErrorActionPreference = "Stop"
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\pyinstaller --noconfirm --clean --windowed --name GrabadorIA `
  --collect-all faster_whisper `
  --collect-all ctranslate2 `
  --collect-all onnxruntime `
  --collect-all pyaudiowpatch `
  --hidden-import keyring.backends.Windows `
  launcher.py
Write-Host "Listo: dist\GrabadorIA\GrabadorIA.exe"
