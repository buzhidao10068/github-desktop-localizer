import sys
import tempfile
from pathlib import Path

from gdt_localizer.gui import LocalizerWindow, TRIAL_SHA256, main


def smoke_test() -> int:
    window = LocalizerWindow(detect=False)
    window.root.withdraw()
    try:
        window.root.update()
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary) / "resources" / "app"
            app.mkdir(parents=True)
            (app / "package.json").write_text('{"name":"desktop","version":"4.0.0"}', encoding="utf-8")
            for filename in ("main.js", "renderer.js"):
                (app / filename).write_text("const synthetic = true;", encoding="utf-8")
            window.controller.select_install(app)
            window._sync_dictionary_path()
            window._refresh_rules()
            window._refresh_controls()
        item = window.backup_tree.insert("", "end", values=("", "4.0.0", "test", ""))
        window.backup_tree.selection_set(item)
        window.root.update()
        valid = (
            window.controller.dictionary is not None
            and window.controller.dictionary._loaded_sha256 == TRIAL_SHA256
            and "应用文件摘要" in (window.controller.dictionary_mismatch_reason or "")
            and window.preview_button.instate(["disabled"])
            and window.controller.release_dir == Path(sys.executable).resolve().parent
            and len(window.notebook.tabs()) == 2
            and not window.restore_button.instate(["disabled"])
            and window.apply_button.instate(["disabled"])
        )
        return 0 if valid else 1
    finally:
        window._close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--smoke-test"]:
        raise SystemExit(smoke_test())
    main()
