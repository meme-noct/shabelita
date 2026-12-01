"""settings.store モジュールのテスト: 画面から変えた設定を安全に保存できるか確かめる。"""

import pytest
import yaml

from shaberryta.settings.store import Settings, SettingsStore, SettingsStoreError


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / "settings.yaml"


def test_missing_file_gives_defaults(path):
    """何も保存していなくても使え、読むだけではファイルを作らない。"""
    assert SettingsStore(path).load() == Settings()
    assert not path.exists()


def test_settings_survive_restart(path):
    """保存した指示は、アプリを再起動しても改行を含めてそのまま残る。"""
    settings = Settings(extra_prompt="一行目\n二行目\n")
    SettingsStore(path).save(settings)
    assert SettingsStore(path).load() == settings


def test_hand_edit_is_reflected(path):
    """ファイルを手で直したら、再起動しなくても反映される。"""
    store = SettingsStore(path)
    store.save(Settings(extra_prompt="前"))
    path.write_text("extra_prompt: 後\n", encoding="utf-8")
    assert store.load().extra_prompt == "後"


def test_unknown_keys_are_kept(path):
    """知らない項目があっても、保存で消さない。"""
    path.parent.mkdir()
    path.write_text("other: 1\n", encoding="utf-8")
    SettingsStore(path).save(Settings(extra_prompt="指示"))
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["other"] == 1


@pytest.mark.parametrize("content", ["[", "- 1\n", "extra_prompt: 1\n"])
def test_broken_file_is_not_overwritten(path, content):
    """読めないファイルは理由を知らせ、上書きして中身を失わせない。"""
    path.parent.mkdir()
    path.write_text(content, encoding="utf-8")
    store = SettingsStore(path)
    with pytest.raises(SettingsStoreError):
        store.load()
    with pytest.raises(SettingsStoreError):
        store.save(Settings(extra_prompt="指示"))
    assert path.read_text(encoding="utf-8") == content
