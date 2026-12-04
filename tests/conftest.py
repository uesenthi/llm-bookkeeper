"""Shared pytest fixtures for llm-bookkeeper.

Provides temporary staging/target directories plus factory fixtures that drop
synthetic files into staging so that later phases (staging watcher, text and
image ingestion, routing) can exercise real file layouts without fixtures.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def staging_dir(tmp_path: Path) -> Path:
    """A temporary staging directory for dropped files."""
    staging = tmp_path / "staging"
    staging.mkdir()
    return staging


@pytest.fixture
def target_dir(tmp_path: Path) -> Path:
    """A temporary target directory for ingested files."""
    target = tmp_path / "target"
    target.mkdir()
    return target


@pytest.fixture
def make_text_file(staging_dir: Path):
    """Create a synthetic text file in the staging directory.

    Usage:
        make_text_file("notes.txt", "hello world") -> Path
    """

    def make_text_file(name: str = "a.txt", content: str = "hello world") -> Path:
        path = staging_dir / name
        path.write_text(content, encoding="utf-8")
        return path

    return make_text_file


@pytest.fixture
def make_image_file(staging_dir: Path):
    """Create a synthetic valid PNG image file in the staging directory.

    Usage:
        make_image_file("photo.png") -> Path
    """

    def make_image_file(
        name: str = "a.png",
        width: int = 16,
        height: int = 16,
        color: tuple = (255, 0, 0),
    ) -> Path:
        path = staging_dir / name
        path.write_bytes(_make_png(width, height, color))
        return path

    return make_image_file


def _make_png(width: int, height: int, color: tuple) -> bytes:
    """Return the bytes of a minimal valid 8-bit RGB PNG image."""

    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        body = chunk_type + data
        return (
            len(data).to_bytes(4, "big")
            + body
            + zlib.crc32(body).to_bytes(4, "big")
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    rows = b""
    for _ in range(height):
        rows += b"\x00" + bytes(color) * width

    ihdr_chunk = chunk(b"IHDR", ihdr)
    idat_chunk = chunk(b"IDAT", zlib.compress(rows))
    iend_chunk = chunk(b"IEND", b"")
    return PNG_SIGNATURE + ihdr_chunk + idat_chunk + iend_chunk
