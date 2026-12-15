"""Import a user-supplied legacy .zh dictionary into the current JSON format."""

from __future__ import annotations

import json
import stat
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import core


LEGACY_SEPARATOR = ">*.*<"
MAX_METADATA_CHARS = 1_000
MAX_FIELD_CHARS = 128_000


def _metadata(value: str, label: str) -> str:
    if not isinstance(value, str):
        raise core.LocalizerError(f"{label} must be text.")
    value = value.strip()
    if not value:
        raise core.LocalizerError(f"{label} must not be empty; use an explicit value such as 'unknown'.")
    if len(value) > MAX_METADATA_CHARS:
        raise core.LocalizerError(f"{label} must be at most {MAX_METADATA_CHARS} characters.")
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise core.LocalizerError(f"{label} must not contain control characters or line breaks.")
    return value


def _validate_field(
    value: str,
    label: str,
    *,
    allow_empty: bool = False,
    allow_tab: bool = True,
) -> None:
    if not value and not allow_empty:
        raise core.LocalizerError(f"Legacy {label} must not be empty.")
    if len(value) > MAX_FIELD_CHARS:
        raise core.LocalizerError(f"Legacy {label} exceeds the {MAX_FIELD_CHARS}-character limit.")
    for char in value:
        if unicodedata.category(char) == "Cc" and not (allow_tab and char == "\t"):
            raise core.LocalizerError(f"Legacy {label} contains a control character.")


def _read_legacy(
    path_value: str | Path,
    *,
    deduplicate_identical: bool,
) -> tuple[Path, bytes, list[dict[str, Any]], list[dict[str, Any]]]:
    path = Path(path_value).expanduser()
    try:
        info = path.lstat()
        if core._path_is_link(path) or not stat.S_ISREG(info.st_mode):
            raise core.LocalizerError(f"Refusing a symbolic-link or non-regular .zh input: {path}")
        if info.st_size > core.MAX_DICTIONARY_BYTES:
            raise core.LocalizerError(
                f"Legacy dictionary is larger than {core.MAX_DICTIONARY_BYTES} bytes."
            )
        with path.open("rb") as stream:
            raw = stream.read(core.MAX_DICTIONARY_BYTES + 1)
    except OSError as exc:
        raise core.LocalizerError(f"Cannot read legacy dictionary {path}: {exc}") from exc
    if len(raw) > core.MAX_DICTIONARY_BYTES:
        raise core.LocalizerError(f"Legacy dictionary is larger than {core.MAX_DICTIONARY_BYTES} bytes.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise core.LocalizerError("Legacy .zh input must be valid UTF-8, optionally with a UTF-8 BOM.") from exc
    if "\x00" in text:
        raise core.LocalizerError("Legacy .zh input contains NUL bytes.")

    entries: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    deduplicated: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        if not raw_line.strip():
            continue
        fields = raw_line.split(LEGACY_SEPARATOR)
        if len(fields) != 4:
            raise core.LocalizerError(
                f"Legacy .zh line {line_number} must contain exactly four fields separated by "
                f"{LEGACY_SEPARATOR!r}."
            )
        source, replacement, group, file_name = fields
        _validate_field(source, f"source on line {line_number}")
        # Empty replacements existed in legacy dictionaries. Parse them here so
        # they can be explicitly omitted and recorded by --skip-inactive.
        _validate_field(replacement, f"replacement on line {line_number}", allow_empty=True)
        _validate_field(group, f"group on line {line_number}") if group else None
        if file_name not in core.APP_FILES:
            raise core.LocalizerError(
                f"Legacy .zh line {line_number} has unsupported type {file_name!r}; "
                "expected main.js or renderer.js."
            )
        key = (file_name, source)
        previous = seen.get(key)
        if previous is not None:
            if previous["replacement"] != replacement:
                raise core.LocalizerError(
                    f"Legacy .zh line {line_number} conflicts with line {previous['line']} for "
                    f"{file_name}: the same source has different replacements."
                )
            if not deduplicate_identical:
                raise core.LocalizerError(
                    f"Legacy .zh line {line_number} duplicates a source string for {file_name}; "
                    "use --deduplicate-identical only when the replacements agree."
                )
            deduplicated.append(
                {
                    "line": line_number,
                    "first_line": previous["line"],
                    "file": file_name,
                    "source": source,
                    "replacement": replacement,
                    "first_group": previous["group"],
                    "duplicate_group": group,
                    "reason": "identical source and replacement collapsed to the first entry",
                }
            )
            continue
        entries.append(
            {
                "line": line_number,
                "id": f"legacy-{len(entries) + 1:06d}",
                "file": file_name,
                "source": source,
                "replacement": replacement,
                "group": group,
            }
        )
        seen[key] = entries[-1]
        if len(entries) > core.MAX_RULES:
            raise core.LocalizerError(f"Legacy dictionary has too many rules (limit {core.MAX_RULES}).")

    if not entries:
        raise core.LocalizerError("Legacy .zh input contains no dictionary entries.")
    return path, raw, entries, deduplicated


def import_legacy_dictionary(
    input_path: str | Path,
    output_dir: str | Path,
    app_value: str | Path,
    *,
    source_version: str,
    source: str,
    author: str,
    license_name: str,
    skip_missing: bool = False,
    deduplicate_identical: bool = False,
    skip_inactive: bool = False,
) -> dict[str, Any]:
    """Convert a local .zh file into a version-pinned JSON dictionary and provenance record.

    The source, author, and license are caller declarations and are not independently verified.
    """
    source_version = _metadata(source_version, "source version")
    source = _metadata(source, "source")
    author = _metadata(author, "author")
    license_name = _metadata(license_name, "license")
    if not isinstance(skip_missing, bool):
        raise core.LocalizerError("skip_missing must be a boolean.")
    if not isinstance(deduplicate_identical, bool):
        raise core.LocalizerError("deduplicate_identical must be a boolean.")
    if not isinstance(skip_inactive, bool):
        raise core.LocalizerError("skip_inactive must be a boolean.")

    snapshot = core.read_snapshot(app_value)
    if source_version != snapshot.version:
        raise core.LocalizerError(
            f"--source-version is {source_version}, but the selected GitHub Desktop app is "
            f"{snapshot.version}; provide the exact installed version."
        )
    input_file, raw_input, entries, deduplicated = _read_legacy(
        input_path,
        deduplicate_identical=deduplicate_identical,
    )
    texts = {name: core._decode_js(snapshot.app_dir / name, data) for name, data in snapshot.originals.items()}

    rules: list[core.Rule] = []
    skipped: list[dict[str, Any]] = []
    skipped_inactive: list[dict[str, Any]] = []
    for entry in entries:
        if not entry["replacement"] or entry["source"] == entry["replacement"]:
            if not skip_inactive:
                state = "empty replacement" if not entry["replacement"] else "replacement equal to source"
                raise core.LocalizerError(
                    f"Legacy rule on line {entry['line']} has an {state}; "
                    "use --skip-inactive to omit and record inactive entries."
                )
            skipped_inactive.append(
                {
                    "line": entry["line"],
                    "id": entry["id"],
                    "file": entry["file"],
                    "source": entry["source"],
                    "replacement": entry["replacement"],
                    "group": entry["group"],
                    "reason": (
                        "replacement is empty"
                        if not entry["replacement"]
                        else "replacement is identical to source"
                    ),
                }
            )
            continue
        count = 0
        start = 0
        text = texts[entry["file"]]
        while True:
            position = text.find(entry["source"], start)
            if position < 0:
                break
            count += 1
            start = position + len(entry["source"])
        if count == 0:
            if not skip_missing:
                raise core.LocalizerError(
                    f"Legacy rule on line {entry['line']} has no match in {entry['file']}; "
                    "use --skip-missing to omit and record unmatched entries."
                )
            skipped.append(
                {
                    "line": entry["line"],
                    "id": entry["id"],
                    "file": entry["file"],
                    "source": entry["source"],
                    "replacement": entry["replacement"],
                    "reason": "source text was not found in the selected app bundle",
                }
            )
            continue
        rules.append(
            core.Rule(
                id=entry["id"],
                file=entry["file"],
                source=entry["source"],
                replacement=entry["replacement"],
                expected_matches=count,
                group=entry["group"],
            )
        )

    if not rules:
        raise core.LocalizerError(
            "No active legacy rules remain for this app version; no dictionary was created."
        )
    dictionary = core.Dictionary(
        snapshot.version,
        tuple(rules),
        snapshot.bundle_hash,
    )
    # Apply validation before making any output path: among other checks, this rejects
    # rules whose actual source ranges overlap in the current bundle.
    core._apply_rules(snapshot, dictionary)

    dictionary_data = {
        "schema_version": 1,
        "target_app": "GitHub Desktop",
        "source_version": snapshot.version,
        "source_bundle_sha256": snapshot.bundle_hash,
        "rules": [
            {
                "id": rule.id,
                "file": rule.file,
                "source": rule.source,
                "replacement": rule.replacement,
                "expected_matches": rule.expected_matches,
                "group": rule.group,
            }
            for rule in rules
        ],
    }
    dictionary_bytes = (json.dumps(dictionary_data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(dictionary_bytes) > core.MAX_DICTIONARY_BYTES:
        raise core.LocalizerError(
            f"Converted dictionary is larger than {core.MAX_DICTIONARY_BYTES} bytes and cannot be loaded."
        )
    provenance = {
        "schema_version": 1,
        "artifact_type": "legacy-zh-import",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "app": "GitHub Desktop",
        "app_version": snapshot.version,
        "source_bundle_sha256": snapshot.bundle_hash,
        "input_filename": input_file.name,
        "input_sha256": core.sha256(raw_input),
        "dictionary_sha256": core.sha256(dictionary_bytes),
        "rule_count": len(rules),
        "skipped_missing_count": len(skipped),
        "skipped_missing": skipped,
        "skipped_inactive_count": len(skipped_inactive),
        "skipped_inactive": skipped_inactive,
        "deduplicated_identical_count": len(deduplicated),
        "deduplicated_identical": deduplicated,
        "declared_by_user": {
            "source": source,
            "author": author,
            "license": license_name,
        },
        "declarations_verified": False,
        "notice": (
            "The source, author, and license are user-provided declarations and have not been "
            "independently verified. Conversion does not grant permission to redistribute the data."
        ),
    }
    provenance_bytes = (json.dumps(provenance, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    directory = core._new_output_directory(output_dir, protected_dirs=(snapshot.install_root,))
    try:
        core._write_file_fully(directory / "dictionary.json", dictionary_bytes)
        core._write_file_fully(directory / "provenance.json", provenance_bytes)
    except OSError as exc:
        raise core.LocalizerError(
            f"Could not finish legacy import output in {directory}: {exc}. "
            "The directory may be incomplete."
        ) from exc
    return {
        "status": "legacy-import",
        "output_dir": str(directory),
        "dictionary": str(directory / "dictionary.json"),
        "provenance": str(directory / "provenance.json"),
        "version": snapshot.version,
        "bundle_sha256": snapshot.bundle_hash,
        "dictionary_sha256": core.sha256(dictionary_bytes),
        "rule_count": len(rules),
        "skipped_missing_count": len(skipped),
        "skipped_inactive_count": len(skipped_inactive),
        "deduplicated_identical_count": len(deduplicated),
    }
