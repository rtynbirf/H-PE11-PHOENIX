# -*- coding: utf-8 -*-
"""Тесты движка летописи pentad/pentad.py (issue #35).

Позитив: append строит честную цепь (n/prev/h), verify_chain принимает её;
канонический dm/ledger.jsonl репо цел.
Негатив: подмена содержимого записи и сбой нумерации ловятся verify_chain.
Версии гипотез: collect_versions/latest_versions/_bindings — фиксация версии
на момент испытания.
"""
from pathlib import Path

import pentad
from pentad import GENESIS, append, collect_versions, latest_versions, read_ledger, seal, verify_chain

REPO = Path(__file__).resolve().parents[1]


def test_seal_is_deterministic_and_ignores_h_field():
    entry = {"type": "наблюдение", "src": "мир", "data": {"x": 1}}
    assert seal(entry) == seal(dict(entry))
    # поле h не входит в пломбу: старый хеш не меняет вычисление нового
    assert seal(entry) == seal(dict(entry, h="какой-бы-то-ни-было"))
    assert seal({"type": "другое"}) != seal(entry)
    # перестановка ключей не меняет пломбу (sort_keys внутри seal)
    assert seal({"data": {"x": 1}, "src": "мир", "type": "наблюдение"}) == seal(entry)


def test_append_builds_verifiable_chain(tmp_path: Path):
    p = str(tmp_path / "ledger.jsonl")
    first = append(p, {"type": "наблюдение", "src": "мир", "data": {"x": 1}})
    second = append(p, {"type": "гипотеза", "data": {"id": "h1", "ver": 1, "preds": {"tA": "да"}}})
    third = append(p, {"type": "испытание", "src": "истA", "data": {"test": "tA", "outcome": "да"}})

    led = read_ledger(p)
    assert [e["n"] for e in led] == [1, 2, 3]
    assert first["prev"] == GENESIS
    assert second["prev"] == first["h"]
    assert third["prev"] == second["h"]

    ok, n, head = verify_chain(led)
    assert ok
    assert n == 3
    assert head == third["h"]


def test_verify_chain_detects_content_tampering(tmp_path: Path):
    p = str(tmp_path / "ledger.jsonl")
    append(p, {"type": "наблюдение", "src": "мир", "data": {"x": 1}})
    append(p, {"type": "гипотеза", "data": {"id": "h1", "ver": 1, "preds": {}}})
    led = read_ledger(p)
    led[0]["data"]["x"] = 999  # подмена после пломбировки
    ok, broken_at, _ = verify_chain(led)
    assert not ok and broken_at == 1


def test_verify_chain_detects_numbering_tampering(tmp_path: Path):
    p = str(tmp_path / "ledger.jsonl")
    append(p, {"type": "наблюдение", "src": "мир", "data": {"x": 1}})
    led = read_ledger(p)
    led[0]["n"] = 7
    ok, _, _ = verify_chain(led)
    assert not ok


def test_repository_ledger_is_valid():
    led = read_ledger(str(REPO / "dm" / "ledger.jsonl"))
    assert len(led) > 0
    ok, n, _ = verify_chain(led)
    assert ok
    assert n == len(led)


def test_collect_versions_and_latest():
    led = [
        {"type": "гипотеза", "data": {"id": "h1", "ver": 1, "preds": {"tA": "да"}}},
        {"type": "наблюдение", "src": "мир", "data": {}},
        {"type": "гипотеза", "data": {"id": "h1", "ver": 2, "preds": {"tA": "нет"}}},
        {"type": "гипотеза", "data": {"id": "h2", "ver": 1, "preds": {}}},
    ]
    versions = collect_versions(led)
    assert set(versions) == {"h1", "h2"}
    assert set(versions["h1"]) == {1, 2}
    assert versions["h1"][1] == {"tA": "да"}
    assert latest_versions(versions) == {"h1": 2, "h2": 1}


def test_bindings_snapshot_hypothesis_versions_at_test_time():
    led = [
        {"type": "гипотеза", "data": {"id": "h1", "ver": 1, "preds": {}}},
        {"type": "гипотеза", "data": {"id": "h2", "ver": 1, "preds": {}}},
        {"type": "испытание", "src": "истA", "data": {"test": "tA", "outcome": "да"}},
        {"type": "гипотеза", "data": {"id": "h1", "ver": 2, "preds": {}}},
        {"type": "испытание", "src": "истB", "data": {"test": "tB", "outcome": "нет",
                                                      "hyp_ver": {"h1": 1}}},
    ]
    b = pentad._bindings(led)
    # на момент первого испытания обе гипотезы в v1 (h1 ещё не обновлялся)
    assert b[2] == {"h1": 1, "h2": 1}
    # второе испытание фиксирует версию ЯВНО: h1 v2 уже вышла, а испытана v1
    assert b[4] == {"h1": 1}
