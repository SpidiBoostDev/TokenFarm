"""Versioned GitHub releases, verified downloads and transactional Windows replacement."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

VERSION = "1.0.2"
REPOSITORY = "SpidiBoostDev/TokenFarm"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
COMPONENTS = {
    "test": ("Test-Telegram.cmd",),
    "notes": ("Обновление.txt",),
    "source": ("Source.zip",),
    "license": ("LICENSE",),
}
OBSOLETE = ("telegram-relay.json",)
MAX_DOWNLOAD = 400 * 1024 * 1024


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+\.\d+", value):
        raise ValueError("Некорректный номер версии")
    return tuple(map(int, value.split(".")))


def request_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "TokenFarm-Updater", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.loads(response.read(1024 * 1024))


def release_url(url):
    prefix = f"https://github.com/{REPOSITORY}/releases/download/"
    if not isinstance(url, str) or not url.startswith(prefix):
        raise ValueError("Неверный источник обновления")
    return url


def validate_manifest(manifest):
    version = manifest["version"]
    version_tuple(version)
    files = manifest["files"]
    allowed = {"app": f"TokenFarm_v{version}.exe",
               **{key: names[0] for key, names in COMPONENTS.items()}}
    if "app" not in files:
        raise ValueError("В обновлении отсутствует приложение")
    for component, entry in files.items():
        name = entry["name"]
        if not isinstance(name, str) or not re.fullmatch(r"[\w .-]+", name) or name in (".", ".."):
            raise ValueError("Небезопасное имя компонента")
        if component in allowed and name != allowed[component]:
            raise ValueError("Неверный компонент обновления")
        if not re.fullmatch("[0-9a-f]{64}", entry["sha256"]):
            raise ValueError("Неверная контрольная сумма")
    for name, hashes in manifest.get("retired_files", {}).items():
        if (name != ".env" or not isinstance(hashes, list)
                or any(not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
                       for digest in hashes)):
            raise ValueError("Неверное описание удаленного файла")
    return manifest


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plan_changes(folder, current_exe, manifest):
    folder, current_exe = Path(folder).resolve(), Path(current_exe).resolve()
    if current_exe.parent != folder:
        raise ValueError("Приложение находится вне папки установки")
    changes = []
    installed = {"app": [current_exe.name]}
    installed.update({key: [name for name in names if (folder / name).is_file()]
                      for key, names in COMPONENTS.items()})
    for component, names in installed.items():
        if not names:
            continue
        entry = manifest["files"].get(component)
        for name in names:
            changes.append({"old": name, "new": entry["name"] if entry else None,
                            "sha256": entry["sha256"] if entry else None})
    for name in OBSOLETE:
        if (folder / name).is_file():
            changes.append({"old": name, "new": None, "sha256": None})
    for name, hashes in manifest.get("retired_files", {}).items():
        path = folder / name
        if name == ".env" and path.is_file() and not path.is_symlink() and sha256(path) in hashes:
            changes.append({"old": name, "new": None, "sha256": None})
    return changes


def download(url, target):
    request = urllib.request.Request(release_url(url), headers={"User-Agent": "TokenFarm-Updater"})
    total = 0
    with urllib.request.urlopen(request, timeout=30) as response, open(target, "wb") as stream:
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_DOWNLOAD:
                raise ValueError("Обновление слишком большое")
            stream.write(chunk)


def stage_release(archive, stage, changes):
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Дублирующиеся файлы обновления")
        for entry in changes:
            name = entry["new"]
            if name is None:
                continue
            info = package.getinfo(name)
            if info.file_size > MAX_DOWNLOAD:
                raise ValueError("Файл обновления слишком большой")
            target = Path(stage) / name
            with package.open(name) as source, open(target, "wb") as dest:
                shutil.copyfileobj(source, dest)
            if sha256(target) != entry["sha256"]:
                raise ValueError("Контрольная сумма обновления не совпала")


def apply_changes(folder, stage, changes):
    """All inputs are verified before moving any installed file. Roll back partial failures."""
    folder, stage = Path(folder).resolve(), Path(stage).resolve()
    permitted = {name for names in COMPONENTS.values() for name in names} | set(OBSOLETE) | {".env"}
    for entry in changes:
        for name in (entry["old"], entry["new"]):
            if name is not None and (Path(name).name != name or
                not (name in permitted or re.fullmatch(r"TokenFarm_v\d+\.\d+\.\d+\.exe", name)
                    )):
                raise ValueError("Небезопасный путь обновления")
        if entry["new"] and sha256(stage / entry["new"]) != entry["sha256"]:
            raise ValueError("Файл обновления поврежден")
        dest = folder / (entry["new"] or entry["old"])
        if entry["new"] != entry["old"] and dest.exists() and entry["new"]:
            raise ValueError("Файл новой версии уже существует")
        if (folder / entry["old"]).is_symlink() or dest.is_symlink():
            raise ValueError("Ссылка вместо файла приложения")
    backups = []
    placed = []
    try:
        for number, entry in enumerate(changes):
            old = folder / entry["old"]
            if not old.is_file():
                raise FileNotFoundError(old.name)
            backup = stage / f"backup-{number}"
            shutil.copy2(old, backup)
            old.unlink()
            backups.append((backup, old))
            if entry["new"]:
                dest = folder / entry["new"]
                placed.append(dest)
                shutil.copy2(stage / entry["new"], dest)
    except Exception:
        for dest in reversed(placed):
            dest.unlink(missing_ok=True)
        for backup, old in reversed(backups):
            shutil.copy2(backup, old)
        raise


def wait_for_process(pid):
    if pid <= 0:
        return
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x100000, False, pid)
    if handle:
        try:
            if kernel.WaitForSingleObject(handle, 60000) != 0:
                raise TimeoutError("Предыдущий процесс еще работает")
        finally:
            kernel.CloseHandle(handle)


def start_process(exe, arguments=()):
    return subprocess.Popen([str(exe), *arguments],
                            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                            close_fds=True)


def apply_pending(plan_file):
    plan_file = Path(plan_file).resolve()
    stage = plan_file.parent
    base = Path(os.environ["LOCALAPPDATA"]) / "TokenFarm" / "updates"
    if (stage.parent != base.resolve() or not stage.name.startswith("stage-")
            or plan_file.name != "plan.json"
            or Path(sys.executable).resolve() != stage / "installer.exe"):
        raise ValueError("Недопустимая папка установщика")
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    original = Path(plan["original"]).resolve()
    folder = original.parent
    new_name = f"TokenFarm_v{VERSION}.exe"
    match = re.fullmatch(r"TokenFarm_v(\d+\.\d+\.\d+)\.exe", original.name)
    if (not match or version_tuple(match[1]) >= version_tuple(VERSION)
            or folder != Path(plan["folder"]).resolve() or plan["new_exe"] != new_name
            or plan["arguments"] not in ([], ["--test-telegram"], ["--self-test"])
            or sha256(stage / new_name) != sha256(sys.executable)):
        raise ValueError("Недопустимый план перезапуска")
    manifest = validate_manifest(json.loads((stage / "manifest.json").read_text(encoding="utf-8")))
    if manifest["version"] != VERSION or plan["changes"] != plan_changes(folder, original, manifest):
        raise ValueError("План обновления не соответствует установленным файлам")
    if any(change["new"] == "Test-Telegram.cmd" for change in plan["changes"]):
        expected = f'@echo off\r\nstart "" "%~dp0{new_name}" --test-telegram\r\n'.encode()
        if (stage / "Test-Telegram.cmd").read_bytes() != expected:
            raise ValueError("Некорректный файл проверки Telegram")
    if (stage / "cancelled").exists():
        return
    (stage / "ready").write_text("ready")
    try:
        for pid in plan["pids"]:
            wait_for_process(pid)
        if (stage / "cancelled").exists():
            return
        apply_changes(folder, stage, plan["changes"])
    except Exception as error:
        (stage / "Update-error.txt").write_text(str(error), encoding="utf-8")
        if Path(plan["original"]).is_file():
            start_process(plan["original"], ["--skip-update", *plan["arguments"]])
        return
    start_process(folder / plan["new_exe"], ["--skip-update", *plan["arguments"]])


def check_and_launch():
    if not getattr(sys, "frozen", False) or "--skip-update" in sys.argv:
        return False
    stage = None
    try:
        release = request_json(LATEST)
        if version_tuple(release["tag_name"].removeprefix("v")) <= version_tuple(VERSION):
            return False
        assets = {item["name"]: item["browser_download_url"] for item in release["assets"]}
        manifest = validate_manifest(request_json(release_url(assets["update.json"])))
        if manifest["version"] != release["tag_name"].removeprefix("v"):
            raise ValueError("Версия манифеста не совпала с релизом")
        original = Path(sys.executable).resolve()
        base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "TokenFarm" / "updates"
        base.mkdir(parents=True, exist_ok=True)
        # Remove only completed staging directories belonging to this updater.
        for old in base.glob("stage-*"):
            if old.is_dir() and time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
        stage = Path(tempfile.mkdtemp(prefix="stage-", dir=base))
        changes = plan_changes(original.parent, original, manifest)
        archive = stage / "release.zip"
        download(assets[f"TokenFarm_v{manifest['version']}.zip"], archive)
        stage_release(archive, stage, changes)
        helper = stage / "installer.exe"
        shutil.copy2(stage / manifest["files"]["app"]["name"], helper)
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        arguments = [arg for arg in sys.argv[1:] if arg == "--test-telegram"]
        plan = {"folder": str(original.parent), "original": str(original),
                "changes": changes, "new_exe": manifest["files"]["app"]["name"],
                "pids": [os.getpid(), os.getppid()], "arguments": arguments}
        (stage / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        helper_process = start_process(helper, ["--apply-update", str(stage / "plan.json")])
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            if (stage / "ready").exists():
                return True
            if helper_process.poll() is not None:
                raise RuntimeError("Не удалось запустить установщик")
            time.sleep(.1)
        raise TimeoutError("Установщик не ответил")
    except Exception as error:
        try:
            logs = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "TokenFarm"
            logs.mkdir(parents=True, exist_ok=True)
            (logs / "Update-error.txt").write_text(
                f"Обновление не установлено. {error}", encoding="utf-8")
        except OSError:
            pass
        # A late installer must not apply after the original resumes.
        if stage and not (stage / "ready").exists():
            (stage / "cancelled").write_text("cancelled")
        return False
