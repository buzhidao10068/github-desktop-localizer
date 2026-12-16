"""Reproduce the platform dictionaries from hash-pinned upstream packages.

Download the packages listed in dictionaries/platform-sources.json first.
Only exact matches of existing Windows rules are retained. This
script writes extracted and localized JS only into an ignored work directory.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gdt_localizer import core  # noqa: E402


SOURCES = [
    {
        "platform": "macos", "arch": "x64", "version": "4.0.0",
        "dictionary": "github-desktop-4.0.0-macos-x64.json",
        "upstream_url": "https://github.com/desktop/desktop/releases/download/release-4.0.0/GitHub.Desktop-x64.zip",
        "upstream_sha256": "b5341498fe6da0ecaed274bd8d4aae8e344893b9777e7f91dbc45e810458d31e",
        "upstream_format": "zip", "download_name": "macos-x64.zip",
        "app_prefix": "GitHub Desktop.app/Contents/Resources/app/",
    },
    {
        "platform": "macos", "arch": "arm64", "version": "4.0.0",
        "dictionary": "github-desktop-4.0.0-macos-arm64.json",
        "upstream_url": "https://github.com/desktop/desktop/releases/download/release-4.0.0/GitHub.Desktop-arm64.zip",
        "upstream_sha256": "75bb26d344a6a480e02a7d8336bb59bfc8464d89fc9999515215b06186dcd3fc",
        "upstream_format": "zip", "download_name": "macos-arm64.zip",
        "app_prefix": "GitHub Desktop.app/Contents/Resources/app/",
    },
    {
        "platform": "linux", "arch": "x64", "version": "3.4.13-linux1",
        "dictionary": "github-desktop-3.4.13-linux1-linux-x64.json",
        "upstream_url": "https://github.com/shiftkey/desktop/releases/download/release-3.4.13-linux1/GitHubDesktop-linux-amd64-3.4.13-linux1.deb",
        "upstream_sha256": "8b5577761c7900cac2896b5fbc1d88f5aea48b6ce771437262be2a66ab38d987",
        "upstream_format": "deb", "download_name": "linux-x64.deb",
        "app_prefix": "usr/lib/github-desktop/resources/app/",
    },
]


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        value = hashlib.file_digest(stream, "sha256") if hasattr(hashlib, "file_digest") else None
        if value is not None:
            return value.hexdigest()
        result = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
        return result.hexdigest()


def deb_data(path: Path) -> bytes:
    """Read a regular ar member without extracting untrusted paths."""
    with path.open("rb") as stream:
        if stream.read(8) != b"!<arch>\n":
            raise ValueError("Expected a Debian ar archive")
        while header := stream.read(60):
            if len(header) != 60 or header[-2:] != b"`\n":
                raise ValueError("Invalid ar member header")
            name = header[:16].decode("ascii").strip().rstrip("/")
            size = int(header[48:58].strip())
            data = stream.read(size)
            if len(data) != size:
                raise ValueError("Truncated ar member")
            if size % 2:
                stream.read(1)
            if name.startswith("data.tar"):
                return data
    raise ValueError("No data.tar member in Debian package")


def extract_app(package: Path, metadata: dict, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    wanted = {"package.json", *core.APP_FILES}
    if metadata["upstream_format"] == "zip":
        with zipfile.ZipFile(package) as archive:
            for name in wanted:
                raw = archive.read(metadata["app_prefix"] + name)
                (destination / name).write_bytes(raw)
    else:
        with tarfile.open(fileobj=io.BytesIO(deb_data(package)), mode="r:*") as archive:
            for member in archive:
                name = member.name.removeprefix("./")
                if name.startswith(metadata["app_prefix"]) and name[len(metadata["app_prefix"]):] in wanted:
                    if not member.isfile():
                        raise ValueError(f"Refusing non-regular file {name}")
                    source = archive.extractfile(member)
                    assert source is not None
                    (destination / Path(name).name).write_bytes(source.read())
    if any(not (destination / name).is_file() for name in wanted):
        raise ValueError(f"Missing application files under {metadata['app_prefix']}")


def derive(metadata: dict, downloads: Path, work: Path, base: dict) -> dict:
    source = copy.deepcopy(metadata)
    package = downloads / source["download_name"]
    if digest(package) != source["upstream_sha256"]:
        raise ValueError(f"Upstream package digest mismatch: {package}")
    label = source["platform"] + "-" + source["arch"]
    app = work / label / "resources" / "app"
    extract_app(package, source, app)
    package_info = json.loads((app / "package.json").read_text(encoding="utf-8-sig"))
    expected_name = "github-desktop" if source["platform"] == "linux" else "desktop"
    if package_info.get("name") != expected_name:
        raise ValueError("Unexpected upstream application package name")
    originals = {name: (app / name).read_bytes() for name in core.APP_FILES}
    snapshot = core.AppSnapshot(
        app, app.parents[1], package_info["version"], originals,
        {name: 0o644 for name in core.APP_FILES},
        {name: core.sha256(raw) for name, raw in originals.items()},
        core._bundle_hash(package_info["version"], originals),
    )
    if snapshot.version != source["version"]:
        raise ValueError(f"Upstream version mismatch: {snapshot.version}")
    texts = {name: snapshot.originals[name].decode("utf-8-sig") for name in core.APP_FILES}
    dictionary = copy.deepcopy(base)
    dictionary.update(
        source_version=snapshot.version, source_bundle_sha256=snapshot.bundle_hash,
        platform=source["platform"], architecture=source["arch"],
        derived_from="github-desktop-4.0.0.json",
    )
    retained = []
    for rule in base["rules"]:
        count = texts[rule["file"]].count(rule["source"])
        if count:
            candidate = copy.deepcopy(rule)
            candidate["expected_matches"] = count
            retained.append(candidate)
    dictionary["rules"] = retained
    path = ROOT / "dictionaries" / "zh-CN" / source["dictionary"]
    path.write_bytes((json.dumps(dictionary, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    parsed = core.load_dictionary(path)
    outputs, results, warnings = core._apply_rules(snapshot, parsed)
    if warnings:
        raise ValueError(warnings)
    output_dir = work / label / "localized"
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, raw in outputs.items():
        localized = output_dir / name
        localized.write_bytes(raw)
        subprocess.run(["node", "--check", str(app / name)], check=True)
        subprocess.run(["node", "--check", str(localized)], check=True)
    source.update(
        sha256=digest(path), source_bundle_sha256=snapshot.bundle_hash,
        rules=len(retained), total_rule_hits=sum(item["actual_matches"] for item in results),
        file_hashes={name: {"original": snapshot.hashes[name], "localized": core.sha256(outputs[name])} for name in core.APP_FILES},
    )
    return source


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, default=ROOT / ".local" / "platform-downloads")
    parser.add_argument("--work", type=Path, default=ROOT / ".local" / "platform-dictionaries")
    args = parser.parse_args()
    base = json.loads((ROOT / "dictionaries" / "zh-CN" / "github-desktop-4.0.0.json").read_text(encoding="utf-8-sig"))
    results = [derive(source, args.downloads, args.work, base) for source in SOURCES]
    output = ROOT / "dictionaries" / "platform-sources.json"
    output.write_bytes((json.dumps({"schema_version": 1, "sources": results}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
