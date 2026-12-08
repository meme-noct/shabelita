"""assistant.definition モジュールのテスト: アシスタント定義をフォルダから読めるか確かめる。"""

from pathlib import Path

import pytest

from shaberryta.assistant.definition import (
    AssistantDef,
    AssistantDefRepository,
    load_assistant_def,
)
from shaberryta.assistant.portrait import DEFAULT_EXPRESSION, find_portrait
from shaberryta.config import DEFAULT_ASSISTANT_FOLDER, ConfigError

REPO_ASSISTANTS_DIR = Path(__file__).parents[2] / "assistants"


def write_assistant(assistants_dir: Path, folder: str, text: str) -> None:
    (assistants_dir / folder).mkdir(parents=True)
    (assistants_dir / folder / "assistant.toml").write_text(text, encoding="utf-8")


def test_assistant_is_read(tmp_path):
    """名前・口調の指示・立ち絵が、指定したアシスタントのフォルダから取られる。"""
    write_assistant(tmp_path, "test", 'name = "テスト子"\nprompt = "語尾は「です」"\n')
    assistant = load_assistant_def((tmp_path,), "test")
    assert assistant.name == "テスト子"
    assert assistant.prompt == "語尾は「です」"
    assert assistant.portrait_dir == tmp_path / "test" / "portraits"


def test_prompt_can_be_omitted(tmp_path):
    """口調の指示を書かなくても、名前だけで会話できる。"""
    write_assistant(tmp_path, "test", 'name = "テスト子"\n')
    assert load_assistant_def((tmp_path,), "test").prompt == ""


def test_bundled_default_assistant_is_usable():
    """同梱のデフォルトのアシスタントは、設定なしでそのまま使え、立ち絵もある。"""
    assistant = load_assistant_def((REPO_ASSISTANTS_DIR,), DEFAULT_ASSISTANT_FOLDER)
    assert assistant.name == "御園 蕾"
    assert assistant.prompt.strip()
    assert find_portrait(assistant.portrait_dir, DEFAULT_EXPRESSION) is not None


def test_missing_assistant_is_rejected(tmp_path):
    """指定したアシスタントのフォルダがなければ、黙って動かずに設定エラーとして知らせる。"""
    with pytest.raises(ConfigError, match="missing"):
        load_assistant_def((tmp_path,), "missing")


@pytest.mark.parametrize(
    "text",
    ["name = \n", "", 'name = ""\n', "name = 1\n", 'name = "テスト子"\nprompt = 1\n'],
)
def test_invalid_assistant_is_rejected(tmp_path, text):
    """壊れたアシスタントの設定は、起動前に設定エラーとして知らせる。"""
    write_assistant(tmp_path, "test", text)
    with pytest.raises(ConfigError):
        load_assistant_def((tmp_path,), "test")


def test_folder_outside_assistants_is_not_read(tmp_path):
    """フォルダ名を細工しても、assistants/ の外の設定ファイルは読まない。"""
    write_assistant(tmp_path, "outside", 'name = "外"\n')
    with pytest.raises(ConfigError):
        load_assistant_def((tmp_path / "assistants",), "../outside")


def test_other_assistant_can_be_looked_up(tmp_path):
    """過去の会話の相手を、指定中でなくてもフォルダ名から呼び出せる。"""
    write_assistant(tmp_path, "other", 'name = "別の子"\n')
    current = AssistantDef("今の子", "", tmp_path)
    assistants = AssistantDefRepository((tmp_path,), "current", current)
    assert assistants.get("other").name == "別の子"
    assert assistants.get("current").name == "今の子"


@pytest.mark.parametrize("folder", ["missing", "broken", "..", "../outside"])
def test_unusable_assistant_is_reported_as_missing(tmp_path, folder):
    """相手のフォルダがない・壊れている・外を指すときは、アプリを止めず「いない」と扱う。"""
    write_assistant(tmp_path, "outside", 'name = "外"\n')
    write_assistant(tmp_path / "assistants", "broken", "name = \n")
    current = AssistantDef("今の子", "", tmp_path)
    assistants = AssistantDefRepository((tmp_path / "assistants",), "current", current)
    assert assistants.get(folder) is None


def test_earlier_directory_wins_on_same_folder(tmp_path):
    """同じフォルダ名が複数の場所にあれば、先に探す場所のアシスタントを使う。"""
    write_assistant(tmp_path / "first", "same", 'name = "先の子"\n')
    write_assistant(tmp_path / "second", "same", 'name = "後の子"\n')
    write_assistant(tmp_path / "second", "only", 'name = "後だけの子"\n')
    dirs = (tmp_path / "first", tmp_path / "second")
    assert load_assistant_def(dirs, "same").name == "先の子"
    assert load_assistant_def(dirs, "only").name == "後だけの子"


def test_broken_folder_does_not_fall_back_to_later_directory(tmp_path):
    """先に見つかったフォルダが壊れていたら、即座にエラーを返す。"""
    write_assistant(tmp_path / "first", "same", "name = \n")
    write_assistant(tmp_path / "second", "same", 'name = "後の子"\n')
    with pytest.raises(ConfigError):
        load_assistant_def((tmp_path / "first", tmp_path / "second"), "same")
