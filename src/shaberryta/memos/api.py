"""メモの API。"""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from shaberryta.memos.store import Memo, MemoNotFoundError, MemoStore


class MemoIn(BaseModel):
    body: str = Field(min_length=1)


class MemoOut(BaseModel):
    id: str
    body: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_memo(cls, memo: Memo) -> "MemoOut":
        return cls(
            id=memo.id, body=memo.body, created_at=memo.created_at, updated_at=memo.updated_at
        )


def create_memo_router(store: MemoStore) -> APIRouter:
    # ID は UUID 型で受けず文字列のまま照合する(手で直したファイルの ID にも届くように)
    router = APIRouter(prefix="/api/memos")

    @router.get("")
    def list_memos() -> list[MemoOut]:
        return [MemoOut.from_memo(m) for m in store.list_memos()]

    @router.post("", status_code=201)
    def create_memo(memo: MemoIn) -> MemoOut:
        return MemoOut.from_memo(store.create(memo.body))

    @router.get("/{memo_id}")
    def get_memo(memo_id: str) -> MemoOut:
        try:
            return MemoOut.from_memo(store.get(memo_id))
        except MemoNotFoundError as e:
            raise _not_found() from e

    @router.put("/{memo_id}")
    def update_memo(memo_id: str, memo: MemoIn) -> MemoOut:
        try:
            return MemoOut.from_memo(store.update(memo_id, memo.body))
        except MemoNotFoundError as e:
            raise _not_found() from e

    @router.delete("/{memo_id}", status_code=204)
    def delete_memo(memo_id: str) -> Response:
        try:
            store.delete(memo_id)
        except MemoNotFoundError as e:
            raise _not_found() from e
        return Response(status_code=204)

    return router


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="メモが見つかりません")
