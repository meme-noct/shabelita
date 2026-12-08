"""preferences.store モジュールのテスト: 画面から変えた設定を安全に保存できるか確かめる。"""

import pytest
import yaml

from shaberryta.preferences.store import Preferences, PreferencesStore, PreferencesStoreError


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / "preferences.yaml"


def test_missing_file_gives_defaults(path):
    """何も保存していなくても使え、読むだけではファイルを作らない。"""
    assert PreferencesStore(path).load() == Preferences()
    assert not path.exists()


def test_preferences_survive_restart(path):
    """保存した指示は、アプリを再起動しても改行を含めてそのまま残る。"""
    preferences = Preferences(extra_prompt="一行目\n二行目\n")
    PreferencesStore(path).save(preferences)
    assert PreferencesStore(path).load() == preferences


def test_hand_edit_is_reflected(path):
    """ファイルを手で直したら、再起動しなくても反映される。"""
    store = PreferencesStore(path)
    store.save(Preferences(extra_prompt="前"))
    path.write_text("extra_prompt: 後\n", encoding="utf-8")
    assert store.load().extra_prompt == "後"


def test_unknown_keys_are_kept(path):
    """知らない項目があっても、保存で消さない。"""
    path.parent.mkdir()
    path.write_text("other: 1\n", encoding="utf-8")
    PreferencesStore(path).save(Preferences(extra_prompt="指示"))
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["other"] == 1


@pytest.mark.parametrize("content", ["[", "- 1\n", "extra_prompt: 1\n"])
def test_broken_file_is_not_overwritten(path, content):
    """読めないファイルは理由を知らせ、上書きして中身を失わせない。"""
    path.parent.mkdir()
    path.write_text(content, encoding="utf-8")
    store = PreferencesStore(path)
    with pytest.raises(PreferencesStoreError):
        store.load()
    with pytest.raises(PreferencesStoreError):
        store.save(Preferences(extra_prompt="指示"))
    assert path.read_text(encoding="utf-8") == content
