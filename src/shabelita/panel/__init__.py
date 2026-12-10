"""情報パネルのプラグイン機構と、その API。

プラグインは `from shabelita.panel import Item, PluginContext` で型を使うため、ここから公開する。
ただしプラグインのインターフェースは当面内部仕様で、互換性は保証しない(docs/design.md)。
"""

from shabelita.panel.core import Item, PluginContext

__all__ = ["Item", "PluginContext"]
