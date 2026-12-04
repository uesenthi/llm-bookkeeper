"""Tests for the shared fixture helpers (make_text_file, make_image_file)."""

from __future__ import annotations

import zlib
from pathlib import Path


def test_staging_dir_and_target_dir_are_separate(staging_dir: Path, target_dir: Path) -> None:
    assert staging_dir.is_dir()
    assert target_dir.is_dir()
    assert staging_dir != target_dir


def test_make_text_file_creates_file(staging_dir: Path, make_text_file) -> None:
    path = make_text_file("notes.txt", "hello world")
    assert path == staging_dir / "notes.txt"
    assert path.is_file()
    assert path.read_text(encoding="utf-8") == "hello world"


def test_make_text_file_defaults(staging_dir: Path, make_text_file) -> None:
    path = make_text_file()
    assert path == staging_dir / "a.txt"
    assert path.read_text(encoding="utf-8") == "hello world"


def test_make_image_file_creates_png(staging_dir: Path, make_image_file) -> None:
    path = make_image_file("photo.png")
    assert path == staging_dir / "photo.png"
    assert path.is_file()
    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_make_image_file_is_valid_png(staging_dir: Path, make_image_file) -> None:
    width, height = 3, 2
    path = make_image_file("photo.png", width=width, height=height, color=(0, 255, 0))
    data = path.read_bytes()

    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert _chunk_order(data) == [b"IHDR", b"IDAT", b"IEND"]

    raw = zlib.decompress(_read_chunk(data, b"IDAT"))
    assert len(raw) == height * (1 + 3 * width)


def _chunk_order(data: bytes) -> list[bytes]:
    offset = 8
    order: list[bytes] = []
    while offset < len(data):
        length = int.from_bytes(data[offset:offset + 4], "big")
        chunk_type = data[offset + 4:offset + 8]
        order.append(chunk_type)
        offset += 12 + length
    return order


def _read_chunk(data: bytes, chunk_type: bytes) -> bytes:
    offset = 8
    while offset < len(data):
        length = int.from_bytes(data[offset:offset + 4], "big")
        if data[offset + 4:offset + 8] == chunk_type:
            return data[offset + 8:offset + 8 + length]
        offset += 12 + length
    raise ValueError(f"chunk {chunk_type!r} not found")
