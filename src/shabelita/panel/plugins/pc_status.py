"""PC の状態プラグイン: CPU・メモリ・ディスクの使用状況を表示する。

Docker 内で動かすと、コンテナから見える値になる。

ctx.options:
- disks: 使用状況を表示するディスクのパスの配列。省略すると起動したフォルダのドライブ。
  設定ファイルからは渡せないため、今は常に省略した扱いになる
"""

from pathlib import Path

import psutil

from shabelita.panel import Item, PluginContext

TITLE = "PC の状態"
DEFAULT_INTERVAL = 5

GIB = 1024**3

# cpu_percent は前回の呼び出しからの使用率を返すため、読み込み時に一度呼んで基準を作る
psutil.cpu_percent(interval=None)


def collect(ctx: PluginContext) -> list[Item]:
    disks = ctx.options.get("disks") or [Path.cwd().anchor]
    if not isinstance(disks, list) or not all(isinstance(d, str) for d in disks):
        raise ValueError("disks はパスの文字列の配列で指定してください")

    memory = psutil.virtual_memory()
    items = [
        Item("CPU", f"{psutil.cpu_percent(interval=None):.0f}%"),
        Item("メモリ", _usage(memory.total - memory.available, memory.total)),
    ]
    for disk in disks:
        usage = psutil.disk_usage(disk)
        items.append(Item(f"ディスク {disk}", _usage(usage.used, usage.total)))
    return items


def _usage(used: int, total: int) -> str:
    percent = used / total * 100 if total else 0.0
    return f"{used / GIB:.1f} / {total / GIB:.1f} GB({percent:.0f}%)"
