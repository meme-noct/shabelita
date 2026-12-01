"""画面から変えるアプリ共通の設定の保存。

人が編集する設定(config.toml)とは分けて、YAML ファイル1つに保存する。
"""

import threading
from dataclasses import dataclass
from pathlib import Path

import yaml

from shaberryta.storage import StoreError, write_yaml

SETTINGS_FILE_NAME = "settings.yaml"


class SettingsStoreError(StoreError):
    """設定のファイルを読めない・書けないときに送出する。"""


@dataclass(frozen=True)
class Settings:
    # 会話のたびに、システムプロンプトの末尾へ付け足す指示
    extra_prompt: str = ""


class SettingsStore:
    """人がファイルを直接直すこともあるため、メモリに持たず、操作のたびにファイルを読む。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> Settings:
        """ファイルや項目がなければ既定値。"""
        with self._lock:
            return self._read()[1]

    def save(self, settings: Settings) -> None:
        with self._lock:
            # 読めないファイルは上書きしない。知らない項目は残す
            data, _ = self._read()
            data["extra_prompt"] = settings.extra_prompt
            try:
                write_yaml(self.path, data)
            except (OSError, UnicodeError) as e:
                raise SettingsStoreError(f"設定のファイルに書き込めません: {self.path}: {e}") from e

    def _read(self) -> tuple[dict, Settings]:
        """ファイルの中身そのものと、そこから読んだ設定を返す。"""
        try:
            data = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}, Settings()
        except (OSError, UnicodeError) as e:
            raise SettingsStoreError(f"設定のファイルを読めません: {self.path}: {e}") from e
        except yaml.YAMLError as e:
            raise SettingsStoreError(
                f"設定のファイルを YAML として読めません: {self.path}: {e}"
            ) from e

        if data is None:
            return {}, Settings()
        if not isinstance(data, dict) or not isinstance(data.get("extra_prompt", ""), str):
            raise SettingsStoreError(f"設定のファイルの形式が正しくありません: {self.path}")
        return data, Settings(extra_prompt=data.get("extra_prompt", ""))
