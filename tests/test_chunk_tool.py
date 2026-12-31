# -*- coding: utf-8 -*-
"""Тесты склада чанков scripts/chunk_tool.py (issue #35).

blob_sha1 сверяется с каноническими git-значениями и живым оракулом
`git hash-object`. cmd_split проверяется на реальной нарезке: манифест
(size/chunks/file_sha256), хеши каждого чанка, побайтовая сборка исходника
из чанков. push/pull требуют Git Data API и сети — вне теста (CI офлайн).
CHUNK для малых файлов локально уменьшается monkeypatch-ом: проверяется
логика нарезки, константа репо не меняется.
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path

import chunk_tool
from chunk_tool import blob_sha1, cmd_split


def split_and_load_manifest(tmp_path, data, chunk=None, filename="payload.bin"):
    src = tmp_path / filename
    src.write_bytes(data)
    dest = tmp_path / "chunks"
    if chunk is not None:
        old = chunk_tool.CHUNK
        chunk_tool.CHUNK = chunk
        try:
            cmd_split(str(src), str(dest))
        finally:
            chunk_tool.CHUNK = old
    else:
        cmd_split(str(src), str(dest))
    manifest = json.loads((dest / "MANIFEST.json").read_text(encoding="utf-8"))
    return src, dest, manifest


def test_blob_sha1_git_canonical_values():
    # канонические хеши git-блобов: пустой и "hello\n" (глобально известные значения)
    assert blob_sha1(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    assert blob_sha1(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_blob_sha1_matches_git_hash_object_oracle():
    data = os.urandom(4096)
    oracle = subprocess.run(
        ["git", "hash-object", "--stdin"],
        input=data, capture_output=True, check=True,
    ).stdout.decode().strip()
    assert blob_sha1(data) == oracle


def test_split_manifest_matches_source(tmp_path):
    data = os.urandom(2500)  # 1024 + 1024 + 452 при CHUNK=1024
    src, dest, manifest = split_and_load_manifest(tmp_path, data, chunk=1024)

    assert manifest["file"] == "payload.bin"
    assert manifest["size"] == len(data)
    assert manifest["chunks"] == 3
    assert manifest["chunk_size"] == 1024
    assert manifest["file_sha256"] == hashlib.sha256(data).hexdigest()

    parts = manifest["parts"]
    assert [p["name"] for p in parts] == [
        "payload.bin.part0000", "payload.bin.part0001", "payload.bin.part0002"]
    assert [p["size"] for p in parts] == [1024, 1024, 452]

    rebuilt = b""
    for i, p in enumerate(parts):
        blob = (dest / p["name"]).read_bytes()
        rebuilt += blob
        assert p["size"] == len(blob)
        assert p["sha256"] == hashlib.sha256(blob).hexdigest()
        assert p["blob_sha1"] == blob_sha1(blob)
        assert blob == data[i * 1024:(i + 1) * 1024]
    assert rebuilt == data  # чанки собираются в исходник байт-в-байт


def test_split_exact_multiple_has_no_remainder_chunk(tmp_path):
    data = os.urandom(2048)  # ровно 2 x 1024
    _, _, manifest = split_and_load_manifest(tmp_path, data, chunk=1024)
    assert manifest["chunks"] == 2
    assert [p["size"] for p in manifest["parts"]] == [1024, 1024]


def test_split_small_file_is_single_chunk_with_repo_constant(tmp_path):
    # без monkeypatch: реальная константа репо (40 MiB) — малый файл режется целиком
    data = os.urandom(100)
    src, dest, manifest = split_and_load_manifest(tmp_path, data)
    assert chunk_tool.CHUNK == 40 * 2**20
    assert manifest["chunks"] == 1
    assert manifest["chunk_size"] == 40 * 2**20
    assert manifest["size"] == 100
    assert (dest / "payload.bin.part0000").read_bytes() == data
