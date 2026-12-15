from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from gdt_localizer import cli, core


class DefaultDictionaryTests(unittest.TestCase):
    def test_preview_uses_exact_version_and_preserves_bundle_lock(self) -> None:
        args = cli.build_parser().parse_args(["preview", "--app", "install"])
        with mock.patch.object(core, "read_snapshot") as read:
            read.return_value.version = "4.0.0"
            read.return_value.bundle_hash = "0" * 64
            with self.assertRaisesRegex(core.LocalizerError, "different GitHub Desktop bundle hash"):
                cli.run(args)
            read.return_value.version = "4.0.0-unsupported"
            with self.assertRaisesRegex(core.LocalizerError, "Specify --dictionary"):
                cli.run(args)


class ApplyOutputTests(unittest.TestCase):
    def test_restore_command_reuses_custom_backup_directory(self) -> None:
        backup_dir = r"C:\Local Backups\GitHub Desktop"
        args = cli.build_parser().parse_args(
            [
                "apply",
                "--app",
                r"C:\GitHub Desktop\app-3.7.1",
                "--dictionary",
                "dictionary.json",
                "--confirm-bundle-hash",
                "a" * 64,
                "--confirm-dictionary-sha256",
                "b" * 64,
                "--yes",
                "--backup-dir",
                backup_dir,
            ]
        )
        result = {
            "version": "3.7.1",
            "backup_id": "20261215T120000Z-abcdef123456",
            "backup_dir": backup_dir,
        }
        output = io.StringIO()

        with mock.patch("gdt_localizer.cli.apply_localization", return_value=result):
            with redirect_stdout(output):
                self.assertEqual(cli.run(args), 0)

        self.assertIn("--backup-dir", output.getvalue())
        self.assertIn(backup_dir, output.getvalue())
        self.assertIn(result["backup_id"], output.getvalue())

    def test_export_and_offline_commands_dispatch_to_core_operations(self) -> None:
        cases = (
            (
                ["export", "--app", "install", "--output", "exported"],
                "gdt_localizer.cli.export_install_files",
                {"version": "3.7.1", "output_dir": "exported", "source_bundle_sha256": "a" * 64, "manifest": "exported/manifest.json"},
            ),
            (
                [
                    "offline-build",
                    "--app",
                    "install",
                    "--dictionary",
                    "dictionary.json",
                    "--confirm-bundle-hash",
                    "a" * 64,
                    "--confirm-dictionary-sha256",
                    "b" * 64,
                    "--output",
                    "built",
                ],
                "gdt_localizer.cli.build_offline_bundle",
                {"version": "3.7.1", "output_dir": "built", "manifest": "built/manifest.json"},
            ),
            (
                [
                    "offline-restore",
                    "--app",
                    "install",
                    "--source-export",
                    "exported",
                    "--output",
                    "restored",
                ],
                "gdt_localizer.cli.restore_offline_export",
                {"version": "3.7.1", "output_dir": "restored", "manifest": "restored/manifest.json"},
            ),
        )

        for argv, target, result in cases:
            with self.subTest(command=argv[0]):
                output = io.StringIO()
                with mock.patch(target, return_value=result) as operation:
                    with redirect_stdout(output):
                        args = cli.build_parser().parse_args(argv)
                        self.assertEqual(cli.run(args), 0)
                operation.assert_called_once()
                if argv[0] == "offline-restore":
                    operation.assert_called_once_with("exported", "restored", app_value="install")
                self.assertIn(result["output_dir"], output.getvalue())

    def test_export_accepts_and_reports_a_user_selected_local_package(self) -> None:
        args = cli.build_parser().parse_args(
            [
                "export",
                "--app",
                "install",
                "--package",
                "downloads/GitHubDesktop-3.7.1-full.nupkg",
                "--output",
                "exported",
            ]
        )
        result = {
            "version": "3.7.1",
            "output_dir": "exported",
            "source_bundle_sha256": "a" * 64,
            "source_kind": "user-selected-local-nupkg",
            "source_name": "GitHubDesktop-3.7.1-full.nupkg",
            "manifest": "exported/manifest.json",
        }
        output = io.StringIO()

        with mock.patch("gdt_localizer.cli.export_install_files", return_value=result) as operation:
            with redirect_stdout(output):
                self.assertEqual(cli.run(args), 0)

        operation.assert_called_once_with(
            "install",
            "exported",
            package_path="downloads/GitHubDesktop-3.7.1-full.nupkg",
        )
        self.assertIn("Local package: GitHubDesktop-3.7.1-full.nupkg", output.getvalue())
        self.assertIn("does not verify official or pristine provenance", output.getvalue())

    def test_import_legacy_parses_options_and_dispatches_exact_arguments(self) -> None:
        args = cli.build_parser().parse_args(
            [
                "import-legacy",
                "--input",
                "Windows.zh",
                "--output",
                "converted",
                "--app",
                "install",
                "--source-version",
                "3.7.1",
                "--source",
                "Owner supplied file",
                "--author",
                "unknown",
                "--license",
                "unknown",
                "--skip-missing",
                "--deduplicate-identical",
                "--skip-inactive",
            ]
        )
        result = {
            "rule_count": 1685,
            "version": "3.7.1",
            "dictionary": "converted/dictionary.json",
            "provenance": "converted/provenance.json",
            "skipped_missing_count": 2,
            "deduplicated_identical_count": 5,
            "skipped_inactive_count": 2,
        }
        output = io.StringIO()

        with mock.patch("gdt_localizer.cli.import_legacy_dictionary", return_value=result) as operation:
            with redirect_stdout(output):
                self.assertEqual(cli.run(args), 0)

        operation.assert_called_once_with(
            "Windows.zh",
            "converted",
            "install",
            source_version="3.7.1",
            source="Owner supplied file",
            author="unknown",
            license_name="unknown",
            skip_missing=True,
            deduplicate_identical=True,
            skip_inactive=True,
        )
        self.assertIn("identical duplicate rules: 5", output.getvalue())
        self.assertIn("inactive rules: 2", output.getvalue())
        self.assertIn("unmatched rules: 2", output.getvalue())


if __name__ == "__main__":
    unittest.main()
