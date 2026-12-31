# -*- coding: utf-8 -*-
"""Тесты автомата проверки утверждений ДОМ/claim_verifier_fsm.py (issue #35).

Позитив/негатив: полная матрица маршрутов вердиктов (факт/вывод/пересказ/
инструкция), универсальный квантор ловится у ЛЮБОГО типа (лазейка переметки
закрыта), контрпример убивает утверждение с источником, scrub чистит невидимые
символы, трасса детерминирована и опломбирована хеш-цепью, revise применяет
доводку, конституция согласована.
"""
import pytest

import claim_verifier_fsm as cvf
from claim_verifier_fsm import (
    Claim,
    VerifierFSM,
    is_universal,
    remedy,
    scrub,
    validate_constitution,
)

CTX = "контекст теста"


def verdict_of(text: str, ctype: str, **kw) -> str:
    kw.setdefault("context", CTX)
    return VerifierFSM().run(Claim(text, ctype, **kw))[0]


# --- детектор универсальности (Е37) ------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Мелкое дно всегда проявляется", True),
    ("все модели поддерживают UEFI", True),
    ("он никогда не опаздывает", True),
    ("он почти всегда опаздывает", False),   # ограничитель перед квантором
    ("некоторые модели поддерживают UEFI", False),
    ("обычное утверждение без кванторов", False),
])
def test_is_universal(text, expected):
    assert is_universal(text) is expected


def test_scrub_removes_invisible_symbols_and_counts_them():
    clean, removed = scrub("слово\u200bс\u00a0пробелом")
    assert clean == "словоспробелом"
    assert removed == 2
    # чистый текст не меняется
    assert scrub("чистый текст") == ("чистый текст", 0)


# --- матрица вердиктов ---------------------------------------------------------

@pytest.mark.parametrize("text,ctype,kw,expected", [
    ("факт с источником", "fact",
     {"has_source": True, "source_checkable": True}, "ACCEPT_FACT"),
    ("факт без источника", "fact", {"has_source": False}, "FLAG_NEEDS_SOURCE"),
    ("факт с непроверяемым источником", "fact",
     {"has_source": True, "source_checkable": False}, "FLAG_NEEDS_SOURCE"),
    ("вывод с выкладкой", "inference",
     {"derivation_shown": True}, "ACCEPT_INFERRED"),
    ("вывод без выкладки", "inference",
     {"derivation_shown": False}, "FLAG_NEEDS_DERIVATION"),
    ("пересказ с пометкой", "report", {"has_source": True}, "ACCEPT_AS_REPORT"),
    ("пересказ без пометки", "report", {"has_source": False}, "FLAG_NEEDS_SOURCE"),
    ("инструкция со спецификацией", "instruction",
     {"spec": "что, куда, чем проверить"}, "ACCEPT_SPEC"),
    ("инструкция без спецификации", "instruction", {"spec": None}, "HOLD_NEEDS_SPEC"),
])
def test_verdict_matrix(text, ctype, kw, expected):
    assert verdict_of(text, ctype, **kw) == expected


def test_missing_context_holds_intake():
    assert verdict_of("факт без канвы", "fact", context="") == "HOLD_NEEDS_CONTEXT"


def test_counterexample_beats_source():
    # контрпример убивает даже факт с проверяемым источником
    assert verdict_of("факт с источником", "fact",
                      has_source=True, source_checkable=True,
                      counterexample="случай Х") == "REJECT_COUNTEREXAMPLE"


def test_universal_quantifier_gate_is_type_agnostic():
    # универсальный квантор в пересказе: переметка report не спасает от испытания
    assert verdict_of("мелкое дно всегда проявляется", "report",
                      has_source=True) == "FLAG_NEEDS_COUNTEREXAMPLE"
    assert verdict_of("мелкое дно всегда проявляется", "report",
                      has_source=True,
                      counterexample="омут") == "REJECT_COUNTEREXAMPLE"


# --- контракты автомата --------------------------------------------------------

def test_claim_rejects_unknown_type():
    with pytest.raises(ValueError):
        Claim("текст", "сказание")


def test_run_is_deterministic_and_seals_trace():
    claim = Claim("факт с источником", "fact", context=CTX,
                  has_source=True, source_checkable=True)
    v1, trace1, hash1 = VerifierFSM().run(claim)
    v2, trace2, hash2 = VerifierFSM().run(claim)
    assert v1 == v2 == "ACCEPT_FACT"
    assert trace1 == trace2
    assert hash1 == hash2
    # каждая строка трассы опломбирована 16-символьным хеш-оттиском
    assert len(trace1) >= 3
    for line in trace1:
        assert line.split("#")[-1] != ""
        assert len(line.split("#")[-1]) == 16


def test_revise_applies_feedback_loop():
    claim = Claim("факт без источника", "fact", context=CTX)
    assert VerifierFSM().run(claim)[0] == "FLAG_NEEDS_SOURCE"
    verdict, _, _ = VerifierFSM().revise(claim, has_source=True, source_checkable=True)
    assert verdict == "ACCEPT_FACT"


def test_remedy_builds_alternative_from_counterexample():
    claim = Claim("все образцы выходят из строя", "fact", context=CTX,
                  counterexample="партия отборная")
    verdict = VerifierFSM().run(claim)[0]
    text = remedy(verdict, claim)
    assert verdict == "REJECT_COUNTEREXAMPLE"
    assert "партия отборная" in text  # «отвергая — предлагай»: альтернатива из утверждения


def test_constitution_is_consistent():
    validate_constitution()  # состояния/вердикты согласованы, тупиков нет
