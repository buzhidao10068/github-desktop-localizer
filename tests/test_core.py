from __future__ import annotations

import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from gdt_localizer import core


class LocalizerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.app = self.root / "GitHub Desktop" / "resources" / "app"
        self.app.mkdir(parents=True)
        (self.app / "package.json").write_text(
            json.dumps({"name": "desktop", "version": "99.1.0"}), encoding="utf-8"
        )
        self.originals = {
            "main.js": b'const label = "GitHub Desktop";\n',
            "renderer.js": b'const button = "Open repository";\n',
        }
        for name, raw in self.originals.items():
            (self.app / name).write_bytes(raw)
        self.dictionary = self.root / "zh-CN.json"
        self.dictionary.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "target_app": "GitHub Desktop",
                    "source_version": "99.1.0",
                    "rules": [
                        {
                            "id": "main-title",
                            "file": "main.js",
                            "source": "GitHub Desktop",
                            "replacement": "GitHub 桌面版",
                            "expected_matches": 1,
                        },
                        {
                            "id": "open-repository",
                            "file": "renderer.js",
                            "source": "Open repository",
                            "replacement": "打开仓库",
                            "expected_matches": 1,
                        },
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        self.backups = self.root / "backups"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _apply(self, expected_hash: str | None = None) -> dict:
        preview = core.preview(self.app, self.dictionary)
        with patch.object(core, "_assert_app_stopped"):
            return core.apply_localization(
                self.app,
                self.dictionary,
                backup_dir=self.backups,
                expected_bundle_hash=expected_hash or preview["bundle_sha256"],
                expected_dictionary_sha256=preview["dictionary_sha256"],
            )

    def test_normalize_deduplicates_paths_to_the_same_app_directory(self) -> None:
        install_root = self.root / "case-alias-install"
        lowercase_app = install_root / "resources" / "app"
        uppercase_app = install_root / "Resources" / "app"
        for app_dir in (lowercase_app, uppercase_app):
            app_dir.mkdir(parents=True, exist_ok=True)
            (app_dir / "package.json").write_text(
                json.dumps({"name": "desktop", "version": "3.7.1"}), encoding="utf-8"
            )
            (app_dir / "main.js").write_text("main", encoding="utf-8")
            (app_dir / "renderer.js").write_text("renderer", encoding="utf-8")

        with patch.object(core.os.path, "samefile", return_value=True) as samefile:
            normalized = core.normalize_app_dir(install_root)

        self.assertEqual(normalized, lowercase_app.resolve())
        if core.os.path.normcase("A") != core.os.path.normcase("a"):
            samefile.assert_called_once_with(uppercase_app.resolve(), lowercase_app.resolve())

    def test_preview_is_read_only_and_counts_exact_rules(self) -> None:
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        result = core.preview(self.app, self.dictionary)
        after = {name: (self.app / name).read_bytes() for name in core.APP_FILES}

        self.assertEqual(before, after)
        self.assertEqual(result["version"], "99.1.0")
        self.assertEqual(result["dictionary_sha256"], hashlib.sha256(self.dictionary.read_bytes()).hexdigest())
        self.assertEqual(result["total_rule_hits"], 2)
        self.assertTrue(all(item["matches_expected"] for item in result["rules"]))
        self.assertEqual(result["files"]["main.js"]["original_sha256"], core.sha256(before["main.js"]))

    def test_export_and_offline_restore_verify_and_preserve_selected_install_files(self) -> None:
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        exported = self.root / "source-export"

        result = core.export_install_files(self.app, exported)

        self.assertEqual(result["status"], "source-export")
        manifest = json.loads((exported / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["artifact_type"], "source-export")
        self.assertEqual(manifest["app_version"], "99.1.0")
        self.assertIn("provenance has not been independently verified", manifest["notice"])
        self.assertEqual({name: (exported / name).read_bytes() for name in core.APP_FILES}, before)

        restored = self.root / "offline-restore"
        restore_result = core.restore_offline_export(exported, restored, app_value=self.app)

        self.assertEqual(restore_result["status"], "offline-restore")
        self.assertEqual(
            {name: (restored / name).read_bytes() for name in core.APP_FILES}, before
        )
        restore_manifest = json.loads((restored / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(restore_manifest["artifact_type"], "offline-restore")
        self.assertEqual(restore_manifest["source_bundle_sha256"], manifest["source_bundle_sha256"])
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, before)

        (exported / "main.js").write_bytes(b"tampered\n")
        with self.assertRaisesRegex(core.LocalizerError, "hash or size verification failed"):
            core.restore_offline_export(
                exported, self.root / "rejected-restore", app_value=self.app
            )
        self.assertFalse((self.root / "rejected-restore").exists())

    def test_offline_build_checks_preview_digests_and_never_changes_install(self) -> None:
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        preview = core.preview(self.app, self.dictionary)
        output = self.root / "offline-build"

        result = core.build_offline_bundle(
            self.app,
            self.dictionary,
            output,
            expected_bundle_hash=preview["bundle_sha256"],
            expected_dictionary_sha256=preview["dictionary_sha256"],
        )

        self.assertEqual(result["status"], "offline-build")
        self.assertNotEqual((output / "main.js").read_bytes(), before["main.js"])
        self.assertNotEqual((output / "renderer.js").read_bytes(), before["renderer.js"])
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, before)
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["dictionary_sha256"], preview["dictionary_sha256"])
        self.assertEqual(manifest["source_bundle_sha256"], preview["bundle_sha256"])
        self.assertEqual(
            manifest["files"]["main.js"]["sha256"],
            core.sha256((output / "main.js").read_bytes()),
        )

        changed_output = self.root / "stale-build"
        with self.assertRaisesRegex(core.LocalizerError, "changed since preview"):
            core.build_offline_bundle(
                self.app,
                self.dictionary,
                changed_output,
                expected_bundle_hash="0" * 64,
                expected_dictionary_sha256=preview["dictionary_sha256"],
            )
        self.assertFalse(changed_output.exists())

    def test_artifact_commands_refuse_reused_or_install_nested_output_paths(self) -> None:
        existing = self.root / "already-exists"
        existing.mkdir()
        with self.assertRaisesRegex(core.LocalizerError, "reuse an existing output path"):
            core.export_install_files(self.app, existing)
        with self.assertRaisesRegex(core.LocalizerError, "inside a protected directory"):
            core.export_install_files(self.app, self.app.parent.parent / "localizer-export")

        exported = self.root / "source-export-for-path-test"
        core.export_install_files(self.app, exported)
        restore_output = self.app.parent.parent / "restore-output"
        with self.assertRaisesRegex(core.LocalizerError, "inside a protected directory"):
            core.restore_offline_export(exported, restore_output, app_value=self.app)
        self.assertFalse(restore_output.exists())

    def test_replacements_use_original_ranges_without_cascading(self) -> None:
        (self.app / "main.js").write_bytes(b"abc,xyc\n")
        data = json.loads(self.dictionary.read_text(encoding="utf-8"))
        data["rules"] = [
            {
                "id": "first",
                "file": "main.js",
                "source": "ab",
                "replacement": "xy",
                "expected_matches": 1,
            },
            {
                "id": "second",
                "file": "main.js",
                "source": "xyc",
                "replacement": "z",
                "expected_matches": 1,
            },
        ]
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")

        result = core.preview(self.app, self.dictionary)

        self.assertEqual([rule["actual_matches"] for rule in result["rules"]], [1, 1])
        self.assertEqual((self.app / "main.js").read_bytes(), b"abc,xyc\n")
        outputs, _, _ = core._apply_rules(core.read_snapshot(self.app), core.load_dictionary(self.dictionary))
        self.assertEqual(outputs["main.js"], b"xyc,z\n")

    def test_replacements_reject_overlapping_original_ranges(self) -> None:
        (self.app / "main.js").write_bytes(b"abc\n")
        data = json.loads(self.dictionary.read_text(encoding="utf-8"))
        data["rules"] = [
            {
                "id": "left",
                "file": "main.js",
                "source": "ab",
                "replacement": "x",
                "expected_matches": 1,
            },
            {
                "id": "right",
                "file": "main.js",
                "source": "bc",
                "replacement": "y",
                "expected_matches": 1,
            },
        ]
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")

        with self.assertRaisesRegex(core.LocalizerError, "overlapping text"):
            core.preview(self.app, self.dictionary)

    def test_source_bundle_hash_pin_is_optional_and_enforced(self) -> None:
        data = json.loads(self.dictionary.read_text(encoding="utf-8"))
        snapshot = core.read_snapshot(self.app)
        data["source_bundle_sha256"] = snapshot.bundle_hash.upper()
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(all(rule["matches_expected"] for rule in core.preview(self.app, self.dictionary)["rules"]))

        data["source_bundle_sha256"] = "0" * 64
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(core.LocalizerError, "different GitHub Desktop bundle hash"):
            core.preview(self.app, self.dictionary)

        data["source_bundle_sha256"] = "not-a-hash"
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(core.LocalizerError, "64-character SHA-256"):
            core.load_dictionary(self.dictionary)

    def test_apply_and_restore_recover_exact_original_bytes(self) -> None:
        result = self._apply()
        self.assertEqual(result["status"], "localized")
        self.assertIn("GitHub 桌面版", (self.app / "main.js").read_text(encoding="utf-8"))
        self.assertIn("打开仓库", (self.app / "renderer.js").read_text(encoding="utf-8"))

        with patch.object(core, "_assert_app_stopped"):
            restored = core.restore_backup(self.app, result["backup_id"], backup_dir=self.backups)

        self.assertEqual(restored["status"], "restored")
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, self.originals)
        backup_records = core.list_backups(self.backups)
        self.assertEqual(len(backup_records), 1)
        self.assertEqual(backup_records[0]["backup_id"], result["backup_id"])

    def test_apply_rejects_bundle_changed_since_preview(self) -> None:
        preview = core.preview(self.app, self.dictionary)
        wrong_hash = "0" * 64
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        with self.assertRaisesRegex(core.LocalizerError, "changed since preview"):
            core.apply_localization(
                self.app,
                self.dictionary,
                backup_dir=self.backups,
                expected_bundle_hash=wrong_hash,
                expected_dictionary_sha256=preview["dictionary_sha256"],
            )
        self.assertEqual(before, {name: (self.app / name).read_bytes() for name in core.APP_FILES})
        self.assertFalse(self.backups.exists())

    def test_apply_rejects_dictionary_changed_since_preview(self) -> None:
        preview = core.preview(self.app, self.dictionary)
        original = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        dictionary = json.loads(self.dictionary.read_text(encoding="utf-8"))
        dictionary["rules"][0]["replacement"] = "其他文字"
        self.dictionary.write_text(json.dumps(dictionary, ensure_ascii=False), encoding="utf-8")

        with self.assertRaisesRegex(core.LocalizerError, "dictionary changed since preview"):
            core.apply_localization(
                self.app,
                self.dictionary,
                backup_dir=self.backups,
                expected_bundle_hash=preview["bundle_sha256"],
                expected_dictionary_sha256=preview["dictionary_sha256"],
            )

        self.assertEqual(original, {name: (self.app / name).read_bytes() for name in core.APP_FILES})
        self.assertFalse(self.backups.exists())

    def test_apply_requires_valid_preview_sha256_for_both_app_and_dictionary(self) -> None:
        preview = core.preview(self.app, self.dictionary)
        valid_digests = {
            "expected_bundle_hash": preview["bundle_sha256"],
            "expected_dictionary_sha256": preview["dictionary_sha256"],
        }
        invalid_cases = (
            (
                "missing bundle digest",
                {"expected_dictionary_sha256": valid_digests["expected_dictionary_sha256"]},
                "expected_bundle_hash",
            ),
            (
                "empty bundle digest",
                {**valid_digests, "expected_bundle_hash": ""},
                "expected_bundle_hash",
            ),
            (
                "malformed bundle digest",
                {**valid_digests, "expected_bundle_hash": "not-a-hash"},
                "expected_bundle_hash",
            ),
            (
                "missing dictionary digest",
                {"expected_bundle_hash": valid_digests["expected_bundle_hash"]},
                "expected_dictionary_sha256",
            ),
            (
                "empty dictionary digest",
                {**valid_digests, "expected_dictionary_sha256": ""},
                "expected_dictionary_sha256",
            ),
            (
                "malformed dictionary digest",
                {**valid_digests, "expected_dictionary_sha256": "not-a-hash"},
                "expected_dictionary_sha256",
            ),
        )
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}

        for label, digest_arguments, digest_name in invalid_cases:
            with self.subTest(label=label):
                with self.assertRaisesRegex(
                    core.LocalizerError,
                    f"{digest_name} is required and must be a 64-character SHA-256 hex string",
                ):
                    core.apply_localization(
                        self.app,
                        self.dictionary,
                        backup_dir=self.backups,
                        **digest_arguments,
                    )

        self.assertEqual(before, {name: (self.app / name).read_bytes() for name in core.APP_FILES})
        self.assertFalse(self.backups.exists())

    def test_apply_rejects_unexpected_match_count_without_writing(self) -> None:
        data = json.loads(self.dictionary.read_text(encoding="utf-8"))
        data["rules"][0]["expected_matches"] = 2
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}

        with self.assertRaisesRegex(core.LocalizerError, "unexpected match count"):
            self._apply()

        self.assertEqual(before, {name: (self.app / name).read_bytes() for name in core.APP_FILES})
        self.assertFalse(self.backups.exists())

    def test_apply_rejects_backup_directory_inside_app(self) -> None:
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        preview = core.preview(self.app, self.dictionary)

        with patch.object(core, "_assert_app_stopped"):
            with self.assertRaisesRegex(core.LocalizerError, "inside the GitHub Desktop app directory"):
                core.apply_localization(
                    self.app,
                    self.dictionary,
                    backup_dir=self.app / "backups",
                    expected_bundle_hash=preview["bundle_sha256"],
                    expected_dictionary_sha256=preview["dictionary_sha256"],
                )

        self.assertEqual(before, {name: (self.app / name).read_bytes() for name in core.APP_FILES})
        self.assertFalse((self.app / "backups").exists())

    def test_restore_refuses_to_overwrite_a_user_change(self) -> None:
        result = self._apply()
        modified = b"user edit\n"
        (self.app / "main.js").write_bytes(modified)

        with patch.object(core, "_assert_app_stopped"):
            with self.assertRaisesRegex(core.LocalizerError, "differs from the localized file"):
                core.restore_backup(self.app, result["backup_id"], backup_dir=self.backups)

        self.assertEqual((self.app / "main.js").read_bytes(), modified)

    def test_restore_rechecks_snapshot_after_process_query(self) -> None:
        result = self._apply()
        modified = b"user edit during restore\n"

        def change_file(app_dir: Path) -> None:
            (app_dir / "main.js").write_bytes(modified)

        with patch.object(core, "_assert_app_stopped", side_effect=change_file):
            with self.assertRaisesRegex(core.LocalizerError, "changed while preparing restore"):
                core.restore_backup(self.app, result["backup_id"], backup_dir=self.backups)

        self.assertEqual((self.app / "main.js").read_bytes(), modified)
        self.assertIn("打开仓库", (self.app / "renderer.js").read_text(encoding="utf-8"))

    def test_backup_manifest_requires_valid_github_desktop_schema(self) -> None:
        result = self._apply()
        manifest_path = self.backups / result["backup_id"] / "manifest.json"
        valid_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        mutations = {
            "wrong app identity": lambda value: value.__setitem__("app", "Not GitHub Desktop"),
            "malformed mode": lambda value: value["files"]["main.js"].__setitem__("original_mode", {"bad": True}),
            "missing localized hash": lambda value: value["files"]["main.js"].pop("localized_sha256"),
            "naive timestamp": lambda value: value.__setitem__("created_utc", "2026-12-14T10:00:00"),
        }

        for label, mutate in mutations.items():
            with self.subTest(label=label):
                malformed = json.loads(json.dumps(valid_manifest))
                mutate(malformed)
                manifest_path.chmod(0o644)
                manifest_path.write_text(json.dumps(malformed), encoding="utf-8")
                with self.assertRaises(core.LocalizerError):
                    core._load_backup(self.backups, result["backup_id"])

    def test_template_refuses_overwrite(self) -> None:
        destination = self.root / "template.json"
        core.write_dictionary_template(destination, "99.1.0")
        self.assertNotIn("source_bundle_sha256", json.loads(destination.read_text(encoding="utf-8")))
        before = destination.read_bytes()
        with self.assertRaisesRegex(core.LocalizerError, "Refusing to overwrite"):
            core.write_dictionary_template(destination, "99.2.0")
        self.assertEqual(destination.read_bytes(), before)

    def test_app_package_identity_must_be_github_desktop(self) -> None:
        (self.app / "package.json").write_text(
            json.dumps({"name": "not-github-desktop", "version": "99.1.0"}), encoding="utf-8"
        )

        with self.assertRaisesRegex(core.LocalizerError, 'package.json name "desktop"'):
            core.read_snapshot(self.app)

    def test_posix_process_check_uses_executable_name_not_arguments(self) -> None:
        with patch.object(core.os, "name", "posix"):
            with patch.object(core.subprocess, "run", return_value=SimpleNamespace(stdout="python\n")) as run:
                core._assert_app_stopped(self.app)
                self.assertEqual(run.call_args.args[0], ["ps", "-A", "-o", "comm="])

            with patch.object(
                core.subprocess,
                "run",
                return_value=SimpleNamespace(stdout="GitHub Desktop\n"),
            ):
                with self.assertRaisesRegex(core.LocalizerError, "GitHub Desktop appears to be running"):
                    core._assert_app_stopped(self.app)

    def test_symlinked_app_path_is_refused(self) -> None:
        linked = self.root / "linked-app"
        try:
            linked.symlink_to(self.app, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlinks are not available in this test environment.")
        with self.assertRaises(core.LocalizerError):
            core.normalize_app_dir(linked)


if __name__ == "__main__":
    unittest.main()
