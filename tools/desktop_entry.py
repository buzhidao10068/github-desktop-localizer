"""Frozen desktop entry point shared by the native release packages."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile
import traceback

from gdt_localizer.gui import LocalizerWindow, main


def smoke_test(report_path: Path | None = None) -> int:
    """Exercise real Tk widgets, bundled data and the incompatible-app guard."""
    report: dict[str, object] = {
        "platform": sys.platform,
        "architecture": platform.machine(),
        "executable": sys.executable,
        "success": False,
    }
    window = None
    try:
        resources = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        catalog_path = resources / "gdt_localizer" / "release_catalog.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        native_platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
        native_arch = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
        targets = [target for target in catalog["targets"]
                   if target["platform"] == native_platform and target["arch"] == native_arch]
        if len(targets) != 1:
            raise RuntimeError(f"Expected one native dictionary target, got {targets!r}")
        target = targets[0]
        # Verify every shipped dictionary, including the ones for other hosts.
        for item in catalog["targets"]:
            dictionary = resources / "dictionaries" / "zh-CN" / item["dictionary"]
            if hashlib.sha256(dictionary.read_bytes()).hexdigest() != item["sha256"]:
                raise RuntimeError(f"Bundled dictionary does not match the catalog: {dictionary.name}")
        window = LocalizerWindow(detect=False)
        window.root.withdraw()
        window.root.update()
        with tempfile.TemporaryDirectory(prefix="gdt-packaged-smoke-") as temporary:
            app = Path(temporary) / "resources" / "app"
            app.mkdir(parents=True)
            (app / "package.json").write_text(
                json.dumps({"name": "desktop", "version": target["version"]}), encoding="utf-8"
            )
            for filename in ("main.js", "renderer.js"):
                (app / filename).write_text("const synthetic = true;", encoding="utf-8")
            window.controller.select_install(app)
            window._sync_dictionary_path()
            window._refresh_rules()
            window._refresh_controls()
            window.root.update()
            report["dictionary"] = str(window.controller.dictionary_path)
            report["mismatch_reason"] = window.controller.dictionary_mismatch_reason
            if window.controller.dictionary is None:
                raise RuntimeError("The native dictionary was not found in the packaged application.")
            if window.controller.dictionary._loaded_sha256 != target["sha256"]:
                raise RuntimeError("The GUI did not load its catalog-pinned native dictionary.")
            if "应用文件摘要" not in (window.controller.dictionary_mismatch_reason or ""):
                raise RuntimeError("The synthetic app did not trigger the bundle hash guard.")
            if not window.preview_button.instate(["disabled"]):
                raise RuntimeError("Preview was enabled for an incompatible application.")
            if not window.apply_button.instate(["disabled"]):
                raise RuntimeError("Apply was enabled for an incompatible application.")
            if len(window.notebook.tabs()) != 2:
                raise RuntimeError("The packaged GUI is missing its application/restore tabs.")
        report["success"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    finally:
        if window is not None:
            window._close()
        if report_path is not None:
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if report["success"] else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--smoke-test"]:
        raise SystemExit(smoke_test(Path(sys.argv[2]) if len(sys.argv) > 2 else None))
    main()
