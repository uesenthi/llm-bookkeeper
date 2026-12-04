"""Tests for the SQLite storage layer."""

import sqlite3
from pathlib import Path

import pytest

from llm_bookkeeper.store import Store


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "test.db")
    yield store
    store.close()


@pytest.fixture
def file_id(store):
    return store.add_file("docs/a.txt", "a.txt", extension="txt", size_bytes=123)


def test_db_file_created(store, tmp_path):
    assert (tmp_path / "test.db").is_file()


def test_parent_dirs_created(tmp_path):
    store = Store(tmp_path / "nested" / "dirs" / "test.db")
    try:
        assert (tmp_path / "nested" / "dirs" / "test.db").is_file()
    finally:
        store.close()


def test_migrate_is_idempotent(store):
    store.migrate()
    store.migrate()


def test_wal_mode(store):
    conn = sqlite3.connect(store.db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert mode == "wal"


def test_add_and_get_file(store):
    file_id = store.add_file(
        "docs/a.txt",
        "a.txt",
        extension="txt",
        size_bytes=123,
        sha256="abc123",
        status="pending",
    )
    assert file_id == 1
    row = store.get_file(file_id)
    assert row is not None
    assert row["path"] == "docs/a.txt"
    assert row["name"] == "a.txt"
    assert row["extension"] == "txt"
    assert row["size_bytes"] == 123
    assert row["sha256"] == "abc123"
    assert row["status"] == "pending"
    assert row["created_at"] is not None
    assert row["updated_at"] is not None


def test_add_file_duplicate_path_rolls_back(store):
    store.add_file("docs/a.txt", "a.txt")
    with pytest.raises(sqlite3.IntegrityError):
        store.add_file("docs/a.txt", "a.txt")
    assert len(store.list_files()) == 1


def test_find_file_by_sha256(store):
    store.add_file("a.txt", "a.txt", sha256="sha-a")
    store.add_file("b.txt", "b.txt", sha256="sha-b")
    row = store.find_file_by_sha256("sha-a")
    assert row is not None
    assert row["path"] == "a.txt"
    assert store.find_file_by_sha256("unknown") is None


def test_update_file_status(store, file_id):
    store.update_file_status(file_id, "processing")
    assert store.get_file(file_id)["status"] == "processing"
    store.update_file_status(file_id, "indexed")
    assert store.get_file(file_id)["status"] == "indexed"


def test_list_files_by_status(store):
    store.add_file("a.txt", "a.txt", status="pending")
    store.add_file("b.txt", "b.txt", status="processing")
    store.add_file("c.txt", "c.txt", status="indexed")
    assert len(store.list_files()) == 3
    assert len(store.list_files("pending")) == 1
    assert store.list_files("pending")[0]["path"] == "a.txt"
    assert store.list_files("missing") == []


def test_add_group(store):
    group_id = store.add_group("docs")
    assert group_id == 1
    row = store.get_group(group_id)
    assert row is not None
    assert row["name"] == "docs"
    assert len(store.list_groups()) == 1


def test_add_group_duplicate_rolls_back(store):
    store.add_group("docs")
    with pytest.raises(sqlite3.IntegrityError):
        store.add_group("docs")
    assert len(store.list_groups()) == 1


def test_file_tags(store, file_id):
    store.add_file_tag(file_id, "important")
    store.add_file_tag(file_id, "important")
    store.add_file_tag(file_id, "work")
    tags = store.list_file_tags(file_id)
    assert [t["tag"] for t in tags] == ["important", "work"]
    store.remove_file_tag(file_id, "important")
    assert [t["tag"] for t in store.list_file_tags(file_id)] == ["work"]


def test_file_metadata_upsert(store, file_id):
    store.set_file_metadata(file_id, "author", "umesh")
    store.set_file_metadata(file_id, "topic", "llm")
    store.set_file_metadata(file_id, "author", "Umesh")
    assert store.get_file_metadata(file_id) == {"author": "Umesh", "topic": "llm"}


def test_add_chunk_and_list_chunks(store, file_id):
    chunk_id = store.add_chunk(file_id, 1, "hello world", token_count=2)
    assert chunk_id == 1
    chunks = store.list_chunks(file_id)
    assert len(chunks) == 1
    assert chunks[0]["content"] == "hello world"
    assert chunks[0]["sequence"] == 1
    assert chunks[0]["token_count"] == 2


def test_fts_search_returns_matching_chunks(store, file_id):
    store.add_chunk(file_id, 1, "the quick brown fox jumps")
    store.add_chunk(file_id, 2, "the lazy dog sleeps")
    results = store.search("quick")
    assert len(results) == 1
    assert results[0]["file_id"] == file_id
    assert results[0]["sequence"] == 1
    assert store.search("nonexistent-word") == []


def test_fts_search_ignores_invalid_query(store, file_id):
    store.add_chunk(file_id, 1, "hello world")
    assert store.search("AND") == []


def test_chunk_delete_clears_fts(store, file_id):
    store.add_chunk(file_id, 1, "foo bar baz")
    assert len(store.search("foo")) == 1
    store.delete_chunks(file_id)
    assert store.search("foo") == []
    assert store.list_chunks(file_id) == []


def test_add_and_list_events(store, file_id):
    store.add_event(file_id, "ingested", "file received")
    store.add_event(file_id, "indexed", None)
    events = store.list_events(file_id)
    assert len(events) == 2
    assert events[0]["event_type"] == "ingested"
    assert events[0]["detail"] == "file received"
    assert events[1]["detail"] is None
    assert len(store.list_events(file_id, "ingested")) == 1
    assert store.list_events(event_type="indexed") == [events[1]]


def test_close_is_idempotent(store):
    store.close()
    store.close()


def test_context_manager(tmp_path):
    with Store(tmp_path / "ctx.db") as store:
        file_id = store.add_file("x.txt", "x.txt")
        assert store.get_file(file_id) is not None
