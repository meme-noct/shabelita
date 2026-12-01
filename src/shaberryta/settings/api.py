"""アプリ共通の設定の API。"""

from fastapi import APIRouter
from pydantic import BaseModel

from shaberryta.settings.store import Settings, SettingsStore


class SettingsBody(BaseModel):
    # 空文字なら何も付け足さない
    extra_prompt: str


def create_settings_router(store: SettingsStore) -> APIRouter:
    router = APIRouter(prefix="/api/settings")

    @router.get("")
    def get_settings() -> SettingsBody:
        return SettingsBody(extra_prompt=store.load().extra_prompt)

    @router.put("")
    def put_settings(body: SettingsBody) -> SettingsBody:
        store.save(Settings(extra_prompt=body.extra_prompt))
        return body

    return router
