#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地单词库：汇总所有查过的单词，支持按首字母排序浏览。"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent
LIBRARY_DIR = BASE_DIR / "data"
LIBRARY_FILE = LIBRARY_DIR / "word_library.json"
WORD_INDEX_FILE = LIBRARY_DIR / "word_index.json"
OUTPUT_DIR = BASE_DIR / "output"

MATCH_PRIORITY = {"main": 0, "similar": 1, "ielts": 2, "word_family": 3, "synonym": 4}
MATCH_LABELS = {
    "main": "主词",
    "similar": "形近词/辨析",
    "ielts": "雅思词汇",
    "word_family": "词族",
    "synonym": "近义词",
}

_lock = threading.Lock()


def normalize_key(word: str) -> str:
    return word.strip().lower()


def first_letter(word: str) -> str:
    for ch in word.strip():
        if ch.isalpha():
            return ch.lower()
    return "#"


def _empty_library() -> dict:
    return {"version": 1, "words": {}}


def _load_raw() -> dict:
    if not LIBRARY_FILE.exists():
        return _empty_library()
    try:
        data = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "words" not in data:
            return _empty_library()
        return data
    except (json.JSONDecodeError, OSError):
        return _empty_library()


def _save_raw(data: dict) -> None:
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    LIBRARY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def entry_from_analysis(data: dict) -> dict:
    word = data.get("input_word") or ""
    key = normalize_key(word)
    roots = data.get("roots") or []
    similar = data.get("similar_words") or []
    return {
        "word": key,
        "display_word": word.strip(),
        "phonetic": data.get("phonetic", ""),
        "meaning_cn": data.get("core_meaning_cn", ""),
        "part_of_speech": data.get("part_of_speech", ""),
        "first_letter": first_letter(word),
        "root_count": len(roots),
        "similar_count": len(similar),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }


def upsert_from_analysis(data: dict) -> dict:
    entry = entry_from_analysis(data)
    key = entry["word"]
    if not key:
        return entry

    with _lock:
        lib = _load_raw()
        lib["words"][key] = entry
        _save_raw(lib)

    rebuild_word_index()
    return entry


def _hit(word: str, owner: str, match_type: str, meaning_cn: str, display: str) -> dict | None:
    key = normalize_key(word)
    if not key or len(key) < 2:
        return None
    return {
        "word": key,
        "owner_word": owner,
        "match_type": match_type,
        "meaning_cn": meaning_cn,
        "matched_display": display.strip() or word.strip(),
    }


def _hits_from_analysis(data: dict, owner: str) -> list[dict]:
    hits: list[dict] = []
    main_display = (data.get("input_word") or "").strip()
    hits.append(_hit(main_display, owner, "main", data.get("core_meaning_cn", ""), main_display))

    for sw in data.get("similar_words") or []:
        h = _hit(sw.get("word", ""), owner, "similar", sw.get("meaning_cn", ""), sw.get("word", ""))
        if h:
            hits.append(h)

    for wf in data.get("word_family") or []:
        h = _hit(wf, owner, "word_family", data.get("core_meaning_cn", ""), wf)
        if h:
            hits.append(h)

    for root in data.get("roots") or []:
        for iw in root.get("ielts_words") or []:
            h = _hit(iw.get("word", ""), owner, "ielts", iw.get("meaning_cn", ""), iw.get("word", ""))
            if h:
                hits.append(h)
            for syn in iw.get("synonyms") or []:
                sh = _hit(syn, owner, "synonym", iw.get("meaning_cn", ""), syn)
                if sh:
                    hits.append(sh)

    return [h for h in hits if h]


def rebuild_word_index() -> dict[str, dict]:
    index: dict[str, dict] = {}
    if not OUTPUT_DIR.exists():
        return index

    for fpath in OUTPUT_DIR.glob("*_latest.json"):
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
            owner = normalize_key(data.get("input_word", ""))
            if not owner:
                continue
            for hit in _hits_from_analysis(data, owner):
                key = hit["word"]
                old = index.get(key)
                if not old or MATCH_PRIORITY[hit["match_type"]] < MATCH_PRIORITY[old["match_type"]]:
                    index[key] = hit
        except (json.JSONDecodeError, OSError):
            continue

    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    WORD_INDEX_FILE.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return index


def _load_index() -> dict[str, dict]:
    if WORD_INDEX_FILE.exists():
        try:
            data = json.loads(WORD_INDEX_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return rebuild_word_index()


def search_word(query: str) -> dict | None:
    key = normalize_key(query)
    if not key:
        return None
    index = _load_index()
    hit = index.get(key)
    if not hit:
        return None
    label = MATCH_LABELS.get(hit["match_type"], hit["match_type"])
    owner = hit["owner_word"]
    if hit["match_type"] == "main":
        message = f"库中已有主词「{hit['matched_display']}」"
    else:
        message = f"「{hit['matched_display']}」已在「{owner}」的{label}中出现"
    return {
        "found": True,
        "query": key,
        "owner_word": owner,
        "match_type": hit["match_type"],
        "match_label": label,
        "matched_display": hit["matched_display"],
        "meaning_cn": hit.get("meaning_cn", ""),
        "message": message,
    }


def list_words(letter: str | None = None) -> list[dict]:
    with _lock:
        lib = _load_raw()
        items = list(lib["words"].values())

    items.sort(key=lambda x: x.get("word", "").lower())

    if letter:
        letter = letter.lower()
        if letter == "all":
            return items
        items = [w for w in items if w.get("first_letter", "#") == letter]

    return items


def group_by_letter() -> dict[str, list[dict]]:
    words = list_words()
    groups: dict[str, list[dict]] = {}
    for w in words:
        letter = w.get("first_letter", "#")
        groups.setdefault(letter, []).append(w)
    return dict(sorted(groups.items(), key=lambda kv: kv[0]))


def letter_index() -> list[dict]:
    """返回 A-Z 字母索引及每个字母下的单词数量。"""
    groups = group_by_letter()
    letters = [chr(c) for c in range(ord("a"), ord("z") + 1)]
    result = [{"letter": "all", "count": sum(len(v) for v in groups.values())}]
    for letter in letters:
        result.append({"letter": letter, "count": len(groups.get(letter, []))})
    if groups.get("#"):
        result.append({"letter": "#", "count": len(groups["#"])})
    return result


def get_count() -> int:
    with _lock:
        lib = _load_raw()
        return len(lib["words"])


def sync_from_output() -> int:
    """从 output/*_latest.json 同步历史记录到单词库，返回新增/更新数量。"""
    if not OUTPUT_DIR.exists():
        return 0

    updated = 0
    with _lock:
        lib = _load_raw()
        for fpath in OUTPUT_DIR.glob("*_latest.json"):
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
                entry = entry_from_analysis(data)
                key = entry["word"]
                if not key:
                    continue
                lib["words"][key] = entry
                updated += 1
            except (json.JSONDecodeError, OSError):
                continue
        _save_raw(lib)
    rebuild_word_index()
    return updated
