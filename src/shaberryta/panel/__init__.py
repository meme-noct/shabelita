"""情報パネルのプラグイン機構と、その API。

プラグインは `from shaberryta.panel import Item, PluginContext` で型を使うため、ここから公開する。
"""

from shaberryta.panel.core import Item, PluginContext

__all__ = ["Item", "PluginContext"]
