"""storage モジュールのテスト: データを人が読める形で、壊さずに書けるか確かめる。"""

import pytest
import yaml

from shaberryta.storage import atomic_write, dump_yaml, write_yaml


def test_yaml_is_human_readable():
    """日本語と改行が、ファイルを開いて書いたとおりに読める。"""
    text = dump_yaml({"body": "一行目\n二行目"})
    assert text == "body: |-\n  一行目\n  二行目\n"
    assert yaml.safe_load(text) == {"body": "一行目\n二行目"}


def test_write_replaces_content(tmp_path):
    """書き直すと中身が入れ替わり、一時ファイルは残らない。"""
    path = tmp_path / "data.yaml"
    atomic_write(path, "古い")
    atomic_write(path, "新しい")
    assert path.read_text(encoding="utf-8") == "新しい"
    assert list(tmp_path.iterdir()) == [path]


def test_interrupted_write_keeps_previous_file(tmp_path, monkeypatch):
    """書き込みが中断されても、前の内容が残り、一時ファイルも残らない。"""
    path = tmp_path / "data.yaml"
    atomic_write(path, "前の内容")

    def interrupted(src, dst):
        raise KeyboardInterrupt

    monkeypatch.setattr("shaberryta.storage.os.replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        atomic_write(path, "新しい内容")

    assert path.read_text(encoding="utf-8") == "前の内容"
    assert list(tmp_path.iterdir()) == [path]


def test_write_yaml_creates_missing_folder(tmp_path):
    """保存先のフォルダがまだなくても、作って書き込める(初回起動で data/ がない場合)。"""
    path = tmp_path / "data" / "sub" / "data.yaml"
    write_yaml(path, {"body": "メモ"})
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {"body": "メモ"}
