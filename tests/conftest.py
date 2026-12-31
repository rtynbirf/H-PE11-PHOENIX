# -*- coding: utf-8 -*-
"""Пути импорта для тест-набора (issue #35).

Модули репо живут в каталогах-гнёздах без __init__.py — добавляем корни
в sys.path до импорта тестами. Существующий код не меняется.
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

for sub in ("tools", "pentad", "ДОМ", "scripts"):
    p = str(REPO / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

# chunk_tool.py при импорте вычисляет TOKEN = gh_token() на уровне модуля
# (GH_TOKEN/GITHUB_TOKEN из окружения). Split-логика токен не использует —
# достаточно непустой заглушки, чтобы импорт состоялся.
os.environ.setdefault("GH_TOKEN", "test-only-token-for-import")
