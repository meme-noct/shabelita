"""home モジュールのテスト: データフォルダの決め方、.env の読み込み順と見本のコピーを確かめる。"""

from pathlib import Path

import pytest

from shaberryta.config import ConfigError
from shaberryta.home import copy_env_example, resolve_home


@pytest.fixture
def user_dir(tmp_path):
    return tmp_path / "user"


def write_env(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_user_data_dir_is_default_home(user_dir):
    """何も指定しなければ、OS のユーザーデータフォルダをデータフォルダにする。"""
    resolved = resolve_home({}, user_dir)
    assert resolved.home == user_dir
    assert resolved.dotenv == {}


def test_later_env_file_wins(tmp_path, user_dir):
    """起動スクリプトの .env より、ユーザーデータフォルダ、データフォルダの .env の値を優先する。"""
    base = tmp_path / "repo"
    write_env(base / ".env", "A=base\nB=base\nC=base\nSHABERRYTA_HOME=../home\n")
    write_env(user_dir / ".env", "B=user\nC=user\n")
    write_env(tmp_path / "home" / ".env", "C=home\n")
    resolved = resolve_home({"SHABERRYTA_BASE_DIR": str(base)}, user_dir)
    assert resolved.dotenv["A"] == "base"
    assert resolved.dotenv["B"] == "user"
    assert resolved.dotenv["C"] == "home"


def test_os_env_wins_over_env_files_without_touching_os_env(tmp_path, user_dir):
    """OS の環境変数は .env より優先する。
    .env の値を OS の環境変数に入れない(APIキー等の機密情報が含まれる為)。"""
    write_env(user_dir / ".env", "A=dotenv\nSECRET=dummy-key\n")
    os_env = {"A": "os"}
    resolved = resolve_home(os_env, user_dir)
    assert resolved.env["A"] == "os"
    assert resolved.env["SECRET"] == "dummy-key"
    assert os_env == {"A": "os"}


def test_os_env_home_wins_over_env_files(tmp_path, user_dir):
    """OS の環境変数で指定したデータフォルダは、どの .env の指定よりも優先する。"""
    write_env(user_dir / ".env", "SHABERRYTA_HOME=from-user-env\n")
    os_home = tmp_path / "os-home"
    assert resolve_home({"SHABERRYTA_HOME": str(os_home)}, user_dir).home == os_home


def test_user_env_home_wins_over_base_env(tmp_path, user_dir):
    """ユーザーデータフォルダの .env での指定は、起動スクリプトの .env での指定より優先する。"""
    base = tmp_path / "repo"
    write_env(base / ".env", "SHABERRYTA_HOME=from-base\n")
    write_env(user_dir / ".env", "SHABERRYTA_HOME=from-user\n")
    resolved = resolve_home({"SHABERRYTA_BASE_DIR": str(base)}, user_dir)
    assert resolved.home == user_dir / "from-user"


def test_relative_home_in_env_file_is_based_on_its_folder(tmp_path, user_dir):
    """.env に書いた相対パスは、起動したフォルダではなくその .env のフォルダを基準にする。"""
    base = tmp_path / "repo"
    write_env(base / ".env", "SHABERRYTA_HOME=my-data\n")
    resolved = resolve_home({"SHABERRYTA_BASE_DIR": str(base)}, user_dir)
    assert resolved.home == tmp_path / "repo" / "my-data"


def test_relative_home_in_os_env_is_rejected(user_dir):
    """基準があいまいな OS の環境変数での相対パスは、推測せずエラーにする。"""
    with pytest.raises(ConfigError, match="SHABERRYTA_HOME"):
        resolve_home({"SHABERRYTA_HOME": "my-data"}, user_dir)


def test_home_in_home_env_is_rejected(tmp_path, user_dir):
    """データフォルダの .env にデータフォルダを書くと循環するので、黙って無視せずエラーにする。"""
    home = tmp_path / "home"
    write_env(home / ".env", "SHABERRYTA_HOME=elsewhere\n")
    with pytest.raises(ConfigError, match="SHABERRYTA_HOME"):
        resolve_home({"SHABERRYTA_HOME": str(home)}, user_dir)


def test_home_may_be_written_in_user_env_when_it_is_home(user_dir):
    """データフォルダがユーザーデータフォルダのままなら、その .env での指定はエラーにしない。"""
    write_env(user_dir / ".env", f"SHABERRYTA_HOME={user_dir}\nA=1\n")
    resolved = resolve_home({}, user_dir)
    assert resolved.home == user_dir
    assert resolved.dotenv == {"SHABERRYTA_HOME": str(user_dir), "A": "1"}


def test_missing_base_env_file_is_skipped(tmp_path, user_dir):
    """起動スクリプトは .env の有無にかかわらず場所を渡すので、ファイルがなくても起動できる。"""
    resolved = resolve_home({"SHABERRYTA_BASE_DIR": str(tmp_path)}, user_dir)
    assert resolved.home == user_dir


def test_relative_base_dir_is_rejected(user_dir):
    """起動時のカレントディレクトリを基準とした相対パスは、
    ユーザーにとって意図しない場所を指す可能性があるためエラーにする。"""
    with pytest.raises(ConfigError, match="SHABERRYTA_BASE_DIR"):
        resolve_home({"SHABERRYTA_BASE_DIR": "repo"}, user_dir)


def test_base_dir_is_kept_for_later_use(tmp_path, user_dir):
    """起動スクリプトのフォルダは、.env 以外(同梱のアシスタントなど)の基準にも使えるよう残す。"""
    assert resolve_home({"SHABERRYTA_BASE_DIR": str(tmp_path)}, user_dir).base_dir == tmp_path
    assert resolve_home({}, user_dir).base_dir is None


def test_empty_home_is_treated_as_missing(tmp_path, user_dir):
    """空のまま書いたデータフォルダの指定は、未設定として扱う。"""
    base = tmp_path / "repo"
    write_env(base / ".env", "SHABERRYTA_HOME=\n")
    resolved = resolve_home(
        {"SHABERRYTA_HOME": "", "SHABERRYTA_BASE_DIR": str(base)}, user_dir
    )
    assert resolved.home == user_dir


def test_env_example_is_copied_to_home(tmp_path):
    """起動スクリプトの .env.example が、.env として読み込まれない名前のまま HOME に用意される。"""
    write_env(tmp_path / "repo" / ".env.example", "# OPENROUTER_API_KEY=\n")
    home = tmp_path / "home"
    copy_env_example(tmp_path / "repo", home)
    assert (home / ".env.example").read_text(encoding="utf-8") == "# OPENROUTER_API_KEY=\n"
    assert not (home / ".env").exists()


def test_env_example_is_kept_up_to_date(tmp_path):
    """HOME/.env.example は、起動のたびに最新の見本に置き換わる。"""
    write_env(tmp_path / "repo" / ".env.example", "# NEW=\n")
    home = tmp_path / "home"
    write_env(home / ".env.example", "# OLD=\n")
    copy_env_example(tmp_path / "repo", home)
    assert (home / ".env.example").read_text(encoding="utf-8") == "# NEW=\n"


@pytest.mark.parametrize("has_base_dir", [False, True])
def test_unavailable_env_example_does_not_stop_startup(tmp_path, has_base_dir):
    """.env.example を読み込めなくても起動は止めず、HOME には何も作らない。"""
    base_dir = tmp_path / "repo" if has_base_dir else None
    home = tmp_path / "home"
    copy_env_example(base_dir, home)
    assert not (home / ".env.example").exists()
