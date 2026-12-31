# -*- coding: utf-8 -*-
"""Тесты SLSA-аттестатора tools/iso_attest.py (issue #35).

Позитив: PAE по спецификации DSSE, sha256_file по хешу, полный цикл
attest→verify с HMAC-ключом, unsigned-конверт с явным флагом.
Негатив: подмена артефакта ловится дайджестом (exit 1), подмена payload —
подписью DSSE PAE (exit 1), unsigned без флага не проходит, отсутствующий
артефакт/ключ — exit 2.
"""
import hashlib
import json
from pathlib import Path

import pytest

import iso_attest
from iso_attest import PAYLOAD_TYPE, main, pae, sha256_file


def run_attest(tmp_path, art, key=None, allow_unsigned=False, name=None):
    argv = ["attest", "--artifact", str(art), "--output", str(tmp_path / "env.json")]
    if key is not None:
        argv += ["--key", str(key)]
    if allow_unsigned:
        argv += ["--allow-unsigned"]
    if name:
        argv += ["--name", name]
    return main(argv)


def load_env(tmp_path):
    return json.loads((tmp_path / "env.json").read_text(encoding="utf-8"))


def test_pae_follows_dsse_spec():
    # PAE = "DSSEv1 " || len(type) || " " || type || " " || len(payload) || " " || payload
    assert pae("application/vnd.in-toto+json", b"{}") == \
        b"DSSEv1 28 application/vnd.in-toto+json 2 {}"
    assert pae("t", b"abc") == b"DSSEv1 1 t 3 abc"


def test_sha256_file_matches_hashlib(tmp_path):
    data = b"\x00phoenix\x11" * 1024
    art = tmp_path / "artifact.bin"
    art.write_bytes(data)
    assert sha256_file(art) == hashlib.sha256(data).hexdigest()
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    assert sha256_file(empty) == hashlib.sha256(b"").hexdigest()


def test_attest_then_verify_roundtrip_signed(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ATTEST_KEY", raising=False)
    art = tmp_path / "iso.bin"
    art.write_bytes(b"PK\x01\x02 fake iso body")
    key = tmp_path / "key.txt"
    key.write_text("секретный ключ хозяйки\n")

    assert run_attest(tmp_path, art, key=key) == 0
    env = load_env(tmp_path)
    assert env["payloadType"] == PAYLOAD_TYPE
    assert env["signatures"][0]["sig"].startswith("hmac-sha256:")
    # subject конверта — дайджест артефакта
    statement = json.loads(env["payload"])
    assert statement["subject"][0]["digest"]["sha256"] == hashlib.sha256(art.read_bytes()).hexdigest()

    assert main(["verify", "--artifact", str(art),
                 "--envelope", str(tmp_path / "env.json"), "--key", str(key)]) == 0
    out = capsys.readouterr().out
    assert "PASS: sha256 артефакта == subject конверта" in out
    assert "PASS: подпись DSSE PAE (HMAC-SHA256) верна" in out
    assert "VERIFY OK" in out


def test_verify_rejects_substituted_artifact(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ATTEST_KEY", raising=False)
    art = tmp_path / "iso.bin"
    art.write_bytes(b"authentic artifact")
    key = tmp_path / "key.txt"
    key.write_text("k")
    assert run_attest(tmp_path, art, key=key) == 0

    art.write_bytes(b"substituted artifact")  # тампер
    rc = main(["verify", "--artifact", str(art),
               "--envelope", str(tmp_path / "env.json"), "--key", str(key)])
    assert rc == 1
    assert "подменён" in capsys.readouterr().out


def test_verify_rejects_payload_tamper(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ATTEST_KEY", raising=False)
    art = tmp_path / "iso.bin"
    art.write_bytes(b"artifact")
    key = tmp_path / "key.txt"
    key.write_text("k")
    assert run_attest(tmp_path, art, key=key) == 0

    # payload правится после подписи (subject digest не трогаем):
    # дайджест сойдётся, а подпись DSSE PAE — нет
    env = load_env(tmp_path)
    statement = json.loads(env["payload"])
    statement["predicate"]["invocation"]["parameters"]["note"] = "правка после подписи"
    env["payload"] = json.dumps(statement, sort_keys=True, ensure_ascii=False,
                                separators=(",", ":"))
    (tmp_path / "env.json").write_text(
        json.dumps(env, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    rc = main(["verify", "--artifact", str(art),
               "--envelope", str(tmp_path / "env.json"), "--key", str(key)])
    assert rc == 1
    assert "payload подменён" in capsys.readouterr().out


def test_unsigned_envelope_roundtrip(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ATTEST_KEY", raising=False)
    art = tmp_path / "iso.bin"
    art.write_bytes(b"unsigned artifact")

    assert run_attest(tmp_path, art, allow_unsigned=True) == 0
    env = load_env(tmp_path)
    assert env["signatures"][0]["sig"] is None  # дайджест зафиксирован, подписи нет

    # unsigned не проходит молча: без явного флага — отказ
    rc = main(["verify", "--artifact", str(art), "--envelope", str(tmp_path / "env.json")])
    assert rc == 1
    assert "конверт без подписи" in capsys.readouterr().out

    rc = main(["verify", "--artifact", str(art),
               "--envelope", str(tmp_path / "env.json"), "--allow-unsigned"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "WARN" in out and "VERIFY OK" in out


def test_attest_missing_artifact_returns_2(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ATTEST_KEY", raising=False)
    rc = run_attest(tmp_path, tmp_path / "нет-такого.bin", allow_unsigned=True)
    assert rc == 2
    assert "не найден" in capsys.readouterr().out


def test_attest_requires_key_or_explicit_unsigned(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ATTEST_KEY", raising=False)
    art = tmp_path / "iso.bin"
    art.write_bytes(b"artifact")
    rc = run_attest(tmp_path, art)  # ни ключа, ни --allow-unsigned
    assert rc == 2
    assert "нет ключа" in capsys.readouterr().out
