"""migration.legacy_layout(データフォルダ導入前の配置からの移行)のテスト。"""

import tomllib
from pathlib import Path

import pytest

from shabelita.config import parse_config
from shabelita.migration.legacy_layout import MigrationError, v_0_2_migrate_legacy_layout
from shabelita.paths import DataPaths


def _setup(tmp_path: Path) -> tuple[Path, DataPaths]:
    base = tmp_path / "app"
    base.mkdir()
    paths = DataPaths(home=tmp_path / "home", assistant_dirs=())
    return base, paths


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_legacy_data_is_copied_to_home(tmp_path):
    """古い置き場所の設定・メモ・会話・画面の設定が、今の置き場所へ揃う。"""
    base, paths = _setup(tmp_path)
    _write(base / "config.toml", '[chat]\nmodel = "dummy/model"\n')
    _write(base / "data" / "memos.yaml", "memos: []\n")
    _write(base / "data" / "settings.yaml", "extra_prompt: ダミー\n")
    _write(base / "data" / "chats" / "a.yaml", "id: a\n")

    v_0_2_migrate_legacy_layout(base, paths)

    assert paths.config_file.read_text(encoding="utf-8") == '[chat]\nmodel = "dummy/model"\n'
    assert paths.memo_file.read_text(encoding="utf-8") == "memos: []\n"
    assert paths.preferences_file.read_text(encoding="utf-8") == "extra_prompt: ダミー\n"
    assert (paths.conversation_dir / "a.yaml").read_text(encoding="utf-8") == "id: a\n"


def test_legacy_files_are_kept(tmp_path):
    """移行しても元のデータは消さない(失敗や取り違えがあっても戻せるように)。"""
    base, paths = _setup(tmp_path)
    _write(base / "data" / "memos.yaml", "memos: []\n")

    v_0_2_migrate_legacy_layout(base, paths)

    assert (base / "data" / "memos.yaml").is_file()


def test_existing_data_in_home_is_not_overwritten(tmp_path):
    """HOME にすでにあるデータは上書きせず、そのことを利用者に知らせる。"""
    base, paths = _setup(tmp_path)
    _write(base / "data" / "memos.yaml", "memos: [old]\n")
    _write(paths.memo_file, "memos: [new]\n")

    report = v_0_2_migrate_legacy_layout(base, paths)

    assert paths.memo_file.read_text(encoding="utf-8") == "memos: [new]\n"
    assert any("コピーしませんでした" in m for m in report.messages)


def test_home_at_legacy_data_dir_is_not_reported(tmp_path):
    """SHABELITA_HOME を古い data/ と同じ場所にしたとき、移行すべきものがないのに警告を出さない。"""
    base = tmp_path / "app"
    paths = DataPaths(home=base / "data", assistant_dirs=())
    _write(paths.memo_file, "memos: []\n")
    _write(paths.conversation_dir / "a.yaml", "id: a\n")

    report = v_0_2_migrate_legacy_layout(base, paths)

    assert report.messages == []
    assert paths.memo_file.read_text(encoding="utf-8") == "memos: []\n"


def test_data_dir_in_legacy_config_is_followed_and_disabled(tmp_path):
    """古い設定の data_dir が指す場所から移し、移した設定は今の版でそのまま読める。"""
    base, paths = _setup(tmp_path)
    _write(
        base / "config.toml",
        '# 見出しのコメント\n[storage]\ndata_dir = "mydata"\n\n[chat]\nmodel = "dummy/model"\n',
    )
    _write(base / "mydata" / "memos.yaml", "memos: []\n")

    v_0_2_migrate_legacy_layout(base, paths)

    assert paths.memo_file.is_file()
    text = paths.config_file.read_text(encoding="utf-8")
    assert "# 見出しのコメント" in text
    assert parse_config(text).chat.model == "dummy/model"


def test_data_dir_that_cannot_be_disabled_stops_migration(tmp_path):
    """data_dir を自動で無効にできない書き方なら、読めない設定を作らずに止める。"""
    base, paths = _setup(tmp_path)
    _write(base / "config.toml", 'storage.data_dir = "data"\n')

    with pytest.raises(MigrationError):
        v_0_2_migrate_legacy_layout(base, paths)
    assert not paths.config_file.exists()


def test_broken_legacy_config_stops_migration(tmp_path):
    """古い設定が読めないときは、推測で移行を続けずに止める。"""
    base, paths = _setup(tmp_path)
    _write(base / "config.toml", "[storage\n")

    with pytest.raises(MigrationError):
        v_0_2_migrate_legacy_layout(base, paths)


def test_migration_is_skipped_without_base_dir(tmp_path):
    """起動スクリプトを使わずに起動したときは、どこも探さずに知らせるだけで起動を続ける。"""
    _, paths = _setup(tmp_path)

    report = v_0_2_migrate_legacy_layout(None, paths)

    assert report.messages
    assert not paths.home.exists()


def test_migration_is_skipped_when_base_folder_is_missing(tmp_path):
    """古い置き場所のフォルダがなければ、知らせるだけで起動を続ける。"""
    _, paths = _setup(tmp_path)
    report = v_0_2_migrate_legacy_layout(tmp_path / "missing", paths)

    assert report.messages
    assert not paths.home.exists()


def test_legacy_plugins_are_not_copied(tmp_path):
    """追加プラグインは任意のコードを実行するので、自動では移さずに知らせるだけにする。"""
    base, paths = _setup(tmp_path)
    _write(base / "plugins" / "mine.py", "")

    report = v_0_2_migrate_legacy_layout(base, paths)

    assert not (paths.home / "plugins").exists()
    assert any("プラグイン" in m for m in report.messages)


def test_nothing_happens_without_legacy_data(tmp_path):
    """古いデータがなければ何も作らない。"""
    base, paths = _setup(tmp_path)

    report = v_0_2_migrate_legacy_layout(base, paths)

    assert report.messages == []
    assert not paths.home.exists()


def test_disabled_data_dir_stays_visible_as_comment(tmp_path):
    """無効にした data_dir は消さずにコメントで残し、何が変わったかを利用者が追えるようにする。"""
    base, paths = _setup(tmp_path)
    _write(base / "config.toml", '[storage]\ndata_dir = "data"\n')

    v_0_2_migrate_legacy_layout(base, paths)

    text = paths.config_file.read_text(encoding="utf-8")
    assert '# data_dir = "data"' in text
    assert tomllib.loads(text)["storage"] == {}
