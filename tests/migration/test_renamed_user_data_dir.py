"""migration.renamed_user_data_dir(旧名のユーザーデータフォルダからの移行)のテスト。"""

import shutil
from pathlib import Path

import pytest

from shabelita.migration.legacy_layout import MigrationError
from shabelita.migration.renamed_user_data_dir import v_0_3_migrate_renamed_user_data_dir


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_old_dir_is_copied_with_contents(tmp_path):
    """名前を訂正しても、旧名のフォルダにあった .env やデータを引き継いで起動できる。"""
    old, new = tmp_path / "shaberryta", tmp_path / "shabelita"
    _write(old / ".env", "OPENROUTER_API_KEY=dummy-key\n")
    _write(old / "data" / "conversations" / "a.yaml", "id: a\n")

    report = v_0_3_migrate_renamed_user_data_dir(old, new)

    assert (new / ".env").read_text(encoding="utf-8") == "OPENROUTER_API_KEY=dummy-key\n"
    assert (new / "data" / "conversations" / "a.yaml").read_text(encoding="utf-8") == "id: a\n"
    assert (old / ".env").is_file()
    assert any("コピーしました" in m for m in report.messages)


def test_existing_new_dir_is_left_untouched(tmp_path):
    """新しい名前のフォルダがあれば、移行済みとみなして中身を変えず、毎回の起動で騒がない。"""
    old, new = tmp_path / "shaberryta", tmp_path / "shabelita"
    _write(old / ".env", "A=old\n")
    _write(new / ".env", "A=new\n")

    report = v_0_3_migrate_renamed_user_data_dir(old, new)

    assert (new / ".env").read_text(encoding="utf-8") == "A=new\n"
    assert report.messages == []


def test_nothing_happens_without_old_dir(tmp_path):
    """旧名のフォルダがなければ(新規の利用者)、何も作らない。"""
    new = tmp_path / "shabelita"

    report = v_0_3_migrate_renamed_user_data_dir(tmp_path / "shaberryta", new)

    assert not new.exists()
    assert report.messages == []


def test_failed_copy_leaves_no_partial_dir(tmp_path, monkeypatch):
    """コピーに失敗したら起動を止め、作りかけのフォルダを移行済みと取り違えないよう残さない。"""
    old, new = tmp_path / "shaberryta", tmp_path / "shabelita"
    _write(old / ".env", "A=1\n")

    def broken_copytree(source, dest, *args, **kwargs):
        Path(dest).mkdir()
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copytree", broken_copytree)
    with pytest.raises(MigrationError):
        v_0_3_migrate_renamed_user_data_dir(old, new)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["shaberryta"]
