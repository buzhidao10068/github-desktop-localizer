"""Build, start and archive the GUI on the host operating system."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "GitHubDesktopLocalizer"


def host_target() -> str:
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    arch = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
    return f"{system}-{arch}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=("windows-x64", "macos-x64", "macos-arm64", "linux-x64"))
    args = parser.parse_args()
    if args.target != host_target():
        raise SystemExit(f"Use a native runner: requested {args.target}, host is {host_target()}")
    output = ROOT / "native-output"
    output.mkdir(exist_ok=True)
    dist = ROOT / "native-dist"
    (ROOT / "native-build").mkdir(exist_ok=True)
    command = [
        sys.executable, "-m", "PyInstaller", "--paths", str(ROOT), "--noconfirm", "--clean",
        "--name", APP_NAME, "--distpath", str(dist), "--workpath", str(ROOT / "native-build"),
        "--specpath", str(ROOT / "native-build"),
        # PyInstaller uses ``;`` as the source/destination separator on
        # Windows and ``:`` on POSIX.  os.pathsep follows the runner host.
        "--add-data", f"{ROOT / 'gdt_localizer' / 'release_catalog.json'}{os.pathsep}gdt_localizer",
        "--add-data", f"{ROOT / 'dictionaries' / 'zh-CN'}{os.pathsep}dictionaries/zh-CN",
        "--add-data", f"{ROOT / 'LICENSE'}{os.pathsep}.",
    ]
    if sys.platform == "darwin":
        command += ["--onedir", "--windowed", "--osx-bundle-identifier", "io.github.buzhidao10068.githubdesktoplocalizer",
                    "--target-architecture", "arm64" if args.target.endswith("arm64") else "x86_64"]
    else:
        command += ["--onefile", "--windowed"]
    command.append(str(ROOT / "tools" / "desktop_entry.py"))
    subprocess.run(command, cwd=ROOT, check=True)
    executable = (dist / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME
                  if sys.platform == "darwin" else dist / (APP_NAME + (".exe" if os.name == "nt" else "")))
    report_path = output / "packaged-gui-smoke.json"
    # A separate working directory catches accidental dependence on source files.
    with tempfile.TemporaryDirectory(prefix="gdt-native-start-") as temporary:
        completed = subprocess.run([str(executable), "--smoke-test", str(report_path)], cwd=temporary, timeout=90)
    if not report_path.is_file():
        raise SystemExit("Packaged GUI did not produce its startup report.")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    # CI consoles may use a legacy encoding such as Windows cp1252.
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if completed.returncode != 0 or report.get("success") is not True:
        raise SystemExit("Packaged GUI startup or dictionary check failed.")
    if sys.platform == "darwin":
        bundle = dist / f"{APP_NAME}.app"
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(bundle)], check=True)
        archive = output / f"{APP_NAME}-{args.target}.zip"
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(bundle), str(archive)], check=True)
    elif os.name == "nt":
        shutil.copy2(executable, output / f"{APP_NAME}.exe")
    else:
        stage = ROOT / "native-stage" / APP_NAME
        stage.mkdir(parents=True, exist_ok=True)
        shutil.copy2(executable, stage / APP_NAME)
        (stage / APP_NAME).chmod(0o755)
        shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
        (stage / "使用说明.txt").write_text(
            "双击 GitHubDesktopLocalizer 启动。词典已经包含在程序中。\n"
            "首次打开若显示文件属性，请允许将文件作为程序执行。\n"
            "本版适配范围和恢复步骤见 GitHub Release 页面。\n", encoding="utf-8"
        )
        with tarfile.open(output / f"{APP_NAME}-{args.target}.tar.gz", "w:gz") as archive:
            archive.add(stage, arcname=APP_NAME)
    print(f"Native package ready: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
