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


if __name__ == "__main__":
    unittest.main()
