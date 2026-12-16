"""Require every native package and assemble one checksummed release."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    "windows-x64": "GitHubDesktopLocalizer.exe",
    "macos-x64": "GitHubDesktopLocalizer-macos-x64.zip",
    "macos-arm64": "GitHubDesktopLocalizer-macos-arm64.zip",
    "linux-x64": "GitHubDesktopLocalizer-linux-x64.tar.gz",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "release-assets")
    parser.add_argument("--tag")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from gdt_localizer import __version__
    if args.tag is not None and args.tag != f"v{__version__}":
        raise SystemExit(f"Tag {args.tag} does not match package version {__version__}.")
    args.output.mkdir(parents=True, exist_ok=True)
    for target, filename in PACKAGES.items():
        source = args.artifacts / f"native-{target}" / filename
        report_path = source.parent / "packaged-gui-smoke.json"
        if not source.is_file() or source.stat().st_size == 0:
            raise SystemExit(f"Native package is missing: {source}")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("success") is not True:
            raise SystemExit(f"Native package did not pass its startup check: {target}")
        integration = json.loads((source.parent / "target-verification.json").read_text(encoding="utf-8"))
        if integration.get("success") is not True or integration.get("restored") is not True:
            raise SystemExit(f"Native target did not pass application and restoration checks: {target}")
        shutil.copy2(source, args.output / filename)
    catalog = json.loads((ROOT / "gdt_localizer" / "release_catalog.json").read_text(encoding="utf-8"))
    if {f"{target['platform']}-{target['arch']}" for target in catalog["targets"]} != set(PACKAGES):
        raise SystemExit("Release catalog does not contain exactly the four native targets.")
    for target in catalog["targets"]:
        source = ROOT / "dictionaries" / "zh-CN" / target["dictionary"]
        if hashlib.sha256(source.read_bytes()).hexdigest() != target["sha256"]:
            raise SystemExit(f"Dictionary does not match trusted catalog: {source}")
        provenance = source.with_suffix(".provenance.md")
        if not provenance.is_file() or not provenance.stat().st_size:
            raise SystemExit(f"Dictionary provenance and license notice are missing: {provenance}")
        shutil.copy2(source, args.output / source.name)
        shutil.copy2(provenance, args.output / provenance.name)
    checksums = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"
                 for path in sorted(args.output.iterdir()) if path.is_file() and path.name != "SHA256SUMS"]
    (args.output / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="ascii")
    print("\n".join(checksums))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
