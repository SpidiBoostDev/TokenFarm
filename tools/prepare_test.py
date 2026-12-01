from pathlib import Path
import hashlib
import json
import urllib.request

root = Path(__file__).resolve().parents[1]
for name, digest in json.loads((root / "tools/asset-hashes.json").read_text()).items():
    data = (root / name).read_bytes()
    if name == "fonts/LICENSE-Inter.txt":
        data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError("Asset checksum mismatch: " + name)
(root / "tessdata").mkdir(exist_ok=True)
for lang, digest in {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "rus": "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225",
}.items():
    target = root / "tessdata" / (lang + ".traineddata")
    if not target.exists():
        urllib.request.urlretrieve(f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{lang}.traineddata", target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise RuntimeError("OCR checksum mismatch")
