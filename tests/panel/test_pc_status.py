"""panel.plugins.pc_status モジュールのテスト: PC の使用状況を読みやすく表示できるか確かめる。"""

from collections import namedtuple
from pathlib import Path

import pytest

from shaberryta.panel import Item, PluginContext
from shaberryta.panel.plugins import pc_status

GIB = 1024**3
Memory = namedtuple("Memory", "total available")
Disk = namedtuple("Disk", "total used")


def collect(options):
    return pc_status.collect(PluginContext(options=options, data_dir=Path("dummy-home")))


@pytest.fixture
def fake_psutil(monkeypatch):
    disks_seen = []

    def disk_usage(path):
        disks_seen.append(path)
        return Disk(total=500 * GIB, used=125 * GIB)

    monkeypatch.setattr(pc_status.psutil, "cpu_percent", lambda interval=None: 12.4)
    monkeypatch.setattr(
        pc_status.psutil, "virtual_memory", lambda: Memory(total=16 * GIB, available=10 * GIB)
    )
    monkeypatch.setattr(pc_status.psutil, "disk_usage", disk_usage)
    return disks_seen


def test_shows_cpu_memory_and_disk(fake_psutil):
    """CPU・メモリ・ディスクの使用状況が、量と割合の分かる形で並ぶ。"""
    items = collect({"disks": ["C:\\"]})
    assert items == [
        Item("CPU", "12%"),
        Item("メモリ", "6.0 / 16.0 GB(38%)"),
        Item("ディスク C:\\", "125.0 / 500.0 GB(25%)"),
    ]


def test_multiple_disks_each_get_an_item(fake_psutil):
    """設定したディスクごとに項目が増える。"""
    items = collect({"disks": ["C:\\", "D:\\"]})
    assert [i.label for i in items[2:]] == ["ディスク C:\\", "ディスク D:\\"]
    assert fake_psutil == ["C:\\", "D:\\"]


def test_default_disk_is_where_the_app_runs(fake_psutil):
    """ディスクを設定しなければ、起動したフォルダのドライブを表示する(OS を問わない)。"""
    collect({})
    assert fake_psutil == [Path.cwd().anchor]


@pytest.mark.parametrize("disks", ["C:\\", [1]])
def test_invalid_disks_setting_is_reported(fake_psutil, disks):
    """ディスクの設定を誤ったら、原因の分かるエラーにする。"""
    with pytest.raises(ValueError, match="disks"):
        collect({"disks": disks})
