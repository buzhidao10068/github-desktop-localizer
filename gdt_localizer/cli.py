"""Command-line interface for the GitHub Desktop localizer."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

from .core import (
    LocalizerError,
    apply_localization,
    build_offline_bundle,
    default_backup_dir,
    discover_installs,
    export_install_files,
    list_backups,
    preview,
    read_snapshot,
    restore_backup,
    restore_offline_export,
    write_dictionary_template,
)
from .legacy import import_legacy_dictionary


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _shell_quote(value: str) -> str:
    if os.name == "nt":
        # The documented Windows examples use PowerShell, whose single-quoted
        # strings escape embedded quotes by doubling them.
        return "'" + value.replace("'", "''") + "'"
    return shlex.quote(value)


def _print_preview(result: dict[str, Any]) -> None:
    print(f"Target: {result['target']}")
    print(f"GitHub Desktop version: {result['version']}")
    print(f"Bundle SHA-256: {result['bundle_sha256']}")
    print(f"Rule hits: {result['total_rule_hits']}")
    for name, details in result["files"].items():
        print(
            f"  {name}: {details['rule_hits']} hit(s), "
            f"{'will change' if details['changed'] else 'unchanged'}"
        )
    for rule in result["rules"]:
        status = "OK" if rule["matches_expected"] else "MISMATCH"
        print(
            f"  [{status}] {rule['id']} ({rule['file']}): "
            f"expected {rule['expected_matches']}, found {rule['actual_matches']}"
        )
    for warning in result["warnings"]:
        print(f"Warning: {warning}")
    print("Preview is read-only. Review the exact version and bundle hash before applying.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gdt-localizer",
        description=(
            "Preview, apply, export, and restore version-pinned GitHub Desktop "
            "localization files."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    detect = sub.add_parser("detect", help="List GitHub Desktop installs in conventional locations.")
    detect.add_argument("--json", action="store_true", dest="as_json", help="Print machine-readable JSON.")

    template = sub.add_parser("template", help="Create a starter dictionary for one installed version.")
    template.add_argument("--app", required=True, help="Install root or resources/app directory.")
    template.add_argument("--output", required=True, help="New JSON file path; existing files are never overwritten.")

    legacy = sub.add_parser(
        "import-legacy",
        help="Convert a local legacy .zh dictionary into a version-pinned JSON dictionary.",
    )
    legacy.add_argument("--input", required=True, help="User-supplied UTF-8 .zh dictionary file.")
    legacy.add_argument("--output", required=True, help="New output directory for dictionary.json and provenance.json.")
    legacy.add_argument("--app", required=True, help="Install root or resources/app directory to verify rules against.")
    legacy.add_argument("--source-version", required=True, help="Exact version read from the selected app.")
    legacy.add_argument("--source", required=True, help="User declaration describing where the dictionary came from.")
    legacy.add_argument("--author", required=True, help="User declaration of the dictionary author; use 'unknown' if needed.")
    legacy.add_argument("--license", required=True, help="User declaration of the dictionary data license; use 'unknown' if needed.")
    legacy.add_argument(
        "--skip-missing",
        action="store_true",
        help="Omit and record entries that do not match the selected app bundle.",
    )
    legacy.add_argument(
        "--deduplicate-identical",
        action="store_true",
        help="Keep the first entry when file, source, and replacement agree; record later duplicates.",
    )
    legacy.add_argument(
        "--skip-inactive",
        action="store_true",
        help="Omit and record entries with an empty replacement or replacement equal to source.",
    )

    inspect = sub.add_parser("preview", help="Show dictionary matches without changing app files.")
    inspect.add_argument("--app", required=True, help="Install root or resources/app directory.")
    inspect.add_argument("--dictionary", required=True, help="Version-pinned JSON dictionary.")
    inspect.add_argument("--json", action="store_true", dest="as_json", help="Print machine-readable JSON.")

    export = sub.add_parser(
        "export", help="Copy an install's JavaScript files and record their observed hashes."
    )
    export.add_argument("--app", required=True, help="Install root or resources/app directory.")
    export.add_argument(
        "--package",
        help="Optional local .nupkg; its GitHub Desktop ID and version must match --app exactly.",
    )
    export.add_argument("--output", required=True, help="New output directory; existing paths are never reused.")

    offline_build = sub.add_parser(
        "offline-build", help="Build localized JavaScript files without changing the install."
    )
    offline_build.add_argument("--app", required=True, help="Install root or resources/app directory.")
    offline_build.add_argument("--dictionary", required=True, help="Version-pinned JSON dictionary.")
    offline_build.add_argument(
        "--confirm-bundle-hash",
        required=True,
        help="Exact bundle_sha256 printed by preview; refuses if the app changed.",
    )
    offline_build.add_argument(
        "--confirm-dictionary-sha256",
        required=True,
        help="Exact dictionary_sha256 printed by preview; refuses if the dictionary changed.",
    )
    offline_build.add_argument("--output", required=True, help="New output directory; existing paths are never reused.")

    offline_restore = sub.add_parser(
        "offline-restore", help="Create a verified restoration bundle from a source export."
    )
    offline_restore.add_argument(
        "--app", required=True, help="Install root or resources/app directory to protect from output."
    )
    offline_restore.add_argument(
        "--source-export", required=True, help="Directory produced by the export command."
    )
    offline_restore.add_argument("--output", required=True, help="New output directory; existing paths are never reused.")

    apply = sub.add_parser("apply", help="Apply a reviewed dictionary after creating an original-file backup.")
    apply.add_argument("--app", required=True, help="Install root or resources/app directory.")
    apply.add_argument("--dictionary", required=True, help="Version-pinned JSON dictionary.")
    apply.add_argument(
        "--confirm-bundle-hash",
        required=True,
        help="Exact bundle_sha256 printed by preview; refuses if the app changed.",
    )
    apply.add_argument(
        "--confirm-dictionary-sha256",
        required=True,
        help="Exact dictionary_sha256 printed by preview; refuses if the dictionary changed.",
    )
    apply.add_argument("--yes", action="store_true", required=True, help="Confirm the file replacement.")
    apply.add_argument("--backup-dir", help="Optional backup root; defaults to the user data directory.")

    backups = sub.add_parser("backups", help="List original-file backups.")
    backups.add_argument("--backup-dir", help="Optional backup root; defaults to the user data directory.")

    restore = sub.add_parser("restore", help="Restore an original backup after conflict and version checks.")
    restore.add_argument("--app", required=True, help="Install root or resources/app directory.")
    restore.add_argument("--backup-id", required=True, help="ID printed by apply or backups.")
    restore.add_argument("--backup-dir", help="Optional backup root; defaults to the user data directory.")
    restore.add_argument("--yes", action="store_true", required=True, help="Confirm the file replacement.")
    return parser


def run(args: argparse.Namespace) -> int:
    if args.command == "detect":
        installs = discover_installs()
        if args.as_json:
            print(_json(installs))
        elif not installs:
            print("No GitHub Desktop installation found in conventional locations.")
            print("You can still pass an explicit install path to another command.")
        else:
            for index, install in enumerate(installs, start=1):
                print(f"{index}. GitHub Desktop {install['version']} at {install['path']}")
                print(f"   Bundle SHA-256: {install['bundle_sha256']}")
        return 0

    if args.command == "template":
        snapshot = read_snapshot(args.app)
        write_dictionary_template(args.output, snapshot.version)
        print(f"Created an example dictionary for GitHub Desktop {snapshot.version}: {Path(args.output)}")
        print("Edit its source/replacement strings, then run preview. The example rule is not a translation.")
        return 0

    if args.command == "import-legacy":
        result = import_legacy_dictionary(
            args.input,
            args.output,
            args.app,
            source_version=args.source_version,
            source=args.source,
            author=args.author,
            license_name=args.license,
            skip_missing=args.skip_missing,
            deduplicate_identical=args.deduplicate_identical,
            skip_inactive=args.skip_inactive,
        )
        print(f"Imported {result['rule_count']} verified rule(s) for GitHub Desktop {result['version']}.")
        print(f"Dictionary: {result['dictionary']}")
        print(f"Provenance: {result['provenance']}")
        if result["skipped_missing_count"]:
            print(f"Skipped and recorded unmatched rules: {result['skipped_missing_count']}")
        if result["deduplicated_identical_count"]:
            print(f"Collapsed and recorded identical duplicate rules: {result['deduplicated_identical_count']}")
        if result["skipped_inactive_count"]:
            print(f"Skipped and recorded inactive rules: {result['skipped_inactive_count']}")
        print("Source, author, and license are user declarations; conversion does not grant redistribution rights.")
        print("Run preview against this dictionary and the same app before applying it.")
        return 0

    if args.command == "preview":
        result = preview(args.app, args.dictionary)
        if args.as_json:
            print(_json(result))
        else:
            _print_preview(result)
        return 0 if all(rule["matches_expected"] for rule in result["rules"]) else 2

    if args.command == "export":
        result = export_install_files(args.app, args.output, package_path=args.package)
        print(f"Exported GitHub Desktop {result['version']} JavaScript files.")
        print(f"Output: {result['output_dir']}")
        if result.get("source_kind") == "user-selected-local-nupkg":
            print(f"Local package: {result['source_name']}")
        print(f"Source bundle SHA-256: {result['source_bundle_sha256']}")
        print(f"Manifest: {result['manifest']}")
        print("The export records the selected local source; it does not verify official or pristine provenance.")
        return 0

    if args.command == "offline-build":
        result = build_offline_bundle(
            args.app,
            args.dictionary,
            args.output,
            expected_bundle_hash=args.confirm_bundle_hash,
            expected_dictionary_sha256=args.confirm_dictionary_sha256,
        )
        print(f"Built offline localization files for GitHub Desktop {result['version']}.")
        print(f"Output: {result['output_dir']}")
        print(f"Manifest: {result['manifest']}")
        print("The installation was not changed. Review the files for packaging and deployment.")
        return 0

    if args.command == "offline-restore":
        result = restore_offline_export(args.source_export, args.output, app_value=args.app)
        print(f"Built offline restoration files for GitHub Desktop {result['version']}.")
        print(f"Output: {result['output_dir']}")
        print(f"Manifest: {result['manifest']}")
        print("The installation was not changed; the source export's file hashes were verified.")
        return 0

    if args.command == "apply":
        result = apply_localization(
            args.app,
            args.dictionary,
            backup_dir=args.backup_dir,
            expected_bundle_hash=args.confirm_bundle_hash,
            expected_dictionary_sha256=args.confirm_dictionary_sha256,
        )
        print(f"Localized GitHub Desktop {result['version']}.")
        print(f"Backup ID: {result['backup_id']}")
        print(f"Backup path: {result['backup_dir']}")
        restore_args = [
            "gdt-localizer",
            "restore",
            "--app",
            "<path>",
            "--backup-id",
            str(result["backup_id"]),
        ]
        if args.backup_dir:
            restore_args.extend(("--backup-dir", args.backup_dir))
        restore_args.append("--yes")
        shell = "PowerShell" if os.name == "nt" else "POSIX shell"
        print(f"Restore with ({shell}): " + " ".join(_shell_quote(item) for item in restore_args))
        return 0

    if args.command == "backups":
        results = list_backups(args.backup_dir)
        if not results:
            print(f"No backups found under {args.backup_dir or default_backup_dir()}.")
        else:
            for item in results:
                print(f"{item['backup_id']}  GitHub Desktop {item['version']}  {item['target']}")
                print(f"  {item['path']}")
        return 0

    if args.command == "restore":
        result = restore_backup(args.app, args.backup_id, backup_dir=args.backup_dir)
        print(f"Restored GitHub Desktop {result['version']} from backup {result['backup_id']}.")
        print(f"Target: {result['target']}")
        return 0

    raise AssertionError(f"Unhandled command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except LocalizerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted; verify the target and backup before launching GitHub Desktop.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
