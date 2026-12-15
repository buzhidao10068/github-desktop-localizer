from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gdt_localizer import core
from gdt_localizer.legacy import _read_legacy, import_legacy_dictionary


class LegacyImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.app = self.root / "GitHub Desktop" / "resources" / "app"
        self.app.mkdir(parents=True)
        (self.app / "package.json").write_text(
            json.dumps({"name": "desktop", "version": "99.1.0"}), encoding="utf-8"
        )
        (self.app / "main.js").write_text('const title = "GitHub Desktop";\n', encoding="utf-8")
        (self.app / "renderer.js").write_text('const button = "Open repository";\n', encoding="utf-8")
        self.input = self.root / "Windows.zh"
        self.input.write_text(
            '"GitHub Desktop">*.*<Localized Desktop>*.*<menu>*.*<main.js\n'
            '"Open repository">*.*<Open Repo>*.*<button>*.*<renderer.js\n',
            encoding="utf-8",
        )
        self.original_input = self.input.read_bytes()
        self.original_app = {name: (self.app / name).read_bytes() for name in core.APP_FILES}

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _import(self, output: Path, **kwargs):
        arguments = {
            "source_version": "99.1.0",
            "source": "Owner-provided local dictionary",
            "author": "Unknown",
            "license_name": "Unknown",
        }
        arguments.update(kwargs)
        return import_legacy_dictionary(self.input, output, self.app, **arguments)

    def test_import_pins_bundle_and_rule_counts_and_round_trips_through_preview(self) -> None:
        output = self.root / "imported"
        result = self._import(output)

        dictionary_path = output / "dictionary.json"
        provenance_path = output / "provenance.json"
        dictionary = json.loads(dictionary_path.read_text(encoding="utf-8"))
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
        snapshot = core.read_snapshot(self.app)
        self.assertEqual(result["rule_count"], 2)
        self.assertEqual(dictionary["source_version"], snapshot.version)
        self.assertEqual(dictionary["source_bundle_sha256"], snapshot.bundle_hash)
        self.assertEqual([rule["expected_matches"] for rule in dictionary["rules"]], [1, 1])
        self.assertEqual(dictionary["rules"][0]["group"], "menu")
        self.assertEqual(provenance["input_sha256"], hashlib.sha256(self.original_input).hexdigest())
        self.assertEqual(provenance["dictionary_sha256"], hashlib.sha256(dictionary_path.read_bytes()).hexdigest())
        self.assertEqual(provenance["declared_by_user"]["license"], "Unknown")
        self.assertFalse(provenance["declarations_verified"])
        preview = core.preview(self.app, dictionary_path)
        self.assertEqual(preview["bundle_sha256"], snapshot.bundle_hash)
        self.assertTrue(all(rule["matches_expected"] for rule in preview["rules"]))
        self.assertEqual(self.input.read_bytes(), self.original_input)
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, self.original_app)

    def test_skip_missing_records_unmatched_entries_without_fabricating_rule_counts(self) -> None:
        self.input.write_text(
            '"GitHub Desktop">*.*<Localized Desktop>*.*<menu>*.*<main.js\n'
            '"Removed in this version">*.*<Removed>*.*<menu>*.*<renderer.js\n',
            encoding="utf-8",
        )
        output = self.root / "skip-missing"
        self._import(output, skip_missing=True)

        dictionary = json.loads((output / "dictionary.json").read_text(encoding="utf-8"))
        provenance = json.loads((output / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(len(dictionary["rules"]), 1)
        self.assertEqual(dictionary["rules"][0]["expected_matches"], 1)
        self.assertEqual(provenance["skipped_missing_count"], 1)
        self.assertEqual(provenance["skipped_missing"][0]["line"], 2)
        self.assertEqual(provenance["skipped_missing"][0]["source"], "\"Removed in this version\"")

    def test_identical_duplicates_require_opt_in_and_record_both_lines_and_groups(self) -> None:
        self.input.write_text(
            '"GitHub Desktop">*.*<Localized Desktop>*.*<menu>*.*<main.js\n'
            '"GitHub Desktop">*.*<Localized Desktop>*.*<window>*.*<main.js\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(core.LocalizerError, "--deduplicate-identical"):
            self._import(self.root / "duplicate-default")
        output = self.root / "deduplicated"
        result = self._import(output, deduplicate_identical=True)

        provenance = json.loads((output / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(result["rule_count"], 1)
        self.assertEqual(result["deduplicated_identical_count"], 1)
        self.assertEqual(provenance["deduplicated_identical"][0]["line"], 2)
        self.assertEqual(provenance["deduplicated_identical"][0]["first_line"], 1)
        self.assertEqual(provenance["deduplicated_identical"][0]["first_group"], "menu")
        self.assertEqual(provenance["deduplicated_identical"][0]["duplicate_group"], "window")

    def test_conflicting_duplicate_is_rejected_even_with_deduplication_enabled(self) -> None:
        self.input.write_text(
            '"GitHub Desktop">*.*<Localized Desktop>*.*<menu>*.*<main.js\n'
            '"GitHub Desktop">*.*<Different Desktop>*.*<window>*.*<main.js\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(core.LocalizerError, "different replacements"):
            self._import(self.root / "conflicting", deduplicate_identical=True)

    def test_skip_inactive_records_empty_and_unchanged_replacements(self) -> None:
        self.input.write_text(
            'Inactive empty>*.*<>*.*<menu>*.*<main.js\n'
            '"Open repository">*.*<"Open repository">*.*<button>*.*<renderer.js\n'
            '"GitHub Desktop">*.*<Localized Desktop>*.*<menu>*.*<main.js\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(core.LocalizerError, "--skip-inactive"):
            self._import(self.root / "inactive-default")
        output = self.root / "skip-inactive"
        result = self._import(output, skip_inactive=True)
        provenance = json.loads((output / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(result["rule_count"], 1)
        self.assertEqual(result["skipped_inactive_count"], 2)
        self.assertEqual(
            [row["reason"] for row in provenance["skipped_inactive"]],
            ["replacement is empty", "replacement is identical to source"],
        )
        self.assertEqual([row["group"] for row in provenance["skipped_inactive"]], ["menu", "button"])

    def test_missing_match_requires_explicit_skip_missing(self) -> None:
        self.input.write_text(
            '"Not present">*.*<Missing>*.*<menu>*.*<main.js\n', encoding="utf-8"
        )
        with self.assertRaisesRegex(core.LocalizerError, "--skip-missing"):
            self._import(self.root / "no-skip")
        self.assertFalse((self.root / "no-skip").exists())

    def test_input_size_limit_preflights_and_caps_the_actual_read(self) -> None:
        self.input.write_bytes(b"12345")
        with mock.patch.object(core, "MAX_DICTIONARY_BYTES", 4):
            with mock.patch.object(Path, "open", side_effect=AssertionError("must reject before opening")) as open_file:
                with self.assertRaisesRegex(core.LocalizerError, "larger than 4 bytes"):
                    _read_legacy(self.input, deduplicate_identical=False)
            open_file.assert_not_called()

        class GrowingStream:
            def __init__(self) -> None:
                self.requested_bytes: int | None = None

            def read(self, size: int) -> bytes:
                self.requested_bytes = size
                return b"12345"

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> None:
                return None

        self.input.write_bytes(b"1")
        stream = GrowingStream()
        with mock.patch.object(core, "MAX_DICTIONARY_BYTES", 4):
            with mock.patch.object(Path, "open", return_value=stream) as open_file:
                with self.assertRaisesRegex(core.LocalizerError, "larger than 4 bytes"):
                    _read_legacy(self.input, deduplicate_identical=False)
        open_file.assert_called_once_with("rb")
        self.assertEqual(stream.requested_bytes, 5)

    def test_rejects_invalid_rows_duplicate_sources_types_encoding_and_nul(self) -> None:
        invalid_inputs = (
            ("malformed", "one>*.*<two>*.*<group\n".encode(), "exactly four fields"),
            (
                "duplicate",
                (
                    "same>*.*<one>*.*<g>*.*<main.js\n"
                    "same>*.*<two>*.*<g>*.*<main.js\n"
                ).encode(),
                "different replacements",
            ),
            ("type", "key>*.*<value>*.*<g>*.*<unknown.js\n".encode(), "unsupported type"),
            ("nul", b"key\x00>*.*<value>*.*<g>*.*<main.js\n", "NUL"),
            ("encoding", b"key>*.*<\xff>*.*<g>*.*<main.js\n", "valid UTF-8"),
        )
        for label, raw, message in invalid_inputs:
            with self.subTest(label=label):
                self.input.write_bytes(raw)
                with self.assertRaisesRegex(core.LocalizerError, message):
                    self._import(self.root / f"invalid-{label}")

    def test_rejects_version_mismatch_overlapping_rules_existing_output_and_app_output(self) -> None:
        with self.assertRaisesRegex(core.LocalizerError, "exact installed version"):
            self._import(self.root / "wrong-version", source_version="99.2.0")
        self.input.write_text(
            'GitHub>*.*<Git>*.*<g>*.*<main.js\n'
            'GitHub Desktop>*.*<Desktop>*.*<g>*.*<main.js\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(core.LocalizerError, "overlapping text"):
            self._import(self.root / "overlap")
        self.input.write_text(
            '"GitHub Desktop">*.*<Localized Desktop>*.*<menu>*.*<main.js\n'
            '"Open repository">*.*<Open Repo>*.*<button>*.*<renderer.js\n',
            encoding="utf-8",
        )
        existing = self.root / "existing"
        existing.mkdir()
        with self.assertRaisesRegex(core.LocalizerError, "existing output path"):
            self._import(existing)
        with self.assertRaisesRegex(core.LocalizerError, "inside a protected directory"):
            self._import(self.app / "legacy-output")


if __name__ == "__main__":
    unittest.main()
