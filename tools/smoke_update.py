"""Native Windows test of waiting, replacement, restart and process exit."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import updater

with tempfile.TemporaryDirectory(prefix="tokenfarm-smoke-") as temp:
    base = Path(temp)
    install, stage = base / "install", base / "TokenFarm" / "updates" / "stage-smoke"
    install.mkdir()
    stage.mkdir(parents=True)
    built = next(Path("dist").glob("TokenFarm_v*.exe")).resolve()
    old = install / "TokenFarm_v0.9.0.exe"
    shutil.copy2(built, old)
    shutil.copy2(built, stage / built.name)
    (install / "Test-Telegram.cmd").write_text("old")
    (install / "telegram-relay.json").write_text("retired")
    shutil.copy2("dist/Test-Telegram.cmd", stage / "Test-Telegram.cmd")
    manifest = json.loads(Path("dist/update.json").read_text(encoding="utf-8"))
    (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    changes = updater.plan_changes(install, old, manifest)
    parent = updater.start_process(old, ["--self-test-wait"])
    shutil.copy2(built, stage / "installer.exe")
    receipt = base / "restarted"
    plan = {"folder": str(install), "original": str(old), "changes": changes,
            "new_exe": built.name, "pids": [parent.pid], "arguments": ["--self-test"]}
    plan_file = stage / "plan.json"
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1", "LOCALAPPDATA": str(base), "TOKENFARM_SELFTEST_RECEIPT": str(receipt)}
    helper = subprocess.Popen([str(stage / "installer.exe"), "--apply-update", str(plan_file)], env=env)
    parent.wait(timeout=60)
    helper.wait(timeout=90)
    deadline = time.monotonic() + 60
    while not receipt.exists() and time.monotonic() < deadline:
        time.sleep(.2)
    assert receipt.read_text() == "ok", "Updated application did not restart"
    assert not old.exists()
    assert not (install / "telegram-relay.json").exists()
    assert (install / "Test-Telegram.cmd").read_bytes() == Path("dist/Test-Telegram.cmd").read_bytes()
    assert not (install / "Обновление.txt").exists(), "Updater added an absent component"
    # Windows prevents removal while a bootloader still holds the executable open.
    deadline = time.monotonic() + 20
    while True:
        try:
            (install / built.name).unlink()
            break
        except PermissionError:
            if time.monotonic() > deadline:
                raise AssertionError("Updated process remained running")
            time.sleep(.2)
print("Native update, restart and process cleanup passed")
