from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gdt_localizer import core, platform_support


def make_install(root: Path, system: str) -> Path:
    application = root / ("GitHub Desktop.app" if system == "Darwin" else "github-desktop")
    app = application / ("Contents/Resources/app" if system == "Darwin" else "resources/app")
    app.mkdir(parents=True)
    (app / "package.json").write_text(json.dumps({"name": "desktop", "version": "4.0.0"}), encoding="utf-8")
    (app / "main.js").write_text('const label = "Open repository";\n', encoding="utf-8")
    (app / "renderer.js").write_text("const renderer = true;\n", encoding="utf-8")
    executable = application / ("Contents/MacOS/GitHub Desktop" if system == "Darwin" else "github-desktop")
    executable.parent.mkdir(parents=True, exist_ok=True)
    executable.write_bytes(b"synthetic executable")
    executable.chmod(0o755)
    return app


class PlatformSupportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.stopped = mock.patch("gdt_localizer.platform_support.core._assert_app_stopped")
        self.stopped.start()

    def tearDown(self) -> None:
        self.stopped.stop()
        self.temporary.cleanup()

    def test_localized_copy_keeps_original_and_remains_available_for_restore(self) -> None:
        source = make_install(self.root / "system", "Linux")
        original = core.read_snapshot(source)
        prepared = platform_support.prepare_install(source, system="Linux", home=self.home)
        self.assertTrue(prepared.created)
        self.assertNotEqual(prepared.app_dir, source)
        dictionary_path = self.root / "dictionary.json"
        dictionary_path.write_text(json.dumps({
            "schema_version": 1, "target_app": "GitHub Desktop",
            "source_version": original.version, "source_bundle_sha256": original.bundle_hash,
            "rules": [{"id": "open", "file": "main.js", "source": "Open repository", "replacement": "打开仓库", "expected_matches": 1}],
        }), encoding="utf-8")
        preview = core.preview(prepared.app_dir, dictionary_path)
        result = core.apply_localization(
            prepared.app_dir, dictionary_path, backup_dir=self.root / "backups",
            expected_bundle_hash=original.bundle_hash,
            expected_dictionary_sha256=preview["dictionary_sha256"],
        )
        localized = core.read_snapshot(prepared.app_dir)
        self.assertNotEqual(localized.bundle_hash, original.bundle_hash)
        reused = platform_support.prepare_install(source, system="Linux", home=self.home)
        self.assertEqual(reused.app_dir, prepared.app_dir)
        self.assertEqual(core.read_snapshot(reused.app_dir).bundle_hash, localized.bundle_hash)
        self.assertFalse(reused.created)
        ready = platform_support.finalize_install(prepared.app_dir, system="Linux", home=self.home)
        self.assertEqual(ready.state, "ready")
        self.assertTrue(ready.launcher_path.is_file())
        self.assertNotIn("--no-sandbox", ready.launcher_path.read_text(encoding="utf-8"))
        with mock.patch("gdt_localizer.platform_support.subprocess.Popen") as launch:
            platform_support.launch_install(ready.app_dir, system="Linux", home=self.home)
        self.assertEqual(launch.call_args.args[0], [str(ready.application_root / "github-desktop")])
        core.restore_backup(ready.app_dir, result["backup_id"], backup_dir=self.root / "backups")
        platform_support.finalize_install(ready.app_dir, system="Linux", home=self.home)
        self.assertEqual(core.read_snapshot(ready.app_dir).bundle_hash, original.bundle_hash)
        self.assertEqual(core.read_snapshot(source).bundle_hash, original.bundle_hash)
        discovered = platform_support.discover_prepared_installs(system="Linux", home=self.home)
        self.assertEqual(discovered[0]["path"], str(ready.app_dir))

    def test_updated_source_gets_a_separate_copy(self) -> None:
        source = make_install(self.root / "system", "Linux")
        first = platform_support.prepare_install(source, system="Linux", home=self.home)
        (source / "main.js").write_text("const updated = true;", encoding="utf-8")
        second = platform_support.prepare_install(source, system="Linux", home=self.home)
        self.assertNotEqual(first.app_dir, second.app_dir)
        self.assertEqual(len(platform_support.discover_prepared_installs(system="Linux", home=self.home)), 2)

    def test_partial_copy_is_not_reused_or_merged(self) -> None:
        source = make_install(self.root / "system", "Linux")
        snapshot = core.read_snapshot(source)
        container = platform_support.managed_root(system="Linux", home=self.home) / f"{snapshot.version}-{snapshot.bundle_hash[:16]}"
        container.mkdir(parents=True)
        sentinel = container / "keep.txt"
        sentinel.write_text("keep", encoding="utf-8")
        with self.assertRaises(core.LocalizerError):
            platform_support.prepare_install(source, system="Linux", home=self.home)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")

    def test_copy_failure_cleans_only_its_staging_directory(self) -> None:
        source = make_install(self.root / "system", "Linux")
        with mock.patch("gdt_localizer.platform_support.shutil.copytree", side_effect=OSError("disk failure")):
            with self.assertRaisesRegex(core.LocalizerError, "original is unchanged"):
                platform_support.prepare_install(source, system="Linux", home=self.home)
        base = platform_support.managed_root(system="Linux", home=self.home)
        self.assertEqual(list(base.iterdir()), [])
        self.assertTrue((source / "main.js").is_file())

    def test_macos_signing_failure_stays_discoverable_and_refuses_launch(self) -> None:
        source = make_install(self.root / "system", "Darwin")
        original = core.read_snapshot(source)
        prepared = platform_support.prepare_install(source, system="Darwin", home=self.home)
        with mock.patch("gdt_localizer.platform_support.subprocess.run", side_effect=subprocess.CalledProcessError(1, "codesign", stderr="signature failure")):
            with self.assertRaisesRegex(core.LocalizerError, "startup failed"):
                platform_support.finalize_install(prepared.app_dir, system="Darwin", home=self.home)
        self.assertEqual(platform_support.prepared_install(prepared.app_dir, system="Darwin", home=self.home).state, "needs-finalize")
        self.assertEqual(platform_support.discover_prepared_installs(system="Darwin", home=self.home)[0]["state"], "needs-finalize")
        with self.assertRaisesRegex(core.LocalizerError, "Retry finalization"):
            platform_support.launch_install(prepared.app_dir, system="Darwin", home=self.home)
        with mock.patch("gdt_localizer.platform_support.subprocess.run") as signer:
            ready = platform_support.finalize_install(prepared.app_dir, system="Darwin", home=self.home)
        self.assertEqual(ready.state, "ready")
        self.assertEqual(signer.call_count, 2)
        for call in signer.call_args_list:
            self.assertEqual(call.args[0][-1], str(prepared.application_root))
            self.assertNotIn(str(source), call.args[0])
        self.assertEqual(core.read_snapshot(source).bundle_hash, original.bundle_hash)

    def test_never_signs_an_unmanaged_original(self) -> None:
        source = make_install(self.root / "system", "Darwin")
        with mock.patch("gdt_localizer.platform_support.subprocess.run") as signer:
            with self.assertRaisesRegex(core.LocalizerError, "prepared user copy"):
                platform_support.finalize_install(source, system="Darwin", home=self.home)
        signer.assert_not_called()

    def test_changed_copy_requires_refinalizing_before_launch(self) -> None:
        source = make_install(self.root / "system", "Linux")
        prepared = platform_support.prepare_install(source, system="Linux", home=self.home)
        platform_support.finalize_install(prepared.app_dir, system="Linux", home=self.home)
        (prepared.app_dir / "main.js").write_text("const changed = true;", encoding="utf-8")
        with self.assertRaisesRegex(core.LocalizerError, "startup preparation"):
            platform_support.launch_install(prepared.app_dir, system="Linux", home=self.home)

    def test_windows_keeps_existing_in_place_behavior(self) -> None:
        source = make_install(self.root / "system", "Linux")
        prepared = platform_support.prepare_install(source, system="Windows", home=self.home)
        self.assertEqual(prepared.app_dir, source.resolve())
        self.assertFalse(prepared.created)
        self.assertEqual(platform_support.discover_prepared_installs(system="Windows", home=self.home), [])

    @unittest.skipIf(os.name == "nt", "POSIX symlink creation")
    def test_internal_links_and_executable_modes_survive_copy_but_external_links_are_rejected(self) -> None:
        source = make_install(self.root / "system", "Linux")
        application = source.parent.parent
        internal = application / "helper"
        internal.symlink_to("github-desktop")
        prepared = platform_support.prepare_install(source, system="Linux", home=self.home)
        self.assertTrue((prepared.application_root / "helper").is_symlink())
        self.assertEqual(os.readlink(prepared.application_root / "helper"), "github-desktop")
        self.assertTrue(os.access(prepared.application_root / "github-desktop", os.X_OK))
        (application / "unsafe").symlink_to(self.root / "outside")
        with self.assertRaisesRegex(core.LocalizerError, "absolute symbolic link"):
            platform_support.prepare_install(source, system="Linux", home=self.root / "another-home")

    @unittest.skipIf(os.name == "nt", "POSIX symlink creation")
    def test_managed_tree_symlink_is_rejected(self) -> None:
        source = make_install(self.root / "system", "Linux")
        base = platform_support.managed_root(system="Linux", home=self.home)
        base.parent.mkdir(parents=True)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        base.symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaisesRegex(core.LocalizerError, "symbolic-link managed location"):
            platform_support.prepare_install(source, system="Linux", home=self.home)
        self.assertEqual(list(elsewhere.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
