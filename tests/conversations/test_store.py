"""conversations.store モジュールのテスト: 会話を失わず保存し、一覧・検索・整理できるか確かめる。"""

import itertools
from datetime import UTC, datetime, timedelta

import pytest

from shaberryta.companion.chat import Message
from shaberryta.conversations.store import (
    ConversationNotArchivedError,
    ConversationNotFoundError,
    ConversationStore,
    ConversationStoreError,
    Exchange,
)


def exchange(minute=0, user="やあ", reply="こんにちは", error=None) -> Exchange:
    at = datetime(2026, 1, 1, 9, 0, tzinfo=UTC) + timedelta(minutes=minute)
    return Exchange(at, at, "dummy/model", user, reply, error)


def fake_ids():
    counter = itertools.count(1)
    return lambda: f"00000000-0000-0000-0000-{next(counter):012}"


@pytest.fixture
def directory(tmp_path):
    return tmp_path / "data" / "chats"


@pytest.fixture
def store(directory):
    return ConversationStore(directory, id_factory=fake_ids())


def create(store, minute: int = 0, **kwargs):
    return store.create("dummy", "テスト子", exchange(minute, **kwargs))


def ids(store, **kwargs) -> list[str]:
    return [c.id for c in store.list_conversations(**kwargs)[0]]


def test_conversation_survives_restart(store, directory):
    """保存した会話は、再起動しても相手やタイトルを含めてそのまま読める。"""
    conversation = create(store, reply="一行目\n二行目")
    conversation = store.append(conversation.id, exchange(1, reply="", error="失敗"))
    conversation = store.rename(conversation.id, "名前")
    assert ConversationStore(directory).get(conversation.id) == conversation


def test_list_shows_recently_talked_first(store):
    """一覧では、最近話した会話が上に来る。整理の操作では順番が変わらない。"""
    first = create(store, 0)
    second = create(store, 1)
    store.append(first.id, exchange(2))
    store.rename(second.id, "名前を変えただけ")
    assert ids(store) == [first.id, second.id]


def test_history_skips_failed_exchanges(store):
    """再開するとき、失敗した往復は LLM へ送らない。"""
    conversation = create(store, user="一", reply="返答一")
    store.append(conversation.id, exchange(1, user="失敗", reply="途中", error="失敗"))
    conversation = store.append(conversation.id, exchange(2, user="二", reply="返答二"))
    assert conversation.history() == [
        Message("user", "一"),
        Message("assistant", "返答一"),
        Message("user", "二"),
        Message("assistant", "返答二"),
    ]


def test_title_defaults_to_first_message(store):
    """名前を付けなくても、最初の発言を短くしたものでどの会話か分かる。"""
    assert create(store, user="今日の\n予定").display_title == "今日の 予定"
    long = create(store, user="あ" * 100).display_title
    assert long.endswith("…") and len(long) < 40


def test_empty_title_restores_automatic_title(store):
    """付けたタイトルを空にすると、最初の発言のタイトルに戻る。"""
    conversation = create(store, user="最初の発言")
    assert store.rename(conversation.id, " 旅行の相談 ").display_title == "旅行の相談"
    assert store.rename(conversation.id, "  ").display_title == "最初の発言"


@pytest.mark.parametrize(
    "query", ["旅行", "京都", "おすすめ", "テスト子", "python 清水寺", "PYTHON", ""]
)
def test_search_finds_conversation(store, query):
    """タイトル、発言、返答、相手の名前のどれからでも、大文字小文字を問わず探せる。"""
    conversation = create(store, user="京都のおすすめは? Python", reply="清水寺かな")
    store.rename(conversation.id, "旅行")
    assert ids(store, query=query) == [conversation.id]


def test_search_requires_all_words(store):
    """複数の語を並べると、すべて含む会話だけに絞れる。"""
    create(store, user="京都の話")
    assert ids(store, query="京都 大阪") == []


def test_archive_moves_between_lists(store):
    """アーカイブした会話は普段の一覧から消え、アーカイブの一覧から元に戻せる。"""
    conversation = create(store)
    store.set_archived(conversation.id, True)
    assert (ids(store), ids(store, archived=True)) == ([], [conversation.id])
    store.set_archived(conversation.id, False)
    assert (ids(store), ids(store, archived=True)) == ([conversation.id], [])


def test_only_archived_conversation_can_be_deleted(store):
    """削除はアーカイブした会話だけにして、うっかり消さないようにする。"""
    conversation = create(store)
    with pytest.raises(ConversationNotArchivedError):
        store.delete(conversation.id)
    assert ids(store) == [conversation.id]

    store.set_archived(conversation.id, True)
    store.delete(conversation.id)
    with pytest.raises(ConversationNotFoundError):
        store.get(conversation.id)


@pytest.mark.parametrize("conversation_id", ["../memos", "memos", ""])
def test_id_cannot_point_outside(store, directory, conversation_id):
    """ID を細工しても、会話以外のファイルは読み書きしない。"""
    directory.mkdir(parents=True)
    (directory.parent / "memos.yaml").write_text("memos: []\n", encoding="utf-8")
    with pytest.raises(ConversationNotFoundError):
        store.get(conversation_id)


@pytest.mark.parametrize(
    "text",
    ["", "exchanges: [\n", "- 一覧\n", "exchanges: []\n", "exchanges: 文字列\n"],
)
def test_broken_file_is_reported_and_kept(store, directory, text):
    """壊れたファイルは上書きせず知らせ、他の会話は使える。"""
    healthy = create(store)
    broken = directory / "ffffffff-ffff-ffff-ffff-ffffffffffff.yaml"
    broken.write_text(text, encoding="utf-8")

    conversations, broken_files = store.list_conversations()
    assert [c.id for c in conversations] == [healthy.id]
    assert broken_files == [broken.name]
    with pytest.raises(ConversationStoreError):
        store.append(broken.stem, exchange())
    assert broken.read_text(encoding="utf-8") == text


def test_failed_write_keeps_previous_file(store, directory, monkeypatch):
    """書き込みに失敗しても、それまでの会話は壊れずに残る。"""
    conversation = create(store)

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("shaberryta.storage.os.replace", broken_replace)
    with pytest.raises(ConversationStoreError):
        store.append(conversation.id, exchange(1))

    assert store.get(conversation.id) == conversation
    assert len(list(directory.iterdir())) == 1
