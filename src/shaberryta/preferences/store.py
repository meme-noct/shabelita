"""画面から変えるアプリ共通の設定の保存。

人が編集する設定(config.toml)とは分けて、YAML ファイル1つに保存する。
"""

import threading
from dataclasses import dataclass
from pathlib import Path

import yaml

from shaberryta.storage import StoreError, write_yaml


class PreferencesStoreError(StoreError):
    """設定ファイルを読めない・書けないときに送出する。"""


@dataclass(frozen=True)
class Preferences:
    # 会話のたびに、システムプロンプトの末尾へ付け足す指示
    extra_prompt: str = ""


class PreferencesStore:
    """エンドユーザーがファイルを直接編集するパターンを考慮し、メモリ上に持たず、操作のたびにファイルを読み込み直す。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> Preferences:
        """ファイルやキーがなければ既定値。"""
        with self._lock:
            return self._read()[1]

    def save(self, preferences: Preferences) -> None:
        with self._lock:
            # 読めないファイルは上書きしない。知らない項目は残す
            data, _ = self._read()
            data["extra_prompt"] = preferences.extra_prompt
            try:
                write_yaml(self.path, data)
            except (OSError, UnicodeError) as e:
                raise PreferencesStoreError(
                    f"設定ファイルに書き込めません: {self.path}: {e}"
                ) from e

    def _read(self) -> tuple[dict, Preferences]:
        """ファイルの中身そのものと、そこから読んだ設定を返す。"""
        try:
            data = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}, Preferences()
        except (OSError, UnicodeError) as e:
            raise PreferencesStoreError(f"設定ファイルを読めません: {self.path}: {e}") from e
        except yaml.YAMLError as e:
            raise PreferencesStoreError(
                f"設定ファイルを YAML として読めません: {self.path}: {e}"
            ) from e

        if data is None:
            return {}, Preferences()
        if not isinstance(data, dict) or not isinstance(data.get("extra_prompt", ""), str):
            raise PreferencesStoreError(f"設定ファイルの形式が正しくありません: {self.path}")
        return data, Preferences(extra_prompt=data.get("extra_prompt", ""))
