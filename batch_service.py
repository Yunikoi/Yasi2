#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量单词分析：解析、检索、并行 API 调用。"""

from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from analyzer import analyze_word, get_api_key, save_results
from word_library import get_count, normalize_key, search_word, upsert_from_analysis

BASE_DIR = Path(__file__).parent
OUTPUT_DIR = BASE_DIR / "output"
MAX_BATCH_SIZE = int(os.getenv("MAX_BATCH_SIZE", "10"))
BATCH_CONCURRENCY = int(os.getenv("BATCH_CONCURRENCY", "3"))

_SPLIT_RE = re.compile(r"[,，;；\n\r\t]+|\s+")


def parse_word_list(text: str, max_words: int | None = None) -> list[str]:
    """从文本解析多个英文单词，去重并保持顺序。"""
    limit = max_words or MAX_BATCH_SIZE
    words: list[str] = []
    seen: set[str] = set()

    for part in _SPLIT_RE.split(text.strip()):
        w = part.strip().strip('"').strip("'")
        if not w:
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z\-']*", w):
            continue
        key = normalize_key(w)
        if key in seen:
            continue
        seen.add(key)
        words.append(w)
        if len(words) >= limit:
            break
    return words


def _load_cached(owner_word: str) -> dict | None:
    safe = re.sub(r"[^\w\-]", "_", owner_word.lower())
    fpath = OUTPUT_DIR / f"{safe}_latest.json"
    if not fpath.exists():
        return None
    try:
        return json.loads(fpath.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def process_one_word(word: str, api_key: str, force: bool = False) -> dict:
    """处理单个单词：先检索词库，未命中则调用 API。"""
    query = word.strip()
    key = normalize_key(query)

    try:
        if not force:
            hit = search_word(query)
            if hit:
                data = _load_cached(hit["owner_word"])
                if data:
                    return {
                        "word": query,
                        "ok": True,
                        "from_cache": True,
                        "search": hit,
                        "data": data,
                    }

        data = analyze_word(query, api_key)
        save_results(data, query)
        upsert_from_analysis(data)
        return {
            "word": query,
            "ok": True,
            "from_cache": False,
            "data": data,
        }
    except Exception as e:
        return {
            "word": query,
            "ok": False,
            "error": str(e),
        }


def analyze_batch(
    words: list[str],
    api_key: str | None = None,
    force: bool = False,
    max_workers: int | None = None,
) -> dict:
    api_key = api_key or get_api_key()
    workers = min(max_workers or BATCH_CONCURRENCY, len(words), BATCH_CONCURRENCY)
    order = {w: i for i, w in enumerate(words)}
    results: list[dict] = []

    if len(words) == 1:
        results.append(process_one_word(words[0], api_key, force))
    else:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(process_one_word, w, api_key, force): w for w in words}
            for fut in as_completed(futures):
                results.append(fut.result())

    results.sort(key=lambda r: order.get(r.get("word", ""), 999))

    cached = sum(1 for r in results if r.get("ok") and r.get("from_cache"))
    analyzed = sum(1 for r in results if r.get("ok") and not r.get("from_cache"))
    failed = sum(1 for r in results if not r.get("ok"))

    return {
        "ok": failed == 0,
        "batch": True,
        "results": results,
        "summary": {
            "total": len(words),
            "cached": cached,
            "analyzed": analyzed,
            "failed": failed,
        },
        "library": {"total": get_count()},
    }
