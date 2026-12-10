"""config モジュールのテスト: TOML 設定と環境変数の読み込みを確かめる。"""

import re
from pathlib import Path

import pytest

from shabelita.config import (
    DEFAULT_ASSISTANT_FOLDER,
    DEFAULT_CHAT_MAX_TURNS,
    DEFAULT_CHAT_MODEL,
    DEFAULT_LISTEN_HOST,
    DEFAULT_LISTEN_PORT,
    DEFAULT_PANEL_PLUGINS,
    Config,
    ConfigError,
    ensure_config_file,
    example_config_text,
    load_config,
    load_runtime_env,
    parse_config,
)


def test_example_config_runs_with_defaults():
    """自動で作られた見本の設定ファイルのままなら、既定値で動く(既定値の変更も反映される)。"""
    assert parse_config(example_config_text()) == Config()


def test_example_config_documents_actual_defaults():
    """見本のコメントに書いた既定値は、行頭の # を外してもそのまま使える正しい値である。"""
    uncommented = re.sub(r"(?m)^# (\w+ = .*)$", r"\1", example_config_text())
    config = parse_config(uncommented)
    assert config.server == Config().server
    assert config.panel.plugins == DEFAULT_PANEL_PLUGINS
    assert config.panel.plugin_dir is None
    assert config.assistant.folder == DEFAULT_ASSISTANT_FOLDER
    assert config.chat.model == DEFAULT_CHAT_MODEL
    assert config.chat.max_turns == DEFAULT_CHAT_MAX_TURNS
    assert config.chat.repetition_penalty is None


def test_missing_config_file_is_created_from_example(tmp_path):
    """設定ファイルがなければ、編集すべき場所に見本が用意される。"""
    path = tmp_path / "config" / "config.toml"
    assert ensure_config_file(path) is True
    assert path.read_text(encoding="utf-8") == example_config_text()


def test_existing_config_file_is_not_overwritten(tmp_path):
    """ユーザーが編集した設定ファイルを見本で上書きしない。"""
    path = tmp_path / "config.toml"
    path.write_text("[chat]\nmodel = 'my/model'\n", encoding="utf-8")
    assert ensure_config_file(path) is False
    assert path.read_text(encoding="utf-8") == "[chat]\nmodel = 'my/model'\n"


def test_allowed_hosts_are_read():
    """設定で追加したホスト名が許可リストに渡る。"""
    config = parse_config('[server]\nallowed_hosts = ["my-pc.local"]\n')
    assert config.server.allowed_hosts == ("my-pc.local",)


def test_removed_data_dir_is_rejected():
    """廃止した保存先の指定が残っていたら、黙って無視せず起動前に知らせる。"""
    with pytest.raises(ConfigError, match="SHABELITA_HOME"):
        parse_config('[storage]\ndata_dir = "D:/shabelita-data"\n')


def test_panel_config_is_read():
    """表示するプラグインとその順番、置き場所、プラグインごとの設定を変えられる。"""
    config = parse_config(
        '[panel]\nplugins = ["weather", "pc_status"]\nplugin_dir = "my-plugins"\n'
        '[plugins.weather]\ninterval = 600\ncity = "Tokyo"\n'
    )
    assert config.panel.plugins == ("weather", "pc_status")
    assert config.panel.plugin_dir == Path("my-plugins")
    assert config.panel.plugin_options == {"weather": {"interval": 600, "city": "Tokyo"}}


def test_assistant_folder_is_read():
    """話し相手にするアシスタントを、フォルダ名で切り替えられる。"""
    assert parse_config('[assistant]\nfolder = "my-waifu_2"\n').assistant.folder == "my-waifu_2"


def test_chat_config_is_read():
    """会話に使うモデルと、LLM へ送る往復数を設定で変えられる。"""
    config = parse_config('[chat]\nmodel = "dummy/model"\nmax_turns = 0\n')
    assert config.chat.model == "dummy/model"
    assert config.chat.max_turns == 0


def test_repetition_penalty_is_read_and_optional():
    """繰り返しの抑制度合いを設定でき、省略したときはモデルの既定に任せられる。"""
    assert parse_config("[chat]\nrepetition_penalty = 1.2\n").chat.repetition_penalty == 1.2
    assert parse_config("[chat]\nrepetition_penalty = 1\n").chat.repetition_penalty == 1.0
    assert parse_config("").chat.repetition_penalty is None


def test_custom_plugins_are_not_read_unless_configured():
    """追加プラグインのフォルダを指定しない限り、どこのファイルもプラグインとして実行しない。"""
    assert parse_config("[panel]\nplugins = []\n").panel.plugin_dir is None
    assert Config().panel.plugin_dir is None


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
    env = load_runtime_env({})
    assert env.listen_host == DEFAULT_LISTEN_HOST == "127.0.0.1"
    assert env.listen_port == DEFAULT_LISTEN_PORT
    assert env.openrouter_api_key is None


def test_runtime_env_from_env():
    """Docker 内などでは、待ち受けアドレスを環境変数で変えられる。"""
    env = load_runtime_env({"SHABELITA_HOST": "0.0.0.0", "SHABELITA_PORT": "9000"})
    assert env.listen_host == "0.0.0.0"
    assert env.listen_port == 9000


def test_removed_config_path_env_is_rejected():
    """廃止した設定ファイルの場所の指定が残っていたら、黙って無視せず起動前に知らせる。"""
    with pytest.raises(ConfigError, match="config/config.toml"):
        load_runtime_env({"SHABERRYTA_CONFIG": "a.toml"})


def test_old_env_names_are_rejected_with_new_names():
    """綴りを誤っていた旧名の環境変数は黙って無視せず、書き換え先の名前を添えて知らせる。"""
    with pytest.raises(ConfigError, match="SHABERRYTA_HOST → SHABELITA_HOST"):
        load_runtime_env({"SHABERRYTA_HOST": "0.0.0.0", "SHABELITA_PORT": "9000"})


def test_api_key_from_env():
    """OpenRouter の API キーは設定ファイルではなく環境変数(.env)から読む。"""
    assert load_runtime_env({"OPENROUTER_API_KEY": "dummy-key"}).openrouter_api_key == (
        "dummy-key"
    )


def test_empty_api_key_is_treated_as_missing():
    """.env に空のまま書いたキーは、未設定として扱う。"""
    assert load_runtime_env({"OPENROUTER_API_KEY": ""}).openrouter_api_key is None


@pytest.mark.parametrize("port", ["abc", "0", "65536"])
def test_invalid_port_is_rejected(port):
    """使えないポート番号は起動前に設定エラーとして知らせる。"""
    with pytest.raises(ConfigError):
        load_runtime_env({"SHABELITA_PORT": port})
