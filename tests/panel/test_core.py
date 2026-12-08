"""panel.core モジュールのテスト: プラグインの読み込み・結果の使い回し・失敗の分離を確かめる。"""

import asyncio
import textwrap
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from shaberryta.panel.core import (
    FALLBACK_INTERVAL,
    MIN_INTERVAL,
    Item,
    Panel,
    Plugin,
    load_plugins,
)

FIXED_NOW = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
DATA_DIR = Path("dummy-home")


def write_plugin(plugin_dir, name, source):
    plugin_dir.mkdir(exist_ok=True)
    (plugin_dir / f"{name}.py").write_text(textwrap.dedent(source), encoding="utf-8")


HELLO = """
    from shaberryta.panel import Item

    TITLE = "あいさつ"
    DEFAULT_INTERVAL = 30

    def collect(ctx):
        return [Item("挨拶", ctx.options.get("greeting", "こんにちは")), Item("件数", "2")]
"""


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value


def make_panel(plugins, **kwargs):
    kwargs.setdefault("now", lambda: FIXED_NOW)
    kwargs.setdefault("data_dir", DATA_DIR)
    return Panel(plugins, **kwargs)


def counting_plugin(name="counter", interval=10.0):
    calls = []

    def collect(ctx):
        calls.append(ctx)
        return [Item("回数", str(len(calls)))]

    return Plugin(name=name, title=name, interval=interval, collect=collect), calls


# --- 読み込み ---


def test_user_plugin_adds_items_without_changing_core(tmp_path):
    """プラグインのファイルを置いて設定で有効にすると、本体を変えずに複数の項目が増える。"""
    write_plugin(tmp_path, "hello", HELLO)
    [plugin] = load_plugins(("hello",), tmp_path, {})
    assert plugin.load_error is None
    assert plugin.title == "あいさつ"
    assert plugin.interval == 30
    result = asyncio.run(make_panel([plugin]).result("hello"))
    assert result.items == (Item("挨拶", "こんにちは"), Item("件数", "2"))


def test_options_override_title_and_interval_and_reach_plugin(tmp_path):
    """設定で表示名と更新間隔を変えられ、それ以外の設定はプラグインに渡る。"""
    write_plugin(tmp_path, "hello", HELLO)
    options = {"hello": {"title": "朝", "interval": 120, "greeting": "おはよう"}}
    [plugin] = load_plugins(("hello",), tmp_path, options)
    assert plugin.title == "朝"
    assert plugin.interval == 120
    assert plugin.options == {"greeting": "おはよう"}
    result = asyncio.run(make_panel([plugin]).result("hello"))
    assert result.items[0] == Item("挨拶", "おはよう")


def test_defaults_when_plugin_declares_nothing(tmp_path):
    """表示名や更新間隔を書かない最小のプラグインも動く。"""
    write_plugin(tmp_path, "tiny", "def collect(ctx):\n    return []\n")
    [plugin] = load_plugins(("tiny",), tmp_path, {})
    assert plugin.title == "tiny"
    assert plugin.interval == FALLBACK_INTERVAL


def test_too_short_interval_is_raised_to_minimum(tmp_path):
    """更新間隔を極端に短くしても、サーバーや外部 API を呼び続けないようにする。"""
    write_plugin(tmp_path, "hello", HELLO)
    [plugin] = load_plugins(("hello",), tmp_path, {"hello": {"interval": 0}})
    assert plugin.interval == MIN_INTERVAL


def test_builtin_plugin_is_loaded(tmp_path):
    """組み込みのプラグインは、フォルダに置かなくても名前だけで使える。"""
    [plugin] = load_plugins(("pc_status",), tmp_path / "no-such-dir", {})
    assert plugin.load_error is None
    assert plugin.title == "PC の状態"


def test_without_plugin_dir_only_builtin_is_used(tmp_path, monkeypatch):
    """追加プラグインのフォルダを指定しなければ、組み込みだけを使い、見つからない理由も伝える。"""
    monkeypatch.chdir(tmp_path)
    write_plugin(tmp_path / "plugins", "hello", HELLO)
    builtin, missing = load_plugins(("pc_status", "hello"), None, {})
    assert builtin.load_error is None
    assert missing.load_error is not None
    assert "plugin_dir" in missing.load_error


def test_user_plugin_overrides_builtin(tmp_path):
    """組み込みと同じ名前の追加プラグインを置くと、自作のほうが使われる。"""
    write_plugin(tmp_path, "pc_status", HELLO)
    [plugin] = load_plugins(("pc_status",), tmp_path, {})
    assert plugin.title == "あいさつ"


def test_plugin_using_dataclass_can_be_loaded(tmp_path):
    """追加プラグインの中で dataclass などの標準的な書き方が使える。"""
    write_plugin(
        tmp_path,
        "with_dataclass",
        """
        from dataclasses import dataclass
        from shaberryta.panel import Item

        @dataclass
        class Reading:
            value: int

        def collect(ctx):
            return [Item("値", str(Reading(1).value))]
        """,
    )
    [plugin] = load_plugins(("with_dataclass",), tmp_path, {})
    assert plugin.load_error is None


@pytest.mark.parametrize(
    ("name", "source"),
    [
        ("missing", None),
        ("broken", "def collect(ctx):\n    return [\n"),
        ("raises", "raise RuntimeError('import failed')\n"),
        ("no_collect", "TITLE = 'x'\n"),
        ("../escape", None),
    ],
)
def test_load_failure_is_isolated(tmp_path, name, source):
    """読み込めないプラグインがあっても起動は止まらず、その欄にだけ理由が出て他は使える。"""
    if source is not None:
        write_plugin(tmp_path, name, source)
    write_plugin(tmp_path, "hello", HELLO)
    failed, ok = load_plugins((name, "hello"), tmp_path, {})

    assert failed.name == name
    assert failed.load_error
    assert ok.load_error is None

    panel = make_panel([failed, ok])
    assert asyncio.run(panel.result(name)).error == failed.load_error
    assert asyncio.run(panel.result("hello")).error is None


# --- 実行と結果の使い回し ---


def test_result_is_reused_within_interval():
    """更新間隔のあいだは結果を使い回し、タブが増えても外部への問い合わせを増やさない。"""
    plugin, calls = counting_plugin(interval=10.0)
    clock = FakeClock()
    panel = make_panel([plugin], monotonic=clock)

    asyncio.run(panel.result("counter"))
    clock.value = 9.9
    asyncio.run(panel.result("counter"))
    assert len(calls) == 1

    clock.value = 10.0
    result = asyncio.run(panel.result("counter"))
    assert len(calls) == 2
    assert result.items == (Item("回数", "2"),)


def test_concurrent_requests_collect_once():
    """同時に問い合わせが来ても、プラグインは1回だけ呼ばれる。"""
    plugin, calls = counting_plugin()
    panel = make_panel([plugin])

    async def main():
        return await asyncio.gather(*(panel.result("counter") for _ in range(5)))

    results = asyncio.run(main())
    assert len(calls) == 1
    assert len({r.items for r in results}) == 1


def test_async_plugin_is_supported():
    """通信を伴うプラグインを async 関数で書ける。"""

    async def collect(ctx):
        await asyncio.sleep(0)
        return [Item("非同期", "ok")]

    plugin = Plugin(name="a", title="a", interval=10, collect=collect)
    assert asyncio.run(make_panel([plugin]).result("a")).items == (Item("非同期", "ok"),)


def test_options_are_copied_for_each_call():
    """プラグインが受け取った設定を書き換えても、次の呼び出しに影響しない。"""
    seen = []

    def collect(ctx):
        seen.append(dict(ctx.options))
        ctx.options["key"] = "changed"
        return []

    clock = FakeClock()
    plugin = Plugin(name="m", title="m", interval=1, collect=collect, options={"key": "orig"})
    panel = make_panel([plugin], monotonic=clock)
    asyncio.run(panel.result("m"))
    clock.value = 5
    asyncio.run(panel.result("m"))
    assert seen == [{"key": "orig"}, {"key": "orig"}]


@pytest.mark.parametrize("asynchronous", [False, True])
def test_plugin_receives_data_dir(asynchronous):
    """.env の内容を環境変数に入れていないので、プラグインにデータフォルダのパスを引数で渡す。"""
    seen = []

    def sync_collect(ctx):
        seen.append(ctx.data_dir)
        return []

    async def async_collect(ctx):
        return sync_collect(ctx)

    collect = async_collect if asynchronous else sync_collect
    plugin = Plugin(name="d", title="d", interval=10, collect=collect)
    asyncio.run(make_panel([plugin]).result("d"))
    assert seen == [DATA_DIR]


def raising(ctx):
    raise RuntimeError("API に接続できません")


def wrong_type(ctx):
    return "文字列"


def wrong_item(ctx):
    return [("ラベル", "値")]


def wrong_value(ctx):
    return [Item("数値", 3)]


@pytest.mark.parametrize(
    ("collect", "expected"),
    [
        (raising, "API に接続できません"),
        (wrong_type, "Item のリスト"),
        (wrong_item, "Item 以外"),
        (wrong_value, "文字列"),
    ],
)
def test_failing_plugin_shows_error_only_in_its_place(collect, expected):
    """プラグインが失敗しても、その欄に理由が出るだけで他のプラグインは表示され続ける。"""
    bad = Plugin(name="bad", title="bad", interval=10, collect=collect)
    good, _ = counting_plugin("good")
    panel = make_panel([bad, good])

    result = asyncio.run(panel.result("bad"))
    assert result.items == ()
    assert expected in result.error
    assert result.updated_at == FIXED_NOW
    assert asyncio.run(panel.result("good")).error is None


def test_slow_plugin_times_out():
    """応答しないプラグインがあっても、画面の更新が止まらない。"""

    async def collect(ctx):
        await asyncio.sleep(10)
        return []

    plugin = Plugin(name="slow", title="slow", interval=10, collect=collect)
    result = asyncio.run(make_panel([plugin], timeout=0.01).result("slow"))
    assert "応答がありません" in result.error


def test_hung_sync_plugin_is_not_called_again_until_it_returns():
    """固まった同期プラグインがスレッドを増やして他の欄を巻き込まず、戻れば表示も復帰する。"""
    release = threading.Event()
    calls = []

    def collect(ctx):
        calls.append(ctx)
        release.wait(5)
        return [Item("状態", "復帰")]

    clock = FakeClock()
    plugin = Plugin(name="hung", title="hung", interval=1, collect=collect)
    panel = make_panel([plugin], timeout=0.05, monotonic=clock)

    async def main():
        try:
            for _ in range(3):
                assert "応答がありません" in (await panel.result("hung")).error
                clock.value += 1
            assert len(calls) == 1
        finally:
            release.set()
        return await panel.result("hung")

    assert asyncio.run(main()).items == (Item("状態", "復帰"),)


def test_unknown_plugin_is_key_error():
    """有効にしていないプラグインの結果は返さない。"""
    with pytest.raises(KeyError):
        asyncio.run(make_panel([]).result("nothing"))
