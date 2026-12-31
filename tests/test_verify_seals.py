# -*- coding: utf-8 -*-
"""Тесты верификатора хеш-цепи пломб tools/verify_seals.py (issue #35).

Позитив: канонический SEALS.jsonl репо цел; синтетическая canon-v2 цепь
с честно вычисленными sha256_self верифицируется без разрывов.
Негатив: тампер содержимого v2-записи, разрыв prev-ссылки (legacy),
регресс seq, битая JSON-строка, неканонический sha256_self, генезис с prev.
CLI: exit 0 (целая) / 1 (разрыв, в т.ч. машиночитаемый --json) / 2 (нет файла).
"""
import hashlib
import json
from pathlib import Path

import verify_seals
from verify_seals import expected_self, main, verify

REPO = Path(__file__).resolve().parents[1]


def make_record(seq: int, prev: str, body: dict) -> dict:
    """Честная canon-v2 запись: sha256_self выводим из содержимого."""
    rec = dict(body, seq=seq, prev_sha256=prev, canon="v2")
    rec["sha256_self"] = expected_self(rec)
    return rec


def make_v2_chain(bodies: list[dict]) -> list[dict]:
    chain, prev = [], ""
    for i, body in enumerate(bodies, 1):
        rec = make_record(i, prev, body)
        chain.append(rec)
        prev = rec["sha256_self"]
    return chain


def write_chain(path: Path, records: list[dict], tail: str = "") -> Path:
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines + [tail]) + "\n", encoding="utf-8")
    return path


def test_canonical_payload_drops_self_hash_and_sorts_keys():
    rec = {"sha256_self": "0" * 64, "b": 2, "a": 1}
    payload = verify_seals.canonical_payload(rec)
    assert payload == b'{"a":1,"b":2}'  # sort_keys, компактные разделители, без sha256_self
    assert expected_self(rec) == hashlib.sha256(payload).hexdigest()
    # то же содержимое — тот же сам-хеш; поле h не входит в канон
    assert expected_self({"a": 1, "b": 2}) == expected_self(rec)


def test_repository_seals_chain_is_intact():
    report = verify(REPO / "SEALS.jsonl")
    assert report["records"] > 0
    assert report["breaks"] == []
    assert report["legacy"] + report["v2"] == report["records"]
    assert verify_seals.HEX64.match(report["head"])


def test_synthetic_v2_chain_verifies_clean(tmp_path: Path):
    p = write_chain(tmp_path / "seals.jsonl", make_v2_chain([
        {"kind": "событие", "summary": "генезис"},
        {"kind": "событие", "summary": "продолжение"},
        {"kind": "событие", "summary": "голова"},
    ]))
    report = verify(p)
    assert report["breaks"] == []
    assert report["records"] == 3
    assert report["v2"] == 3 and report["legacy"] == 0
    last_line = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()][-1]
    assert report["head"] == json.loads(last_line)["sha256_self"]


def test_detects_tampered_v2_content(tmp_path: Path):
    records = make_v2_chain([
        {"kind": "событие", "summary": "генезис"},
        {"kind": "событие", "summary": "продолжение"},
    ])
    records[1]["summary"] = "подменено после пломбировки"
    report = verify(write_chain(tmp_path / "seals.jsonl", records))
    kinds = {b["kind"] for b in report["breaks"]}
    assert kinds == {"tamper"}  # содержимое уже не выводит заявленный sha256_self


def test_detects_broken_prev_link_in_legacy(tmp_path: Path):
    # legacy-записи: содержимое не перепроверяется — разрыв виден только по prev-ссылке
    records = [
        {"seq": 1, "sha256_self": "a" * 64, "prev_sha256": ""},
        {"seq": 2, "sha256_self": "b" * 64, "prev_sha256": "x" * 64},  # != sha256_self первой
    ]
    report = verify(write_chain(tmp_path / "seals.jsonl", records))
    kinds = {b["kind"] for b in report["breaks"]}
    assert kinds == {"link"}


def test_detects_seq_regression(tmp_path: Path):
    first = make_record(1, "", {"kind": "событие", "summary": "один"})
    # вторая запись честно запломбирована, но seq откатился назад
    second = make_record(1, first["sha256_self"], {"kind": "событие", "summary": "два"})
    report = verify(write_chain(tmp_path / "seals.jsonl", [first, second]))
    kinds = {b["kind"] for b in report["breaks"]}
    assert kinds == {"seq"}


def test_detects_genesis_with_prev(tmp_path: Path):
    records = [make_record(1, "f" * 64, {"kind": "событие", "summary": "генезис с чужим prev"})]
    report = verify(write_chain(tmp_path / "seals.jsonl", records))
    kinds = {b["kind"] for b in report["breaks"]}
    assert kinds == {"genesis"}


def test_detects_non_hex64_self_hash(tmp_path: Path):
    rec = make_record(1, "", {"kind": "событие", "summary": "г"})
    rec["sha256_self"] = "не-хеш"
    report = verify(write_chain(tmp_path / "seals.jsonl", [rec]))
    kinds = {b["kind"] for b in report["breaks"]}
    assert kinds == {"self-hash"}


def test_detects_broken_json_line(tmp_path: Path):
    good = make_record(1, "", {"kind": "событие", "summary": "г"})
    p = tmp_path / "seals.jsonl"
    p.write_text(json.dumps(good, ensure_ascii=False) + "\n{{{не json\n", encoding="utf-8")
    report = verify(p)
    kinds = {b["kind"] for b in report["breaks"]}
    assert kinds == {"json"}
    assert report["records"] == 1  # битая строка не считается записью


def test_main_exit_codes_and_reports(tmp_path: Path, capsys):
    good = write_chain(tmp_path / "good.jsonl", make_v2_chain([{"kind": "с", "summary": "г"}]))
    assert main([str(good)]) == 0
    assert "OK: цепь целая" in capsys.readouterr().out

    tampered = make_v2_chain([{"kind": "с", "summary": "г"}, {"kind": "с", "summary": "д"}])
    tampered[1]["summary"] = "подменено"
    bad = write_chain(tmp_path / "bad.jsonl", tampered)
    assert main([str(bad)]) == 1
    assert "FAIL: разрывов" in capsys.readouterr().out

    assert main([str(tmp_path / "missing.jsonl")]) == 2
    capsys.readouterr()  # отчёт об отсутствующем файле не смешиваем с --json

    # машиночитаемый отчёт: ok=false при разрыве, json парсится
    assert main(["--json", str(bad)]) == 1
    out = capsys.readouterr().out
    report = json.loads(out)
    assert report["ok"] is False
    assert report["records"] == 2
    assert any(b["kind"] == "tamper" for b in report["breaks"])
