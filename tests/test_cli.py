from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from gdt_localizer import cli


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


if __name__ == "__main__":
    unittest.main()
