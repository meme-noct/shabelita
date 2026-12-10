"""データフォルダ(HOME)導入前の配置からの移行。

古い版は、起動したフォルダ(起動スクリプトのフォルダ)に次のものを置いていた。

- config.toml
- data/memos.yaml, data/chats/, data/settings.yaml
  (data/ の場所は config.toml の [storage] data_dir で変えられた)

起動したフォルダは利用者が自由に変えられて当てにならないため、
起動スクリプトが設定する SHABELITA_BASE_DIR(起動スクリプトのフォルダ)を古い置き場所とみなす。

元のファイルは消さずにコピーし、コピー先にすでにあるものは上書きしない。
そのため移行済みかどうかの印を持たず、毎回の起動で同じ判定をしても結果は変わらない。
"""

import os
import re
import shutil
import tempfile
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from shabelita.home import ENV_BASE_DIR
from shabelita.paths import DataPaths
from shabelita.storage import atomic_write

LEGACY_CONFIG_FILE_NAME = "config.toml"
LEGACY_DATA_DIR_NAME = "data"
LEGACY_MEMO_FILE_NAME = "memos.yaml"
LEGACY_CONVERSATION_DIR_NAME = "chats"
LEGACY_PREFERENCES_FILE_NAME = "settings.yaml"
LEGACY_PLUGIN_DIR_NAME = "plugins"

_TABLE_HEADER = re.compile(r"^\s*\[\[?\s*([^\[\]]+?)\s*\]")
_DATA_DIR_LINE = re.compile(r"^\s*data_dir\s*=")
_DISABLED_NOTE = "# 移行時に無効にしました。データフォルダは SHABELITA_HOME で指定します\n"


class MigrationError(Exception):
    """移行に失敗した。起動を中止する。"""


@dataclass
class MigrationReport:
    # 起動時にコンソールへ出すメッセージ
    messages: list[str] = field(default_factory=list)


def v_0_2_migrate_legacy_layout(base_dir: Path | None, paths: DataPaths) -> MigrationReport:
    """古い置き場所にデータがあれば HOME へコピーする。

    base_dir は起動スクリプトのフォルダ(未設定なら None)。
    古い置き場所を決められないときは、メッセージだけ残して何もしない。
    コピーの途中で失敗したら MigrationError にする。
    """
    report = MigrationReport()
    base = _legacy_base(base_dir, report)
    if base is None:
        return report

    legacy_config = base / LEGACY_CONFIG_FILE_NAME
    data_dir = base / LEGACY_DATA_DIR_NAME
    if legacy_config.is_file():
        text = _read_text(legacy_config)
        configured = _legacy_data_dir(text, legacy_config)
        if configured is not None:
            # 古い版の相対パスは起動したフォルダ(= 古い置き場所)が基準
            data_dir = base / configured
        _copy_item(
            legacy_config,
            paths.config_file,
            report,
            lambda dest: atomic_write(dest, _disable_data_dir(text, legacy_config)),
        )

    for source, dest in (
        (data_dir / LEGACY_MEMO_FILE_NAME, paths.memo_file),
        (data_dir / LEGACY_PREFERENCES_FILE_NAME, paths.preferences_file),
    ):
        if source.is_file():
            _copy_item(source, dest, report, lambda d, s=source: _copy_file(s, d))
    legacy_chats = data_dir / LEGACY_CONVERSATION_DIR_NAME
    if legacy_chats.is_dir():
        _copy_item(
            legacy_chats, paths.conversation_dir, report, lambda d: _copy_dir(legacy_chats, d)
        )

    legacy_plugins = base / LEGACY_PLUGIN_DIR_NAME
    if legacy_plugins.is_dir():
        report.messages.append(
            f"追加プラグインは自動では移しません: {legacy_plugins}"
            "(使うときは README の手順でデータフォルダへ移し、plugin_dir を書いてください)"
        )
    return report


def _legacy_base(base_dir: Path | None, report: MigrationReport) -> Path | None:
    if base_dir is None:
        report.messages.append(
            f"{ENV_BASE_DIR} が未設定のため、移行すべき旧仕様データがあるか確認しませんでした"
        )
        return None
    if not base_dir.is_dir():
        report.messages.append(
            f"{ENV_BASE_DIR} のフォルダが見つからないため、"
            f"移行すべき旧仕様データがあるか確認しませんでした: {base_dir}"
        )
        return None
    return base_dir


def _copy_item(
    source: Path, dest: Path, report: MigrationReport, copy: Callable[[Path], None]
) -> None:
    if dest.exists():
        # SHABELITA_HOME に明示的に旧式の data/ と同じパスを設定した場所、
        # 移行が必要と誤認され、移行元と移行先が同じになる。無視する。
        if os.path.samefile(source, dest):
            return
        report.messages.append(
            f"移行先にすでにあるため、コピーしませんでした: {source} → {dest}"
            "(必要なら手で移し、不要なら元を消してください)"
        )
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        copy(dest)
    except OSError as e:
        raise MigrationError(f"移行のコピーに失敗しました: {source} → {dest}: {e}") from e
    report.messages.append(
        f"古い置き場所からコピーしました: {source} → {dest}(確認後、元は消してかまいません)"
    )


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        raise MigrationError(f"移行元の設定ファイルを読めません: {path}: {e}") from e


def _legacy_data_dir(text: str, path: Path) -> Path | None:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise MigrationError(f"移行元の設定ファイルを TOML として読めません: {path}: {e}") from e
    storage = data.get("storage")
    if not isinstance(storage, dict) or "data_dir" not in storage:
        return None
    value = storage["data_dir"]
    if not isinstance(value, str) or not value:
        raise MigrationError(f"移行元の [storage] data_dir が文字列ではありません: {path}")
    return Path(value)


def _disable_data_dir(text: str, path: Path) -> str:
    """[storage] の data_dir の行をコメントにする。ほかの行やコメントはそのまま残す。"""
    lines = text.splitlines(keepends=True)
    table = None
    result: list[str] = []
    for line in lines:
        header = _TABLE_HEADER.match(line)
        if header:
            table = header.group(1)
        if table == "storage" and _DATA_DIR_LINE.match(line):
            result += [_DISABLED_NOTE, "# " + line]
        else:
            result.append(line)
    disabled = "".join(result)
    # 想定外の書き方(ドット付きのキーなど)で残っていたら、壊れた設定を作らずに止める
    if _legacy_data_dir(disabled, path) is not None:
        raise MigrationError(
            f"移行元の [storage] data_dir を自動で無効にできません: {path}"
            "(data_dir の行を消してから起動し直してください)"
        )
    return disabled


def _copy_file(source: Path, dest: Path) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    os.close(fd)
    try:
        shutil.copyfile(source, tmp_name)
        os.replace(tmp_name, dest)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _copy_dir(source: Path, dest: Path) -> None:
    tmp_dir = Path(tempfile.mkdtemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp"))
    try:
        # copytree はコピー先が存在しないことを求めるので、一時フォルダの中に作ってから移す
        staged = tmp_dir / dest.name
        shutil.copytree(source, staged)
        os.replace(staged, dest)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
