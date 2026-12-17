"""Check release archives and smoke-test the installed console command."""

from __future__ import annotations

import email.parser
import json
import os
import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile


CATALOG_FILE = "gdt_localizer/release_catalog.json"


def _dictionary_files(root: Path) -> set[str]:
    """Return every catalog dictionary and its provenance record.

    Keeping this list derived from the catalog prevents a new native target
    from being silently omitted from the wheel or source archive.  Provenance
    uses the conventional sibling name ``<dictionary>.provenance.md``; every
    release dictionary is required to carry that record.
    """
    catalog_path = root / CATALOG_FILE
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        _fail(f"cannot read release catalog: {exc}")
    targets = catalog.get("targets") if isinstance(catalog, dict) else None
    if not isinstance(targets, list) or not targets:
        _fail("release catalog has no targets")
    files: set[str] = set()
    for target in targets:
        if not isinstance(target, dict) or not isinstance(target.get("dictionary"), str):
            _fail("release catalog target has no dictionary filename")
        dictionary = Path("dictionaries") / "zh-CN" / target["dictionary"]
        if dictionary.name != target["dictionary"] or dictionary.suffix != ".json":
            _fail(f"invalid dictionary filename in release catalog: {target['dictionary']!r}")
        provenance = dictionary.with_suffix(".provenance.md")
        files.update({dictionary.as_posix(), provenance.as_posix()})
    return files


FORBIDDEN_COMPONENTS = {
    "recovered-source",
    "recovered_source",
    "decompiled-source",
    "decompiled_source",
    "reverse-engineered",
    "reverse_engineered",
}
FORBIDDEN_SUFFIXES = {
    ".exe",
    ".dll",
    ".msi",
    ".dmg",
    ".app",
    ".appx",
    ".msix",
    ".deb",
    ".rpm",
    ".pkg",
    ".appimage",
    ".asar",
    ".pdb",
    ".cs",
    ".xaml",
    ".resx",
    ".sln",
    ".csproj",
    ".zh",
    ".so",
    ".dylib",
    ".pyd",
    ".bin",
    ".7z",
    ".rar",
    ".zip",
}
EGG_INFO_FILES = {
    "PKG-INFO",
    "SOURCES.txt",
    "dependency_links.txt",
    "entry_points.txt",
    "requires.txt",
    "top_level.txt",
    "not-zip-safe",
    "zip-safe",
}


def _fail(message: str) -> None:
    raise SystemExit(f"distribution verification failed: {message}")


def _safe_member_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        _fail(f"unsafe archive member path: {name}")
    lowered_parts = {part.lower() for part in path.parts}
    if lowered_parts & FORBIDDEN_COMPONENTS:
        _fail(f"forbidden release material: {name}")
    if path.suffix.lower() in FORBIDDEN_SUFFIXES:
        _fail(f"binary, legacy, or installed-app file in release: {name}")
    return path


def _project_metadata(root: Path) -> tuple[str, str]:
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    project = re.search(r"(?ms)^\[project\]\s*(.*?)(?=^\[|\Z)", text)
    if not project:
        _fail("pyproject.toml has no [project] section")
    name = re.search(r'(?m)^name\s*=\s*["\']([^"\']+)["\']\s*$', project.group(1))
    version = re.search(r'(?m)^version\s*=\s*["\']([^"\']+)["\']\s*$', project.group(1))
    if not name or not version:
        _fail("could not read project name and version from pyproject.toml")
    return name.group(1), version.group(1)


def _metadata(raw: bytes, artifact: str, expected_name: str, expected_version: str) -> None:
    message = email.parser.BytesParser().parsebytes(raw)
    normalized_name = re.sub(r"[-_.]+", "-", message.get("Name", "")).lower()
    if normalized_name != re.sub(r"[-_.]+", "-", expected_name).lower():
        _fail(f"{artifact} metadata has unexpected project name {message.get('Name')!r}")
    if message.get("Version") != expected_version:
        _fail(f"{artifact} metadata version is {message.get('Version')!r}, expected {expected_version}")


def _package_source_paths(root: Path) -> set[str]:
    package = root / "gdt_localizer"
    return {
        "gdt_localizer/" + path.relative_to(package).as_posix()
        for path in package.rglob("*.py")
        if path.is_file()
    }


def _wheel_files(
    wheel: Path, expected_name: str, expected_version: str, root: Path, dictionary_files: set[str]
) -> None:
    package_paths = _package_source_paths(root)
    data_paths = {f"gdt_localizer/{name}": root / name for name in dictionary_files}
    data_paths[CATALOG_FILE] = root / CATALOG_FILE
    data_paths["gdt_localizer/dictionaries/platform-sources.json"] = root / "dictionaries/platform-sources.json"
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        safe_paths = [_safe_member_path(name) for name in names]
        for name, source in data_paths.items():
            if not source.is_file():
                _fail(f"source tree is missing packaged data file {source}")
            if names.count(name) != 1 or archive.read(name) != source.read_bytes():
                _fail(f"wheel must contain exactly one matching copy of {name}")
        if not any(name.endswith((".dist-info/LICENSE", ".dist-info/licenses/LICENSE")) for name in names):
            _fail("wheel is missing LICENSE")
        module_files = {name for name in names if name.endswith(".py") and name.startswith("gdt_localizer/")}
        if module_files != package_paths:
            missing = sorted(package_paths - module_files)
            extra = sorted(module_files - package_paths)
            _fail(f"wheel package source mismatch; missing={missing}, extra={extra}")

        metadata_files = [name for name in names if name.endswith(".dist-info/METADATA")]
        entry_point_files = [name for name in names if name.endswith(".dist-info/entry_points.txt")]
        if len(metadata_files) != 1 or len(entry_point_files) != 1:
            _fail("wheel must contain one .dist-info/METADATA and entry_points.txt")
        _metadata(archive.read(metadata_files[0]), wheel.name, expected_name, expected_version)
        entry_points = archive.read(entry_point_files[0]).decode("utf-8")
        if not re.search(r"(?m)^gdt-localizer\s*=\s*gdt_localizer\.cli:main\s*$", entry_points):
            _fail("wheel is missing the gdt-localizer console entry point")

        for name, path in zip(names, safe_paths):
            if name.endswith("/") or name in data_paths:
                continue
            if path.parts[0] == "gdt_localizer" and path.suffix != ".py":
                _fail(f"unexpected non-source package data in wheel: {name}")
            if path.parts[0] == "gdt_localizer":
                continue
            if (
                len(path.parts) == 2
                and path.parts[0].endswith(".dist-info")
                and path.parts[1] in {"METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt", "LICENSE"}
            ):
                continue
            if (
                len(path.parts) == 3
                and path.parts[0].endswith(".dist-info")
                and path.parts[1:] == ("licenses", "LICENSE")
            ):
                continue
            _fail(f"unexpected file outside package and wheel metadata: {name}")


def _sdist_files(
    sdist: Path, expected_name: str, expected_version: str, root: Path, dictionary_files: set[str]
) -> None:
    expected_files = {
        *dictionary_files,
        CATALOG_FILE,
        "dictionaries/platform-sources.json",
        "README.md",
        "LICENSE",
        "pyproject.toml",
        "MANIFEST.in",
        ".github/workflows/tests.yml",
        ".github/workflows/desktop-release.yml",
        *[path.relative_to(root).as_posix() for path in (root / "docs").glob("*.md") if path.is_file()],
        *[path.relative_to(root).as_posix() for path in (root / "tests").rglob("*.py") if path.is_file()],
        *[path.relative_to(root).as_posix() for path in (root / "tools").rglob("*.py") if path.is_file()],
        *[path.relative_to(root).as_posix() for path in (root / "tools").rglob("*.cjs") if path.is_file()],
        *[path.relative_to(root).as_posix() for path in (root / "gdt_localizer").rglob("*.py") if path.is_file()],
    }
    with tarfile.open(sdist, "r:gz") as archive:
        files = [member for member in archive.getmembers() if member.isfile()]
        relative: dict[str, tarfile.TarInfo] = {}
        top_levels: set[str] = set()
        for member in files:
            path = _safe_member_path(member.name)
            if not path.parts:
                _fail(f"invalid source archive member: {member.name}")
            top_levels.add(path.parts[0])
            relative_path = PurePosixPath(*path.parts[1:]).as_posix()
            if relative_path in relative:
                _fail(f"duplicate source archive member: {relative_path}")
            relative[relative_path] = member

        if len(top_levels) != 1:
            _fail(f"sdist must contain one top-level directory, found {sorted(top_levels)}")
        for required in sorted(expected_files):
            if required not in relative:
                _fail(f"sdist is missing required source file {required}")
        for name in dictionary_files:
            extracted = archive.extractfile(relative[name])
            if extracted is None or extracted.read() != (root / name).read_bytes():
                _fail(f"sdist data mismatch for {name}")

        for relative_path, member in relative.items():
            parts = PurePosixPath(relative_path).parts
            if relative_path in expected_files or relative_path in {"PKG-INFO", "setup.cfg"}:
                continue
            if len(parts) == 2 and parts[0].endswith(".egg-info") and parts[1] in EGG_INFO_FILES:
                continue
            _fail(f"unexpected file in sdist: {relative_path}")

        metadata_member = relative.get("PKG-INFO")
        if metadata_member is None:
            _fail("sdist is missing PKG-INFO")
        extracted = archive.extractfile(metadata_member)
        if extracted is None:
            _fail("could not read sdist PKG-INFO")
        _metadata(extracted.read(), sdist.name, expected_name, expected_version)


def _smoke_install(wheel: Path, root: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="gdt-dist-verify-") as temporary:
        temp_root = Path(temporary).resolve()
        try:
            temp_root.relative_to(root.resolve())
        except ValueError:
            pass
        else:
            _fail(f"temporary installation directory is inside the source tree: {temp_root}")

        environment = temp_root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        windows = os.name == "nt"
        scripts = environment / ("Scripts" if windows else "bin")
        python = scripts / ("python.exe" if windows else "python")
        cli = scripts / ("gdt-localizer.exe" if windows else "gdt-localizer")
        subprocess.run(
            [str(python), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel.resolve())],
            cwd=temp_root,
            check=True,
        )
        if not cli.is_file():
            _fail(f"installed console command was not created: {cli}")
        for arguments in (["--help"], ["import-legacy", "--help"], ["export", "--help"]):
            result = subprocess.run(
                [str(cli), *arguments], cwd=temp_root, check=True, capture_output=True, text=True
            )
            if arguments[0] == "export" and "--package" not in result.stdout:
                _fail("installed export command is missing the --package option")

        import_code = """
import hashlib
import pathlib
import sys
import gdt_localizer
from gdt_localizer import core, gui
from gdt_localizer.release_catalog import all_release_targets
module = pathlib.Path(gdt_localizer.__file__).resolve()
assert pathlib.Path(sys.prefix).resolve() in module.parents, module
targets = all_release_targets()
assert len(targets) == 4, targets
for target in targets:
    path = gui.find_default_dictionary(
        target['version'], bundle_sha256=target['source_bundle_sha256'])
    assert path and module.parent in path.resolve().parents, path
    assert path.name == target['dictionary'], path
    assert hashlib.sha256(path.read_bytes()).hexdigest() == target['sha256'], path
    document = gui.DictionaryDocument.load(path)
    dictionary = core.load_dictionary(path)
    assert document.rules and dictionary.rules, path
    assert dictionary.source_version == target['version'], path
    assert dictionary.source_bundle_sha256 == target['source_bundle_sha256'], path
    assert all(rule.expected_matches for rule in dictionary.rules), path
    print(path)
"""
        subprocess.run([str(python), "-I", "-c", import_code], cwd=temp_root, check=True)
        app = temp_root / "resources" / "app"
        app.mkdir(parents=True)
        (app / "package.json").write_text('{"name":"desktop","version":"4.0.1"}', encoding="utf-8")
        for filename in ("main.js", "renderer.js"):
            (app / filename).write_text("const synthetic = true;", encoding="utf-8")
        result = subprocess.run(
            [str(cli), "preview", "--app", str(app)], cwd=temp_root, capture_output=True, text=True
        )
        if result.returncode != 1 or "pinned to a different GitHub Desktop bundle hash" not in result.stderr:
            _fail(f"installed CLI did not enforce the bundled dictionary lock: {result.stderr}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the built wheel and source archive.")
    parser.add_argument("dist", nargs="?", help="Directory containing the wheel and source archive (default: dist/).")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    dist = Path(args.dist).resolve() if args.dist else root / "dist"
    expected_name, expected_version = _project_metadata(root)
    distribution = re.sub(r"[-_.]+", "_", expected_name).lower()
    wheels = sorted(dist.glob(f"{distribution}-{expected_version}-*.whl"))
    sdists = sorted(dist.glob(f"{distribution}-{expected_version}.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        _fail(f"expected exactly one wheel and one .tar.gz sdist in {dist}; found {len(wheels)} and {len(sdists)}")

    if not _package_source_paths(root):
        _fail("no gdt_localizer Python source files found")
    dictionary_files = _dictionary_files(root)
    _wheel_files(wheels[0], expected_name, expected_version, root, dictionary_files)
    _sdist_files(sdists[0], expected_name, expected_version, root, dictionary_files)
    _smoke_install(wheels[0], root)
    print(f"Verified {wheels[0].name} and {sdists[0].name}; installed CLI smoke checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
