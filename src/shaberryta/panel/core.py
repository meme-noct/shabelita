"""情報パネルのプラグイン機構。

プラグインは Python のモジュールで、次のものを定義する。

- collect(ctx): 表示する項目(Item)のリストを返す関数。async 関数でもよい。
  ctx は PluginContext で、プラグインに渡す値をまとめたもの
- TITLE: 表示名(省略するとプラグイン名)
- DEFAULT_INTERVAL: 更新間隔の秒数(省略すると 60 秒)

プラグインの失敗(読み込み・例外・時間切れ・返り値の誤り)は、そのプラグインの結果に
エラーとして入れるだけにし、他のプラグインやアプリを止めない。

.env の値は os.environ に入れていないため、プラグインが必要とする値は ctx で明示的に渡す。
"""

import asyncio
import importlib
import importlib.util
import inspect
import logging
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

logger = logging.getLogger(__name__)

BUILTIN_PACKAGE = "shaberryta.panel.plugins"
USER_MODULE_PREFIX = "shaberryta_user_plugins"
FALLBACK_INTERVAL = 60.0
MIN_INTERVAL = 1.0
COLLECT_TIMEOUT = 10.0

# プラグイン名はファイル名とモジュール名にそのまま使うため、識別子の形に限る
_NAME_PATTERN = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class Item:
    """情報パネルに表示する1項目。"""

    label: str
    value: str


@dataclass(frozen=True)
class PluginContext:
    """collect に渡す値。渡すものが増えたら、ここに項目を足す。"""

    # 設定ファイルの [plugins.<名前>] から interval と title を除いたもの。呼び出しごとの複製
    options: dict[str, Any]
    # データフォルダ(SHABERRYTA_HOME)
    data_dir: Path


@dataclass(frozen=True)
class PluginResult:
    items: tuple[Item, ...] = ()
    error: str | None = None
    updated_at: datetime | None = None


@dataclass
class Plugin:
    name: str
    title: str
    interval: float
    collect: Callable[[PluginContext], Any] | None = None
    options: dict[str, Any] = field(default_factory=dict)
    # 読み込みに失敗したときの理由。このときは collect を呼ばずにエラーを返す
    load_error: str | None = None


class PluginLoadError(Exception):
    pass


def load_plugins(
    names: tuple[str, ...], plugin_dir: Path | None, options: Mapping[str, Mapping[str, Any]]
) -> list[Plugin]:
    """設定で有効にしたプラグインを読み込む。読み込めないものもエラーを持った Plugin として返す。

    plugin_dir は追加プラグインのフォルダ。None なら組み込みのプラグインだけを探す。
    """
    plugins = []
    for name in names:
        plugin_options = dict(options.get(name, {}))
        title = plugin_options.pop("title", None)
        interval = plugin_options.pop("interval", None)
        try:
            module = _import_plugin(name, plugin_dir)
            collect = getattr(module, "collect", None)
            if not callable(collect):
                raise PluginLoadError("collect 関数が定義されていません")
            plugins.append(
                Plugin(
                    name=name,
                    title=_title(title, getattr(module, "TITLE", None), name),
                    interval=_interval(interval, getattr(module, "DEFAULT_INTERVAL", None)),
                    collect=collect,
                    options=plugin_options,
                )
            )
        except Exception as e:
            logger.exception("プラグイン %s を読み込めません", name)
            plugins.append(
                Plugin(
                    name=name,
                    title=_title(title, None, name),
                    interval=_interval(interval, None),
                    load_error=f"プラグインを読み込めません: {_describe(e)}",
                )
            )
    return plugins


def _import_plugin(name: str, plugin_dir: Path | None) -> ModuleType:
    """追加プラグインのフォルダを先に探し、なければ組み込みから読み込む。"""
    if not _NAME_PATTERN.match(name):
        raise PluginLoadError(f"プラグイン名は英小文字・数字・_ で書いてください: {name!r}")

    path = plugin_dir / f"{name}.py" if plugin_dir is not None else None
    if path is not None and path.is_file():
        module_name = f"{USER_MODULE_PREFIX}.{name}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise PluginLoadError(f"読み込めないファイルです: {path}")
        module = importlib.util.module_from_spec(spec)
        # dataclass などはモジュールが sys.modules にある前提で動くため、実行前に登録する
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[module_name]
            raise
        return module

    try:
        return importlib.import_module(f"{BUILTIN_PACKAGE}.{name}")
    except ModuleNotFoundError as e:
        if e.name == f"{BUILTIN_PACKAGE}.{name}":
            if path is None:
                raise PluginLoadError(
                    f"組み込みのプラグイン {name} はありません"
                    "(追加プラグインを使うには [panel] plugin_dir を設定してください)"
                ) from e
            raise PluginLoadError(f"{path} も組み込みのプラグインも見つかりません") from e
        raise


def _title(configured: Any, declared: Any, name: str) -> str:
    for candidate in (configured, declared):
        if isinstance(candidate, str) and candidate:
            return candidate
    return name


def _interval(configured: Any, declared: Any) -> float:
    for candidate in (configured, declared):
        if isinstance(candidate, int | float) and not isinstance(candidate, bool):
            return max(float(candidate), MIN_INTERVAL)
    return FALLBACK_INTERVAL


def _describe(error: BaseException) -> str:
    message = str(error)
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


class Panel:
    """プラグインの結果を更新間隔のあいだ使い回し、同じプラグインを同時に何度も呼ばない。"""

    def __init__(
        self,
        plugins: list[Plugin],
        data_dir: Path,
        timeout: float = COLLECT_TIMEOUT,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    ) -> None:
        self.plugins = {p.name: p for p in plugins}
        self._data_dir = data_dir
        self._timeout = timeout
        self._monotonic = monotonic
        self._now = now
        self._cache: dict[str, tuple[float, PluginResult]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        # 同期プラグインの直近の呼び出し
        self._running: dict[str, asyncio.Task[Any]] = {}

    async def result(self, name: str) -> PluginResult:
        """プラグインの最新の結果。未知の名前なら KeyError。"""
        plugin = self.plugins[name]
        lock = self._locks.setdefault(name, asyncio.Lock())
        async with lock:
            cached = self._cache.get(name)
            if cached and self._monotonic() - cached[0] < plugin.interval:
                return cached[1]
            result = await self._collect(plugin)
            self._cache[name] = (self._monotonic(), result)
            return result

    async def _collect(self, plugin: Plugin) -> PluginResult:
        if plugin.load_error is not None or plugin.collect is None:
            return PluginResult(error=plugin.load_error, updated_at=self._now())
        try:
            if inspect.iscoroutinefunction(plugin.collect):
                call = plugin.collect(self._context(plugin))
                raw = await asyncio.wait_for(call, self._timeout)
            else:
                raw = await self._collect_in_thread(plugin)
            items = _validate_items(raw)
        except TimeoutError:
            return PluginResult(
                error=f"{self._timeout:g} 秒以内に応答がありませんでした", updated_at=self._now()
            )
        except Exception as e:
            logger.exception("プラグイン %s の実行に失敗しました", plugin.name)
            return PluginResult(error=_describe(e), updated_at=self._now())
        return PluginResult(items=items, updated_at=self._now())

    def _context(self, plugin: Plugin) -> PluginContext:
        # プラグインが options を書き換えても次の呼び出しに残らないよう、毎回複製する
        return PluginContext(options=dict(plugin.options), data_dir=self._data_dir)

    async def _collect_in_thread(self, plugin: Plugin) -> Any:
        """同期関数の collect を別スレッドで呼ぶ。時間内に終わらなければ TimeoutError。

        スレッドは外から止められないので、前の呼び出しが終わっていなければ新しく呼ばずに
        その完了を待つ。固まったプラグインがスレッドを使い切るのを防ぐため。
        """
        task = self._running.get(plugin.name)
        if task is None or task.done():
            call = asyncio.to_thread(plugin.collect, self._context(plugin))
            task = self._running[plugin.name] = asyncio.create_task(call)
        # wait_for と違い、wait は時間切れでもタスクを取り消さないので、実行中かどうかを追える
        done, _ = await asyncio.wait({task}, timeout=self._timeout)
        if not done:
            raise TimeoutError
        return task.result()


def _validate_items(raw: Any) -> tuple[Item, ...]:
    if not isinstance(raw, list | tuple):
        raise TypeError(f"collect は Item のリストを返してください(返り値: {type(raw).__name__})")
    for item in raw:
        if not isinstance(item, Item):
            raise TypeError(f"collect の返り値に Item 以外が含まれています: {item!r}")
        if not isinstance(item.label, str) or not isinstance(item.value, str):
            raise TypeError(f"Item の label と value は文字列にしてください: {item!r}")
    return tuple(raw)
