"""情報パネルの API。"""

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from shaberryta.panel.core import Panel


class PluginInfo(BaseModel):
    name: str
    title: str
    interval: float


class ItemOut(BaseModel):
    label: str
    value: str


class PluginResultOut(BaseModel):
    items: list[ItemOut]
    # プラグインの失敗は HTTP のエラーにせず、ここに理由を入れて画面に表示させる
    error: str | None
    updated_at: datetime | None


def create_panel_router(panel: Panel) -> APIRouter:
    router = APIRouter(prefix="/api/panel")

    @router.get("")
    def list_plugins() -> list[PluginInfo]:
        return [
            PluginInfo(name=p.name, title=p.title, interval=p.interval)
            for p in panel.plugins.values()
        ]

    @router.get("/{name}")
    async def plugin_result(name: str) -> PluginResultOut:
        try:
            result = await panel.result(name)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="プラグインが見つかりません") from e
        return PluginResultOut(
            items=[ItemOut(label=i.label, value=i.value) for i in result.items],
            error=result.error,
            updated_at=result.updated_at,
        )

    return router
