"""Chinese desktop interface and state controller for GitHub Desktop Localizer.

The GUI is a separate interface over :mod:`gdt_localizer.core`; it does not
contain recovered code from the former WPF application.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import queue
import sys
import tempfile
import threading
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable

from . import core
from . import platform_support
from .core import find_default_dictionary
from .release_catalog import release_targets


_RULE_FILES = core.APP_FILES
_RULE_FIELDS = {"id", "file", "source", "replacement", "expected_matches", "group"}
MAX_DIFF_CHARS = 40_000
TRIAL_VERSION = "4.0.0"
TRIAL_SHA256 = "651e771414a3b6f2da4ecdc30fe2c275b4527e95914d4a2fb4dce6791850c38d"


class DictionaryDocument:
    """Editable JSON dictionary that keeps unknown metadata and rule fields."""

    def __init__(self, data: dict[str, Any], path: Path | None = None) -> None:
        self._data = copy.deepcopy(data)
        self.path = path
        self._saved_data: dict[str, Any] | None = copy.deepcopy(data) if path else None
        self._loaded_sha256: str | None = None
        if path is not None:
            try:
                self._loaded_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError as exc:
                raise core.LocalizerError(f"Cannot read dictionary {path}: {exc}") from exc

    @classmethod
    def load(cls, path: str | Path) -> "DictionaryDocument":
        dictionary_path = Path(path).expanduser()
        try:
            raw = dictionary_path.read_bytes()
            data = json.loads(raw.decode("utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise core.LocalizerError(f"Cannot read valid UTF-8 JSON from {dictionary_path}: {exc}") from exc
        if not isinstance(data, dict):
            raise core.LocalizerError(f"Expected a JSON object in {dictionary_path}.")
        # Reuse the core's full schema checks while retaining fields it does not
        # interpret (for example language, attribution, and custom rule notes).
        core.load_dictionary(dictionary_path)
        return cls(data, dictionary_path.resolve())

    @classmethod
    def new(cls, version: str, source_bundle_sha256: str | None = None) -> "DictionaryDocument":
        if not core.VERSION_RE.fullmatch(version):
            raise core.LocalizerError("Enter a valid GitHub Desktop version before creating a dictionary.")
        if source_bundle_sha256 is not None and not core._SHA256_RE.fullmatch(source_bundle_sha256):
            raise core.LocalizerError("The selected app bundle hash is invalid.")
        data: dict[str, Any] = {
            "schema_version": 1,
            "target_app": "GitHub Desktop",
            "source_version": version,
            "language": "zh-CN",
            "translation_notice": "Community-authored translation; review source and license before sharing.",
            "rules": [
                {
                    "id": "example-rule",
                    "file": "renderer.js",
                    "source": "Example source text",
                    "replacement": "示例译文",
                    "expected_matches": 1,
                    "group": "示例规则：请替换为实际词条",
                }
            ],
        }
        if source_bundle_sha256:
            data["source_bundle_sha256"] = source_bundle_sha256.casefold()
        return cls(data)

    @property
    def source_version(self) -> str:
        return str(self._data.get("source_version", ""))

    @property
    def source_bundle_sha256(self) -> str | None:
        value = self._data.get("source_bundle_sha256")
        return value if isinstance(value, str) else None

    @property
    def dirty(self) -> bool:
        return self._saved_data is None or self._data != self._saved_data

    @property
    def rules(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._data.get("rules", []))

    def to_bytes(self) -> bytes:
        return (json.dumps(self._data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    def _find_rule(self, rule_id: str) -> tuple[int, dict[str, Any]]:
        for index, rule in enumerate(self._data.get("rules", [])):
            if rule.get("id") == rule_id:
                return index, rule
        raise core.LocalizerError(f"Rule not found: {rule_id}")

    @staticmethod
    def _check_rule_fields(rule: dict[str, Any]) -> None:
        rule_id = rule.get("id")
        file = rule.get("file")
        source = rule.get("source")
        replacement = rule.get("replacement")
        expected = rule.get("expected_matches")
        group = rule.get("group", "")
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise core.LocalizerError("Rule id cannot be empty.")
        if file not in _RULE_FILES:
            raise core.LocalizerError("Choose main.js or renderer.js for this rule.")
        if not isinstance(source, str) or not source:
            raise core.LocalizerError("Source text cannot be empty.")
        if not isinstance(replacement, str) or not replacement:
            raise core.LocalizerError("Replacement text cannot be empty.")
        if source == replacement:
            raise core.LocalizerError("Source and replacement text must be different.")
        if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
            raise core.LocalizerError("Expected matches must be a positive whole number.")
        if not isinstance(group, str):
            raise core.LocalizerError("Rule group must be text.")

    def add_rule(self, rule: dict[str, Any]) -> None:
        if not isinstance(rule, dict):
            raise core.LocalizerError("Rule must be a JSON object.")
        candidate = {key: copy.deepcopy(rule[key]) for key in _RULE_FIELDS if key in rule}
        self._check_rule_fields(candidate)
        rules = self._data.setdefault("rules", [])
        if any(item.get("id") == candidate["id"] for item in rules):
            raise core.LocalizerError(f"Duplicate rule id: {candidate['id']}")
        if any(item.get("file") == candidate["file"] and item.get("source") == candidate["source"] for item in rules):
            raise core.LocalizerError(f"Duplicate source string for {candidate['file']}.")
        rules.append(candidate)

    def update_rule(self, rule_id: str, changes: dict[str, Any]) -> None:
        if set(changes) - _RULE_FIELDS:
            raise core.LocalizerError("Only the visible dictionary rule fields can be edited.")
        index, original = self._find_rule(rule_id)
        updated = copy.deepcopy(original)
        updated.update(copy.deepcopy(changes))
        self._check_rule_fields(updated)
        for other_index, other in enumerate(self._data["rules"]):
            if other_index == index:
                continue
            if other.get("id") == updated["id"]:
                raise core.LocalizerError(f"Duplicate rule id: {updated['id']}")
            if other.get("file") == updated["file"] and other.get("source") == updated["source"]:
                raise core.LocalizerError(f"Duplicate source string for {updated['file']}.")
        self._data["rules"][index] = updated

    def delete_rule(self, rule_id: str) -> None:
        index, _ = self._find_rule(rule_id)
        del self._data["rules"][index]

    def reload(self) -> None:
        if self.path is None:
            raise core.LocalizerError("This new dictionary has not been saved yet.")
        replacement = self.load(self.path)
        self._data = replacement._data
        self._saved_data = replacement._saved_data
        self._loaded_sha256 = replacement._loaded_sha256

    def save(self, path: str | Path | None = None, *, overwrite: bool = False) -> Path:
        destination = Path(path).expanduser() if path is not None else self.path
        if destination is None:
            raise core.LocalizerError("Choose a path to save this dictionary.")
        if destination.is_symlink():
            raise core.LocalizerError(f"Refusing to replace a symbolic-link dictionary: {destination}")
        destination = destination.resolve(strict=False)
        same_path = self.path is not None and destination == self.path.resolve(strict=False)
        if same_path:
            if not destination.is_file():
                raise core.LocalizerError("The dictionary file was removed after it was opened; reload or save as another file.")
            try:
                current_hash = hashlib.sha256(destination.read_bytes()).hexdigest()
            except OSError as exc:
                raise core.LocalizerError(f"Cannot verify the current dictionary file: {exc}") from exc
            if current_hash != self._loaded_sha256:
                raise core.LocalizerError("The dictionary changed on disk after it was opened. Reload before saving.")
        elif destination.exists() and not overwrite:
            raise core.LocalizerError(f"Refusing to overwrite existing dictionary: {destination}")

        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            descriptor, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
            temporary = Path(temporary_name)
            with os.fdopen(descriptor, "wb") as stream:
                encoded = self.to_bytes()
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            core.load_dictionary(temporary)
            if destination.exists() and not same_path and not overwrite:
                raise core.LocalizerError(f"Refusing to overwrite existing dictionary: {destination}")
            os.replace(temporary, destination)
            temporary = None
        except core.LocalizerError:
            raise
        except OSError as exc:
            raise core.LocalizerError(f"Could not save dictionary {destination}: {exc}") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

        self.path = destination
        self._saved_data = copy.deepcopy(self._data)
        self._loaded_sha256 = hashlib.sha256(destination.read_bytes()).hexdigest()
        return destination


@dataclass(frozen=True)
class PreviewRequest:
    token: int
    revision: int
    app_dir: Path
    dictionary_path: Path


@dataclass(frozen=True)
class ApplyRequest:
    token: int
    revision: int
    app_dir: Path
    dictionary_path: Path
    backup_dir: Path | None
    bundle_sha256: str
    dictionary_sha256: str


@dataclass(frozen=True)
class RestoreRequest:
    token: int
    revision: int
    app_dir: Path
    backup_id: str
    backup_dir: Path | None


class LocalizerController:
    """Tk-independent state and freshness checks for the desktop workflow."""

    def __init__(
        self,
        *,
        backup_dir: str | Path | None = None,
        dictionaries_dir: str | Path | None = None,
        release_dir: Path | None = None,
        release_platform: str | None = None,
        release_arch: str | None = None,
    ) -> None:
        self.app_dir: Path | None = None
        self.app_version: str | None = None
        self.app_bundle_sha256: str | None = None
        self.dictionary: DictionaryDocument | None = None
        self.backup_dir = Path(backup_dir).expanduser() if backup_dir is not None else None
        self.dictionaries_dir = Path(dictionaries_dir).expanduser() if dictionaries_dir is not None else None
        self.release_dir = release_dir
        self.release_targets = release_targets(release_platform, release_arch) if release_dir is not None else []
        self.preview_result: dict[str, Any] | None = None
        self.preview_error: Exception | None = None
        self.last_action: dict[str, Any] | None = None
        self.last_error: Exception | None = None
        self._revision = 0
        self._token = 0
        self._preview_revision: int | None = None
        self._lock = threading.RLock()

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def dictionary_path(self) -> Path | None:
        return self.dictionary.path if self.dictionary else None

    @property
    def dictionary_mismatch_reason(self) -> str | None:
        """Explain why the open dictionary does not target the selected install."""
        if self.release_dir is not None:
            versions = {target["version"] for target in self.release_targets}
            if self.app_version and self.app_version not in versions:
                supported = "、".join(sorted(versions)) or "本次发布列出的构建"
                return f"检测到 GitHub Desktop {self.app_version}。此程序仅支持 {supported}，请重新选择安装目录。"
            if not self.dictionary:
                return "请点“打开…”选择本次发布的 JSON 词典。恢复备份无需词典。"
            if (not any(target["sha256"] == self.dictionary._loaded_sha256
                        and target["source_bundle_sha256"] == self.dictionary.source_bundle_sha256
                        and target["version"] == self.dictionary.source_version
                        for target in self.release_targets)):
                return "词典摘要不匹配。请重新下载并打开本次发布的原始 JSON。"
            if self.app_bundle_sha256 and self.dictionary.source_bundle_sha256 != self.app_bundle_sha256:
                return "应用文件摘要不匹配，已停止预览。如已应用中文，请在“备份与恢复”中还原。"
        if not self.dictionary or not self.app_version or not self.app_bundle_sha256:
            return None
        dictionary_version = self.dictionary.source_version.strip()
        if dictionary_version != self.app_version:
            return (
                f"Dictionary is for GitHub Desktop {dictionary_version}, but the selected installation "
                f"is {self.app_version}."
            )
        dictionary_bundle = self.dictionary.source_bundle_sha256
        if dictionary_bundle is not None and dictionary_bundle.casefold() != self.app_bundle_sha256.casefold():
            return "Dictionary is pinned to a different GitHub Desktop app bundle."
        return None

    @property
    def dictionary_matches_install(self) -> bool:
        return bool(
            self.app_dir
            and self.app_version
            and self.app_bundle_sha256
            and self.dictionary
            and self.dictionary_mismatch_reason is None
        )

    @property
    def can_preview(self) -> bool:
        return bool(
            self.app_dir
            and self.dictionary
            and self.dictionary.path
            and not self.dictionary.dirty
            and self.dictionary_matches_install
        )

    @property
    def can_apply(self) -> bool:
        result = self.preview_result
        return bool(
            result
            and self._preview_revision == self._revision
            and self.app_dir
            and self.dictionary
            and self.dictionary.path
            and not self.dictionary.dirty
            and self.dictionary_matches_install
            and result.get("bundle_sha256") == self.app_bundle_sha256
            and (self.release_dir is None or any(result.get("dictionary_sha256") == target["sha256"]
                                                 for target in self.release_targets))
            and all(rule.get("matches_expected") for rule in result.get("rules", []))
            and bool(result.get("rules"))
            and not result.get("warnings")
            and result.get("total_rule_hits", 0) > 0
        )

    def _changed(self) -> None:
        with self._lock:
            self._revision += 1
            self._token += 1
            self.preview_result = None
            self.preview_error = None
            self._preview_revision = None

    def select_install(self, app_value: str | Path, *, load_default: bool = True) -> dict[str, Any]:
        snapshot = core.read_snapshot(app_value)
        if self.dictionary and self.dictionary.dirty and self.dictionary.source_version != snapshot.version:
            raise core.LocalizerError("Save or discard the edited dictionary before selecting a different app version.")
        changed_install = (
            self.app_dir != snapshot.app_dir
            or self.app_version != snapshot.version
            or self.app_bundle_sha256 != snapshot.bundle_hash
        )
        self.app_dir = snapshot.app_dir
        self.app_version = snapshot.version
        self.app_bundle_sha256 = snapshot.bundle_hash
        if changed_install:
            self._changed()
        if load_default and (
            self.dictionary is None
            or self.dictionary.source_version != snapshot.version
            or (not self.dictionary.dirty and self.dictionary.source_bundle_sha256 != snapshot.bundle_hash)
        ):
            if self.release_dir is None:
                default_path = find_default_dictionary(snapshot.version, self.dictionaries_dir, bundle_sha256=snapshot.bundle_hash)
            else:
                targets = sorted(
                    (target for target in self.release_targets if target["version"] == snapshot.version),
                    key=lambda target: target["source_bundle_sha256"] != snapshot.bundle_hash,
                )
                roots = [self.release_dir / "dictionaries" / "zh-CN", self.release_dir]
                if hasattr(sys, "_MEIPASS"):
                    roots.append(Path(sys._MEIPASS) / "dictionaries" / "zh-CN")
                candidates = (root / target["dictionary"] for target in targets for root in roots)
                default_path = next((path for path in candidates if path.is_file() and not path.is_symlink()), None)
            if default_path is not None:
                self.dictionary = DictionaryDocument.load(default_path)
                self._changed()
            elif self.dictionary is None:
                self._changed()
        return {
            "path": str(snapshot.app_dir),
            "version": snapshot.version,
            "bundle_sha256": snapshot.bundle_hash,
        }

    def open_dictionary(self, path: str | Path, *, discard_dirty: bool = False) -> DictionaryDocument:
        if self.dictionary and self.dictionary.dirty and not discard_dirty:
            raise core.LocalizerError("Save or discard the current dictionary before opening another.")
        self.dictionary = DictionaryDocument.load(path)
        self._changed()
        return self.dictionary

    def new_dictionary(self, *, discard_dirty: bool = False) -> DictionaryDocument:
        if not self.app_dir or not self.app_version or not self.app_bundle_sha256:
            raise core.LocalizerError("Select a GitHub Desktop installation before creating a dictionary.")
        if self.dictionary and self.dictionary.dirty and not discard_dirty:
            raise core.LocalizerError("Save or discard the current dictionary before creating another.")
        self.dictionary = DictionaryDocument.new(self.app_version, self.app_bundle_sha256)
        self._changed()
        return self.dictionary

    def save_dictionary(self, path: str | Path | None = None, *, overwrite: bool = False) -> Path:
        if not self.dictionary:
            raise core.LocalizerError("Open or create a dictionary first.")
        destination = self.dictionary.save(path, overwrite=overwrite)
        self._changed()
        return destination

    def reload_dictionary(self) -> None:
        if not self.dictionary:
            raise core.LocalizerError("Open a dictionary first.")
        self.dictionary.reload()
        self._changed()

    def add_rule(self, rule: dict[str, Any]) -> None:
        if not self.dictionary:
            raise core.LocalizerError("Open or create a dictionary first.")
        self.dictionary.add_rule(rule)
        self._changed()

    def update_rule(self, rule_id: str, changes: dict[str, Any]) -> None:
        if not self.dictionary:
            raise core.LocalizerError("Open or create a dictionary first.")
        self.dictionary.update_rule(rule_id, changes)
        self._changed()

    def delete_rule(self, rule_id: str) -> None:
        if not self.dictionary:
            raise core.LocalizerError("Open or create a dictionary first.")
        self.dictionary.delete_rule(rule_id)
        self._changed()

    def begin_preview(self) -> PreviewRequest:
        mismatch_reason = self.dictionary_mismatch_reason
        if mismatch_reason:
            raise core.LocalizerError(
                f"{mismatch_reason} Open, import, or create a dictionary for the selected installation."
            )
        if not self.can_preview:
            raise core.LocalizerError("Select an installation and save a valid dictionary before previewing.")
        assert self.app_dir is not None and self.dictionary is not None and self.dictionary.path is not None
        with self._lock:
            self._token += 1
            request = PreviewRequest(self._token, self._revision, self.app_dir, self.dictionary.path)
            self.preview_result = None
            self.preview_error = None
            self._preview_revision = None
        return request

    def complete_preview(
        self,
        request: PreviewRequest,
        *,
        result: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> bool:
        with self._lock:
            if request.token != self._token or request.revision != self._revision:
                return False
            self.preview_result = result
            self.preview_error = error
            self._preview_revision = self._revision if result is not None else None
            return True

    def preview(self) -> dict[str, Any]:
        request = self.begin_preview()
        try:
            result = core.preview(request.app_dir, request.dictionary_path)
        except Exception as exc:
            self.complete_preview(request, error=exc)
            raise
        self.complete_preview(request, result=result)
        return result

    def begin_apply(self) -> ApplyRequest:
        if not self.can_apply:
            raise core.LocalizerError("Save the dictionary and create a clean, current preview before applying.")
        assert self.app_dir is not None and self.dictionary is not None and self.dictionary.path is not None
        result = self.preview_result
        assert result is not None
        # Recheck both snapshots before the UI starts its background write. The
        # core repeats these checks immediately before changing app files.
        current_app = core.read_snapshot(self.app_dir)
        current_dictionary = core.load_dictionary(self.dictionary.path)
        if current_app.bundle_hash != result["bundle_sha256"]:
            self._changed()
            raise core.LocalizerError("The app changed after preview. Run preview again before applying.")
        if current_dictionary.dictionary_sha256 != result["dictionary_sha256"]:
            self._changed()
            raise core.LocalizerError("The dictionary changed after preview. Reload and preview it again.")
        with self._lock:
            self._token += 1
            return ApplyRequest(
                self._token,
                self._revision,
                self.app_dir,
                self.dictionary.path,
                self.backup_dir,
                result["bundle_sha256"],
                result["dictionary_sha256"],
            )

    def complete_apply(
        self,
        request: ApplyRequest,
        *,
        result: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> bool:
        with self._lock:
            if request.token != self._token or request.revision != self._revision:
                return False
            self.last_action = result
            self.last_error = error
        if result is not None:
            self._changed()
        return True

    def begin_restore(self, backup_id: str) -> RestoreRequest:
        if self.release_dir is not None and self.app_version not in {target["version"] for target in self.release_targets}:
            raise core.LocalizerError("请先选择本次发布支持的 GitHub Desktop 安装或汉化副本。")
        if not self.app_dir:
            raise core.LocalizerError("Select a GitHub Desktop installation before restoring a backup.")
        if not backup_id:
            raise core.LocalizerError("Select a backup to restore.")
        with self._lock:
            self._token += 1
            return RestoreRequest(self._token, self._revision, self.app_dir, backup_id, self.backup_dir)

    def complete_restore(
        self,
        request: RestoreRequest,
        *,
        result: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> bool:
        with self._lock:
            if request.token != self._token or request.revision != self._revision:
                return False
            self.last_action = result
            self.last_error = error
        if result is not None:
            self._changed()
        return True

    def list_backups(self) -> list[dict[str, Any]]:
        return core.list_backups(self.backup_dir)


def _read_text(widget: tk.Text) -> str:
    return widget.get("1.0", "end-1c")


class LocalizerWindow:
    """A small Tkinter workflow for editing and applying Chinese dictionaries."""

    def __init__(self, root: tk.Tk | None = None, controller: LocalizerController | None = None, *, detect: bool = True) -> None:
        self.root = root or tk.Tk()
        release_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None
        self.controller = controller or LocalizerController(release_dir=release_dir)
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gdt-localizer")
        self.results: queue.Queue[tuple[Callable[[Future[Any]], None], Future[Any]]] = queue.Queue()
        self._busy = False
        self._write_active = False
        self._busy_widgets: list[tuple[Any, str]] = []
        self._editing_rule_id: str | None = None
        self._last_diff = ""
        self._install_by_display: dict[str, str] = {}
        self.root.title("GitHub Desktop 中文本地化助手")
        self.root.minsize(860, 680)
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.after(80, self._drain_results)
        if detect:
            self._start_detect()

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)

        ttk.Label(outer, text="GitHub Desktop 安装目录").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        self.app_var = tk.StringVar()
        self.app_entry = ttk.Entry(outer, textvariable=self.app_var)
        self.app_entry.grid(row=0, column=1, sticky="ew", pady=3)
        self._track_busy(self.app_entry)
        self.app_entry.bind("<Return>", self._use_app_path)
        self.use_path_button = ttk.Button(outer, text="使用路径", command=self._use_app_path)
        self.use_path_button.grid(row=0, column=2, padx=(6, 0), pady=3)
        self._track_busy(self.use_path_button)
        self.browse_button = ttk.Button(outer, text="选择目录…", command=self._browse_app)
        self.browse_button.grid(row=0, column=3, padx=(6, 0), pady=3)
        self._track_busy(self.browse_button)
        self.detect_button = ttk.Button(outer, text="检测安装", command=self._start_detect)
        self.detect_button.grid(row=0, column=4, padx=(6, 0), pady=3)

        self.install_var = tk.StringVar()
        self.install_combo = ttk.Combobox(outer, textvariable=self.install_var, state="readonly")
        self.install_combo.grid(row=1, column=1, columnspan=4, sticky="ew", pady=(0, 8))
        self._track_busy(self.install_combo, "readonly")
        self.install_combo.bind("<<ComboboxSelected>>", self._select_detected)
        ttk.Label(outer, text="检测到的版本").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(0, 8))

        ttk.Label(outer, text="词典文件").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=3)
        self.dictionary_var = tk.StringVar()
        self.dictionary_entry = ttk.Entry(outer, textvariable=self.dictionary_var, state="readonly")
        self.dictionary_entry.grid(row=2, column=1, sticky="ew", pady=3)
        self._track_busy(self.dictionary_entry, "readonly")
        actions = ttk.Frame(outer)
        actions.grid(row=2, column=2, columnspan=3, sticky="e", padx=(6, 0), pady=3)
        self.open_dictionary_button = ttk.Button(actions, text="打开…", command=self._open_dictionary)
        self.open_dictionary_button.pack(side="left", padx=2)
        self._track_busy(self.open_dictionary_button)
        self.new_dictionary_button = ttk.Button(actions, text="新建", command=self._new_dictionary)
        self.new_dictionary_button.pack(side="left", padx=2)
        self._track_busy(self.new_dictionary_button)
        self.save_dictionary_button = ttk.Button(actions, text="保存", command=self._save_dictionary)
        self.save_dictionary_button.pack(side="left", padx=2)
        self._track_busy(self.save_dictionary_button)
        self.reload_dictionary_button = ttk.Button(actions, text="重载", command=self._reload_dictionary)
        self.reload_dictionary_button.pack(side="left", padx=2)
        self._track_busy(self.reload_dictionary_button)

        self.notebook = ttk.Notebook(outer)
        self.notebook.grid(row=3, column=0, columnspan=5, sticky="nsew")
        outer.rowconfigure(3, weight=1)
        if self.controller.release_dir is None:
            self._build_editor_tab()
        else:
            self.new_dictionary_button.pack_forget()
            self.save_dictionary_button.pack_forget()
        self._build_preview_tab()
        self._build_backup_tab()
        self.status_var = tk.StringVar(value="正在查找 GitHub Desktop 安装…")
        ttk.Label(outer, textvariable=self.status_var, anchor="w").grid(row=4, column=0, columnspan=5, sticky="ew", pady=(8, 0))
        ttk.Label(outer, text="应用或恢复前，请先完全退出 GitHub Desktop。助手不会自动关闭应用。").grid(
            row=5, column=0, columnspan=5, sticky="w", pady=4
        )
        self._refresh_controls()

    def _track_busy(self, widget: Any, idle_state: str = "normal") -> Any:
        self._busy_widgets.append((widget, idle_state))
        return widget

    def _build_editor_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        tab.columnconfigure(0, weight=3)
        tab.columnconfigure(1, weight=2)
        tab.rowconfigure(0, weight=1)
        self.notebook.add(tab, text="词典编辑")

        table_frame = ttk.Frame(tab)
        table_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        columns = ("file", "id", "expected", "source", "replacement")
        self.rule_tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        self._track_busy(self.rule_tree)
        headings = {"file": "文件", "id": "规则 ID", "expected": "预期命中", "source": "原文", "replacement": "译文"}
        widths = {"file": 80, "id": 150, "expected": 75, "source": 170, "replacement": 170}
        for column in columns:
            self.rule_tree.heading(column, text=headings[column])
            self.rule_tree.column(column, width=widths[column], minwidth=55, stretch=column in ("source", "replacement"))
        self.rule_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.rule_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.rule_tree.configure(yscrollcommand=scroll.set)
        self.rule_tree.bind("<<TreeviewSelect>>", self._select_rule)
        rule_buttons = ttk.Frame(table_frame)
        rule_buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.add_rule_button = ttk.Button(rule_buttons, text="新增规则", command=self._start_new_rule)
        self.add_rule_button.pack(side="left")
        self._track_busy(self.add_rule_button)
        self.delete_rule_button = ttk.Button(rule_buttons, text="删除选中", command=self._delete_rule)
        self.delete_rule_button.pack(side="left", padx=6)
        self._track_busy(self.delete_rule_button)

        form = ttk.LabelFrame(tab, text="规则内容", padding=8)
        form.grid(row=0, column=1, sticky="nsew")
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="规则 ID").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=3)
        self.rule_id_var = tk.StringVar()
        self.rule_id_entry = self._track_busy(ttk.Entry(form, textvariable=self.rule_id_var))
        self.rule_id_entry.grid(row=0, column=1, sticky="ew", pady=3)
        ttk.Label(form, text="目标文件").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=3)
        self.rule_file_var = tk.StringVar(value="renderer.js")
        self.rule_file_combo = self._track_busy(
            ttk.Combobox(form, textvariable=self.rule_file_var, values=_RULE_FILES, state="readonly"), "readonly"
        )
        self.rule_file_combo.grid(row=1, column=1, sticky="ew", pady=3)
        ttk.Label(form, text="预期命中数").grid(row=2, column=0, sticky="w", padx=(0, 6), pady=3)
        self.rule_expected_var = tk.StringVar(value="1")
        self.rule_expected_entry = self._track_busy(ttk.Entry(form, textvariable=self.rule_expected_var, width=8))
        self.rule_expected_entry.grid(row=2, column=1, sticky="w", pady=3)
        ttk.Label(form, text="分组").grid(row=3, column=0, sticky="w", padx=(0, 6), pady=3)
        self.rule_group_var = tk.StringVar()
        self.rule_group_entry = self._track_busy(ttk.Entry(form, textvariable=self.rule_group_var))
        self.rule_group_entry.grid(row=3, column=1, sticky="ew", pady=3)
        ttk.Label(form, text="原文").grid(row=4, column=0, sticky="nw", padx=(0, 6), pady=3)
        self.rule_source_text = tk.Text(form, height=5, wrap="word")
        self.rule_source_text.grid(row=4, column=1, sticky="ew", pady=3)
        self._track_busy(self.rule_source_text)
        ttk.Label(form, text="中文译文").grid(row=5, column=0, sticky="nw", padx=(0, 6), pady=3)
        self.rule_replacement_text = tk.Text(form, height=5, wrap="word")
        self.rule_replacement_text.grid(row=5, column=1, sticky="ew", pady=3)
        self._track_busy(self.rule_replacement_text)
        self.save_rule_button = ttk.Button(form, text="保存规则到词典", command=self._save_rule)
        self.save_rule_button.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._track_busy(self.save_rule_button)

    def _build_preview_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        tab.rowconfigure(2, weight=1)
        tab.columnconfigure(0, weight=1)
        self.notebook.add(tab, text="预览与应用")
        buttons = ttk.Frame(tab)
        buttons.grid(row=0, column=0, sticky="ew")
        self.preview_button = ttk.Button(buttons, text="生成只读预览", command=self._preview)
        self.preview_button.pack(side="left")
        self.apply_button = ttk.Button(buttons, text="应用词典…", command=self._apply)
        self.apply_button.pack(side="left", padx=6)
        self.launch_button = ttk.Button(buttons, text="打开汉化版", command=self._launch)
        self.launch_button.pack(side="left", padx=6)
        self.export_button = ttk.Button(buttons, text="导出完整 diff…", command=self._export_diff)
        self.export_button.pack(side="right")
        self.preview_summary_var = tk.StringVar(value="尚未生成预览。")
        ttk.Label(tab, textvariable=self.preview_summary_var, justify="left", wraplength=1000).grid(row=1, column=0, sticky="ew", pady=8)
        panes = ttk.Panedwindow(tab, orient="vertical")
        panes.grid(row=2, column=0, sticky="nsew")
        warning_frame = ttk.LabelFrame(panes, text="命中情况与警告", padding=4)
        diff_frame = ttk.LabelFrame(panes, text="统一 diff", padding=4)
        self.preview_text = tk.Text(warning_frame, height=8, wrap="word", state="disabled")
        warning_scroll = ttk.Scrollbar(warning_frame, orient="vertical", command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=warning_scroll.set)
        self.preview_text.pack(side="left", fill="both", expand=True)
        warning_scroll.pack(side="right", fill="y")
        self.diff_text = tk.Text(diff_frame, wrap="none", state="disabled")
        diff_scroll_y = ttk.Scrollbar(diff_frame, orient="vertical", command=self.diff_text.yview)
        diff_scroll_x = ttk.Scrollbar(diff_frame, orient="horizontal", command=self.diff_text.xview)
        self.diff_text.configure(yscrollcommand=diff_scroll_y.set, xscrollcommand=diff_scroll_x.set)
        self.diff_text.grid(row=0, column=0, sticky="nsew")
        diff_scroll_y.grid(row=0, column=1, sticky="ns")
        diff_scroll_x.grid(row=1, column=0, sticky="ew")
        diff_frame.rowconfigure(0, weight=1)
        diff_frame.columnconfigure(0, weight=1)
        panes.add(warning_frame, weight=1)
        panes.add(diff_frame, weight=3)

    def _build_backup_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        tab.rowconfigure(0, weight=1)
        tab.columnconfigure(0, weight=1)
        self.notebook.add(tab, text="备份与恢复")
        columns = ("created", "version", "id", "target")
        self.backup_tree = ttk.Treeview(tab, columns=columns, show="headings", selectmode="browse")
        labels = {"created": "备份时间", "version": "GitHub Desktop 版本", "id": "备份 ID", "target": "原安装目录"}
        for column in columns:
            self.backup_tree.heading(column, text=labels[column])
            self.backup_tree.column(column, width=170 if column != "target" else 300, stretch=column == "target")
        self.backup_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(tab, orient="vertical", command=self.backup_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.backup_tree.configure(yscrollcommand=scroll.set)
        self.backup_tree.bind("<<TreeviewSelect>>", lambda _event: self._refresh_controls())
        actions = ttk.Frame(tab)
        actions.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.refresh_backups_button = ttk.Button(actions, text="刷新备份", command=self._refresh_backups)
        self.refresh_backups_button.pack(side="left")
        self._track_busy(self.refresh_backups_button)
        self.restore_button = ttk.Button(actions, text="恢复选中备份…", command=self._restore)
        self.restore_button.pack(side="left", padx=6)

    def _show_error(self, error: Exception) -> None:
        detail = str(error)
        reason = detail.casefold()
        if detail.startswith("请先选择"):
            message = detail
        elif "running" in reason or "closed" in reason:
            message = "无法确认 GitHub Desktop 已退出。请完全退出后重试。"
        elif "different github desktop installation" in reason or "across versions" in reason:
            message = "备份与所选安装目录或版本不匹配，已停止恢复。"
        elif "differs from the localized file" in reason:
            message = "当前文件与备份中记录的汉化后摘要不符，已停止恢复。"
        elif "main.js" in reason or "renderer.js" in reason:
            message = "请检查 main.js 和 renderer.js 是否齐全且可读取。"
        elif "backup" in reason:
            message = "无法创建或校验备份。请检查原安装目录、备份文件、可用空间和权限。"
        elif "dictionary" in reason or "json" in reason:
            message = "词典或配置文件无法读取或已变化。请检查文件，重新打开后再预览。"
        elif "bundle" in reason or "changed" in reason or "differs" in reason:
            message = "应用文件摘要已变化，请核对版本和安装目录后重新预览。"
        else:
            message = "操作停止。请检查安装目录、文件是否齐全及读写权限。"
        self.status_var.set(message)
        messagebox.showerror("操作失败", message, detail=detail, parent=self.root)

    def _submit(
        self,
        work: Callable[[], Any],
        done: Callable[[Future[Any]], None],
        status: str,
        *,
        write: bool = False,
    ) -> bool:
        if self._busy:
            self.status_var.set("另一项操作仍在进行，请等待完成后再试。")
            return False
        self._busy = True
        self._write_active = write
        self.status_var.set(status)
        self._refresh_controls()
        try:
            future = self.executor.submit(work)
        except Exception as exc:
            self._busy = False
            self._write_active = False
            self._refresh_controls()
            self._show_error(exc)
            return False
        future.add_done_callback(lambda completed: self.results.put((done, completed)))
        return True

    def _drain_results(self) -> None:
        try:
            while True:
                done, future = self.results.get_nowait()
                try:
                    done(future)
                except Exception as exc:
                    self._show_error(exc)
                finally:
                    self._busy = False
                    self._write_active = False
                    self._refresh_controls()
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(80, self._drain_results)

    def _start_detect(self) -> None:
        self._submit(
            lambda: [*platform_support.discover_prepared_installs(), *core.discover_installs()],
            self._detected, "正在查找已安装应用和汉化副本…",
        )

    def _detected(self, future: Future[Any]) -> None:
        installs = future.result()
        if getattr(self.controller, "release_dir", None) is not None:
            versions = {target["version"] for target in self.controller.release_targets}
            installs = sorted(installs, key=lambda item: (item["version"] not in versions, not item.get("prepared")))
        self._install_by_display.clear()
        displays: list[str] = []
        for item in installs:
            kind = "汉化副本" if item.get("prepared") else "原安装"
            display = f"GitHub Desktop {item['version']}（{kind}）— {item['path']}"
            displays.append(display)
            self._install_by_display[display] = item["path"]
        self.install_combo.configure(values=displays)
        if installs:
            self.install_var.set(displays[0])
            self._select_install_path(installs[0]["path"])
        else:
            self.status_var.set("未检测到常见安装位置；可以手动选择 GitHub Desktop 安装目录。")

    def _select_detected(self, _event: tk.Event[Any] | None = None) -> None:
        if self._busy:
            return
        path = self._install_by_display.get(self.install_var.get())
        if path:
            self._select_install_path(path)

    def _select_install_path(self, value: str) -> None:
        try:
            info = self.controller.select_install(value)
            self.app_var.set(value)
            self._sync_dictionary_path()
            self._refresh_rules()
            self._refresh_controls()
            self._set_dictionary_status(f"已选择 GitHub Desktop {info['version']}。请检查词典并生成预览。")
        except Exception as exc:
            self.controller.app_dir = None
            self.controller._changed()
            self._refresh_controls()
            self._show_error(exc)

    def _browse_app(self) -> None:
        if self._busy:
            return
        selected = filedialog.askdirectory(title="选择 GitHub Desktop 安装目录", parent=self.root)
        if selected:
            self._select_install_path(selected)

    def _use_app_path(self, _event: tk.Event[Any] | None = None) -> str | None:
        if self._busy:
            return "break" if _event is not None else None
        selected = self.app_var.get().strip()
        if not selected:
            self.status_var.set("请先输入或选择 GitHub Desktop 安装目录。")
        else:
            self._select_install_path(selected)
        return "break" if _event is not None else None

    def _sync_dictionary_path(self) -> None:
        path = self.controller.dictionary_path
        self.dictionary_var.set(str(path) if path else "（尚未打开词典）")

    def _set_dictionary_status(self, message: str) -> None:
        version = self.controller.app_version
        if getattr(self.controller, "release_dir", None) is not None:
            message = self.controller.dictionary_mismatch_reason or message
        elif version and not self.controller.dictionary_matches_install:
            message = (
                f"当前词典未匹配 GitHub Desktop {version} 的版本或应用文件。"
                "请打开、导入或新建适用于该安装的词典，再生成预览。"
            )
        self.status_var.set(message)

    def _open_dictionary(self) -> None:
        selected = filedialog.askopenfilename(
            title="打开版本词典",
            filetypes=(("JSON 词典", "*.json"), ("所有文件", "*.*")),
            parent=self.root,
        )
        if not selected:
            return
        discard = False
        current = self.controller.dictionary
        if current and current.dirty:
            discard = messagebox.askyesno("放弃未保存更改？", "当前词典有未保存更改。继续打开会放弃这些更改。", parent=self.root)
            if not discard:
                return
        try:
            self.controller.open_dictionary(selected, discard_dirty=discard)
            self._sync_dictionary_path()
            self._refresh_rules()
            self._refresh_controls()
            self._set_dictionary_status("词典已打开；请生成预览后再应用。")
        except Exception as exc:
            self._show_error(exc)

    def _new_dictionary(self) -> None:
        current = self.controller.dictionary
        if current and current.dirty and not messagebox.askyesno(
            "放弃未保存更改？", "新建词典会放弃当前未保存的更改。继续吗？", parent=self.root
        ):
            return
        try:
            document = self.controller.new_dictionary(discard_dirty=bool(current and current.dirty))
            self._sync_dictionary_path()
            self._refresh_rules()
            self._refresh_controls()
            self.status_var.set(f"已创建 GitHub Desktop {document.source_version} 的新词典草稿。")
        except Exception as exc:
            self._show_error(exc)

    def _save_dictionary(self) -> None:
        document = self.controller.dictionary
        if document is None:
            messagebox.showinfo("没有词典", "请先打开或新建词典。", parent=self.root)
            return
        path: str | None = None
        overwrite = False
        if document.path is None:
            path = filedialog.asksaveasfilename(
                title="保存词典",
                defaultextension=".json",
                initialfile=f"github-desktop-{document.source_version}.json",
                filetypes=(("JSON 词典", "*.json"),),
                parent=self.root,
            )
            if not path:
                return
            overwrite = Path(path).exists() and messagebox.askyesno(
                "覆盖词典？", f"文件已存在，是否覆盖？\n{path}", parent=self.root
            )
            if Path(path).exists() and not overwrite:
                return
        try:
            self.controller.save_dictionary(path, overwrite=overwrite)
            self._sync_dictionary_path()
            self._refresh_controls()
            self._set_dictionary_status("词典已保存。现在可以生成预览。")
        except Exception as exc:
            self._show_error(exc)

    def _reload_dictionary(self) -> None:
        document = self.controller.dictionary
        if document is None or document.path is None:
            messagebox.showinfo("无法重载", "先打开并保存一个词典文件。", parent=self.root)
            return
        if document.dirty and not messagebox.askyesno("放弃未保存更改？", "重载会丢弃未保存的词典更改。继续吗？", parent=self.root):
            return
        try:
            self.controller.reload_dictionary()
            self._refresh_rules()
            self._refresh_controls()
            self._set_dictionary_status("词典已从磁盘重载。请重新生成预览后再应用。")
        except Exception as exc:
            self._show_error(exc)

    def _refresh_rules(self) -> None:
        if not hasattr(self, "rule_tree"):
            return
        for item in self.rule_tree.get_children():
            self.rule_tree.delete(item)
        document = self.controller.dictionary
        if not document:
            return
        for rule in document.rules:
            self.rule_tree.insert(
                "",
                "end",
                iid=str(rule["id"]),
                values=(rule["file"], rule["id"], rule["expected_matches"], rule["source"], rule["replacement"]),
            )

    def _clear_rule_form(self) -> None:
        self._editing_rule_id = None
        self.rule_id_var.set("")
        self.rule_file_var.set("renderer.js")
        self.rule_expected_var.set("1")
        self.rule_group_var.set("")
        self.rule_source_text.delete("1.0", "end")
        self.rule_replacement_text.delete("1.0", "end")

    def _start_new_rule(self) -> None:
        if not self.controller.dictionary:
            messagebox.showinfo("没有词典", "请先打开或新建词典。", parent=self.root)
            return
        self.rule_tree.selection_remove(self.rule_tree.selection())
        self._clear_rule_form()
        self.status_var.set("填写规则内容后，点击“保存规则到词典”。")

    def _select_rule(self, _event: tk.Event[Any] | None = None) -> None:
        selected = self.rule_tree.selection()
        document = self.controller.dictionary
        if not selected or not document:
            return
        rule_id = selected[0]
        rule = next((item for item in document.rules if item["id"] == rule_id), None)
        if rule is None:
            return
        self._editing_rule_id = rule_id
        self.rule_id_var.set(rule["id"])
        self.rule_file_var.set(rule["file"])
        self.rule_expected_var.set(str(rule["expected_matches"]))
        self.rule_group_var.set(rule.get("group", ""))
        self.rule_source_text.delete("1.0", "end")
        self.rule_source_text.insert("1.0", rule["source"])
        self.rule_replacement_text.delete("1.0", "end")
        self.rule_replacement_text.insert("1.0", rule["replacement"])

    def _save_rule(self) -> None:
        expected_text = self.rule_expected_var.get().strip()
        if not expected_text.isdigit():
            self._show_error(core.LocalizerError("预期命中数必须是正整数。"))
            return
        rule = {
            "id": self.rule_id_var.get().strip(),
            "file": self.rule_file_var.get(),
            "expected_matches": int(expected_text),
            "group": self.rule_group_var.get(),
            "source": _read_text(self.rule_source_text),
            "replacement": _read_text(self.rule_replacement_text),
        }
        try:
            if self._editing_rule_id is None:
                self.controller.add_rule(rule)
            else:
                self.controller.update_rule(self._editing_rule_id, rule)
                self._editing_rule_id = rule["id"]
            self._refresh_rules()
            self.rule_tree.selection_set(rule["id"])
            self._refresh_controls()
            self.status_var.set("规则已加入词典草稿；保存词典后才能生成预览。")
        except Exception as exc:
            self._show_error(exc)

    def _delete_rule(self) -> None:
        selected = self.rule_tree.selection()
        if not selected:
            return
        rule_id = selected[0]
        if not messagebox.askyesno("删除规则", f"确定删除规则 {rule_id} 吗？", parent=self.root):
            return
        try:
            self.controller.delete_rule(rule_id)
            self._clear_rule_form()
            self._refresh_rules()
            self._refresh_controls()
            self.status_var.set("规则已删除；保存词典后才能生成预览。")
        except Exception as exc:
            self._show_error(exc)

    def _preview(self) -> None:
        try:
            request = self.controller.begin_preview()
        except Exception as exc:
            self._show_error(exc)
            return

        def done(future: Future[Any]) -> None:
            try:
                result = future.result()
            except Exception as exc:
                self.controller.complete_preview(request, error=exc)
                self._show_error(exc)
                self._show_preview(None)
                return
            accepted = self.controller.complete_preview(request, result=result)
            if accepted:
                self._show_preview(result)
                self.status_var.set("预览完成；只有所有规则命中数准确且无警告时才能应用。")
            else:
                self.status_var.set("预览结果已过期，词典或目标在运行期间发生变化；请重新预览。")

        self._show_preview(None)
        self._submit(lambda: core.preview(request.app_dir, request.dictionary_path), done, "正在读取并预览 GitHub Desktop 文件（只读）…")

    def _show_preview(self, result: dict[str, Any] | None) -> None:
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        self.diff_text.configure(state="normal")
        self.diff_text.delete("1.0", "end")
        self._last_diff = ""
        if result is None:
            self.preview_summary_var.set("尚未生成有效预览。")
        else:
            self._last_diff = result.get("diff", "")
            lines = [
                f"目标：{result['target']}",
                f"GitHub Desktop 版本：{result['version']}",
                f"规则命中：{result['total_rule_hits']}",
                f"Bundle SHA-256：{result['bundle_sha256']}",
                f"词典 SHA-256：{result['dictionary_sha256']}",
            ]
            for name, data in result["files"].items():
                lines.append(f"{name}：{data['rule_hits']} 次命中，{'将修改' if data['changed'] else '不变'}")
            self.preview_summary_var.set("\n".join(lines))
            rule_lines = [
                f"{'✓' if rule['matches_expected'] else '✗'} {rule['id']}（{rule['file']}）：预期 {rule['expected_matches']}，实际 {rule['actual_matches']}"
                for rule in result["rules"]
            ]
            rule_lines.extend(f"警告：{warning}" for warning in result["warnings"])
            if not result["warnings"]:
                rule_lines.append("没有命中数警告。")
            self.preview_text.insert("1.0", "\n".join(rule_lines))
            shown = self._last_diff
            if len(shown) > MAX_DIFF_CHARS:
                shown = shown[:MAX_DIFF_CHARS] + "\n\n… diff 过长，当前仅显示前 40,000 个字符。请导出完整 diff。\n"
            self.diff_text.insert("1.0", shown or "（没有文本变化）")
        self.preview_text.configure(state="disabled")
        self.diff_text.configure(state="disabled")
        self._refresh_controls()

    def _export_diff(self) -> None:
        if not self._last_diff:
            return
        path = filedialog.asksaveasfilename(
            title="导出完整 diff",
            defaultextension=".diff",
            filetypes=(("Diff 文件", "*.diff *.patch"), ("文本文件", "*.txt")),
            parent=self.root,
        )
        if not path:
            return
        try:
            Path(path).write_text(self._last_diff, encoding="utf-8", newline="\n")
            self.status_var.set(f"完整 diff 已导出到 {path}")
        except OSError as exc:
            self._show_error(exc)

    def _apply(self) -> None:
        if not self.controller.can_apply:
            self.status_var.set("应用已锁定：保存词典并生成无警告、命中数完全符合的当前预览。")
            return
        result = self.controller.preview_result
        assert result is not None
        copy_notice = (
            "将在用户目录创建独立汉化副本，保留原安装；之后请用“打开汉化版”启动。\n\n"
            if sys.platform in {"darwin", "linux"} else ""
        )
        if not messagebox.askyesno(
            "应用中文词典",
            f"请先完全退出 GitHub Desktop。应用前会自动备份。\n\n{copy_notice}"
            f"版本：{result['version']}\n命中：{result['total_rule_hits']}\n\n确认继续？",
            parent=self.root,
        ):
            return
        try:
            request = self.controller.begin_apply()
        except Exception as exc:
            self._show_error(exc)
            return

        prepared_path: list[Path] = []

        def work() -> dict[str, Any]:
            core._assert_app_stopped(request.app_dir)
            prepared = platform_support.prepare_install(request.app_dir)
            prepared_path.append(prepared.app_dir)
            if core.read_snapshot(prepared.app_dir).bundle_hash != request.bundle_sha256:
                raise core.LocalizerError("已有汉化副本。请选中该副本恢复备份，或点“打开汉化版”使用。")
            outcome = core.apply_localization(
                prepared.app_dir,
                request.dictionary_path,
                backup_dir=request.backup_dir,
                expected_bundle_hash=request.bundle_sha256,
                expected_dictionary_sha256=request.dictionary_sha256,
            )
            try:
                finalized = platform_support.finalize_install(prepared.app_dir)
            except Exception as exc:
                raise core.LocalizerError(
                    f"翻译已写入并备份，但启动准备未完成：{exc}\n"
                    f"副本：{prepared.app_dir}\n备份 ID：{outcome['backup_id']}\n"
                    "可点“打开汉化版”重试启动准备，或在“备份与恢复”中还原。"
                ) from exc
            outcome["app_dir"] = str(finalized.app_dir if finalized is not None else prepared.app_dir)
            return outcome

        def done(future: Future[Any]) -> None:
            try:
                outcome = future.result()
            except Exception as exc:
                self.controller.complete_apply(request, error=exc)
                if prepared_path:
                    self.controller.select_install(prepared_path[0])
                    self.app_var.set(str(prepared_path[0]))
                    self._sync_dictionary_path()
                self._refresh_backups()
                self._show_error(exc)
                return
            accepted = self.controller.complete_apply(request, result=outcome)
            if accepted:
                self.controller.select_install(outcome["app_dir"])
                self.app_var.set(outcome["app_dir"])
                self._sync_dictionary_path()
            self._refresh_backups()
            if accepted:
                self._show_preview(None)
                messagebox.showinfo(
                    "本地化已应用",
                    f"已完成 GitHub Desktop {outcome['version']} 的本地化。\n请点“打开汉化版”启动。\n"
                    f"备份 ID：{outcome['backup_id']}\n备份位置：{outcome['backup_dir']}",
                    parent=self.root,
                )
                self.status_var.set("本地化已应用；点“打开汉化版”启动。需要还原时使用“备份与恢复”。")
            else:
                self.status_var.set("应用操作已完成，但界面上下文已变化；请重新检测状态并核对备份。")

        self._submit(work, done, "正在核验预览摘要、创建备份并应用词典…", write=True)

    def _launch(self) -> None:
        if not self.controller.app_dir or self._busy:
            return
        target = self.controller.app_dir

        def work() -> None:
            prepared = platform_support.prepared_install(target)
            if prepared is not None and prepared.state != "ready":
                platform_support.finalize_install(target)
            platform_support.launch_install(target)

        def done(future: Future[Any]) -> None:
            future.result()
            self.status_var.set("已请求打开所选 GitHub Desktop。")

        self._submit(work, done, "正在准备并打开 GitHub Desktop…", write=True)

    def _refresh_backups(self) -> None:
        try:
            records = self.controller.list_backups()
        except Exception as exc:
            self._show_error(exc)
            return
        for item in self.backup_tree.get_children():
            self.backup_tree.delete(item)
        for index, item in enumerate(records):
            self.backup_tree.insert(
                "",
                "end",
                iid=f"{item['backup_id']}-{index}",
                values=(item.get("created_utc", ""), item.get("version", ""), item.get("backup_id", ""), item.get("target", "")),
            )
        self._refresh_controls()

    def _restore(self) -> None:
        selected = self.backup_tree.selection()
        if not selected:
            self.status_var.set("请先选择一个备份。")
            return
        backup_id = self.backup_tree.item(selected[0], "values")[2]
        if not messagebox.askyesno(
            "恢复原文件",
            f"将使用校验过的备份恢复 GitHub Desktop 文件：\n{backup_id}\n\n"
            "请先完全退出 GitHub Desktop。恢复前会核对版本、安装目录及当前文件；不匹配时会停止。继续吗？",
            parent=self.root,
        ):
            return
        try:
            request = self.controller.begin_restore(backup_id)
        except Exception as exc:
            self._show_error(exc)
            return

        def work() -> dict[str, Any]:
            outcome = core.restore_backup(request.app_dir, request.backup_id, backup_dir=request.backup_dir)
            platform_support.finalize_install(request.app_dir)
            return outcome

        def done(future: Future[Any]) -> None:
            try:
                outcome = future.result()
            except Exception as exc:
                self.controller.complete_restore(request, error=exc)
                self._show_error(exc)
                return
            accepted = self.controller.complete_restore(request, result=outcome)
            if accepted:
                self.controller.select_install(request.app_dir)
                self._show_preview(None)
                self.status_var.set(f"已恢复备份 {outcome['backup_id']}。")
            else:
                self.status_var.set("恢复操作已完成，但界面上下文已变化；请核对目标文件。")

        self._submit(work, done, "正在核验备份并安全恢复原文件…", write=True)

    def _refresh_controls(self) -> None:
        if not hasattr(self, "preview_button"):
            return
        for widget, idle_state in self._busy_widgets:
            widget.configure(state="disabled" if self._busy else idle_state)
        self.preview_button.configure(state="disabled" if self._busy or not self.controller.can_preview else "normal")
        self.apply_button.configure(state="disabled" if self._busy or not self.controller.can_apply else "normal")
        self.launch_button.configure(state="disabled" if self._busy or not self.controller.app_dir else "normal")
        self.restore_button.configure(state="disabled" if self._busy or not self.backup_tree.selection() else "normal")
        self.export_button.configure(state="normal" if self._last_diff else "disabled")
        self.detect_button.configure(state="disabled" if self._busy else "normal")

    def _close(self) -> None:
        if self._write_active:
            messagebox.showwarning(
                "操作仍在进行",
                "正在应用词典或恢复备份。请等待写入完成后再关闭窗口。",
                parent=self.root,
            )
            return
        dictionary = self.controller.dictionary
        if dictionary is not None and dictionary.dirty and not messagebox.askyesno(
            "放弃未保存更改？",
            "当前词典有未保存更改。关闭窗口会放弃这些更改，继续吗？",
            parent=self.root,
        ):
            return
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    LocalizerWindow().run()


if __name__ == "__main__":
    main()
