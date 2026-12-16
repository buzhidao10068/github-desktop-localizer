"""Prepare user-owned application copies without changing system installations.

macOS resources are sealed by a code signature.  Only the managed local copy is
re-signed, using an ad-hoc identity; this is not Developer ID signing or
notarization and does not change any Gatekeeper setting.  Linux copies use the
normal Chromium user-namespace sandbox, never an implicit ``--no-sandbox``.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import core


_MARKER = "localizer-install.json"
_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class PreparedInstall:
    source_app_dir: Path
    app_dir: Path
    application_root: Path
    system: str
    created: bool = False
    launcher_path: Path | None = None
    state: str = "prepared"


def managed_root(*, system: str | None = None, home: Path | None = None) -> Path:
    """The sole tree in which this module may copy or re-sign an application."""
    system = system or platform.system()
    home = Path(home) if home is not None else Path.home()
    if system == "Darwin":
        return home / "Applications" / "GitHub Desktop Localized"
    return home / ".local" / "share" / "github-desktop-localizer" / "apps"


def _assert_no_links(path: Path) -> None:
    for candidate in (path, *path.parents):
        if core._path_is_link(candidate) and not core._is_macos_system_path_alias(candidate):
            raise core.LocalizerError(f"Refusing a symbolic-link managed location: {candidate}")


def _application_root(app_dir: Path, system: str) -> Path:
    if system == "Darwin":
        candidate = app_dir.parent.parent.parent
        if app_dir.parent.parent.name != "Contents" or candidate.suffix != ".app":
            raise core.LocalizerError("Choose the installed GitHub Desktop.app on macOS.")
        return candidate
    return app_dir.parent.parent


def _slug(version: str, bundle_hash: str) -> str:
    return f"{version}-{bundle_hash[:16]}"


def _read_marker(container: Path) -> dict[str, Any]:
    marker = container / _MARKER
    if marker.is_symlink() or not marker.is_file():
        raise core.LocalizerError(f"The local application copy has no valid manifest: {container}")
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise core.LocalizerError(f"Cannot read local application manifest: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != _SCHEMA_VERSION
        or data.get("system") not in {"Darwin", "Linux"}
        or not isinstance(data.get("source_version"), str)
        or not core.VERSION_RE.fullmatch(data["source_version"])
        or not isinstance(data.get("source_bundle_sha256"), str)
        or not core._SHA256_RE.fullmatch(data["source_bundle_sha256"])
        or not isinstance(data.get("source_app_dir"), str)
        or not Path(data["source_app_dir"]).is_absolute()
        or data.get("state") not in {"prepared", "needs-finalize", "ready"}
    ):
        raise core.LocalizerError(f"Invalid local application manifest: {marker}")
    if container.name != _slug(data["source_version"], data["source_bundle_sha256"]):
        raise core.LocalizerError(f"Local application manifest does not match its directory: {marker}")
    return data


def _write_marker(container: Path, data: dict[str, Any]) -> None:
    _assert_no_links(container)
    marker = container / _MARKER
    if marker.is_symlink():
        raise core.LocalizerError(f"Refusing a symbolic-link manifest: {marker}")
    temporary: Path | None = None
    try:
        fd, name = tempfile.mkstemp(prefix=".manifest-", suffix=".json", dir=container)
        temporary = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, marker)
        temporary = None
    except OSError as exc:
        raise core.LocalizerError(f"Cannot save local application manifest: {exc}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _launcher_path(container: Path, *, home: Path) -> Path:
    return home / ".local" / "share" / "applications" / f"github-desktop-localized-{container.name}.desktop"


def prepared_install(
    app_value: str | Path, *, system: str | None = None, home: Path | None = None
) -> PreparedInstall | None:
    """Recognize only a validated copy under this user's managed application tree."""
    system = system or platform.system()
    if system not in {"Darwin", "Linux"}:
        return None
    app_dir = core.normalize_app_dir(app_value)
    application_root = _application_root(app_dir, system)
    container = application_root.parent
    base = managed_root(system=system, home=home)
    try:
        inside = container.resolve(strict=True).parent == base.resolve(strict=False)
    except (OSError, RuntimeError):
        inside = False
    if not inside:
        return None
    _assert_no_links(container)
    _assert_no_links(application_root)
    data = _read_marker(container)
    expected_name = "GitHub Desktop.app" if system == "Darwin" else "GitHubDesktop"
    if data["system"] != system or application_root.name != expected_name:
        raise core.LocalizerError("The local application copy does not match this platform.")
    snapshot = core.read_snapshot(app_dir)
    if snapshot.version != data["source_version"]:
        raise core.LocalizerError("The local application copy was updated; select its new original installation.")
    return PreparedInstall(
        source_app_dir=Path(data["source_app_dir"]),
        app_dir=app_dir,
        application_root=application_root,
        system=system,
        launcher_path=_launcher_path(container, home=Path(home) if home is not None else Path.home()) if system == "Linux" else application_root,
        state=data["state"],
    )


def _inspect_copy_tree(source: Path) -> int:
    """Do not let preserved links write or launch files outside the copied tree."""
    size = 0
    canonical = source.resolve(strict=True)
    for directory, directories, filenames in os.walk(source, followlinks=False):
        for name in [*directories, *filenames]:
            entry = Path(directory) / name
            info = entry.lstat()
            if stat.S_ISLNK(info.st_mode):
                target = os.readlink(entry)
                if Path(target).is_absolute():
                    raise core.LocalizerError(f"Cannot copy an application containing an absolute symbolic link: {entry}")
                try:
                    entry.resolve(strict=False).relative_to(canonical)
                except (ValueError, OSError, RuntimeError) as exc:
                    raise core.LocalizerError(f"Application symbolic link leaves its installation: {entry}") from exc
            elif stat.S_ISREG(info.st_mode):
                size += info.st_size
            elif not stat.S_ISDIR(info.st_mode):
                raise core.LocalizerError(f"Cannot copy a special application file: {entry}")
    return size


def _make_copy_writable(root: Path) -> None:
    for directory, directories, filenames in os.walk(root, followlinks=False):
        for path in [Path(directory), *(Path(directory) / name for name in filenames)]:
            if path.is_symlink():
                continue
            info = path.stat()
            # A user-owned copy must not inherit setuid/setgid bits from a system installation.
            path.chmod((stat.S_IMODE(info.st_mode) | stat.S_IWUSR) & ~(stat.S_ISUID | stat.S_ISGID))


def prepare_install(
    app_value: str | Path, *, system: str | None = None, home: Path | None = None
) -> PreparedInstall:
    """Copy macOS/Linux installs once; never overwrite an existing localized copy.

    A version/bundle-specific copy remains discoverable for restore even after
    localization changes its JS hashes.  A source update gets a separate copy.
    """
    system = system or platform.system()
    snapshot = core.read_snapshot(app_value)
    if system not in {"Darwin", "Linux"}:
        return PreparedInstall(snapshot.app_dir, snapshot.app_dir, snapshot.install_root, system, state="ready")
    existing = prepared_install(snapshot.app_dir, system=system, home=home)
    if existing is not None:
        return existing
    source = _application_root(snapshot.app_dir, system)
    _assert_no_links(source)
    core._assert_app_stopped(snapshot.app_dir)
    base = managed_root(system=system, home=home)
    _assert_no_links(base)
    container = base / _slug(snapshot.version, snapshot.bundle_hash)
    application_name = "GitHub Desktop.app" if system == "Darwin" else "GitHubDesktop"
    target = container / application_name
    if container.exists():
        existing = prepared_install(target, system=system, home=home)
        if existing is None:
            raise core.LocalizerError(f"Refusing to overwrite an unrecognized application copy: {container}")
        data = _read_marker(container)
        if data["source_bundle_sha256"] != snapshot.bundle_hash:
            raise core.LocalizerError("Existing application copy has a different source; no files were changed.")
        return existing
    staged: Path | None = None
    try:
        required_bytes = _inspect_copy_tree(source)
        base.mkdir(parents=True, exist_ok=True)
        _assert_no_links(base)
        if shutil.disk_usage(base).free < required_bytes + 64 * 1024 * 1024:
            raise core.LocalizerError("There is not enough free disk space for a separate GitHub Desktop copy.")
        staged = Path(tempfile.mkdtemp(prefix=".preparing-", dir=base))
        staged_application = staged / application_name
        shutil.copytree(source, staged_application, symlinks=True)
        _inspect_copy_tree(staged_application)
        _make_copy_writable(staged_application)
        copied = core.read_snapshot(staged_application)
        current_source = core.read_snapshot(snapshot.app_dir)
        if copied.version != snapshot.version or copied.bundle_hash != snapshot.bundle_hash or current_source.bundle_hash != snapshot.bundle_hash:
            raise core.LocalizerError("The source changed during copying. No installation files were modified; retry after closing GitHub Desktop.")
        marker = {
            "schema_version": _SCHEMA_VERSION,
            "system": system,
            "source_app_dir": str(snapshot.app_dir),
            "source_version": snapshot.version,
            "source_bundle_sha256": snapshot.bundle_hash,
            "state": "prepared",
        }
        # The final version-specific directory is never replaced or merged.
        _write_marker(staged, marker)
        if container.exists():
            raise core.LocalizerError("Another local copy was created concurrently. Please refresh and select it.")
        staged.rename(container)
        staged = None
        prepared = prepared_install(target, system=system, home=home)
        assert prepared is not None
        return PreparedInstall(
            prepared.source_app_dir, prepared.app_dir, prepared.application_root, prepared.system,
            created=True, launcher_path=prepared.launcher_path, state=prepared.state,
        )
    except core.LocalizerError:
        raise
    except (OSError, shutil.Error) as exc:
        raise core.LocalizerError(f"Could not prepare a local GitHub Desktop copy; the original is unchanged: {exc}") from exc
    finally:
        if staged is not None:
            # Only this call's mkdtemp output inside the checked managed root may be removed.
            if staged.resolve(strict=False).parent == base.resolve(strict=False) and staged.name.startswith(".preparing-"):
                shutil.rmtree(staged, ignore_errors=True)


def _desktop_argument(value: str) -> str:
    if any(character in value for character in "\r\n\x00="):
        raise core.LocalizerError("This application path cannot be represented in a desktop launcher.")
    # Exec quoting is separate from the desktop file's string-value escaping.
    quoted = value.replace("%", "%%")
    for character in ("\\", '"', "`", "$"):
        quoted = quoted.replace(character, "\\" + character)
    return '"' + quoted.replace("\\", "\\\\") + '"'


def _linux_executable(root: Path) -> Path:
    for name in ("github-desktop", "GitHubDesktop", "githubdesktop"):
        candidate = root / name
        if candidate.is_file() and not candidate.is_symlink() and os.access(candidate, os.X_OK):
            return candidate
    raise core.LocalizerError(f"Cannot find an executable GitHub Desktop in {root}.")


def _write_linux_launcher(prepared: PreparedInstall) -> None:
    executable = _linux_executable(prepared.application_root)
    assert prepared.launcher_path is not None
    path = prepared.launcher_path
    _assert_no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _assert_no_links(path.parent)
    contents = (
        "[Desktop Entry]\nType=Application\nVersion=1.0\n"
        "Name=GitHub Desktop (中文副本)\nComment=User-owned localized GitHub Desktop copy\n"
        f"Exec={_desktop_argument(str(executable))} %U\n"
        "Terminal=false\nCategories=Development;RevisionControl;\n"
        "StartupWMClass=GitHub Desktop\n"
    )
    core._atomic_replace(path, contents.encode("utf-8"), 0o644)


def finalize_install(
    app_value: str | Path, *, system: str | None = None, home: Path | None = None
) -> PreparedInstall | None:
    """Make a managed copy launchable after apply *or restore*.

    A failure leaves ``needs-finalize`` recorded, retaining the JS backup and
    refusing our launch action until finalization is retried successfully.
    """
    system = system or platform.system()
    if system not in {"Darwin", "Linux"}:
        return None
    prepared = prepared_install(app_value, system=system, home=home)
    if prepared is None:
        raise core.LocalizerError("Select a prepared user copy before applying changes on this platform.")
    container = prepared.application_root.parent
    data = _read_marker(container)
    data["state"] = "needs-finalize"
    _write_marker(container, data)
    core._assert_app_stopped(prepared.app_dir)
    _inspect_copy_tree(prepared.application_root)
    try:
        if system == "Darwin":
            # Nested binaries are unchanged.  Re-sign the outer resource seal only,
            # retaining the original executable's entitlements and hardened flags.
            subprocess.run(
                ["/usr/bin/codesign", "--force", "--sign", "-", "--preserve-metadata=entitlements,flags", "--timestamp=none", str(prepared.application_root)],
                check=True, capture_output=True, text=True, timeout=180,
            )
            subprocess.run(
                ["/usr/bin/codesign", "--verify", "--deep", "--strict", "--verbose=2", str(prepared.application_root)],
                check=True, capture_output=True, text=True, timeout=180,
            )
        else:
            _write_linux_launcher(prepared)
    except (OSError, subprocess.SubprocessError) as exc:
        details = getattr(exc, "stderr", None) or str(exc)
        raise core.LocalizerError(
            "The copied files are retained, but preparing application startup failed. "
            "Do not launch this copy yet; retry finalization or restore its backup. "
            f"Original installation is unchanged. Details: {details}"
        ) from exc
    data["state"] = "ready"
    data["finalized_bundle_sha256"] = core.read_snapshot(prepared.app_dir).bundle_hash
    _write_marker(container, data)
    return prepared_install(prepared.app_dir, system=system, home=home)


def launch_install(
    app_value: str | Path, *, system: str | None = None, home: Path | None = None
) -> None:
    """Launch the exact verified user copy, without shell or sandbox switches."""
    system = system or platform.system()
    snapshot = core.read_snapshot(app_value)
    if system in {"Darwin", "Linux"}:
        prepared = prepared_install(snapshot.app_dir, system=system, home=home)
        if prepared is None:
            raise core.LocalizerError("Select the prepared localized copy to launch it.")
        data = _read_marker(prepared.application_root.parent)
        if data["state"] != "ready" or data.get("finalized_bundle_sha256") != snapshot.bundle_hash:
            raise core.LocalizerError("This application copy needs startup preparation. Retry finalization before launching.")
        command = ["/usr/bin/open", "-n", str(prepared.application_root)] if system == "Darwin" else [str(_linux_executable(prepared.application_root))]
        cwd = prepared.application_root.parent
    else:
        executable = snapshot.app_dir.parent.parent / "GitHubDesktop.exe"
        if not executable.is_file() or executable.is_symlink():
            raise core.LocalizerError(f"Cannot find GitHubDesktop.exe: {executable}")
        command = [str(executable)]
        cwd = executable.parent
    try:
        subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        raise core.LocalizerError(f"Cannot launch GitHub Desktop: {exc}") from exc


def discover_prepared_installs(
    *, system: str | None = None, home: Path | None = None
) -> list[dict[str, str]]:
    """Include unfinished copies, so backups stay reachable after signing errors."""
    system = system or platform.system()
    if system not in {"Darwin", "Linux"}:
        return []
    base = managed_root(system=system, home=home)
    _assert_no_links(base)
    if not base.is_dir():
        return []
    name = "GitHub Desktop.app" if system == "Darwin" else "GitHubDesktop"
    results: list[dict[str, str]] = []
    for container in sorted(base.iterdir(), key=lambda entry: entry.name, reverse=True):
        if container.name.startswith(".") or container.is_symlink() or not container.is_dir():
            continue
        try:
            prepared = prepared_install(container / name, system=system, home=home)
            if prepared is None:
                continue
            snapshot = core.read_snapshot(prepared.app_dir)
        except (core.LocalizerError, OSError):
            continue
        results.append({
            "path": str(prepared.app_dir), "version": snapshot.version,
            "bundle_sha256": snapshot.bundle_hash, "prepared": "true", "state": prepared.state,
        })
    return results
