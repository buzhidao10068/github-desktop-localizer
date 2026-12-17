"""Verify a pinned upstream app through apply, native startup and restore.

Only disposable extracted/copy installations are touched. Upstream downloads
are hash-checked before extraction and are never included in release assets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gdt_localizer import core
from gdt_localizer.platform_support import finalize_install, prepare_install
from gdt_localizer.gui import LocalizerController


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(target: dict, destination: Path) -> None:
    url = target["upstream_url"]
    if not (url.startswith("https://github.com/") or url.startswith("https://desktop.githubusercontent.com/")):
        raise RuntimeError(f"Unexpected upstream source URL: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "GitHubDesktopLocalizer-CI"})
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    actual = file_hash(destination)
    if actual != target["upstream_sha256"]:
        raise RuntimeError(f"Upstream download digest mismatch: {actual}")


def extract(target: dict, package: Path, directory: Path) -> Path:
    directory.mkdir()
    package_format = target["upstream_format"]
    if package_format == "zip" and sys.platform == "darwin":
        subprocess.run(["ditto", "-x", "-k", str(package), str(directory)], check=True)
    elif package_format in {"zip", "nupkg"}:
        with zipfile.ZipFile(package) as archive:
            # Full windows nupkg has a single application tree under lib/net45.
            # Copy it without running the installer or its update scripts.
            prefix = "lib/net45/" if package_format == "nupkg" else ""
            for info in archive.infolist():
                if info.is_dir() or not info.filename.startswith(prefix):
                    continue
                relative = Path(info.filename[len(prefix):])
                if relative.is_absolute() or ".." in relative.parts:
                    raise RuntimeError(f"Unsafe upstream archive member: {info.filename}")
                path = directory / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, path.open("wb") as output:
                    shutil.copyfileobj(source, output)
    elif package_format == "deb":
        subprocess.run(["dpkg-deb", "--extract", str(package), str(directory)], check=True)
    else:
        raise RuntimeError(f"Unsupported pinned package format: {package_format}")
    candidates = [path.parent for path in directory.rglob("package.json")
                  if path.parent.name == "app" and path.parent.parent.name.lower() == "resources"]
    candidates = [path for path in candidates if (path / "main.js").is_file() and (path / "renderer.js").is_file()]
    if len(candidates) != 1:
        raise RuntimeError(f"Expected one upstream app resource directory: {candidates}")
    return candidates[0]


def app_executable(app_dir: Path) -> Path:
    if sys.platform == "darwin":
        contents = app_dir.parents[1]
        metadata = plistlib.loads((contents / "Info.plist").read_bytes())
        return contents / "MacOS" / metadata["CFBundleExecutable"]
    root = app_dir.parents[1]
    names = ("GitHubDesktop.exe",) if os.name == "nt" else ("github-desktop", "GitHubDesktop", "githubdesktop")
    for name in names:
        executable = root / name
        if executable.is_file():
            return executable
    raise RuntimeError(f"Cannot find native GitHub Desktop executable in {root}")


def stop_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        # The whole disposable app process group is separate from CI's Python.
        import signal
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            import signal
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.wait(timeout=10)


def launch_check(app_dir: Path, directory: Path, label: str) -> dict:
    executable = app_executable(app_dir)
    log_path = directory / f"{label}-native.log"
    environment = os.environ.copy()
    environment["ELECTRON_ENABLE_LOGGING"] = "1"
    environment["ELECTRON_ENABLE_STACK_DUMPING"] = "1"
    environment.pop("ELECTRON_RUN_AS_NODE", None)
    started = time.monotonic()
    with log_path.open("wb") as output:
        process = subprocess.Popen(
            [str(executable), f"--user-data-dir={directory / (label + '-profile')}"],
            cwd=executable.parent, env=environment, stdout=output, stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
        try:
            # No help/version exit: start the actual main/renderer application.
            while time.monotonic() - started < 15:
                if process.poll() is not None:
                    break
                time.sleep(0.25)
            alive = process.poll() is None
            code = process.poll()
            observed_seconds = round(time.monotonic() - started, 1)
            # Closing a whole Electron process group can itself produce fatal
            # GPU/zygote diagnostics. Keep the startup snapshot separate from
            # messages emitted by our deliberate shutdown.
            startup_bytes = log_path.read_bytes()
        finally:
            stop_tree(process)
    log = startup_bytes.decode("utf-8", errors="replace")
    teardown_log = log_path.read_bytes()[len(startup_bytes):].decode("utf-8", errors="replace")
    result = {"executable": str(executable), "running_after_seconds": observed_seconds,
              "remained_running": alive, "early_exit_code": code, "log_tail": log[-16000:],
              "teardown_log_tail": teardown_log[-16000:]}
    if not alive:
        raise RuntimeError(f"{label} app exited before native startup check completed: {result}")
    fatal_markers = ("SyntaxError:", "A JavaScript error occurred in the main process",
                     "FATAL:", "No usable sandbox!", "Trace/breakpoint trap")
    if any(marker in log for marker in fatal_markers):
        raise RuntimeError(f"{label} native startup reported a fatal error: {result}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = {"target": args.target, "success": False}
    try:
        catalog = json.loads((ROOT / "gdt_localizer" / "release_catalog.json").read_text(encoding="utf-8"))
        targets = [target for target in catalog["targets"] if f"{target['platform']}-{target['arch']}" == args.target]
        if len(targets) != 1:
            raise RuntimeError(f"Expected one catalog target for {args.target}")
        target = targets[0]
        dictionary = ROOT / "dictionaries" / "zh-CN" / target["dictionary"]
        if file_hash(dictionary) != target["sha256"]:
            raise RuntimeError("Dictionary digest does not match the release catalog.")
        with tempfile.TemporaryDirectory(prefix="gdt-native-target-") as temporary:
            temporary = Path(temporary)
            package = temporary / "upstream-package"
            download(target, package)
            report["upstream_sha256"] = file_hash(package)
            source = extract(target, package, temporary / "extracted")
            original = core.read_snapshot(source)
            if original.bundle_hash != target["source_bundle_sha256"]:
                raise RuntimeError("Extracted upstream bundle does not match the release catalog.")
            home = temporary / "user-home"
            home.mkdir()
            prepared = prepare_install(source, home=home)
            app = prepared.app_dir
            report["managed_copy"] = bool(app != source)
            # Test the unmodified scripts in the same user-owned copy used by
            # real users. A freshly extracted deb does not have the ownership
            # of a root-installed system package's setuid sandbox helper.
            if sys.platform != "win32":
                finalize_install(app, home=home)
            report["original_startup"] = launch_check(app, temporary, "original")
            controller = LocalizerController(dictionaries_dir=ROOT / "dictionaries" / "zh-CN", release_dir=ROOT)
            controller.select_install(app)
            if controller.dictionary is None or controller.dictionary._loaded_sha256 != target["sha256"]:
                raise RuntimeError("Native GUI controller did not select the pinned platform dictionary.")
            preview = controller.preview()
            if preview["warnings"] or not all(rule["matches_expected"] for rule in preview["rules"]):
                raise RuntimeError("Native dictionary preview has warnings or unexpected matches.")
            report["version"] = preview["version"]
            report["bundle_sha256"] = preview["bundle_sha256"]
            report["dictionary_sha256"] = preview["dictionary_sha256"]
            report["rule_count"] = len(preview["rules"])
            report["total_rule_hits"] = preview["total_rule_hits"]
            report["files"] = preview["files"]
            backups = temporary / "backups"
            applied = core.apply_localization(app, dictionary, backup_dir=backups,
                expected_bundle_hash=preview["bundle_sha256"], expected_dictionary_sha256=preview["dictionary_sha256"])
            for filename in core.APP_FILES:
                subprocess.run(["node", "--check", str(app / filename)], check=True)
                if file_hash(app / filename) != preview["files"][filename]["localized_sha256"]:
                    raise RuntimeError(f"Applied file differs from preview: {filename}")
            if sys.platform != "win32":
                finalize_install(app, home=home)
            report["localized_startup"] = launch_check(app, temporary, "localized")
            restored = core.restore_backup(app, applied["backup_id"], backup_dir=backups)
            if restored["files"] != original.hashes:
                raise RuntimeError("Restored scripts differ from upstream originals.")
            if sys.platform != "win32":
                finalize_install(app, home=home)
            report["restored_startup"] = launch_check(app, temporary, "restored")
            if core.read_snapshot(source).hashes != original.hashes:
                raise RuntimeError("The upstream source installation changed during copy localization.")
            report["source_unchanged"] = True
            report["restored"] = True
            report["success"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Keep console diagnostics safe on Windows runners using cp1252 stdout.
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
