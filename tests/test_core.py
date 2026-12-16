from __future__ import annotations

import json
import hashlib
import stat
import tempfile
import unittest
import warnings
import zipfile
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

    def _write_nupkg(
        self,
        path: Path,
        *,
        package_id: str = "GitHubDesktop",
        version: str = "99.1.0",
        layout: str = "lib/net45/resources/app",
        files: dict[str, bytes] | None = None,
        extra_entries: tuple[tuple[str | zipfile.ZipInfo, bytes], ...] = (),
        members: tuple[tuple[str | zipfile.ZipInfo, bytes], ...] | None = None,
        nuspec: bytes | None = None,
    ) -> Path:
        if nuspec is None:
            nuspec = (
                "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
                "<package><metadata><id>"
                + package_id
                + "</id><version>"
                + version
                + "</version></metadata></package>"
            ).encode("utf-8")
        package_files = files if files is not None else {
            "main.js": b"package main\n",
            "renderer.js": b"package renderer\n",
        }
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("GitHubDesktop.nuspec", nuspec)
                if members is None:
                    for name, raw in package_files.items():
                        archive.writestr(f"{layout}/{name}", raw)
                    for name, raw in extra_entries:
                        archive.writestr(name, raw)
                else:
                    for name, raw in members:
                        archive.writestr(name, raw)
        return path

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

    def test_export_from_local_nupkg_records_source_hashes_and_preserves_install(self) -> None:
        package_files = {
            "main.js": b"package main\n",
            "renderer.js": b"package renderer\n",
        }
        package = self._write_nupkg(self.root / "GitHubDesktop-99.1.0-full.nupkg", files=package_files)
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        output = self.root / "package-export"

        result = core.export_install_files(self.app, output, package_path=package)

        expected_hash = core._bundle_hash("99.1.0", package_files)
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(result["source_kind"], "user-selected-local-nupkg")
        self.assertEqual(result["source_name"], package.name)
        self.assertEqual(result["source_bundle_sha256"], expected_hash)
        self.assertEqual(manifest["source_kind"], "user-selected-local-nupkg")
        self.assertEqual(manifest["source_name"], package.name)
        self.assertEqual(manifest["source_bundle_sha256"], expected_hash)
        self.assertEqual(
            {name: (output / name).read_bytes() for name in core.APP_FILES}, package_files
        )
        for name, raw in package_files.items():
            self.assertEqual(manifest["files"][name], {"sha256": core.sha256(raw), "bytes": len(raw)})
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, before)
        self.assertFalse((self.root / "resources").exists())

        restored = self.root / "package-restore"
        core.restore_offline_export(output, restored, app_value=self.app)
        restored_manifest = json.loads((restored / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(restored_manifest["source_kind"], "user-selected-local-nupkg")
        self.assertEqual(restored_manifest["source_name"], package.name)
        self.assertEqual(
            {name: (restored / name).read_bytes() for name in core.APP_FILES}, package_files
        )

    def test_offline_restore_reads_legacy_schema1_install_export(self) -> None:
        exported = self.root / "legacy-source-export"
        core.export_install_files(self.app, exported)
        manifest_path = exported / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["schema_version"] = 1
        manifest["notice"] = core._ARTIFACT_NOTICE_V1
        del manifest["source_kind"]
        del manifest["source_name"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        restored = self.root / "legacy-offline-restore"
        result = core.restore_offline_export(exported, restored, app_value=self.app)

        self.assertEqual(result["source_kind"], "selected-install")
        self.assertIsNone(result["source_name"])
        self.assertEqual(
            {name: (restored / name).read_bytes() for name in core.APP_FILES}, self.originals
        )

    def test_offline_restore_rejects_malformed_source_metadata_before_creating_output(self) -> None:
        exported = self.root / "source-metadata-validation"
        core.export_install_files(self.app, exported)
        manifest_path = exported / "manifest.json"
        original = json.loads(manifest_path.read_text(encoding="utf-8"))
        cases = (
            (
                "schema1 with schema2 fields",
                {"schema_version": 1, "notice": core._ARTIFACT_NOTICE_V1},
                (),
                "missing or unsupported fields",
            ),
            (
                "schema2 missing source fields",
                {},
                ("source_kind", "source_name"),
                "missing or unsupported fields",
            ),
            ("invalid source kind", {"source_kind": "remote-download"}, (), "source_kind is unsupported"),
            ("non-string source kind", {"source_kind": []}, (), "source_kind is unsupported"),
            (
                "install source names a package",
                {"source_name": "unexpected.nupkg"},
                (),
                "must not name a local package",
            ),
            ("notice array", {"notice": []}, (), "provenance notice"),
            ("notice object", {"notice": {}}, (), "provenance notice"),
            (
                "legacy notice array",
                {"schema_version": 1, "notice": []},
                ("source_kind", "source_name"),
                "provenance notice",
            ),
        ) + tuple(
            (
                f"invalid package name {value!r}",
                {"source_kind": "user-selected-local-nupkg", "source_name": value},
                (),
                "record only its package filename",
            )
            for value in (None, 1, [], "", "../package.nupkg", r"folder\package.nupkg", "C:package.nupkg", "package.zip")
        )
        for index, (label, changes, removed_fields, message) in enumerate(cases):
            with self.subTest(case=label):
                manifest = {**original, **changes}
                for field in removed_fields:
                    del manifest[field]
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                output = self.root / f"source-metadata-rejected-{index}"
                with self.assertRaisesRegex(core.LocalizerError, message):
                    core.restore_offline_export(exported, output, app_value=self.app)
                self.assertFalse(output.exists())

    def test_artifact_writer_rejects_nonportable_package_names_before_creating_output(self) -> None:
        for index, name in enumerate(("bad:name.nupkg", r"bad\name.nupkg")):
            with self.subTest(package_name=name):
                output = self.root / f"invalid-package-name-{index}"
                with self.assertRaisesRegex(core.LocalizerError, "record only its package filename"):
                    core._write_artifact(
                        output,
                        "source-export",
                        "99.1.0",
                        core._bundle_hash("99.1.0", self.originals),
                        self.originals,
                        protected_dirs=(self.app,),
                        source_kind="user-selected-local-nupkg",
                        source_name=name,
                    )
                self.assertFalse(output.exists())

    def test_local_nupkg_supports_documented_app_layouts(self) -> None:
        package_files = {"main.js": b"m\n", "renderer.js": b"r\n"}
        for index, layout in enumerate(core._NUPKG_LAYOUTS):
            with self.subTest(layout=layout):
                package = self._write_nupkg(
                    self.root / f"layout-{index}.nupkg", layout=layout, files=package_files
                )
                output = self.root / f"layout-export-{index}"
                core.export_install_files(self.app, output, package_path=package)
                self.assertEqual(
                    {name: (output / name).read_bytes() for name in core.APP_FILES}, package_files
                )

    def test_local_nupkg_accepts_utf8_nuspec_with_or_without_bom_and_declaration(self) -> None:
        metadata = (
            "<package><metadata><id>GitHubDesktop</id>"
            "<version>99.1.0</version></metadata></package>"
        )
        cases = (
            metadata.encode("utf-8"),
            ("<?xml version='1.0' encoding='UTF-8'?>" + metadata).encode("utf-8-sig"),
        )
        for index, nuspec in enumerate(cases):
            with self.subTest(case=index):
                package = self._write_nupkg(self.root / f"utf8-{index}.nupkg", nuspec=nuspec)
                output = self.root / f"utf8-export-{index}"
                core.export_install_files(self.app, output, package_path=package)
                self.assertTrue((output / "main.js").is_file())

    def test_local_nupkg_rejects_non_utf8_nuspec_and_dtd_or_entity_declarations(self) -> None:
        metadata = (
            "<package><metadata><id>GitHubDesktop</id>"
            "<version>99.1.0</version></metadata></package>"
        )
        utf16_xml = "<?xml version='1.0' encoding='utf-16'?>" + metadata
        cases = (
            ("UTF-16 BOM", utf16_xml.encode("utf-16"), "must use UTF-8"),
            ("UTF-16 LE", utf16_xml.encode("utf-16-le"), "must use UTF-8"),
            ("UTF-16 BE", utf16_xml.encode("utf-16-be"), "must use UTF-8"),
            ("UTF-32 BOM", metadata.encode("utf-32"), "must use UTF-8"),
            ("invalid UTF-8", metadata.encode("utf-8") + b"\xff", "must use UTF-8"),
            (
                "other declared encoding",
                ("<?xml version='1.0' encoding='iso-8859-1'?>" + metadata).encode("utf-8"),
                "must use UTF-8",
            ),
            (
                "DTD",
                ("<!DOCTYPE package>" + metadata).encode("utf-8"),
                "DTD and entity declarations are not allowed",
            ),
            (
                "internal entity",
                (
                    "<!DOCTYPE package [<!ENTITY appid 'GitHubDesktop'>]>"
                    + metadata.replace("GitHubDesktop", "&appid;")
                ).encode("utf-8-sig"),
                "DTD and entity declarations are not allowed",
            ),
        )
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        for index, (label, nuspec, message) in enumerate(cases):
            with self.subTest(case=label):
                package = self._write_nupkg(self.root / f"xml-rejected-{index}.nupkg", nuspec=nuspec)
                output = self.root / f"xml-rejected-export-{index}"
                with self.assertRaisesRegex(core.LocalizerError, message):
                    core.export_install_files(self.app, output, package_path=package)
                self.assertFalse(output.exists())
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, before)

    def test_local_nupkg_requires_matching_identity_version_and_one_supported_layout(self) -> None:
        cases = (
            (
                "wrong package ID",
                {"package_id": "AnotherPackage"},
                'package ID must be "GitHubDesktop"',
            ),
            (
                "wrong version",
                {"version": "99.2.0"},
                "versions must match exactly",
            ),
            (
                "second nuspec",
                {"extra_entries": (("other.nuspec", b"<package/>"),)},
                "exactly one .nuspec",
            ),
            (
                "missing JavaScript member",
                {"files": {"main.js": b"main\n"}},
                "exactly one supported renderer.js member",
            ),
            (
                "unsupported layout",
                {"layout": "tools/app"},
                "exactly one supported main.js member",
            ),
            (
                "mixed layout",
                {
                    "members": (
                        ("lib/net45/resources/app/main.js", b"main\n"),
                        ("resources/app/renderer.js", b"renderer\n"),
                    )
                },
                "mixed or ambiguous app layouts",
            ),
        )
        before = {name: (self.app / name).read_bytes() for name in core.APP_FILES}

        for index, (label, options, message) in enumerate(cases):
            with self.subTest(case=label):
                package = self._write_nupkg(self.root / f"invalid-{index}.nupkg", **options)
                output = self.root / f"invalid-export-{index}"
                with self.assertRaisesRegex(core.LocalizerError, message):
                    core.export_install_files(self.app, output, package_path=package)
                self.assertFalse(output.exists())
                self.assertEqual(
                    {name: (self.app / name).read_bytes() for name in core.APP_FILES}, before
                )

    def test_local_nupkg_rejects_unsafe_duplicate_and_link_members(self) -> None:
        valid_main = "lib/net45/resources/app/main.js"
        valid_renderer = "lib/net45/resources/app/renderer.js"
        symlink = zipfile.ZipInfo(valid_main)
        symlink.create_system = 3
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases: tuple[tuple[str, dict, str], ...] = (
            (
                "parent traversal",
                {"extra_entries": (("lib/net45/resources/app/../../../../evil", b"x"),)},
                "unsafe .nupkg member path",
            ),
            (
                "absolute path",
                {"extra_entries": (("/tmp/evil", b"x"),)},
                "unsafe .nupkg member path",
            ),
            (
                "backslash path",
                {"extra_entries": ((r"lib\\net45\\evil", b"x"),)},
                "unsafe .nupkg member path",
            ),
            (
                "duplicate case-folded member",
                {"extra_entries": ((valid_main.upper(), b"duplicate"),)},
                "Duplicate or ambiguous .nupkg member path",
            ),
            (
                "symlink member",
                {"members": ((symlink, b"target"), (valid_renderer, b"renderer\n"))},
                "link or special file in .nupkg",
            ),
        )
        for index, (label, options, message) in enumerate(cases):
            with self.subTest(case=label):
                package = self._write_nupkg(self.root / f"unsafe-{index}.nupkg", **options)
                output = self.root / f"unsafe-export-{index}"
                with self.assertRaisesRegex(core.LocalizerError, message):
                    core.export_install_files(self.app, output, package_path=package)
                self.assertFalse(output.exists())

    def test_local_nupkg_rejects_other_compression_methods_before_reading_members(self) -> None:
        for compression in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with self.subTest(compression=compression):
                member = zipfile.ZipInfo("lib/net45/resources/app/main.js")
                member.compress_type = compression
                package = self._write_nupkg(
                    self.root / f"compression-{compression}.nupkg",
                    members=(
                        (member, b"main\n"),
                        ("lib/net45/resources/app/renderer.js", b"renderer\n"),
                    ),
                )
                output = self.root / f"compression-rejected-{compression}"
                with patch.object(core, "_read_nupkg_member") as read_member:
                    with self.assertRaisesRegex(core.LocalizerError, "only ZIP Store or Deflate"):
                        core.export_install_files(self.app, output, package_path=package)
                read_member.assert_not_called()
                self.assertFalse(output.exists())

    def test_local_nupkg_rejects_size_limits_malformed_metadata_and_corrupt_archives(self) -> None:
        package = self._write_nupkg(self.root / "limits.nupkg")
        limit_cases = (
            ("package bytes", "MAX_NUPKG_BYTES", 1, "file-size limit"),
            ("entry count", "MAX_NUPKG_ENTRIES", 1, "must contain between"),
            ("expanded bytes", "MAX_NUPKG_EXPANDED_BYTES", 1, "expanded bytes"),
            ("nuspec bytes", "MAX_NUPKG_NUSPEC_BYTES", 1, "metadata exceeds"),
            ("JavaScript bytes", "MAX_NUPKG_JS_BYTES", 1, "main.js exceeds"),
        )
        for index, (label, constant, value, message) in enumerate(limit_cases):
            with self.subTest(limit=label):
                output = self.root / f"limit-export-{index}"
                with patch.object(core, constant, value):
                    with self.assertRaisesRegex(core.LocalizerError, message):
                        core.export_install_files(self.app, output, package_path=package)
                self.assertFalse(output.exists())

        malformed = self._write_nupkg(
            self.root / "malformed.nupkg", package_id="GitHubDesktop & Co"
        )
        with self.assertRaisesRegex(core.LocalizerError, "invalid .nuspec XML"):
            core.export_install_files(self.app, self.root / "malformed-export", package_path=malformed)

        corrupt = self.root / "corrupt.nupkg"
        corrupt.write_bytes(b"not a ZIP archive")
        with self.assertRaisesRegex(core.LocalizerError, "not a readable ZIP package"):
            core.export_install_files(self.app, self.root / "corrupt-export", package_path=corrupt)

        crc_corrupt = self._write_nupkg(self.root / "crc-corrupt.nupkg")
        with zipfile.ZipFile(crc_corrupt, "r") as archive:
            info = archive.getinfo("lib/net45/resources/app/main.js")
        with crc_corrupt.open("r+b") as stream:
            stream.seek(info.header_offset + 26)
            header_lengths = stream.read(4)
            name_length = int.from_bytes(header_lengths[:2], "little")
            extra_length = int.from_bytes(header_lengths[2:], "little")
            data_offset = info.header_offset + 30 + name_length + extra_length
            stream.seek(data_offset)
            first_byte = stream.read(1)
            stream.seek(data_offset)
            stream.write(bytes([first_byte[0] ^ 0xFF]))
        with self.assertRaisesRegex(core.LocalizerError, "Could not safely read main.js"):
            core.export_install_files(self.app, self.root / "crc-corrupt-export", package_path=crc_corrupt)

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

    def test_macos_system_path_aliases_require_the_expected_private_target(self) -> None:
        with patch.object(core.platform, "system", return_value="Darwin"):
            for alias, target in (
                (Path("/var"), Path("/private/var")),
                (Path("/tmp"), Path("/private/tmp")),
            ):
                with self.subTest(alias=alias):
                    with patch.object(Path, "resolve", autospec=True, return_value=target):
                        self.assertTrue(core._is_macos_system_path_alias(alias))
                    with patch.object(
                        Path, "resolve", autospec=True, return_value=Path("/unexpected")
                    ):
                        self.assertFalse(core._is_macos_system_path_alias(alias))

            with patch.object(Path, "resolve", autospec=True, return_value=Path("/private/var")):
                self.assertFalse(core._is_macos_system_path_alias(Path("/var/folders")))

    @unittest.skipUnless(core.platform.system() == "Darwin", "macOS system path aliases are macOS-specific")
    def test_macos_system_path_aliases_create_outputs_and_still_protect_install_trees(self) -> None:
        for private_parent, alias_parent in (
            (Path("/private/var/tmp"), Path("/var/tmp")),
            (Path("/private/tmp"), Path("/tmp")),
        ):
            with self.subTest(alias=alias_parent):
                with tempfile.TemporaryDirectory(dir=private_parent) as temp_dir:
                    temp_root_name = Path(temp_dir).name
                    alias_root = alias_parent / temp_root_name
                    protected = alias_root / "protected-install"
                    protected.mkdir()

                    output = core._new_output_directory(
                        alias_root / "artifact", protected_dirs=(protected,)
                    )

                    self.assertTrue(output.is_dir())
                    self.assertEqual(output, (private_parent / temp_root_name / "artifact").resolve())
                    with self.assertRaisesRegex(core.LocalizerError, "inside a protected directory"):
                        core._new_output_directory(
                            protected / "artifact", protected_dirs=(protected,)
                        )
                    self.assertFalse((protected / "artifact").exists())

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

    def test_backup_write_failure_leaves_originals_intact(self) -> None:
        with patch.object(core, "_write_file_fully", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(core.LocalizerError, "backup"):
                self._apply()
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, self.originals)
        self.assertEqual(core.list_backups(self.backups), [])

    def test_running_desktop_blocks_restore_before_writing(self) -> None:
        outcome = self._apply()
        localized = {name: (self.app / name).read_bytes() for name in core.APP_FILES}
        with patch.object(core, "_assert_app_stopped", side_effect=core.LocalizerError("running")):
            with self.assertRaisesRegex(core.LocalizerError, "running"):
                core.restore_backup(self.app, outcome["backup_id"], backup_dir=self.backups)
        self.assertEqual({name: (self.app / name).read_bytes() for name in core.APP_FILES}, localized)

    def test_missing_bundle_file_blocks_apply(self) -> None:
        preview = core.preview(self.app, self.dictionary)
        (self.app / "renderer.js").unlink()
        with self.assertRaises(core.LocalizerError):
            core.apply_localization(self.app, self.dictionary, backup_dir=self.backups,
                                    expected_bundle_hash=preview["bundle_sha256"],
                                    expected_dictionary_sha256=preview["dictionary_sha256"])
        self.assertFalse(self.backups.exists())
        self.assertEqual((self.app / "main.js").read_bytes(), self.originals["main.js"])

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

        with self.assertRaisesRegex(core.LocalizerError, 'official or supported community GitHub Desktop'):
            core.read_snapshot(self.app)

    def test_community_package_requires_full_github_desktop_identity(self) -> None:
        package = self.app / "package.json"
        valid = {
            "name": "github-desktop",
            "productName": "GitHub Desktop",
            "bundleID": "com.github.GitHubClient",
            "version": "3.4.13-linux1",
        }
        package.write_text(json.dumps(valid), encoding="utf-8")
        self.assertEqual(core.read_snapshot(self.app).version, "3.4.13-linux1")
        for field in ("productName", "bundleID"):
            with self.subTest(missing=field):
                incomplete = dict(valid)
                del incomplete[field]
                package.write_text(json.dumps(incomplete), encoding="utf-8")
                with self.assertRaisesRegex(core.LocalizerError, "supported community GitHub Desktop"):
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
