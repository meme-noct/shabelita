"""assistant モジュールのテスト: アシスタントの人格をフォルダから読めるか確かめる。"""

from pathlib import Path

import pytest

from shaberryta.assistant import load_assistant
from shaberryta.config import DEFAULT_ASSISTANT_FOLDER, ConfigError
from shaberryta.portrait import DEFAULT_EXPRESSION, find_portrait

REPO_ASSISTANTS_DIR = Path(__file__).parent.parent / "assistants"


def write_assistant(assistants_dir: Path, folder: str, text: str) -> None:
    (assistants_dir / folder).mkdir(parents=True)
    (assistants_dir / folder / "assistant.toml").write_text(text, encoding="utf-8")


def test_assistant_is_read(tmp_path):
    """名前・口調の指示・立ち絵が、指定したアシスタントのフォルダから取られる。"""
    write_assistant(tmp_path, "test", 'name = "テスト子"\nprompt = "語尾は「です」"\n')
    assistant = load_assistant(tmp_path, "test")
    assert assistant.name == "テスト子"
    assert assistant.prompt == "語尾は「です」"
    assert assistant.portrait_dir == tmp_path / "test" / "portraits"


def test_prompt_can_be_omitted(tmp_path):
    """口調の指示を書かなくても、名前だけで会話できる。"""
    write_assistant(tmp_path, "test", 'name = "テスト子"\n')
    assert load_assistant(tmp_path, "test").prompt == ""


def test_bundled_default_assistant_is_usable():
    """同梱のデフォルトのアシスタントは、設定なしでそのまま使え、立ち絵もある。"""
    assistant = load_assistant(REPO_ASSISTANTS_DIR, DEFAULT_ASSISTANT_FOLDER)
    assert assistant.name == "御園 蕾"
    assert assistant.prompt.strip()
    assert find_portrait(assistant.portrait_dir, DEFAULT_EXPRESSION) is not None


def test_missing_assistant_is_rejected(tmp_path):
    """指定したアシスタントのフォルダがなければ、黙って動かずに設定エラーとして知らせる。"""
    with pytest.raises(ConfigError, match="missing"):
        load_assistant(tmp_path, "missing")


@pytest.mark.parametrize(
    "text",
    ["name = \n", "", 'name = ""\n', "name = 1\n", 'name = "テスト子"\nprompt = 1\n'],
)
def test_invalid_assistant_is_rejected(tmp_path, text):
    """壊れたアシスタントの設定は、起動前に設定エラーとして知らせる。"""
    write_assistant(tmp_path, "test", text)
    with pytest.raises(ConfigError):
        load_assistant(tmp_path, "test")


def test_folder_outside_assistants_is_not_read(tmp_path):
    """フォルダ名を細工しても、assistants/ の外の設定ファイルは読まない。"""
    write_assistant(tmp_path, "outside", 'name = "外"\n')
    with pytest.raises(ConfigError):
        load_assistant(tmp_path / "assistants", "../outside")
