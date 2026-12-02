#!/usr/bin/env python3
"""seal_guard.py — автомат-страж пломб (Волна 10 тикета 0026, P0).

Раз в сутки и по требованию: ворклог бит-в-бит равен последней пломбе?
  1) цепь пломб цела (canonical SPEC-0003 + prev_sha256) — машина scripts/seal_worklog.py;
  2) sha256(worklog.md) == sha256_worklog последней пломбы SEALS.jsonl.
Незапечатанный рост / рваная цепь → issue P0 (дедуп по фингерпринту: повторное
показание — комментом в ту же язву, не дублем) + exit 1 (П5: тишина = тревога).
Лечение по ТЗ: немедленная пломба — python3 scripts/seal_worklog.py --subject … --note …
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seal_worklog import WORKLOG, SEALS, canonical_sha256, load_seals

API = "https://api.github.com"
REPO = os.environ.get("GH_REPO", "rtynbirf/H-PE11-PHOENIX")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")

T_GROWTH = "P0 · незапечатанный рост ворклога (страж пломб)"
T_CHAIN = "P0 · цепь пломб рвана (страж пломб)"


def api(path: str, method: str = "GET", body: dict | None = None):
    req = urllib.request.Request(f"{API}{path}", method=method)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Accept", "application/vnd.github+json")
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(req, data) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


def repo_path() -> str:
    return "/" + REPO


def find_open(title: str):
    st, arr = api(f"{repo_path()}/issues?state=open&per_page=100")
    for it in arr if st == 200 else []:
        if it.get("title") == title and "pull_request" not in it:
            return it
    return None


def raise_or_comment(title: str, body: str) -> str:
    """Дедуп: открытая язва с тем же фингерпринтом получает коммент, не дубль (Закон ст.6)."""
    it = find_open(title)
    if it:
        st, c = api(f"{repo_path()}/issues/{it['number']}/comments", "POST", {"body": body})
        return f"коммент в открытую язву #{it['number']} (HTTP {st})"
    st, it2 = api(f"{repo_path()}/issues", "POST",
                  {"title": title, "body": body,
                   "labels": ["P0"] if _label_exists("P0") else []})
    return f"создана язва #{it2.get('number', '?')} (HTTP {st})"


def _label_exists(name: str) -> bool:
    st, _ = api(f"{repo_path()}/labels/{name}")
    return st == 200


def main() -> int:
    seals = load_seals()
    if not seals:
        print("ПЛОМБ НЕТ — пломб-ритуал мёртв (ст.5 Закона додела)")
        print(raise_or_comment(T_CHAIN, "SEALS.jsonl пуст — пломб-ритуал умер. Лечение: восстановить цепь пломб."))
        return 1

    # 1) цепь пломб
    prev = ""
    for i, env in enumerate(seals, 1):
        if env.get("prev_sha256") != prev:
            msg = (f"ЦЕПЬ РВАНА на пломбе {i}: prev_sha256 не сходится. "
                   f"Лечение: fail-closed — разобрать факт, потом починить цепь (fail-closed по канону).")
            print(msg)
            print(raise_or_comment(T_CHAIN, msg))
            return 1
        if canonical_sha256(env) != env.get("sha256_self"):
            msg = (f"ПЛОМБА {i} ПОДМЕНЕНА: каноническая форма не совпадает с sha256_self. "
                   f"Лечение: разобрать факт подмены до пломбирования новых записей.")
            print(msg)
            print(raise_or_comment(T_CHAIN, msg))
            return 1
        prev = env["sha256_self"]

    last = seals[-1]
    wl = hashlib.sha256(WORKLOG.read_bytes()).hexdigest() if WORKLOG.exists() else ""

    # 2) ворклог == последняя пломба (бит-в-бит)?
    if wl == last["sha256_worklog"]:
        print(f"ЗДОРОВ: цепь цела ({len(seals)} пломб), ворклог бит-в-бит запечатан "
              f"(пломба #{last['seq']}, {last.get('created_at', '?')})")
        return 0

    growth = WORKLOG.stat().st_size - last.get("bytes", 0) if WORKLOG.exists() else 0
    msg = (f"Незапечатанный рост ворклога: {growth:+d} байт после пломбы "
           f"#{last['seq']} ({last.get('created_at', '?')}, subject={last.get('subject', '?')}).\n\n"
           f"**Закон додела ст.5:** каждая содержательная запись закрывается пломбой в тот же такт.\n"
           f"**Лечение:** немедленная пломба — `python3 scripts/seal_worklog.py --subject <ид-операции> --note \"…\"`.\n"
           f"**Показание стража:** ворклог {WORKLOG.stat().st_size} б / пломба зафиксировала {last.get('bytes')} б.")
    print(msg)
    print(raise_or_comment(T_GROWTH, msg))
    return 1


if __name__ == "__main__":
    sys.exit(main())
