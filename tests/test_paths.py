"""paths(データの置き場所)のテスト。"""

from pathlib import Path

import pytest

from shaberryta.assistant.definition import load_assistant_def
from shaberryta.config import ConfigError
from shaberryta.paths import assistant_search_dirs


def _write_assistant(parent: Path, folder: str, name: str) -> None:
    directory = parent / folder
    directory.mkdir(parents=True)
    (directory / "assistant.toml").write_text(f'name = "{name}"\n', encoding="utf-8")


def test_assistant_in_home_wins_over_bundled(tmp_path):
    """同じフォルダ名なら、ユーザーがデータフォルダに置いたアシスタントを同梱のものより優先する。"""
    home = tmp_path / "home"
    base = tmp_path / "app"
    _write_assistant(home / "assistants", "tsubomi", "ユーザー版")
    _write_assistant(base / "assistants", "tsubomi", "同梱版")

    assistant = load_assistant_def(assistant_search_dirs(home, base), "tsubomi")

    assert assistant.name == "ユーザー版"


def test_bundled_assistant_is_used_without_home_assistants(tmp_path):
    """データフォルダに assistants/ がなくても、同梱のアシスタントで動く。"""
    home = tmp_path / "home"
    base = tmp_path / "app"
    _write_assistant(base / "assistants", "tsubomi", "同梱版")

    assistant = load_assistant_def(assistant_search_dirs(home, base), "tsubomi")

    assert assistant.name == "同梱版"


def test_bundled_assistants_are_not_searched_without_base_dir(tmp_path, monkeypatch):
    """起動スクリプトの親フォルダが分からない場合に、
    起動時のカレントディレクトリにある assistants/ を検索しない。"""
    home = tmp_path / "home"
    _write_assistant(tmp_path / "assistants", "tsubomi", "起動したフォルダ版")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ConfigError, match="tsubomi"):
        load_assistant_def(assistant_search_dirs(home, None), "tsubomi")
