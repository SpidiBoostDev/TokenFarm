"""Reproducible native Windows release with no Telegram credentials in client artifacts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from updater import VERSION

models = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "rus": "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225",
}
Path("tessdata").mkdir(exist_ok=True)
for language, digest in models.items():
    path = Path("tessdata", language + ".traineddata")
    if not path.exists():
        urllib.request.urlretrieve(
            f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{language}.traineddata", path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise RuntimeError("OCR model checksum mismatch")

url, key = os.environ.get("RELAY_URL", ""), os.environ.get("CLIENT_KEY", "")
if not url.startswith("https://") or not key:
    raise RuntimeError("RELAY_URL and CLIENT_KEY must be configured in Actions Secrets")
Path("build_config.py").write_text(f"RELAY_URL = {url!r}\nCLIENT_KEY = {key!r}\n", encoding="utf-8")
exe = f"TokenFarm_v{VERSION}.exe"
command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
           "--windowed", "--uac-admin", "--name", exe[:-4], "--icon", "assets/icon.ico",
           "--additional-hooks-dir", "hooks", "--hidden-import", "PIL._tkinter_finder",
           "--hidden-import", "build_config"]
for name in ("templates", "assets", "fonts", "tessdata"):
    command += ["--add-data", f"{name};{name}"]
command += ["--add-data", "LICENSE;.", "fortnite_farm.py"]
subprocess.run(command, check=True)
dist = ROOT / "dist"
script = dist / "Test-Telegram.cmd"
script.write_bytes(f'@echo off\r\nstart "" "%~dp0{exe}" --test-telegram\r\n'.encode())
shutil.copy2("LICENSE", dist / "LICENSE")
(dist / "Обновление.txt").write_text(
    f"TokenFarm {VERSION}\nУведомления через Vercel. Автообновление из GitHub Releases.\n"
    "Распакуйте архив в отдельную папку.\nTest-Telegram.cmd проверяет доставку.\n", encoding="utf-8")
files = {"app": exe, "test": script.name, "license": "LICENSE", "notes": "Обновление.txt"}
manifest = {"version": VERSION, "files": {
    kind: {"name": name, "sha256": hashlib.sha256((dist / name).read_bytes()).hexdigest()}
    for kind, name in files.items()}}
(dist / "update.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
with zipfile.ZipFile(dist / f"TokenFarm_v{VERSION}.zip", "w", zipfile.ZIP_STORED) as archive:
    for name in files.values():
        archive.write(dist / name, name)
# Remove the generated credential module from the workspace after packaging.
Path("build_config.py").unlink()
