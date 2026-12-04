"""メモの API。"""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from shaberryta.memos.store import Memo, MemoNotArchivedError, MemoNotFoundError, MemoStore


class MemoIn(BaseModel):
    body: str = Field(min_length=1)


class MemoPatch(BaseModel):
    archived: bool


class MemoOrder(BaseModel):
    # 並べ替えたいメモの ID を、新しい順に並べる
    ids: list[str]


class MemoOut(BaseModel):
    id: str
    body: str
    created_at: datetime
    updated_at: datetime
    archived: bool

    @classmethod
    def from_memo(cls, memo: Memo) -> "MemoOut":
        return cls(
            id=memo.id,
            body=memo.body,
            created_at=memo.created_at,
            updated_at=memo.updated_at,
            archived=memo.archived,
        )


def create_memo_router(store: MemoStore) -> APIRouter:
    # ID は UUID 型で受けず文字列のまま照合する(手で直したファイルの ID にも届くように)
    router = APIRouter(prefix="/api/memos")

    @router.get("")
    def list_memos(archived: bool = False) -> list[MemoOut]:
        return [MemoOut.from_memo(m) for m in store.list_memos(archived=archived)]

    @router.post("", status_code=201)
    def create_memo(memo: MemoIn) -> MemoOut:
        return MemoOut.from_memo(store.create(memo.body))

    @router.post("/order", status_code=204)
    def reorder_memos(order: MemoOrder) -> Response:
        try:
            store.reorder(order.ids)
        except MemoNotFoundError as e:
            raise _not_found() from e
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        return Response(status_code=204)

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

    @router.patch("/{memo_id}")
    def patch_memo(memo_id: str, patch: MemoPatch) -> MemoOut:
        try:
            return MemoOut.from_memo(store.set_archived(memo_id, patch.archived))
        except MemoNotFoundError as e:
            raise _not_found() from e

    @router.delete("/{memo_id}", status_code=204)
    def delete_memo(memo_id: str) -> Response:
        try:
            store.delete(memo_id)
        except MemoNotFoundError as e:
            raise _not_found() from e
        except MemoNotArchivedError as e:
            raise HTTPException(status_code=409, detail="削除する前にアーカイブしてください") from e
        return Response(status_code=204)

    return router


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="メモが見つかりません")
