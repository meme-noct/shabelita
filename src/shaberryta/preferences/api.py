"""アプリ共通の設定の API。"""

from fastapi import APIRouter
from pydantic import BaseModel

from shaberryta.preferences.store import Preferences, PreferencesStore


class PreferencesBody(BaseModel):
    # 空文字なら何も付け足さない
    extra_prompt: str


def create_preferences_router(store: PreferencesStore) -> APIRouter:
    router = APIRouter(prefix="/api/preferences")

    @router.get("")
    def get_preferences() -> PreferencesBody:
        return PreferencesBody(extra_prompt=store.load().extra_prompt)

    @router.put("")
    def put_preferences(body: PreferencesBody) -> PreferencesBody:
        store.save(Preferences(extra_prompt=body.extra_prompt))
        return body

    return router
