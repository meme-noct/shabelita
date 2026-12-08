"""assistant.portrait モジュールのテスト: SillyTavern と同じ規約で立ち絵を探せるか確かめる。"""

import pytest

from shaberryta.assistant.portrait import find_portrait


def test_png_is_found(tmp_path):
    """フォルダ直下の <表情名>.png が立ち絵になる。"""
    (tmp_path / "neutral.png").write_bytes(b"dummy")
    assert find_portrait(tmp_path, "neutral") == tmp_path / "neutral.png"


def test_webp_is_found(tmp_path):
    """WebP の立ち絵も使える。"""
    (tmp_path / "neutral.webp").write_bytes(b"dummy")
    assert find_portrait(tmp_path, "neutral") == tmp_path / "neutral.webp"


def test_png_wins_over_webp(tmp_path):
    """同じ表情の PNG と WebP があれば、決まったほう(PNG)を使う。"""
    (tmp_path / "neutral.webp").write_bytes(b"dummy")
    (tmp_path / "neutral.png").write_bytes(b"dummy")
    assert find_portrait(tmp_path, "neutral") == tmp_path / "neutral.png"


def test_missing_portrait_is_none(tmp_path):
    """画像やフォルダがなくても失敗せず、「ない」と分かる。"""
    (tmp_path / "joy.png").write_bytes(b"dummy")
    assert find_portrait(tmp_path, "neutral") is None
    assert find_portrait(tmp_path / "missing", "neutral") is None


def test_unsupported_format_is_ignored(tmp_path):
    """対応していない形式の画像は立ち絵として扱わない。"""
    (tmp_path / "neutral.gif").write_bytes(b"dummy")
    assert find_portrait(tmp_path, "neutral") is None


@pytest.mark.parametrize("expression", ["../secret", "sub/neutral", "neutral.png", ""])
def test_expression_cannot_escape_folder(tmp_path, expression):
    """表情名を細工しても、立ち絵フォルダの外のファイルを返さない。"""
    (tmp_path / "secret.png").write_bytes(b"dummy")
    portraits = tmp_path / "portraits"
    (portraits / "sub").mkdir(parents=True)
    (portraits / "sub" / "neutral.png").write_bytes(b"dummy")
    assert find_portrait(portraits, expression) is None
