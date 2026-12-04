"""memos.store モジュールのテスト: メモを YAML へ安全に保存し、人が読み書きできるか確かめる。"""

import itertools
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import yaml

from shaberryta.memos.store import (
    MemoNotArchivedError,
    MemoNotFoundError,
    MemoStore,
    MemoStoreError,
)

BASE_TIME = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def fake_clock():
    """呼ぶたびに1分ずつ進む時計。"""
    counter = itertools.count()
    return lambda: BASE_TIME + timedelta(minutes=next(counter))


def fake_ids():
    counter = itertools.count(1)
    return lambda: f"id-{next(counter)}"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / "memos.yaml"


@pytest.fixture
def store(path):
    return MemoStore(path, clock=fake_clock(), id_factory=fake_ids())


def test_memos_survive_restart(store, path):
    """作ったメモは、アプリを再起動しても残っている。"""
    memo = store.create("買い物リスト")
    reopened = MemoStore(path)
    assert reopened.get(memo.id) == memo


def test_default_ids_are_uuid(path):
    """ID は UUID にし、将来ほかのサービスと連携しても衝突しないようにする。"""
    memo = MemoStore(path).create("メモ")
    assert str(uuid.UUID(memo.id)) == memo.id


def test_new_memo_goes_to_top_and_edit_keeps_order(store):
    """新しいメモは一番上に入り、編集しても手で決めた順序は変わらない。"""
    first = store.create("一つ目")
    second = store.create("二つ目")
    store.update(first.id, "一つ目(更新)")
    assert [m.id for m in store.list_memos()] == [second.id, first.id]


def test_reorder_is_kept_after_restart(store, path):
    """並べ替えた順序は、再起動後も保たれる。"""
    a, b, c = (store.create(x) for x in "abc")
    store.reorder([a.id, c.id, b.id])
    assert [m.id for m in MemoStore(path).list_memos()] == [a.id, c.id, b.id]


def test_reorder_subset_keeps_other_memos_in_place(store):
    """一部のメモだけ並べ替えても、指定しなかったメモの位置は動かない。"""
    a, b, c, d = (store.create(x) for x in "abcd")  # 一覧は d, c, b, a
    store.reorder([b.id, d.id])  # d と b の位置を入れ替える
    assert [m.id for m in store.list_memos()] == [b.id, c.id, d.id, a.id]


def test_reorder_ignores_archived_memos_position(store):
    """アーカイブ済みのメモは、通常の一覧の並べ替えに巻き込まれない。"""
    a, b, c = (store.create(x) for x in "abc")
    store.set_archived(b.id, True)
    store.reorder([a.id, c.id])
    assert [m.id for m in store.list_memos()] == [a.id, c.id]
    assert [m.id for m in store.list_memos(archived=True)] == [b.id]


def test_reorder_rejects_unknown_or_duplicate_and_changes_nothing(store):
    """存在しない ID や重複を含む並べ替えは、一覧を変えずに失敗する。"""
    a = store.create("a")
    b = store.create("b")
    with pytest.raises(MemoNotFoundError):
        store.reorder([a.id, "no-such-id"])
    with pytest.raises(ValueError):
        store.reorder([a.id, a.id])
    assert [m.id for m in store.list_memos()] == [b.id, a.id]


def test_archive_moves_memo_between_lists(store):
    """アーカイブしたメモは通常の一覧から消えてアーカイブ側に出て、元に戻すと一番上に戻る。"""
    a = store.create("a")
    b = store.create("b")
    archived = store.set_archived(a.id, True)
    assert archived.archived
    assert [m.id for m in store.list_memos()] == [b.id]
    assert [m.id for m in store.list_memos(archived=True)] == [a.id]
    store.set_archived(a.id, False)
    assert [m.id for m in store.list_memos()] == [a.id, b.id]
    assert store.list_memos(archived=True) == []


def test_most_recently_archived_is_listed_first(store):
    """アーカイブ側では、最後にアーカイブしたメモが上に来る。"""
    a = store.create("a")
    b = store.create("b")
    store.set_archived(a.id, True)
    store.set_archived(b.id, True)
    assert [m.id for m in store.list_memos(archived=True)] == [b.id, a.id]


def test_archive_keeps_body_and_timestamps(store, path):
    """アーカイブしても本文と日時は変わらず、再起動後もアーカイブのまま残る。"""
    memo = store.create("残す")
    store.set_archived(memo.id, True)
    restored = MemoStore(path).get(memo.id)
    assert restored.archived
    assert (restored.body, restored.created_at, restored.updated_at) == (
        memo.body,
        memo.created_at,
        memo.updated_at,
    )


def test_old_file_without_archived_is_active(store, path):
    """アーカイブ導入前のファイル(archived なし)のメモは、通常のメモとして読む。"""
    path.parent.mkdir(parents=True)
    path.write_text(
        "memos:\n- id: old\n  body: 古いメモ\n"
        "  created_at: 2026-01-01 09:00:00+00:00\n  updated_at: 2026-01-01 09:00:00+00:00\n",
        encoding="utf-8",
    )
    assert [m.id for m in store.list_memos()] == ["old"]


def test_update_keeps_created_at(store):
    """編集しても、作成日時は変わらず更新日時だけが進む。"""
    memo = store.create("下書き")
    updated = store.update(memo.id, "清書")
    assert updated.body == "清書"
    assert updated.created_at == memo.created_at
    assert updated.updated_at > memo.updated_at
    assert store.get(memo.id) == updated


def test_delete_requires_archive(store):
    """アーカイブしていないメモは削除できず、誤って消えない。"""
    memo = store.create("消さないメモ")
    with pytest.raises(MemoNotArchivedError):
        store.delete(memo.id)
    assert store.get(memo.id) == memo


def test_delete_removes_archived_memo(store):
    """アーカイブしたメモは削除でき、どの一覧からも消えて再び取得もできない。"""
    memo = store.create("消すメモ")
    store.set_archived(memo.id, True)
    store.delete(memo.id)
    assert store.list_memos() == []
    assert store.list_memos(archived=True) == []
    with pytest.raises(MemoNotFoundError):
        store.get(memo.id)


@pytest.mark.parametrize("operation", ["get", "update", "delete", "set_archived"])
def test_unknown_id_is_not_found(store, operation):
    """存在しないメモを操作しても、他のメモを巻き込まず「見つからない」と分かる。"""
    store.create("残るメモ")
    extra = {"update": ("本文",), "set_archived": (True,)}.get(operation, ())
    args = ("no-such-id", *extra)
    with pytest.raises(MemoNotFoundError):
        getattr(store, operation)(*args)
    assert len(store.list_memos()) == 1


def test_missing_file_means_no_memos(store):
    """初回起動でファイルがなくても、メモ0件として動く。"""
    assert store.list_memos() == []


def test_empty_file_means_no_memos(store, path):
    """中身を空にしたファイルも、メモ0件として扱う。"""
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    assert store.list_memos() == []


def test_file_is_human_readable(store, path):
    """ファイルを直接開いたとき、日本語や改行や日時が書いたとおりに読める。"""
    store.create("明日の会議\n- 資料を印刷する")
    text = path.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    assert "body: |-" in lines
    assert "明日の会議" in lines
    assert "- 資料を印刷する" in lines
    # 作成日時と更新日時が同じでも、参照記法にせずそれぞれに日時を書く
    assert "created_at: 2026-01-01 09:00:00+00:00" in lines
    assert "updated_at: 2026-01-01 09:00:00+00:00" in lines


@pytest.mark.parametrize(
    "body", ["yes", "123", "2026-01-01", "null", "  前後の空白  ", "末尾改行\n"]
)
def test_body_round_trips_exactly(store, path, body):
    """YAML で別の型や別の値に化けそうな本文も、書いたとおりに戻る。"""
    memo = store.create(body)
    assert MemoStore(path).get(memo.id).body == body


def test_hand_edited_file_is_readable(store, path):
    """人が手で書いたメモ(日時が文字列やタイムゾーンなし)も読み込める。"""
    path.parent.mkdir(parents=True)
    path.write_text(
        "memos:\n"
        "- id: hand-1\n"
        "  body: 手で書いたメモ\n"
        "  created_at: 2026-01-01 09:00:00\n"
        "  updated_at: '2026-01-02T09:00:00+09:00'\n",
        encoding="utf-8",
    )
    memo = store.get("hand-1")
    assert memo.body == "手で書いたメモ"
    assert memo.created_at.tzinfo is not None
    assert memo.updated_at == datetime.fromisoformat("2026-01-02T09:00:00+09:00")


@pytest.mark.parametrize(
    "text",
    [
        "memos: [\n",
        "- 一覧だけ\n",
        "memos: 文字列\n",
        "memos:\n- 文字列\n",
        "memos:\n- id: a\n  body: 本文\n",
        "memos:\n- id: 1\n  body: 本文\n  created_at: 2026-01-01\n  updated_at: 2026-01-01\n",
        "memos:\n- id: a\n  body: 本文\n  created_at: 昨日\n  updated_at: 昨日\n",
        "memos:\n- id: a\n  body: 本文\n  created_at: 2026-01-01\n  updated_at: 2026-01-01\n"
        "  archived: はい\n",
    ],
)
def test_broken_file_is_never_overwritten(store, path, text):
    """壊れたファイルを読めないときはエラーにし、上書きして手で書いた内容を失わせない。"""
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(MemoStoreError):
        store.create("新しいメモ")
    assert path.read_text(encoding="utf-8") == text


def test_failed_write_keeps_previous_file(store, path, monkeypatch):
    """書き込みの途中で失敗しても、前の内容が壊れずに残り、一時ファイルも残らない。"""
    store.create("大事なメモ")
    before = path.read_text(encoding="utf-8")

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("shaberryta.storage.os.replace", broken_replace)
    with pytest.raises(MemoStoreError):
        store.create("書き込めないメモ")

    assert path.read_text(encoding="utf-8") == before
    assert list(path.parent.iterdir()) == [path]


def test_saved_file_has_expected_structure(store, path):
    """保存形式(memos の下に ID・本文・日時)を保ち、手で直すときの手がかりにする。"""
    store.create("メモ")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert list(data) == ["memos"]
    assert list(data["memos"][0]) == ["id", "body", "created_at", "updated_at"]
    store.set_archived(store.list_memos()[0].id, True)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["memos"][0]["archived"] is True
