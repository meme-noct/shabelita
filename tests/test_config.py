"""config モジュールのテスト: TOML 設定と環境変数の読み込みを確かめる。"""

from pathlib import Path

import pytest

from shaberryta.config import (
    DEFAULT_ASSISTANT_FOLDER,
    DEFAULT_CHAT_MAX_TURNS,
    DEFAULT_CHAT_MODEL,
    DEFAULT_CONFIG_PATH,
    DEFAULT_LISTEN_HOST,
    DEFAULT_LISTEN_PORT,
    DEFAULT_PANEL_PLUGINS,
    DEFAULT_PLUGIN_DIR,
    Config,
    ConfigError,
    load_config,
    load_runtime_settings,
    parse_config,
)


def test_example_config_is_valid():
    """リポジトリの見本設定は、そのままコピーして使える正しい内容である。"""
    text = (Path(__file__).parent.parent / "config.example.toml").read_text(encoding="utf-8")
    config = parse_config(text)
    assert config.server == Config().server
    assert config.storage == Config().storage
    assert config.panel.plugins == DEFAULT_PANEL_PLUGINS
    assert config.panel.plugin_dir == DEFAULT_PLUGIN_DIR
    assert config.assistant.folder == DEFAULT_ASSISTANT_FOLDER
    assert config.chat.model == DEFAULT_CHAT_MODEL
    assert config.chat.max_turns == DEFAULT_CHAT_MAX_TURNS


def test_allowed_hosts_are_read():
    """設定で追加したホスト名が許可リストに渡る。"""
    config = parse_config('[server]\nallowed_hosts = ["my-pc.local"]\n')
    assert config.server.allowed_hosts == ("my-pc.local",)


def test_data_dir_is_read():
    """メモなどの保存先を設定で変えられる。"""
    config = parse_config('[storage]\ndata_dir = "D:/shaberryta-data"\n')
    assert config.storage.data_dir == Path("D:/shaberryta-data")


def test_panel_settings_are_read():
    """表示するプラグインとその順番、置き場所、プラグインごとの設定を変えられる。"""
    config = parse_config(
        '[panel]\nplugins = ["weather", "pc_status"]\nplugin_dir = "my-plugins"\n'
        '[plugins.weather]\ninterval = 600\ncity = "Tokyo"\n'
    )
    assert config.panel.plugins == ("weather", "pc_status")
    assert config.panel.plugin_dir == Path("my-plugins")
    assert config.panel.plugin_settings == {"weather": {"interval": 600, "city": "Tokyo"}}


def test_assistant_folder_is_read():
    """話し相手にするアシスタントを、フォルダ名で切り替えられる。"""
    assert parse_config('[assistant]\nfolder = "my-waifu_2"\n').assistant.folder == "my-waifu_2"


def test_chat_settings_are_read():
    """会話に使うモデルと、LLM へ送る往復数を設定で変えられる。"""
    config = parse_config('[chat]\nmodel = "dummy/model"\nmax_turns = 0\n')
    assert config.chat.model == "dummy/model"
    assert config.chat.max_turns == 0


def test_repetition_penalty_is_read_and_optional():
    """繰り返しの抑制度合いを設定でき、省略したときはモデルの既定に任せられる。"""
    assert parse_config("[chat]\nrepetition_penalty = 1.2\n").chat.repetition_penalty == 1.2
    assert parse_config("[chat]\nrepetition_penalty = 1\n").chat.repetition_penalty == 1.0
    assert parse_config("").chat.repetition_penalty is None


def test_panel_can_be_emptied():
    """情報パネルのプラグインをすべて外せる。"""
    assert parse_config("[panel]\nplugins = []\n").panel.plugins == ()


def test_empty_config_uses_defaults():
    """設定項目を省略しても既定値で動く。"""
    assert parse_config("") == Config()


@pytest.mark.parametrize(
    "text",
    [
        "[server\n",
        "server = 1\n",
        "storage = 1\n",
        '[storage]\ndata_dir = ""\n',
        "[storage]\ndata_dir = 1\n",
        '[panel]\nplugins = "pc_status"\n',
        '[panel]\nplugin_dir = ""\n',
        "plugins = 1\n",
        "[plugins]\npc_status = 1\n",
        '[server]\nallowed_hosts = "my-pc.local"\n',
        "[server]\nallowed_hosts = [1]\n",
        "assistant = 1\n",
        '[assistant]\nfolder = ""\n',
        "[assistant]\nfolder = 1\n",
        '[chat]\nmodel = ""\n',
        "[chat]\nmax_turns = -1\n",
        "[chat]\nmax_turns = 1.5\n",
        "[chat]\nmax_turns = true\n",
        "[chat]\nrepetition_penalty = -0.1\n",
        "[chat]\nrepetition_penalty = 2.5\n",
        '[chat]\nrepetition_penalty = "1.1"\n',
        "[chat]\nrepetition_penalty = true\n",
    ],
)
def test_invalid_config_is_rejected(text):
    """壊れた設定は黙って無視せず、設定エラーとして利用者に知らせる。"""
    with pytest.raises(ConfigError):
        parse_config(text)


@pytest.mark.parametrize("folder", ["..", "../secret", "a/b", "a\\b","C:/assistants/x", "."])
def test_assistant_folder_cannot_be_a_path(folder):
    """アシスタントはフォルダ名でしか指定できず、assistants/ の外のファイルを読ませられない。"""
    with pytest.raises(ConfigError):
        parse_config(f"[assistant]\nfolder = '{folder}'\n")


def test_missing_config_file_uses_defaults(tmp_path):
    """設定ファイルを用意しなくても起動できる。"""
    assert load_config(tmp_path / "missing.toml") == Config()


def test_runtime_defaults_listen_only_on_loopback():
    """環境変数を指定しなければ、ホスト自身からしか接続できないアドレスで待ち受ける。"""
    settings = load_runtime_settings({})
    assert settings.listen_host == DEFAULT_LISTEN_HOST == "127.0.0.1"
    assert settings.listen_port == DEFAULT_LISTEN_PORT
    assert settings.config_path == DEFAULT_CONFIG_PATH
    assert settings.openrouter_api_key is None


def test_runtime_settings_from_env():
    """Docker 内などでは、待ち受けアドレスと設定ファイルの場所を環境変数で変えられる。"""
    settings = load_runtime_settings(
        {"SHABERRYTA_HOST": "0.0.0.0", "SHABERRYTA_PORT": "9000", "SHABERRYTA_CONFIG": "a.toml"}
    )
    assert settings.listen_host == "0.0.0.0"
    assert settings.listen_port == 9000
    assert settings.config_path == Path("a.toml")


def test_api_key_from_env():
    """OpenRouter の API キーは設定ファイルではなく環境変数(.env)から読む。"""
    assert load_runtime_settings({"OPENROUTER_API_KEY": "dummy-key"}).openrouter_api_key == (
        "dummy-key"
    )


def test_empty_api_key_is_treated_as_missing():
    """.env に空のまま書いたキーは、未設定として扱う。"""
    assert load_runtime_settings({"OPENROUTER_API_KEY": ""}).openrouter_api_key is None


@pytest.mark.parametrize("port", ["abc", "0", "65536"])
def test_invalid_port_is_rejected(port):
    """使えないポート番号は起動前に設定エラーとして知らせる。"""
    with pytest.raises(ConfigError):
        load_runtime_settings({"SHABERRYTA_PORT": port})
