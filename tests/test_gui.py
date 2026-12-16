from __future__ import annotations

import json
import queue
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from typing import Callable
from unittest import mock

from gdt_localizer import core
from gdt_localizer.gui import (
    DictionaryDocument,
    LocalizerController,
    LocalizerWindow,
    find_default_dictionary,
)


def make_install(root: Path, *, version: str = "3.7.1") -> Path:
    app_dir = root / "GitHubDesktop" / "resources" / "app"
    app_dir.mkdir(parents=True)
    (app_dir / "package.json").write_text(
        json.dumps({"name": "desktop", "version": version}), encoding="utf-8"
    )
    (app_dir / "main.js").write_text("const title = 'Open repository';\n", encoding="utf-8")
    (app_dir / "renderer.js").write_text("const label = 'Create branch';\n", encoding="utf-8")
    return app_dir.parent.parent


def dictionary_data(*, expected_matches: int = 1) -> dict[str, object]:
    return {
        "schema_version": 1,
        "target_app": "GitHub Desktop",
        "source_version": "3.7.1",
        "rules": [
            {
                "id": "open-repository",
                "file": "main.js",
                "source": "Open repository",
                "replacement": "打开仓库",
                "expected_matches": expected_matches,
            }
        ],
    }


class LocalizerControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.install_root = make_install(self.root)
        self.dictionary_path = self.root / "github-desktop-3.7.1.json"
        self.write_dictionary(dictionary_data())
        self.controller = LocalizerController(backup_dir=self.root / "backups")
        self.controller.select_install(self.install_root, load_default=False)
        self.controller.open_dictionary(self.dictionary_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_dictionary(self, data: dict[str, object]) -> None:
        self.dictionary_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_apply_requires_saved_dictionary_and_clean_matching_preview(self) -> None:
        self.controller.update_rule("open-repository", {"replacement": "Unsaved translation"})
        self.assertFalse(self.controller.can_apply)
        with self.assertRaises(core.LocalizerError):
            self.controller.begin_apply()

        self.controller.save_dictionary()
        result = self.controller.preview()
        self.assertTrue(result["rules"][0]["matches_expected"])
        self.assertTrue(self.controller.can_apply)

        self.write_dictionary(dictionary_data(expected_matches=2))
        self.controller.reload_dictionary()
        mismatch = self.controller.preview()
        self.assertFalse(mismatch["rules"][0]["matches_expected"])
        self.assertTrue(mismatch["warnings"])
        self.assertFalse(self.controller.can_apply)

    def test_dictionary_edits_invalidate_pending_preview(self) -> None:
        request = self.controller.begin_preview()
        stale_result = core.preview(request.app_dir, request.dictionary_path)

        self.controller.update_rule("open-repository", {"replacement": "打开仓库"})

        self.assertFalse(self.controller.complete_preview(request, result=stale_result))
        self.assertIsNone(self.controller.preview_result)
        self.assertFalse(self.controller.can_apply)

    def test_app_upgrade_requires_matching_dictionary_and_fresh_preview(self) -> None:
        self.controller.preview()
        self.assertTrue(self.controller.can_apply)
        request = self.controller.begin_preview()
        stale_result = core.preview(request.app_dir, request.dictionary_path)
        package_path = self.install_root / "resources" / "app" / "package.json"
        package_path.write_text(json.dumps({"name": "desktop", "version": "3.8.0"}), encoding="utf-8")

        self.controller.select_install(self.install_root, load_default=False)

        self.assertFalse(self.controller.dictionary_matches_install)
        self.assertFalse(self.controller.can_preview)
        self.assertFalse(self.controller.can_apply)
        self.assertIsNone(self.controller.preview_result)
        self.assertFalse(self.controller.complete_preview(request, result=stale_result))
        with self.assertRaisesRegex(core.LocalizerError, "selected installation is 3.8.0"):
            self.controller.begin_preview()

        matching_data = dictionary_data()
        matching_data["source_version"] = "3.8.0"
        matching_data["source_bundle_sha256"] = self.controller.app_bundle_sha256
        self.write_dictionary(matching_data)
        self.controller.open_dictionary(self.dictionary_path)

        self.assertTrue(self.controller.can_preview)
        self.assertFalse(self.controller.can_apply)
        self.controller.preview()
        self.assertTrue(self.controller.can_apply)

    def test_changed_bundle_rejects_pinned_dictionary_until_replaced_and_previewed(self) -> None:
        pinned_data = dictionary_data()
        pinned_data["source_bundle_sha256"] = self.controller.app_bundle_sha256
        self.write_dictionary(pinned_data)
        self.controller.reload_dictionary()
        self.controller.preview()
        self.assertTrue(self.controller.can_apply)
        request = self.controller.begin_preview()
        stale_result = core.preview(request.app_dir, request.dictionary_path)
        main_path = self.install_root / "resources" / "app" / "main.js"
        main_path.write_text("const title = 'Open repository';\n// revised bundle\n", encoding="utf-8")

        self.controller.select_install(self.install_root, load_default=False)

        self.assertEqual(self.controller.app_version, "3.7.1")
        self.assertFalse(self.controller.dictionary_matches_install)
        self.assertFalse(self.controller.can_preview)
        self.assertFalse(self.controller.can_apply)
        self.assertIsNone(self.controller.preview_result)
        self.assertFalse(self.controller.complete_preview(request, result=stale_result))
        with self.assertRaisesRegex(core.LocalizerError, "different GitHub Desktop app bundle"):
            self.controller.begin_preview()

        assert self.controller.app_bundle_sha256 is not None
        pinned_data["source_bundle_sha256"] = self.controller.app_bundle_sha256.upper()
        self.write_dictionary(pinned_data)
        self.controller.open_dictionary(self.dictionary_path)

        self.assertTrue(self.controller.dictionary_matches_install)
        self.assertTrue(self.controller.can_preview)
        self.assertFalse(self.controller.can_apply)
        self.controller.preview()
        self.assertTrue(self.controller.can_apply)

    def test_rule_edit_and_save_preserves_unrecognized_metadata(self) -> None:
        data = dictionary_data()
        data["source_bundle_sha256"] = "a" * 64
        data["contributor_note"] = "keep this provenance note"
        rules = data["rules"]
        assert isinstance(rules, list)
        rules[0]["review_status"] = "human-reviewed"
        self.write_dictionary(data)
        self.controller.reload_dictionary()

        self.controller.update_rule("open-repository", {"replacement": "打开仓库"})
        self.controller.save_dictionary()

        saved = json.loads(self.dictionary_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["source_bundle_sha256"], "a" * 64)
        self.assertEqual(saved["contributor_note"], "keep this provenance note")
        self.assertEqual(saved["rules"][0]["review_status"], "human-reviewed")
        self.assertEqual(saved["rules"][0]["replacement"], "打开仓库")

    def test_apply_request_carries_both_preview_hashes_without_writing(self) -> None:
        result = self.controller.preview()

        request = self.controller.begin_apply()

        self.assertEqual(request.bundle_sha256, result["bundle_sha256"])
        self.assertEqual(request.dictionary_sha256, result["dictionary_sha256"])
        self.assertEqual(request.dictionary_sha256, core.load_dictionary(self.dictionary_path).dictionary_sha256)
        self.assertEqual((self.install_root / "resources" / "app" / "main.js").read_text(encoding="utf-8"),
                         "const title = 'Open repository';\n")

    def test_new_dictionary_requires_explicit_discard_for_unsaved_edits(self) -> None:
        self.controller.update_rule("open-repository", {"replacement": "Unsaved translation"})
        self.assertTrue(self.controller.dictionary.dirty)

        with self.assertRaises(core.LocalizerError):
            self.controller.new_dictionary()

        document = self.controller.new_dictionary(discard_dirty=True)

        self.assertTrue(document.dirty)
        self.assertEqual(document.source_version, "3.7.1")


class DefaultDictionaryTests(unittest.TestCase):
    def test_release_requires_matching_version_bundle_and_original_dictionary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            install = make_install(root, version="4.0.0")
            controller = LocalizerController(release_dir=root)
            controller.select_install(install)
            self.assertFalse(controller.can_preview)
            self.assertIn("打开", controller.dictionary_mismatch_reason)
            filename = "github-desktop-4.0.0.json"
            original = Path(__file__).resolve().parents[1] / "dictionaries" / "zh-CN" / filename
            direct = root / filename
            direct.write_bytes(original.read_bytes())
            controller.select_install(install)
            self.assertEqual(controller.dictionary_path, direct.resolve())
            self.assertIn("应用文件摘要", controller.dictionary_mismatch_reason)
            nested = root / "dictionaries" / "zh-CN" / filename
            nested.parent.mkdir(parents=True)
            unpinned = json.loads(original.read_bytes())
            del unpinned["source_bundle_sha256"]
            nested.write_text(json.dumps(unpinned), encoding="utf-8")
            controller = LocalizerController(release_dir=root)
            controller.select_install(install)
            self.assertEqual(controller.dictionary_path, nested.resolve())
            self.assertIn("词典摘要", controller.dictionary_mismatch_reason)
            self.assertFalse(controller.can_preview)
            self.assertFalse(controller.can_apply)
            controller.select_install(make_install(root / "other"))
            self.assertIn("仅支持", controller.dictionary_mismatch_reason)
            with self.assertRaises(core.LocalizerError):
                controller.begin_restore("backup")

    def test_bundled_trial_loads_and_rejects_a_different_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            controller = LocalizerController()
            controller.select_install(make_install(Path(temp), version="4.0.0"))
            self.assertEqual(controller.dictionary.source_version, "4.0.0")
            self.assertEqual(len(controller.dictionary.rules), 922)
            self.assertFalse(controller.can_preview)
            path = controller.dictionary.path
            self.assertTrue(path.with_suffix(".provenance.md").is_file())
            dictionary = core.load_dictionary(path)
            self.assertEqual(sum(rule.expected_matches for rule in dictionary.rules), 1153)
            self.assertEqual(dictionary.source_bundle_sha256, "f95a7d3cccb8a6cb3472e401f5a649194cfdda31dcb566342c1ee303cc0b425e")

    def test_dictionary_path_uses_language_and_exact_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            dictionaries = Path(temp) / "dictionaries"
            language_dir = dictionaries / "zh-CN"
            language_dir.mkdir(parents=True)
            expected = language_dir / "github-desktop-3.7.1.json"
            expected.write_text("{}", encoding="utf-8")
            (language_dir / "github-desktop-3.7.10.json").write_text("{}", encoding="utf-8")

            self.assertEqual(find_default_dictionary("3.7.1", dictionaries), expected)
            self.assertIsNone(find_default_dictionary("3.7", dictionaries))

    def test_save_refuses_symbolic_link_destination_before_resolving(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "target.json"
            target.write_text("keep this file", encoding="utf-8")
            link = root / "linked-dictionary.json"
            try:
                link.symlink_to(target)
            except OSError as exc:
                self.skipTest(f"symbolic links are unavailable: {exc}")

            document = DictionaryDocument.new("3.7.1")
            with self.assertRaisesRegex(core.LocalizerError, "symbolic-link dictionary"):
                document.save(link, overwrite=True)

            self.assertEqual(target.read_text(encoding="utf-8"), "keep this file")


class _FakeRoot:
    def __init__(self) -> None:
        self.destroyed = False

    def destroy(self) -> None:
        self.destroyed = True


class _FakeExecutor:
    def __init__(self) -> None:
        self.submissions: list[Callable[[], object]] = []
        self.shutdown_args: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def submit(self, work: Callable[[], object]) -> Future[object]:
        self.submissions.append(work)
        return Future()

    def shutdown(self, *args: object, **kwargs: object) -> None:
        self.shutdown_args.append((args, kwargs))


class _FakeStatus:
    def __init__(self) -> None:
        self.value = ""

    def set(self, value: str) -> None:
        self.value = value


class _FakeDictionary:
    def __init__(self, dirty: bool) -> None:
        self.dirty = dirty


class _FakeController:
    def __init__(self, dictionary: _FakeDictionary | None = None) -> None:
        self.dictionary = dictionary
        self.app_version = "3.7.1"
        self.dictionary_matches_install = True
        self.can_preview = True
        self.can_apply = True


class _FakeWidget:
    def __init__(self, selection: tuple[object, ...] = ()) -> None:
        self.states: list[str] = []
        self._selection = selection

    def configure(self, **kwargs: object) -> None:
        state = kwargs.get("state")
        if isinstance(state, str):
            self.states.append(state)

    def selection(self) -> tuple[object, ...]:
        return self._selection


class LocalizerWindowTests(unittest.TestCase):
    def make_window(self, dictionary: _FakeDictionary | None = None) -> LocalizerWindow:
        window = LocalizerWindow.__new__(LocalizerWindow)
        window.root = _FakeRoot()
        window.controller = _FakeController(dictionary)
        window.executor = _FakeExecutor()
        window.results = queue.Queue()
        window.status_var = _FakeStatus()
        window._busy = False
        window._write_active = False
        window._busy_widgets = []
        window._refresh_controls = lambda: None
        return window

    def test_mismatched_dictionary_status_explains_how_to_continue(self) -> None:
        window = self.make_window(_FakeDictionary(dirty=False))
        window.controller.dictionary_matches_install = False
        window.controller.app_version = "3.8.0"

        window._set_dictionary_status("Ready to preview")

        self.assertIn("GitHub Desktop 3.8.0", window.status_var.value)
        self.assertIn("打开、导入或新建", window.status_var.value)
        self.assertIn("再生成预览", window.status_var.value)

    def test_install_detection_preserves_dictionary_mismatch_guidance(self) -> None:
        window = self.make_window(_FakeDictionary(dirty=False))
        window._install_by_display = {}
        window.install_combo = mock.Mock()
        window.install_var = _FakeStatus()
        guidance = "请打开、导入或新建适用于该安装的词典，再生成预览。"
        window._select_install_path = lambda _path: window.status_var.set(guidance)
        future: Future[object] = Future()
        future.set_result([{"version": "3.8.0", "path": "C:/Apps/GitHubDesktop"}])

        window._detected(future)

        self.assertEqual(window.status_var.value, guidance)

    def test_close_confirms_discard_of_dirty_dictionary(self) -> None:
        window = self.make_window(_FakeDictionary(dirty=True))

        with mock.patch("gdt_localizer.gui.messagebox.askyesno", return_value=False) as ask:
            window._close()

        ask.assert_called_once()
        self.assertFalse(window.root.destroyed)
        self.assertEqual(window.executor.shutdown_args, [])

        with mock.patch("gdt_localizer.gui.messagebox.askyesno", return_value=True):
            window._close()

        self.assertTrue(window.root.destroyed)
        self.assertEqual(
            window.executor.shutdown_args,
            [((), {"wait": False, "cancel_futures": True})],
        )

    def test_close_refuses_while_apply_or_restore_write_is_running(self) -> None:
        window = self.make_window()
        window._busy = True
        window._write_active = True

        with mock.patch("gdt_localizer.gui.messagebox.showwarning") as warning:
            window._close()

        warning.assert_called_once()
        self.assertFalse(window.root.destroyed)
        self.assertEqual(window.executor.shutdown_args, [])

    def test_close_can_cancel_in_flight_read_only_task(self) -> None:
        window = self.make_window()
        window._busy = True
        window._write_active = False

        window._close()

        self.assertTrue(window.root.destroyed)
        self.assertEqual(
            window.executor.shutdown_args,
            [((), {"wait": False, "cancel_futures": True})],
        )

    def test_submit_rejects_a_second_task_and_tracks_write_activity(self) -> None:
        window = self.make_window()

        started = window._submit(lambda: None, lambda _future: None, "writing", write=True)
        repeated = window._submit(lambda: None, lambda _future: None, "duplicate")

        self.assertTrue(started)
        self.assertFalse(repeated)
        self.assertEqual(len(window.executor.submissions), 1)
        self.assertTrue(window._busy)
        self.assertTrue(window._write_active)

    def test_busy_refresh_disables_target_and_dictionary_editing_controls(self) -> None:
        window = self.make_window()
        app_entry = _FakeWidget()
        install_combo = _FakeWidget()
        window._busy_widgets = [(app_entry, "normal"), (install_combo, "readonly")]
        window.preview_button = _FakeWidget()
        window.apply_button = _FakeWidget()
        window.restore_button = _FakeWidget()
        window.export_button = _FakeWidget()
        window.detect_button = _FakeWidget()
        window.backup_tree = _FakeWidget()
        window._last_diff = ""
        window._busy = True
        window._refresh_controls = LocalizerWindow._refresh_controls.__get__(window)

        window._refresh_controls()

        self.assertEqual(app_entry.states[-1], "disabled")
        self.assertEqual(install_combo.states[-1], "disabled")

        window._busy = False
        window._refresh_controls()

        self.assertEqual(app_entry.states[-1], "normal")
        self.assertEqual(install_combo.states[-1], "readonly")

    def test_enter_or_button_uses_the_manual_install_path(self) -> None:
        window = self.make_window()

        class _Value:
            def get(self) -> str:
                return "  C:\\Apps\\GitHub Desktop\\app-3.7.1  "

        window.app_var = _Value()
        selected: list[str] = []
        window._select_install_path = selected.append

        result = window._use_app_path(object())

        self.assertEqual(result, "break")
        self.assertEqual(selected, ["C:\\Apps\\GitHub Desktop\\app-3.7.1"])

    def test_manual_install_path_is_ignored_while_busy(self) -> None:
        window = self.make_window()

        class _Value:
            def get(self) -> str:
                return "C:\\Apps\\GitHub Desktop\\app-3.7.1"

        window.app_var = _Value()
        selected: list[str] = []
        window._select_install_path = selected.append
        window._busy = True

        window._use_app_path()

        self.assertEqual(selected, [])


if __name__ == "__main__":
    unittest.main()
