"""情報パネルのプラグイン機構と、その API。

プラグインは `from shabelita.panel import Item, PluginContext` で型を使うため、ここから公開する。
"""

from shabelita.panel.core import Item, PluginContext

__all__ = ["Item", "PluginContext"]
