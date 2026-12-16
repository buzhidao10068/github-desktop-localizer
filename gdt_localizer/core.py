from __future__ import annotations

import csv
import difflib
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree


APP_FILES = ("main.js", "renderer.js")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
MAX_DICTIONARY_BYTES = 5 * 1024 * 1024
MAX_RULES = 50_000
MAX_NUPKG_BYTES = 1024 * 1024 * 1024
MAX_NUPKG_ENTRIES = 50_000
MAX_NUPKG_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
MAX_NUPKG_NUSPEC_BYTES = 1024 * 1024
MAX_NUPKG_JS_BYTES = 128 * 1024 * 1024
_BACKUP_ID_RE = re.compile(r"^[A-Za-z0-9T._-]{1,100}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_ARTIFACT_MANIFEST = "manifest.json"
_ARTIFACT_NOTICE = (
    "Files come from the recorded user-selected local source; their official or pristine "
    "provenance has not been independently verified."
)
_ARTIFACT_NOTICE_V1 = (
    "Files are copied from the selected local installation; their official or pristine "
    "provenance has not been independently verified."
)
_NUPKG_LAYOUTS = (
    "lib/net45/resources/app",
    "resources/app",
    "app",
)


class LocalizerError(Exception):
    """A safe, user-actionable error from the localizer."""


@dataclass(frozen=True)
class Rule:
    id: str
    file: str
    source: str
    replacement: str
    expected_matches: int
    group: str = ""


@dataclass(frozen=True)
class Dictionary:
    source_version: str
    rules: tuple[Rule, ...]
    source_bundle_sha256: str | None = None
    dictionary_sha256: str = ""


@dataclass(frozen=True)
class AppSnapshot:
    app_dir: Path
    install_root: Path
    version: str
    originals: dict[str, bytes]
    modes: dict[str, int]
    hashes: dict[str, str]
    bundle_hash: str


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bundle_hash(version: str, files: dict[str, bytes]) -> str:
    return sha256(
        (version + "\n" + "\n".join(f"{name}:{sha256(files[name])}" for name in APP_FILES)).encode(
            "utf-8"
        )
    )


def _require_sha256(value: str | None, label: str) -> str:
    """Validate a caller-supplied preview digest before any write can occur."""
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise LocalizerError(
            f"{label} is required and must be a 64-character SHA-256 hex string. "
            "Run preview again and pass its exact digest."
        )
    return value.casefold()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        parsed = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LocalizerError(f"Cannot read valid UTF-8 JSON from {path}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LocalizerError(f"Expected a JSON object in {path}.")
    return parsed


def normalize_app_dir(value: str | Path) -> Path:
    """Accept a resources/app directory, a platform app bundle, or version root."""
    supplied = Path(value).expanduser()
    if _path_is_link(supplied):
        raise LocalizerError(f"Refusing a symbolic-link install path: {supplied}")
    if not supplied.exists():
        raise LocalizerError(f"Path does not exist: {supplied}")

    candidates = [supplied]
    candidates.extend((supplied / "resources" / "app", supplied / "Resources" / "app"))
    candidates.append(supplied / "Contents" / "Resources" / "app")
    valid: list[Path] = []
    seen: set[str] = set()
    seen_directories: list[Path] = []
    for candidate in candidates:
        if _has_link_between(supplied, candidate):
            raise LocalizerError(f"Refusing a symbolic-link app path: {candidate}")
        try:
            canonical = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        key = os.path.normcase(str(canonical))
        if key in seen or not canonical.is_dir() or canonical.name != "app":
            continue
        same_directory = False
        for previous in seen_directories:
            try:
                if os.path.samefile(canonical, previous):
                    same_directory = True
                    break
            except OSError:
                # Keep scanning if a directory disappears while candidates are checked.
                continue
        if same_directory:
            continue
        seen.add(key)
        seen_directories.append(canonical)
        if canonical.parent.name.casefold() != "resources":
            continue
        valid.append(canonical)

    if len(valid) != 1:
        if not valid:
            raise LocalizerError(
                "Could not identify a GitHub Desktop resources/app directory. "
                "Choose the directory containing package.json, main.js and renderer.js."
            )
        paths = "\n".join(f"  - {path}" for path in valid)
        raise LocalizerError(f"More than one resources/app directory was found under {supplied}:\n{paths}")

    app_dir = valid[0]
    package_path = app_dir / "package.json"
    if package_path.is_symlink() or not package_path.is_file():
        raise LocalizerError(f"Expected a regular package.json in {app_dir}.")
    package = _read_json(package_path)
    official = package.get("name") == "desktop"
    community = (
        package.get("name") == "github-desktop"
        and package.get("productName") == "GitHub Desktop"
        and package.get("bundleID") == "com.github.GitHubClient"
    )
    if not (official or community):
        raise LocalizerError(
            f"Expected an official or supported community GitHub Desktop package.json in {app_dir}."
        )
    version = package.get("version")
    if not isinstance(version, str) or not version.strip():
        raise LocalizerError(f"Could not determine the GitHub Desktop version from {package_path}.")

    for name in APP_FILES:
        file_path = app_dir / name
        if file_path.is_symlink() or not file_path.is_file():
            raise LocalizerError(f"Expected a regular {name} file in {app_dir}; links are refused.")
    return app_dir


def _install_root(app_dir: Path, version: str) -> Path:
    """Return the containing application tree for artifact output protection."""
    resources_dir = app_dir.parent
    contents_dir = resources_dir.parent
    if (
        contents_dir.name.casefold() == "contents"
        and contents_dir.parent.suffix.casefold() == ".app"
    ):
        return contents_dir.parent.resolve(strict=True)
    if contents_dir.name.casefold() == f"app-{version}".casefold():
        return contents_dir.parent.resolve(strict=True)
    return contents_dir.resolve(strict=True)


def _path_is_link(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    # Windows junctions and other reparse points can redirect directory access
    # even when pathlib does not report them as ordinary symbolic links.
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse_flag and getattr(info, "st_file_attributes", 0) & reparse_flag)


def _is_macos_system_path_alias(path: Path) -> bool:
    """Allow Apple's conventional /var and /tmp links only when their targets match."""
    if platform.system() != "Darwin":
        return False
    expected_targets = {
        Path("/var"): Path("/private/var"),
        Path("/tmp"): Path("/private/tmp"),
    }
    expected_target = expected_targets.get(path)
    if expected_target is None:
        return False
    try:
        return path.resolve(strict=True) == expected_target
    except (OSError, RuntimeError):
        return False


def _has_link_between(base: Path, candidate: Path) -> bool:
    """Check the supplied path and any appended components before resolving."""
    if _path_is_link(base):
        return True
    try:
        parts = candidate.relative_to(base).parts
    except ValueError:
        return _path_is_link(candidate)
    current = base
    for part in parts:
        current = current / part
        if _path_is_link(current):
            return True
    return False


def _decode_js(path: Path, raw: bytes) -> str:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise LocalizerError(f"{path} is not valid UTF-8. No files were changed.") from exc
    if "\x00" in text:
        raise LocalizerError(f"{path} contains NUL bytes and is not treated as a text bundle.")
    return text


def read_snapshot(app_value: str | Path) -> AppSnapshot:
    app_dir = normalize_app_dir(app_value)
    package = _read_json(app_dir / "package.json")
    version = str(package["version"]).strip()
    originals: dict[str, bytes] = {}
    modes: dict[str, int] = {}
    hashes: dict[str, str] = {}
    for name in APP_FILES:
        path = app_dir / name
        try:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                raise LocalizerError(f"Refusing a non-regular target file: {path}")
            raw = path.read_bytes()
        except OSError as exc:
            raise LocalizerError(f"Cannot read {path}: {exc}") from exc
        _decode_js(path, raw)
        originals[name] = raw
        modes[name] = stat.S_IMODE(info.st_mode)
        hashes[name] = sha256(raw)
    bundle_hash = _bundle_hash(version, originals)
    return AppSnapshot(
        app_dir,
        _install_root(app_dir, version),
        version,
        originals,
        modes,
        hashes,
        bundle_hash,
    )


def find_default_dictionary(
    version: str, dictionaries_dir: str | Path | None = None, *, bundle_sha256: str | None = None
) -> Path | None:
    """Find a dictionary for the exact version and, when known, app bundle."""
    if not VERSION_RE.fullmatch(version):
        return None
    package = Path(__file__).resolve().parent
    bundled = package / "dictionaries"
    roots = [Path(dictionaries_dir).expanduser()] if dictionaries_dir is not None else []
    roots.append(bundled if bundled.is_dir() else package.parent / "dictionaries")
    roots.append(Path(os.environ.get("PROGRAMDATA", Path.home())) / "GitHubDesktopLocalizer" / "dictionaries")
    fallback: Path | None = None
    for root in roots:
        language_dir = root / "zh-CN"
        base = language_dir / f"github-desktop-{version}.json"
        candidates = [base, *sorted(language_dir.glob(f"github-desktop-{version}-*.json"))]
        for candidate in candidates:
            if not candidate.is_file() or candidate.is_symlink():
                continue
            if bundle_sha256 is None:
                return candidate
            try:
                dictionary = load_dictionary(candidate)
            except LocalizerError:
                continue
            if dictionary.source_version != version:
                continue
            if fallback is None:
                fallback = candidate
            if dictionary.source_bundle_sha256 == bundle_sha256:
                return candidate
    # Retain a version match to explain a bundle mismatch instead of silently
    # accepting a different build. preview/apply enforce the hash lock.
    return fallback


def _dictionary_for_version(
    version: str, path: str | Path | None, *, bundle_sha256: str | None = None
) -> Dictionary:
    if path is None:
        path = find_default_dictionary(version, bundle_sha256=bundle_sha256)
        if path is None:
            raise LocalizerError(f"No default dictionary for GitHub Desktop {version}. Specify --dictionary.")
    return load_dictionary(path)


def load_dictionary(path: str | Path) -> Dictionary:
    dictionary_path = Path(path).expanduser()
    try:
        raw = dictionary_path.read_bytes()
    except OSError as exc:
        raise LocalizerError(f"Cannot read dictionary {dictionary_path}: {exc}") from exc
    if len(raw) > MAX_DICTIONARY_BYTES:
        raise LocalizerError(f"Dictionary is larger than {MAX_DICTIONARY_BYTES} bytes.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise LocalizerError(f"Dictionary must be valid UTF-8 JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise LocalizerError("Dictionary must be a JSON object with schema_version: 1.")
    if data.get("target_app") != "GitHub Desktop":
        raise LocalizerError('Dictionary target_app must be exactly "GitHub Desktop".')
    source_version = data.get("source_version")
    if not isinstance(source_version, str) or not source_version.strip():
        raise LocalizerError("Dictionary source_version must pin the exact GitHub Desktop version.")
    source_bundle_sha256: str | None = None
    if "source_bundle_sha256" in data:
        raw_bundle_hash = data["source_bundle_sha256"]
        if not isinstance(raw_bundle_hash, str) or not _SHA256_RE.fullmatch(raw_bundle_hash):
            raise LocalizerError("Dictionary source_bundle_sha256 must be a 64-character SHA-256 hex string.")
        source_bundle_sha256 = raw_bundle_hash.casefold()
    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise LocalizerError("Dictionary rules must be a non-empty array.")
    if len(raw_rules) > MAX_RULES:
        raise LocalizerError(f"Dictionary has too many rules (limit {MAX_RULES}).")

    rules: list[Rule] = []
    seen_ids: set[str] = set()
    seen_sources: set[tuple[str, str]] = set()
    for index, item in enumerate(raw_rules, start=1):
        if not isinstance(item, dict):
            raise LocalizerError(f"Rule {index} must be a JSON object.")
        rule_id = item.get("id")
        file = item.get("file")
        source = item.get("source")
        replacement = item.get("replacement")
        expected_matches = item.get("expected_matches")
        group = item.get("group", "")
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise LocalizerError(f"Rule {index} must have a non-empty id.")
        if rule_id in seen_ids:
            raise LocalizerError(f"Duplicate rule id: {rule_id}")
        if file not in APP_FILES:
            raise LocalizerError(f"Rule {rule_id} file must be main.js or renderer.js.")
        if not isinstance(source, str) or not source:
            raise LocalizerError(f"Rule {rule_id} source must be a non-empty string.")
        if not isinstance(replacement, str) or not replacement:
            raise LocalizerError(f"Rule {rule_id} replacement must be a non-empty string.")
        if source == replacement:
            raise LocalizerError(f"Rule {rule_id} does not change its source text.")
        if isinstance(expected_matches, bool) or not isinstance(expected_matches, int) or expected_matches < 1:
            raise LocalizerError(f"Rule {rule_id} expected_matches must be a positive integer.")
        if not isinstance(group, str):
            raise LocalizerError(f"Rule {rule_id} group must be a string when supplied.")
        source_key = (file, source)
        if source_key in seen_sources:
            raise LocalizerError(f"Duplicate source string for {file}: rule {rule_id}")
        seen_sources.add(source_key)
        seen_ids.add(rule_id)
        rules.append(Rule(rule_id, file, source, replacement, expected_matches, group))
    return Dictionary(source_version.strip(), tuple(rules), source_bundle_sha256, sha256(raw))


def _apply_rules(snapshot: AppSnapshot, dictionary: Dictionary) -> tuple[dict[str, bytes], list[dict[str, Any]], list[str]]:
    if dictionary.source_version != snapshot.version:
        raise LocalizerError(
            f"Dictionary is for GitHub Desktop {dictionary.source_version}, but the selected app is "
            f"{snapshot.version}. Create or select a dictionary for this exact version."
        )
    if (
        dictionary.source_bundle_sha256 is not None
        and dictionary.source_bundle_sha256 != snapshot.bundle_hash.casefold()
    ):
        raise LocalizerError(
            "Dictionary is pinned to a different GitHub Desktop bundle hash. "
            "Create or select a dictionary for this exact app bundle."
        )
    texts = {name: _decode_js(snapshot.app_dir / name, raw) for name, raw in snapshot.originals.items()}
    had_bom = {name: snapshot.originals[name].startswith(b"\xef\xbb\xbf") for name in APP_FILES}
    rule_results: list[dict[str, Any]] = []
    warnings: list[str] = []
    rules_by_file: dict[str, list[Rule]] = {name: [] for name in APP_FILES}
    for rule in dictionary.rules:
        rules_by_file[rule.file].append(rule)

    for name in APP_FILES:
        file_rules = rules_by_file[name]
        source_text = texts[name]
        occurrences: list[tuple[int, int, Rule]] = []
        for rule in file_rules:
            rule_occurrences: list[tuple[int, int]] = []
            start = 0
            while True:
                position = source_text.find(rule.source, start)
                if position < 0:
                    break
                end = position + len(rule.source)
                rule_occurrences.append((position, end))
                occurrences.append((position, end, rule))
                start = end
            count = len(rule_occurrences)
            rule_results.append(
                {
                    "id": rule.id,
                    "file": rule.file,
                    "group": rule.group,
                    "expected_matches": rule.expected_matches,
                    "actual_matches": count,
                    "matches_expected": count == rule.expected_matches,
                }
            )
            if count != rule.expected_matches:
                warnings.append(
                    f"Rule {rule.id}: expected {rule.expected_matches} match(es), found {count}."
                )

        ordered_occurrences = sorted(occurrences, key=lambda item: (item[0], item[1]))
        for previous, current in zip(ordered_occurrences, ordered_occurrences[1:]):
            if current[0] < previous[1]:
                raise LocalizerError(
                    f"Rules {previous[2].id} and {current[2].id} match overlapping text in {name}; "
                    "make their matched ranges distinct before applying."
                )

        pieces: list[str] = []
        cursor = 0
        for start, end, rule in ordered_occurrences:
            pieces.append(source_text[cursor:start])
            pieces.append(rule.replacement)
            cursor = end
        pieces.append(source_text[cursor:])
        texts[name] = "".join(pieces)

    outputs: dict[str, bytes] = {}
    for name in APP_FILES:
        encoded = texts[name].encode("utf-8")
        if had_bom[name]:
            encoded = b"\xef\xbb\xbf" + encoded
        outputs[name] = encoded
    return outputs, rule_results, list(dict.fromkeys(warnings))


def preview(app_value: str | Path, dictionary_path: str | Path | None) -> dict[str, Any]:
    snapshot = read_snapshot(app_value)
    dictionary = _dictionary_for_version(
        snapshot.version, dictionary_path, bundle_sha256=snapshot.bundle_hash
    )
    outputs, rules, warnings = _apply_rules(snapshot, dictionary)
    files: dict[str, Any] = {}
    diff_lines: list[str] = []
    total_hits = 0
    for name in APP_FILES:
        hits = sum(result["actual_matches"] for result in rules if result["file"] == name)
        total_hits += hits
        before_text = _decode_js(snapshot.app_dir / name, snapshot.originals[name])
        after_text = _decode_js(snapshot.app_dir / name, outputs[name])
        diff_lines.extend(
            difflib.unified_diff(
                before_text.splitlines(),
                after_text.splitlines(),
                fromfile=f"a/{name}",
                tofile=f"b/{name}",
                lineterm="",
            )
        )
        files[name] = {
            "original_sha256": snapshot.hashes[name],
            "localized_sha256": sha256(outputs[name]),
            "original_bytes": len(snapshot.originals[name]),
            "localized_bytes": len(outputs[name]),
            "changed": outputs[name] != snapshot.originals[name],
            "rule_hits": hits,
        }
    return {
        "target": str(snapshot.app_dir),
        "app": "GitHub Desktop",
        "version": snapshot.version,
        "bundle_sha256": snapshot.bundle_hash,
        "dictionary_sha256": dictionary.dictionary_sha256,
        "total_rule_hits": total_hits,
        "files": files,
        "diff": "\n".join(diff_lines),
        "rules": rules,
        "warnings": warnings,
    }


def _new_output_directory(value: str | Path, *, protected_dirs: tuple[Path, ...]) -> Path:
    """Create a fresh artifact directory outside protected trees and existing paths."""
    destination = Path(value).expanduser()
    if not destination.is_absolute():
        destination = Path.cwd() / destination
    if ".." in destination.parts or destination.name in {"", ".", ".."}:
        raise LocalizerError("Output must name a new directory without parent-traversal components.")

    parent = destination.parent
    if not parent.exists() or not parent.is_dir():
        raise LocalizerError(f"Output parent directory must already exist: {parent}")
    current = Path(parent.anchor)
    for component in parent.parts[1:]:
        current = current / component
        if _path_is_link(current) and not _is_macos_system_path_alias(current):
            raise LocalizerError(f"Refusing an output path through a symbolic link or reparse point: {current}")

    try:
        canonical_parent = parent.resolve(strict=True)
        canonical_protected_dirs = tuple(path.resolve(strict=True) for path in protected_dirs)
    except (OSError, RuntimeError) as exc:
        raise LocalizerError(f"Could not validate output path {destination}: {exc}") from exc
    canonical_destination = canonical_parent / destination.name
    for canonical_protected in canonical_protected_dirs:
        try:
            canonical_destination.relative_to(canonical_protected)
        except ValueError:
            continue
        raise LocalizerError(
            f"Output directory {canonical_destination} is inside a protected directory."
        )

    if _path_is_link(destination) or destination.exists():
        raise LocalizerError(f"Refusing to reuse an existing output path: {destination}")
    try:
        canonical_destination.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise LocalizerError(f"Refusing to reuse an existing output path: {canonical_destination}") from exc
    except OSError as exc:
        raise LocalizerError(f"Could not create output directory {canonical_destination}: {exc}") from exc
    return canonical_destination


def _artifact_manifest(
    artifact_type: str,
    app_version: str,
    source_bundle_hash: str,
    files: dict[str, bytes],
    *,
    dictionary_sha256: str | None = None,
    source_kind: str = "selected-install",
    source_name: str | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "artifact_type": artifact_type,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "app": "GitHub Desktop",
        "app_version": app_version,
        "source_bundle_sha256": source_bundle_hash,
        "source_kind": source_kind,
        "source_name": source_name,
        "dictionary_sha256": dictionary_sha256,
        "files": {
            name: {"sha256": sha256(files[name]), "bytes": len(files[name])}
            for name in APP_FILES
        },
        "notice": _ARTIFACT_NOTICE,
    }


def _write_artifact(
    output_dir: str | Path,
    artifact_type: str,
    app_version: str,
    source_bundle_hash: str,
    files: dict[str, bytes],
    *,
    protected_dirs: tuple[Path, ...],
    dictionary_sha256: str | None = None,
    source_kind: str = "selected-install",
    source_name: str | None = None,
) -> dict[str, Any]:
    manifest = _artifact_manifest(
        artifact_type,
        app_version,
        source_bundle_hash,
        files,
        dictionary_sha256=dictionary_sha256,
        source_kind=source_kind,
        source_name=source_name,
    )
    _validate_artifact_manifest(manifest, expected_type=artifact_type)
    directory = _new_output_directory(output_dir, protected_dirs=protected_dirs)
    try:
        for name in APP_FILES:
            _write_file_fully(directory / name, files[name])
        _write_file_fully(
            directory / _ARTIFACT_MANIFEST,
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )
    except OSError as exc:
        raise LocalizerError(
            f"Could not finish {artifact_type} output in {directory}: {exc}. "
            "The directory may be incomplete and is not a valid artifact without its manifest."
        ) from exc
    return {
        "status": artifact_type,
        "output_dir": str(directory),
        "app": "GitHub Desktop",
        "version": app_version,
        "source_bundle_sha256": source_bundle_hash,
        "source_kind": source_kind,
        "source_name": source_name,
        "dictionary_sha256": dictionary_sha256,
        "files": manifest["files"],
        "manifest": str(directory / _ARTIFACT_MANIFEST),
    }


def _zip_member_parts(info: zipfile.ZipInfo) -> tuple[str, ...]:
    """Validate a ZIP member path without extracting it and return case-folded parts."""
    raw_name = getattr(info, "orig_filename", info.filename)
    if (
        not isinstance(raw_name, str)
        or not raw_name
        or "\\" in raw_name
        or raw_name.startswith("/")
        or ":" in raw_name
        or any(ord(character) < 32 or ord(character) == 127 for character in raw_name)
    ):
        raise LocalizerError(f"Refusing an unsafe .nupkg member path: {info.filename!r}.")

    is_directory = raw_name.endswith("/")
    path_name = raw_name[:-1] if is_directory else raw_name
    parts = path_name.split("/")
    if any(not part or part in {".", ".."} or part.endswith((".", " ")) for part in parts):
        raise LocalizerError(f"Refusing an unsafe .nupkg member path: {info.filename!r}.")

    mode = info.external_attr >> 16
    file_type = stat.S_IFMT(mode)
    if stat.S_ISLNK(mode) or file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise LocalizerError(f"Refusing a link or special file in .nupkg: {info.filename!r}.")
    if is_directory != (file_type == stat.S_IFDIR) and file_type != 0:
        raise LocalizerError(f"Refusing a mismatched file type in .nupkg: {info.filename!r}.")
    if is_directory and info.file_size != 0:
        raise LocalizerError(f"Refusing a directory with file content in .nupkg: {info.filename!r}.")
    if info.file_size < 0 or info.compress_size < 0:
        raise LocalizerError(f"Refusing an invalid member size in .nupkg: {info.filename!r}.")
    return tuple(part.casefold() for part in parts)


def _read_nupkg_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    maximum_bytes: int,
    label: str,
) -> bytes:
    if info.file_size > maximum_bytes:
        raise LocalizerError(f"The .nupkg {label} exceeds the {maximum_bytes}-byte limit.")
    chunks: list[bytes] = []
    total = 0
    try:
        with archive.open(info, "r") as stream:
            while True:
                chunk = stream.read(min(64 * 1024, maximum_bytes - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > maximum_bytes:
                    raise LocalizerError(f"The .nupkg {label} exceeds the {maximum_bytes}-byte limit.")
                chunks.append(chunk)
    except LocalizerError:
        raise
    except Exception as exc:
        raise LocalizerError(f"Could not safely read {label} from the .nupkg: {exc}") from exc
    if total != info.file_size:
        raise LocalizerError(f"The .nupkg {label} size does not match its ZIP directory record.")
    return b"".join(chunks)


def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].casefold()


def _read_nupkg(package_value: str | Path, *, expected_version: str) -> dict[str, bytes]:
    """Read only the supported JavaScript members from a local NuGet package in memory."""
    package_path = Path(package_value).expanduser()
    if package_path.suffix.casefold() != ".nupkg":
        raise LocalizerError(f"The selected package must have a .nupkg extension: {package_path}")
    if _path_is_link(package_path):
        raise LocalizerError(f"Refusing a symbolic-link .nupkg path: {package_path}")

    try:
        package_file = package_path.open("rb")
    except OSError as exc:
        raise LocalizerError(f"Cannot open local .nupkg {package_path}: {exc}") from exc

    try:
        with package_file:
            file_info = os.fstat(package_file.fileno())
            if not stat.S_ISREG(file_info.st_mode):
                raise LocalizerError(f"The selected .nupkg must be a regular file: {package_path}")
            if file_info.st_size > MAX_NUPKG_BYTES:
                raise LocalizerError(f"The .nupkg exceeds the {MAX_NUPKG_BYTES}-byte file-size limit.")
            try:
                archive = zipfile.ZipFile(package_file, "r")
            except Exception as exc:
                raise LocalizerError(f"The selected .nupkg is not a readable ZIP package: {exc}") from exc

            with archive:
                members = archive.infolist()
                if not members or len(members) > MAX_NUPKG_ENTRIES:
                    raise LocalizerError(
                        f"The .nupkg must contain between 1 and {MAX_NUPKG_ENTRIES} entries."
                    )
                expanded_total = 0
                normalized_members: dict[tuple[str, ...], zipfile.ZipInfo] = {}
                parts_by_info: dict[int, tuple[str, ...]] = {}
                for info in members:
                    if info.flag_bits & 0x1:
                        raise LocalizerError(f"Encrypted .nupkg members are not supported: {info.filename!r}.")
                    if info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
                        raise LocalizerError("The .nupkg must use only ZIP Store or Deflate compression.")
                    parts = _zip_member_parts(info)
                    if parts in normalized_members:
                        raise LocalizerError(f"Duplicate or ambiguous .nupkg member path: {info.filename!r}.")
                    normalized_members[parts] = info
                    parts_by_info[id(info)] = parts
                    expanded_total += info.file_size
                    if expanded_total > MAX_NUPKG_EXPANDED_BYTES:
                        raise LocalizerError(
                            f"The .nupkg declares more than {MAX_NUPKG_EXPANDED_BYTES} expanded bytes."
                        )

                nuspecs = [
                    info
                    for info in members
                    if not info.is_dir() and parts_by_info[id(info)][-1].endswith(".nuspec")
                ]
                if len(nuspecs) != 1:
                    raise LocalizerError("The .nupkg must contain exactly one .nuspec metadata file.")
                nuspec_bytes = _read_nupkg_member(
                    archive,
                    nuspecs[0],
                    maximum_bytes=MAX_NUPKG_NUSPEC_BYTES,
                    label=".nuspec metadata",
                )
                try:
                    nuspec_text = nuspec_bytes.decode("utf-8-sig")
                except UnicodeDecodeError as exc:
                    raise LocalizerError("The .nuspec metadata must use UTF-8 encoding.") from exc
                if "\x00" in nuspec_text:
                    raise LocalizerError("The .nuspec metadata must use UTF-8 encoding.")
                declaration = re.match(r"<\?xml\s+[^?]*\?>", nuspec_text, flags=re.IGNORECASE)
                if declaration is not None:
                    encoding = re.search(
                        r"\bencoding\s*=\s*(['\"])(.*?)\1",
                        declaration.group(),
                        flags=re.IGNORECASE,
                    )
                    if encoding is not None and encoding.group(2).casefold() not in {"utf-8", "utf8"}:
                        raise LocalizerError("The .nuspec metadata must use UTF-8 encoding.")
                if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", nuspec_text, flags=re.IGNORECASE):
                    raise LocalizerError("DTD and entity declarations are not allowed in .nuspec metadata.")
                try:
                    root = ElementTree.fromstring(nuspec_text)
                except ElementTree.ParseError as exc:
                    raise LocalizerError(f"The .nupkg has invalid .nuspec XML: {exc}") from exc
                if _xml_local_name(root.tag) != "package":
                    raise LocalizerError("The .nupkg .nuspec root must be a package element.")
                metadata_nodes = [child for child in root if _xml_local_name(child.tag) == "metadata"]
                if len(metadata_nodes) != 1:
                    raise LocalizerError("The .nupkg .nuspec must contain exactly one metadata element.")

                def metadata_value(name: str) -> str:
                    values = [
                        child
                        for child in metadata_nodes[0]
                        if _xml_local_name(child.tag) == name
                    ]
                    if len(values) != 1 or not (values[0].text or "").strip():
                        raise LocalizerError(f"The .nupkg .nuspec must contain one non-empty {name} value.")
                    return (values[0].text or "").strip()

                package_id = metadata_value("id")
                package_version = metadata_value("version")
                if package_id.casefold() != "githubdesktop":
                    raise LocalizerError(
                        f'The selected .nupkg package ID must be "GitHubDesktop", not {package_id!r}.'
                    )
                if package_version != expected_version:
                    raise LocalizerError(
                        f"The selected .nupkg is GitHub Desktop {package_version}, but the selected "
                        f"installation is {expected_version}; versions must match exactly."
                    )

                allowed_members: dict[tuple[str, ...], tuple[str, str]] = {}
                for layout in _NUPKG_LAYOUTS:
                    for name in APP_FILES:
                        member_path = tuple(part.casefold() for part in f"{layout}/{name}".split("/"))
                        allowed_members[member_path] = (layout, name)
                selected: dict[str, list[tuple[str, zipfile.ZipInfo]]] = {
                    name: [] for name in APP_FILES
                }
                for parts, info in normalized_members.items():
                    candidate = allowed_members.get(parts)
                    if candidate is not None and not info.is_dir():
                        layout, name = candidate
                        selected[name].append((layout, info))
                for name, candidates in selected.items():
                    if len(candidates) != 1:
                        raise LocalizerError(
                            f"The .nupkg must contain exactly one supported {name} member; "
                            f"found {len(candidates)}."
                        )
                layouts = {selected[name][0][0] for name in APP_FILES}
                if len(layouts) != 1:
                    raise LocalizerError("The .nupkg JavaScript members use mixed or ambiguous app layouts.")

                files: dict[str, bytes] = {}
                for name in APP_FILES:
                    member = selected[name][0][1]
                    raw = _read_nupkg_member(
                        archive,
                        member,
                        maximum_bytes=MAX_NUPKG_JS_BYTES,
                        label=name,
                    )
                    _decode_js(package_path / name, raw)
                    files[name] = raw
                return files
    except LocalizerError:
        raise
    except OSError as exc:
        raise LocalizerError(f"Cannot read local .nupkg {package_path}: {exc}") from exc


def export_install_files(
    app_value: str | Path,
    output_dir: str | Path,
    *,
    package_path: str | Path | None = None,
) -> dict[str, Any]:
    """Export the selected install's files or matching JavaScript files from a local .nupkg."""
    snapshot = read_snapshot(app_value)
    source_kind = "selected-install"
    source_name = None
    files = snapshot.originals
    source_bundle_hash = snapshot.bundle_hash
    if package_path is not None:
        package = Path(package_path).expanduser()
        files = _read_nupkg(package, expected_version=snapshot.version)
        source_kind = "user-selected-local-nupkg"
        source_name = package.name
        source_bundle_hash = _bundle_hash(snapshot.version, files)
    return _write_artifact(
        output_dir,
        "source-export",
        snapshot.version,
        source_bundle_hash,
        files,
        protected_dirs=(snapshot.install_root,),
        source_kind=source_kind,
        source_name=source_name,
    )


def build_offline_bundle(
    app_value: str | Path,
    dictionary_path: str | Path | None,
    output_dir: str | Path,
    *,
    expected_bundle_hash: str | None,
    expected_dictionary_sha256: str | None,
) -> dict[str, Any]:
    """Build localized JavaScript in a new directory without touching the install."""
    expected_bundle_hash = _require_sha256(expected_bundle_hash, "expected_bundle_hash")
    expected_dictionary_sha256 = _require_sha256(
        expected_dictionary_sha256, "expected_dictionary_sha256"
    )
    snapshot = read_snapshot(app_value)
    dictionary = _dictionary_for_version(
        snapshot.version, dictionary_path, bundle_sha256=snapshot.bundle_hash
    )
    outputs, rule_results, _warnings = _apply_rules(snapshot, dictionary)
    if expected_bundle_hash != snapshot.bundle_hash:
        raise LocalizerError("The app bundle changed since preview. Run preview again before building.")
    if expected_dictionary_sha256 != dictionary.dictionary_sha256:
        raise LocalizerError("The dictionary changed since preview. Run preview again before building.")
    if any(not result["matches_expected"] for result in rule_results):
        raise LocalizerError("At least one dictionary rule has an unexpected match count. No bundle was created.")
    if not any(outputs[name] != snapshot.originals[name] for name in APP_FILES):
        raise LocalizerError("The dictionary produced no changes. No bundle was created.")
    return _write_artifact(
        output_dir,
        "offline-build",
        snapshot.version,
        snapshot.bundle_hash,
        outputs,
        protected_dirs=(snapshot.install_root,),
        dictionary_sha256=dictionary.dictionary_sha256,
    )


def _validate_artifact_manifest(manifest: dict[str, Any], *, expected_type: str) -> None:
    common_fields = {
        "schema_version",
        "artifact_type",
        "created_utc",
        "app",
        "app_version",
        "source_bundle_sha256",
        "dictionary_sha256",
        "files",
        "notice",
    }
    schema_version = manifest.get("schema_version")
    if schema_version == 1:
        expected_fields = common_fields
    elif schema_version == 2:
        expected_fields = common_fields | {"source_kind", "source_name"}
    else:
        expected_fields = set()
    if set(manifest) != expected_fields:
        raise LocalizerError("Artifact manifest has missing or unsupported fields.")
    if type(schema_version) is not int or schema_version not in {1, 2}:
        raise LocalizerError("Artifact manifest has an unsupported schema version.")
    if manifest["artifact_type"] != expected_type:
        raise LocalizerError(f"Expected a {expected_type} artifact.")
    if manifest["app"] != "GitHub Desktop":
        raise LocalizerError('Artifact manifest app must be exactly "GitHub Desktop".')
    expected_notice = _ARTIFACT_NOTICE_V1 if schema_version == 1 else _ARTIFACT_NOTICE
    if manifest["notice"] != expected_notice:
        raise LocalizerError("Artifact manifest provenance notice is missing or unsupported.")

    created_utc = manifest["created_utc"]
    if not isinstance(created_utc, str):
        raise LocalizerError("Artifact manifest created_utc must be a timezone-aware ISO timestamp.")
    try:
        created = datetime.fromisoformat(created_utc)
    except ValueError as exc:
        raise LocalizerError("Artifact manifest created_utc must be a timezone-aware ISO timestamp.") from exc
    if created.tzinfo is None or created.utcoffset() is None:
        raise LocalizerError("Artifact manifest created_utc must be a timezone-aware ISO timestamp.")

    app_version = manifest["app_version"]
    if not isinstance(app_version, str) or not app_version.strip() or app_version != app_version.strip():
        raise LocalizerError("Artifact manifest app_version must be a non-empty version string.")
    source_bundle_hash = manifest["source_bundle_sha256"]
    if not isinstance(source_bundle_hash, str) or not _SHA256_RE.fullmatch(source_bundle_hash):
        raise LocalizerError("Artifact manifest source_bundle_sha256 must be a SHA-256 hex string.")
    if schema_version == 2:
        source_kind = manifest["source_kind"]
        source_name = manifest["source_name"]
        if not isinstance(source_kind, str) or source_kind not in {
            "selected-install",
            "user-selected-local-nupkg",
        }:
            raise LocalizerError("Artifact manifest source_kind is unsupported.")
        if source_kind == "user-selected-local-nupkg":
            if (
                not isinstance(source_name, str)
                or not source_name
                or "/" in source_name
                or "\\" in source_name
                or ":" in source_name
                or Path(source_name).suffix.casefold() != ".nupkg"
            ):
                raise LocalizerError("A local .nupkg artifact must record only its package filename.")
        elif source_name is not None:
            raise LocalizerError("An install-sourced artifact must not name a local package.")
    dictionary_hash = manifest["dictionary_sha256"]
    if dictionary_hash is not None and (
        not isinstance(dictionary_hash, str) or not _SHA256_RE.fullmatch(dictionary_hash)
    ):
        raise LocalizerError("Artifact manifest dictionary_sha256 must be null or a SHA-256 hex string.")

    files_data = manifest["files"]
    if not isinstance(files_data, dict) or set(files_data) != set(APP_FILES):
        raise LocalizerError("Artifact manifest must contain exactly the supported JavaScript files.")
    for name in APP_FILES:
        metadata = files_data[name]
        if not isinstance(metadata, dict) or set(metadata) != {"sha256", "bytes"}:
            raise LocalizerError(f"Artifact manifest record for {name} has missing or unsupported fields.")
        if not isinstance(metadata["sha256"], str) or not _SHA256_RE.fullmatch(metadata["sha256"]):
            raise LocalizerError(f"Artifact manifest {name}.sha256 must be a SHA-256 hex string.")
        if type(metadata["bytes"]) is not int or metadata["bytes"] < 0:
            raise LocalizerError(f"Artifact manifest {name}.bytes must be a non-negative integer.")
    if expected_type == "source-export" and dictionary_hash is not None:
        raise LocalizerError("A source-export artifact must not name a localization dictionary.")


def _read_source_export(directory_value: str | Path) -> tuple[Path, dict[str, Any], dict[str, bytes]]:
    directory = Path(directory_value).expanduser()
    manifest_path = directory / _ARTIFACT_MANIFEST
    if _path_is_link(directory) or not directory.is_dir():
        raise LocalizerError(f"Source export must be a regular directory: {directory}")
    if _path_is_link(manifest_path) or not manifest_path.is_file():
        raise LocalizerError(f"Source export manifest not found: {manifest_path}")
    manifest = _read_json(manifest_path)
    _validate_artifact_manifest(manifest, expected_type="source-export")

    files: dict[str, bytes] = {}
    for name in APP_FILES:
        path = directory / name
        if _path_is_link(path) or not path.is_file():
            raise LocalizerError(f"Source export is missing a regular {name} file.")
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise LocalizerError(f"Source export is missing a regular {name} file.")
            raw = path.read_bytes()
        except OSError as exc:
            raise LocalizerError(f"Cannot read source export file {path}: {exc}") from exc
        metadata = manifest["files"][name]
        if len(raw) != metadata["bytes"] or sha256(raw) != metadata["sha256"].casefold():
            raise LocalizerError(f"Source export hash or size verification failed for {name}.")
        _decode_js(path, raw)
        files[name] = raw

    version = manifest["app_version"]
    bundle_hash = _bundle_hash(version, files)
    if bundle_hash != manifest["source_bundle_sha256"].casefold():
        raise LocalizerError("Source export bundle hash does not match its file records.")
    return directory, manifest, files


def restore_offline_export(
    source_export_dir: str | Path,
    output_dir: str | Path,
    *,
    app_value: str | Path,
) -> dict[str, Any]:
    """Create a restoration bundle from a verified export; the app install is never changed."""
    source_dir, manifest, files = _read_source_export(source_export_dir)
    snapshot = read_snapshot(app_value)
    return _write_artifact(
        output_dir,
        "offline-restore",
        manifest["app_version"],
        manifest["source_bundle_sha256"],
        files,
        protected_dirs=(source_dir, snapshot.install_root),
        source_kind=manifest.get("source_kind", "selected-install"),
        source_name=manifest.get("source_name"),
    )


def _user_data_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            raise LocalizerError("LOCALAPPDATA is not set; specify --backup-dir explicitly.")
        return Path(base) / "GitHubDesktopLocalizer" / "backups"
    if sys_platform := platform.system().lower():
        if sys_platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "GitHubDesktopLocalizer" / "backups"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / "github-desktop-localizer" / "backups"


def default_backup_dir() -> Path:
    return _user_data_dir()


def _backup_path(backup_dir: str | Path | None, backup_id: str) -> Path:
    if not _BACKUP_ID_RE.fullmatch(backup_id) or Path(backup_id).name != backup_id:
        raise LocalizerError("Invalid backup id.")
    root = Path(backup_dir).expanduser() if backup_dir else default_backup_dir()
    return root / backup_id


def _write_file_fully(path: Path, data: bytes, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if mode is not None:
        os.chmod(path, mode)


def _new_staged_file(destination: Path, data: bytes, mode: int) -> Path:
    fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.gdtl-", dir=str(destination.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, mode)
        return temp_path
    except BaseException:
        try:
            temp_path.unlink(missing_ok=True)
        finally:
            raise


def _atomic_replace(destination: Path, data: bytes, mode: int) -> None:
    staged = _new_staged_file(destination, data, mode)
    try:
        os.replace(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def _assert_app_stopped(app_dir: Path) -> None:
    """Fail closed when the platform process query cannot establish a stopped app."""
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            process_names = {row[0].casefold() for row in csv.reader(result.stdout.splitlines()) if row}
            if "githubdesktop.exe" in process_names:
                raise LocalizerError("GitHub Desktop is running. Close it fully, then retry.")
        else:
            result = subprocess.run(
                ["ps", "-A", "-o", "comm="],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            app_names = {
                "githubdesktop",
                "github-desktop",
                "github desktop",
                "github desktop helper",
                "github desktop helper (renderer)",
                "github desktop helper (gpu)",
                "github desktop helper (plugin)",
            }
            for process_name in result.stdout.splitlines():
                # `comm` contains only the executable name. Reading `args` here
                # would match this localizer's own `--app ...github-desktop...` argument.
                executable = process_name.strip().replace("\\", "/").rsplit("/", 1)[-1].casefold()
                if executable in app_names:
                    raise LocalizerError("GitHub Desktop appears to be running. Close it fully, then retry.")
    except LocalizerError:
        raise
    except (OSError, subprocess.SubprocessError) as exc:
        raise LocalizerError(f"Could not confirm that GitHub Desktop is closed: {exc}") from exc


def _make_backup_id(snapshot: AppSnapshot) -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{now}-{snapshot.bundle_hash[:12]}"


def _create_backup(
    snapshot: AppSnapshot,
    outputs: dict[str, bytes],
    backup_dir: str | Path | None,
) -> tuple[str, Path]:
    root = Path(backup_dir).expanduser() if backup_dir else default_backup_dir()
    try:
        canonical_app = snapshot.app_dir.resolve(strict=True)
        canonical_root = root.resolve(strict=False)
        canonical_root.relative_to(canonical_app)
        root_is_inside_app = True
    except ValueError:
        root_is_inside_app = False
    except (OSError, RuntimeError) as exc:
        raise LocalizerError(f"Could not validate backup directory {root}: {exc}") from exc
    if root_is_inside_app:
        raise LocalizerError(
            f"Backup directory {root} is inside the GitHub Desktop app directory; "
            "choose a backup location outside the installation."
        )
    backup_id = _make_backup_id(snapshot)
    directory = root / backup_id
    try:
        directory.mkdir(parents=True, exist_ok=False)
        for name in APP_FILES:
            _write_file_fully(directory / name, snapshot.originals[name], 0o444)
        manifest = {
            "schema_version": 1,
            "backup_id": backup_id,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "app": "GitHub Desktop",
            "app_version": snapshot.version,
            "app_dir": str(snapshot.app_dir),
            "bundle_sha256_before": snapshot.bundle_hash,
            "files": {
                name: {
                    "original_sha256": snapshot.hashes[name],
                    "localized_sha256": sha256(outputs[name]),
                    "original_mode": snapshot.modes[name],
                    "backup_sha256": sha256(snapshot.originals[name]),
                }
                for name in APP_FILES
            },
        }
        _write_file_fully(directory / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"), 0o444)
    except OSError as exc:
        raise LocalizerError(f"Could not create an original-file backup at {directory}: {exc}") from exc
    return backup_id, directory


def _safe_atomic_commit(
    app_dir: Path,
    before: dict[str, bytes],
    desired: dict[str, bytes],
    modes: dict[str, int],
) -> None:
    staged: dict[str, Path] = {}
    replaced: list[str] = []
    try:
        for name in APP_FILES:
            staged[name] = _new_staged_file(app_dir / name, desired[name], modes[name])
        for name in APP_FILES:
            os.replace(staged[name], app_dir / name)
            replaced.append(name)
        for name in APP_FILES:
            if (app_dir / name).read_bytes() != desired[name]:
                raise LocalizerError(f"Post-write verification failed for {name}.")
    except BaseException as exc:
        rollback_errors: list[str] = []
        for name in reversed(replaced):
            try:
                _atomic_replace(app_dir / name, before[name], modes[name])
            except BaseException as rollback_exc:
                rollback_errors.append(f"{name}: {rollback_exc}")
        if rollback_errors:
            raise LocalizerError(
                f"Write failed and rollback was incomplete ({'; '.join(rollback_errors)}). "
                "The verified backup is retained; do not launch the application until repaired."
            ) from exc
        if isinstance(exc, LocalizerError):
            raise
        raise LocalizerError(f"Write failed; original files were restored: {exc}") from exc
    finally:
        for staged_path in staged.values():
            staged_path.unlink(missing_ok=True)


def apply_localization(
    app_value: str | Path,
    dictionary_path: str | Path | None,
    *,
    backup_dir: str | Path | None = None,
    expected_bundle_hash: str | None = None,
    expected_dictionary_sha256: str | None = None,
) -> dict[str, Any]:
    expected_bundle_hash = _require_sha256(expected_bundle_hash, "expected_bundle_hash")
    expected_dictionary_sha256 = _require_sha256(
        expected_dictionary_sha256, "expected_dictionary_sha256"
    )
    snapshot = read_snapshot(app_value)
    dictionary = _dictionary_for_version(
        snapshot.version, dictionary_path, bundle_sha256=snapshot.bundle_hash
    )
    outputs, rule_results, warnings = _apply_rules(snapshot, dictionary)
    if expected_bundle_hash != snapshot.bundle_hash:
        raise LocalizerError("The app bundle changed since preview. Run preview again before applying.")
    if expected_dictionary_sha256 != dictionary.dictionary_sha256:
        raise LocalizerError("The dictionary changed since preview. Run preview again before applying.")
    if any(not result["matches_expected"] for result in rule_results):
        raise LocalizerError("At least one dictionary rule has an unexpected match count. No files were changed.")
    if not any(outputs[name] != snapshot.originals[name] for name in APP_FILES):
        raise LocalizerError("The dictionary produced no changes. No files were changed.")

    _assert_app_stopped(snapshot.app_dir)
    current = read_snapshot(snapshot.app_dir)
    if current.bundle_hash != snapshot.bundle_hash:
        raise LocalizerError("The app bundle changed during preview. Run preview again; no files were changed.")
    backup_id, backup_path = _create_backup(snapshot, outputs, backup_dir)
    try:
        # Re-check immediately before touching the originals, including version and both file hashes.
        if read_snapshot(snapshot.app_dir).bundle_hash != snapshot.bundle_hash:
            raise LocalizerError("The app bundle changed after backup creation. No app files were changed.")
        _safe_atomic_commit(snapshot.app_dir, snapshot.originals, outputs, snapshot.modes)
    except BaseException:
        # Keep the backup for diagnosis/recovery if commit or rollback failed.
        raise
    return {
        "status": "localized",
        "backup_id": backup_id,
        "backup_dir": str(backup_path),
        "target": str(snapshot.app_dir),
        "version": snapshot.version,
        "bundle_sha256_before": snapshot.bundle_hash,
        "rules": rule_results,
        "warnings": warnings,
    }


def list_backups(backup_dir: str | Path | None = None) -> list[dict[str, Any]]:
    root = Path(backup_dir).expanduser() if backup_dir else default_backup_dir()
    if not root.exists():
        return []
    results: list[dict[str, Any]] = []
    for manifest_path in sorted(root.glob("*/manifest.json"), reverse=True):
        try:
            manifest = _read_json(manifest_path)
            results.append(
                {
                    "backup_id": manifest.get("backup_id", manifest_path.parent.name),
                    "created_utc": manifest.get("created_utc", ""),
                    "version": manifest.get("app_version", ""),
                    "target": manifest.get("app_dir", ""),
                    "path": str(manifest_path.parent),
                }
            )
        except LocalizerError:
            continue
    return results


def _validate_backup_manifest(manifest: dict[str, Any], backup_id: str) -> None:
    required_fields = {
        "schema_version",
        "backup_id",
        "created_utc",
        "app",
        "app_version",
        "app_dir",
        "bundle_sha256_before",
        "files",
    }
    if set(manifest) != required_fields:
        raise LocalizerError("Backup manifest has missing or unsupported fields.")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise LocalizerError("Backup manifest has an unsupported schema version.")
    if manifest["backup_id"] != backup_id:
        raise LocalizerError("Backup manifest does not match the requested id.")
    if manifest["app"] != "GitHub Desktop":
        raise LocalizerError('Backup manifest app must be exactly "GitHub Desktop".')

    created_utc = manifest["created_utc"]
    if not isinstance(created_utc, str):
        raise LocalizerError("Backup manifest created_utc must be a timezone-aware ISO timestamp.")
    try:
        created = datetime.fromisoformat(created_utc)
    except ValueError as exc:
        raise LocalizerError("Backup manifest created_utc must be a timezone-aware ISO timestamp.") from exc
    if created.tzinfo is None or created.utcoffset() is None:
        raise LocalizerError("Backup manifest created_utc must be a timezone-aware ISO timestamp.")

    app_version = manifest["app_version"]
    if not isinstance(app_version, str) or not app_version.strip() or app_version != app_version.strip():
        raise LocalizerError("Backup manifest app_version must be a non-empty version string.")
    app_dir = manifest["app_dir"]
    if not isinstance(app_dir, str) or not app_dir.strip() or "\x00" in app_dir:
        raise LocalizerError("Backup manifest app_dir must be a non-empty path string.")
    try:
        if not Path(app_dir).is_absolute():
            raise LocalizerError("Backup manifest app_dir must be an absolute path.")
    except (TypeError, ValueError) as exc:
        raise LocalizerError("Backup manifest app_dir is not a valid path.") from exc

    bundle_hash = manifest["bundle_sha256_before"]
    if not isinstance(bundle_hash, str) or not _SHA256_RE.fullmatch(bundle_hash):
        raise LocalizerError("Backup manifest bundle_sha256_before must be a SHA-256 hex string.")

    files_data = manifest["files"]
    if not isinstance(files_data, dict) or set(files_data) != set(APP_FILES):
        raise LocalizerError("Backup manifest must contain exactly the supported file records.")
    metadata_fields = {"original_sha256", "localized_sha256", "original_mode", "backup_sha256"}
    for name in APP_FILES:
        metadata = files_data[name]
        if not isinstance(metadata, dict) or set(metadata) != metadata_fields:
            raise LocalizerError(f"Backup manifest record for {name} has missing or unsupported fields.")
        for hash_field in ("original_sha256", "localized_sha256", "backup_sha256"):
            value = metadata[hash_field]
            if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
                raise LocalizerError(f"Backup manifest {name}.{hash_field} must be a SHA-256 hex string.")
        if metadata["backup_sha256"] != metadata["original_sha256"]:
            raise LocalizerError(f"Backup manifest hashes disagree for {name}.")
        mode = metadata["original_mode"]
        if type(mode) is not int or not 0 <= mode <= 0o777:
            raise LocalizerError(f"Backup manifest {name}.original_mode must be a file permission mode.")

    expected_bundle_hash = sha256(
        (
            app_version
            + "\n"
            + "\n".join(f"{name}:{files_data[name]['original_sha256']}" for name in APP_FILES)
        ).encode("utf-8")
    )
    if bundle_hash.casefold() != expected_bundle_hash:
        raise LocalizerError("Backup manifest bundle hash does not match its original file records.")


def _load_backup(backup_dir: str | Path | None, backup_id: str) -> tuple[Path, dict[str, Any], dict[str, bytes]]:
    directory = _backup_path(backup_dir, backup_id)
    manifest_path = directory / "manifest.json"
    if _path_is_link(manifest_path) or not manifest_path.is_file():
        raise LocalizerError(f"Backup manifest not found: {manifest_path}")
    manifest = _read_json(manifest_path)
    _validate_backup_manifest(manifest, backup_id)
    files_data = manifest["files"]
    originals: dict[str, bytes] = {}
    for name in APP_FILES:
        metadata = files_data.get(name)
        path = directory / name
        if _path_is_link(path) or not path.is_file():
            raise LocalizerError(f"Backup is missing a regular {name} file.")
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise LocalizerError(f"Backup is missing a regular {name} file.")
            raw = path.read_bytes()
        except OSError as exc:
            raise LocalizerError(f"Cannot read backup file {path}: {exc}") from exc
        if sha256(raw) != metadata.get("backup_sha256") or sha256(raw) != metadata.get("original_sha256"):
            raise LocalizerError(f"Backup hash verification failed for {name}; refusing to restore.")
        _decode_js(path, raw)
        originals[name] = raw
    return directory, manifest, originals


def restore_backup(
    app_value: str | Path,
    backup_id: str,
    *,
    backup_dir: str | Path | None = None,
) -> dict[str, Any]:
    app_dir = normalize_app_dir(app_value)
    directory, manifest, originals = _load_backup(backup_dir, backup_id)
    recorded_app = Path(str(manifest.get("app_dir", "")))
    try:
        same_app = recorded_app.resolve(strict=True) == app_dir.resolve(strict=True)
    except (OSError, RuntimeError):
        same_app = False
    if not same_app:
        raise LocalizerError("This backup belongs to a different GitHub Desktop installation.")

    snapshot = read_snapshot(app_dir)
    if snapshot.version != manifest.get("app_version"):
        raise LocalizerError(
            f"Installed version is {snapshot.version}, but backup is for {manifest.get('app_version')}. "
            "Refusing to restore across versions."
        )
    records = manifest["files"]
    for name in APP_FILES:
        expected = records[name].get("localized_sha256")
        if snapshot.hashes[name] != expected:
            raise LocalizerError(
                f"Current {name} differs from the localized file recorded by backup {backup_id}. "
                "It may have been changed by the user or an app update; resolve the conflict manually."
            )
    _assert_app_stopped(app_dir)
    precommit_snapshot = read_snapshot(app_dir)
    if (
        precommit_snapshot.version != snapshot.version
        or precommit_snapshot.hashes != snapshot.hashes
        or precommit_snapshot.modes != snapshot.modes
    ):
        raise LocalizerError(
            "The GitHub Desktop app files changed while preparing restore; no files were changed."
        )
    current = {name: precommit_snapshot.originals[name] for name in APP_FILES}
    modes = {
        name: int(records[name].get("original_mode", snapshot.modes[name]))
        for name in APP_FILES
    }
    _safe_atomic_commit(app_dir, current, originals, modes)
    restored = read_snapshot(app_dir)
    for name in APP_FILES:
        if restored.hashes[name] != records[name].get("original_sha256"):
            raise LocalizerError(f"Restored {name} did not match its original hash; backup retained at {directory}.")
    return {
        "status": "restored",
        "backup_id": backup_id,
        "backup_dir": str(directory),
        "target": str(app_dir),
        "version": restored.version,
        "files": {name: restored.hashes[name] for name in APP_FILES},
    }


def discover_installs() -> list[dict[str, str]]:
    """Find a small set of conventional installs without recursive disk searches."""
    candidates: list[Path] = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            base = Path(local) / "GitHubDesktop"
            if base.is_dir():
                candidates.extend(path / "resources" / "app" for path in base.glob("app-*"))
                candidates.append(base / "resources" / "app")
        for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_name)
            if base:
                candidates.append(Path(base) / "GitHub Desktop" / "resources" / "app")
    elif platform.system() == "Darwin":
        candidates.extend(
            (
                Path("/Applications/GitHub Desktop.app/Contents/Resources/app"),
                Path.home() / "Applications/GitHub Desktop.app/Contents/Resources/app",
            )
        )
    else:
        candidates.extend(
            (
                Path("/usr/lib/github-desktop/resources/app"),
                Path("/opt/GitHub Desktop/resources/app"),
                Path.home() / ".local/share/GitHubDesktop/resources/app",
            )
        )

    results: dict[str, dict[str, str]] = {}
    for candidate in candidates:
        try:
            app_dir = normalize_app_dir(candidate)
            snapshot = read_snapshot(app_dir)
        except (LocalizerError, OSError):
            continue
        results[os.path.normcase(str(app_dir))] = {
            "path": str(app_dir),
            "version": snapshot.version,
            "bundle_sha256": snapshot.bundle_hash,
        }
    return sorted(results.values(), key=lambda item: item["path"].casefold())


def write_dictionary_template(path: str | Path, version: str) -> None:
    if not version.strip():
        raise LocalizerError("A detected GitHub Desktop version is required to create a dictionary template.")
    destination = Path(path).expanduser()
    if destination.exists():
        raise LocalizerError(f"Refusing to overwrite existing file: {destination}")
    template = {
        "schema_version": 1,
        "target_app": "GitHub Desktop",
        "source_version": version,
        "rules": [
            {
                "id": "example-not-a-translation",
                "file": "renderer.js",
                "source": "Example source text",
                "replacement": "示例译文",
                "expected_matches": 1,
                "group": "Example only; replace this rule",
            }
        ],
    }
    try:
        _write_file_fully(destination, json.dumps(template, ensure_ascii=False, indent=2).encode("utf-8"))
    except OSError as exc:
        raise LocalizerError(f"Could not write dictionary template {destination}: {exc}") from exc
