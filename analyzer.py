#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""词根 / 形近词分析核心模块。"""

from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import requests

from word_library import upsert_from_analysis

BASE_DIR = Path(__file__).parent
OUTPUT_DIR = BASE_DIR / "output"
API_BASE = "https://api.deepseek.com"
MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

PROMPT_ROOTS = """你是一位精通英语词源学、拉丁/希腊词根与雅思（IELTS）词汇的专家。
用户给你一个英文单词，请完成：基本信息、词根拆解、雅思考纲词汇、记忆技巧。
必须严格输出合法 JSON，不要 markdown 代码块。

{
  "input_word": "用户输入的单词",
  "phonetic": "国际音标",
  "part_of_speech": "词性",
  "core_meaning_cn": "核心中文释义（1-2句）",
  "core_meaning_en": "核心英文释义（1句）",
  "word_family": ["同词族相关形式"],
  "etymology_summary": "词源简述（2-4句）",
  "roots": [
    {
      "root": "词根形式",
      "origin_language": "来源语言",
      "root_meaning_cn": "词根本义（中文）",
      "root_meaning_en": "词根本义（英文）",
      "in_input_word": "该词根在输入单词中的构词说明",
      "prefixes": [{"form": "前缀", "meaning_cn": "含义"}],
      "suffixes": [{"form": "后缀", "meaning_cn": "含义"}],
      "ielts_words": [
        {
          "word": "雅思考纲单词",
          "phonetic": "音标",
          "part_of_speech": "词性",
          "meaning_cn": "中文释义",
          "meaning_en": "英文释义",
          "ielts_relevance": "为何属于雅思高频/考纲词汇（1句）",
          "root_connection": "该词如何体现此词根",
          "example_sentence": "雅思风格例句",
          "example_translation": "例句中文翻译",
          "collocations": ["搭配1", "搭配2"],
          "synonyms": ["近义词"],
          "antonyms": ["反义词，无则[]"]
        }
      ]
    }
  ],
  "memory_tips": "基于词根的记忆技巧（2-3条）",
  "common_mistakes": "中国考生常见混淆或误用（1-3条）"
}

要求：
1. 拆解所有有意义的词根、前缀、后缀。
2. 每个词根 5-8 个雅思考纲词汇，释义准确，例句符合雅思场景。
3. 输入词若在雅思词表中，必须在对应词根的 ielts_words 中包含。
4. 只输出 JSON。"""

PROMPT_SIMILAR = """你是一位精通英语词汇与雅思（IELTS）的专家。
用户给你一个英文单词，请列出所有形近词/易混词。
必须严格输出合法 JSON，不要 markdown 代码块。

{
  "input_word": "用户输入的单词",
  "similar_words": [
    {
      "word": "形近词",
      "phonetic": "音标",
      "part_of_speech": "词性",
      "meaning_cn": "中文释义",
      "meaning_en": "英文释义",
      "similarity_type": "拼写形近/读音形近/词根相似/易混组合",
      "similarity_detail": "与输入词哪里相似（1-2句）",
      "difference": "与输入词的关键区别（1-2句）",
      "confusion_tip": "中国考生如何避免混淆",
      "ielts_relevance": "雅思场景关联（1句）",
      "example_sentence": "例句（英文）",
      "example_translation": "例句中文翻译"
    }
  ]
}

要求：
1. 至少 8-12 个形近词/易混词：拼写相似、发音相似、词根相同前缀不同、中国考生常混淆组合。
2. 每个词字段必须完整，释义准确，例句符合雅思场景。
3. 只输出 JSON。"""

# 保留旧名供兼容
SYSTEM_PROMPT = PROMPT_ROOTS


def load_env_file(path: Path | None = None) -> None:
    path = path or BASE_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()


def create_session() -> requests.Session:
    """创建 HTTP 会话。默认 trust_env=False，绕过 Windows 失效的系统代理。"""
    session = requests.Session()
    if os.getenv("USE_SYSTEM_PROXY", "").strip().lower() not in ("1", "true", "yes"):
        session.trust_env = False
    return session


def get_api_key() -> str:
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise ValueError("未找到 DEEPSEEK_API_KEY，请在 .env 文件中配置。")
    return key


def parse_json_response(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "last_raw_response.txt").write_text(content, encoding="utf-8")
        raise ValueError(f"API 返回内容无法解析为 JSON: {e}") from e


def _call_api(system_prompt: str, word: str, api_key: str) -> dict:
    session = create_session()
    url = f"{API_BASE}/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"请分析单词：{word.strip()}"},
        ],
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
    }
    resp = session.post(url, headers=headers, json=payload, timeout=120)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    return parse_json_response(content)


def _merge_analysis(roots_data: dict, similar_data: dict, word: str) -> dict:
    merged = dict(roots_data)
    merged["input_word"] = merged.get("input_word") or similar_data.get("input_word") or word.strip()
    merged["similar_words"] = similar_data.get("similar_words") or []
    if similar_data.get("common_mistakes") and merged.get("common_mistakes"):
        merged["common_mistakes"] = (
            f"{merged['common_mistakes']}\n{similar_data['common_mistakes']}"
        )
    return merged


def analyze_word(word: str, api_key: str | None = None, session: requests.Session | None = None) -> dict:
    """并行请求：词根分析与形近词分析同时进行，缩短总耗时。"""
    api_key = api_key or get_api_key()
    word = word.strip()

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_roots = pool.submit(_call_api, PROMPT_ROOTS, word, api_key)
        fut_similar = pool.submit(_call_api, PROMPT_SIMILAR, word, api_key)
        roots_data = fut_roots.result()
        similar_data = fut_similar.result()

    return _merge_analysis(roots_data, similar_data, word)


def format_markdown(data: dict) -> str:
    lines: list[str] = []
    w = data.get("input_word", "")
    lines.append(f"# 词根分析报告：{w}")
    lines.append("")
    lines.append(f"- **音标**：{data.get('phonetic', '')}")
    lines.append(f"- **词性**：{data.get('part_of_speech', '')}")
    lines.append(f"- **核心释义**：{data.get('core_meaning_cn', '')}")
    lines.append("")

    family = data.get("word_family") or []
    if family:
        lines.append("## 词族")
        for item in family:
            lines.append(f"- {item}")
        lines.append("")

    lines.append("## 词源概述")
    lines.append(data.get("etymology_summary", ""))
    lines.append("")

    similar = data.get("similar_words") or []
    if similar:
        lines.append("## 形近词 / 易混词")
        lines.append("")
        for j, sw in enumerate(similar, 1):
            lines.append(f"### {j}. {sw.get('word', '')} {sw.get('phonetic', '')}")
            lines.append(f"- **词性**：{sw.get('part_of_speech', '')}")
            lines.append(f"- **中文释义**：{sw.get('meaning_cn', '')}")
            lines.append(f"- **相似类型**：{sw.get('similarity_type', '')}")
            lines.append(f"- **相似点**：{sw.get('similarity_detail', '')}")
            lines.append(f"- **区别**：{sw.get('difference', '')}")
            lines.append(f"- **防混淆**：{sw.get('confusion_tip', '')}")
            lines.append(f"- **例句**：{sw.get('example_sentence', '')}")
            lines.append(f"- **翻译**：{sw.get('example_translation', '')}")
            lines.append("")

    for i, root in enumerate(data.get("roots") or [], 1):
        lines.append(f"## 词根 {i}：{root.get('root', '')}")
        lines.append("")
        lines.append("| 项目 | 内容 |")
        lines.append("|------|------|")
        lines.append(f"| 来源语言 | {root.get('origin_language', '')} |")
        lines.append(f"| 词根本义 | {root.get('root_meaning_cn', '')} ({root.get('root_meaning_en', '')}) |")
        lines.append(f"| 在输入词中 | {root.get('in_input_word', '')} |")
        lines.append("")

        prefixes = root.get("prefixes") or []
        if prefixes:
            lines.append("**前缀**")
            for p in prefixes:
                lines.append(f"- `{p.get('form', '')}`：{p.get('meaning_cn', '')}")
            lines.append("")

        suffixes = root.get("suffixes") or []
        if suffixes:
            lines.append("**后缀**")
            for s in suffixes:
                lines.append(f"- `{s.get('form', '')}`：{s.get('meaning_cn', '')}")
            lines.append("")

        lines.append("### 雅思考纲词汇（含该词根）")
        lines.append("")

        for j, iw in enumerate(root.get("ielts_words") or [], 1):
            lines.append(f"#### {j}. {iw.get('word', '')} {iw.get('phonetic', '')}")
            lines.append(f"- **词性**：{iw.get('part_of_speech', '')}")
            lines.append(f"- **中文释义**：{iw.get('meaning_cn', '')}")
            lines.append(f"- **英文释义**：{iw.get('meaning_en', '')}")
            lines.append(f"- **雅思关联**：{iw.get('ielts_relevance', '')}")
            lines.append(f"- **构词分析**：{iw.get('root_connection', '')}")
            lines.append(f"- **例句**：{iw.get('example_sentence', '')}")
            lines.append(f"- **翻译**：{iw.get('example_translation', '')}")

            coll = iw.get("collocations") or []
            if coll:
                lines.append(f"- **搭配**：{', '.join(coll)}")

            syns = iw.get("synonyms") or []
            if syns:
                lines.append(f"- **近义词**：{', '.join(syns)}")

            ants = iw.get("antonyms") or []
            if ants:
                lines.append(f"- **反义词**：{', '.join(ants)}")

            lines.append("")

    lines.append("## 记忆技巧")
    lines.append(data.get("memory_tips", ""))
    lines.append("")
    lines.append("## 常见易错点")
    lines.append(data.get("common_mistakes", ""))
    lines.append("")
    lines.append(f"---\n*生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

    return "\n".join(lines)


def save_results(data: dict, word: str) -> tuple[Path, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe_word = re.sub(r"[^\w\-]", "_", word.strip().lower())
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    json_path = OUTPUT_DIR / f"{safe_word}_{ts}.json"
    md_path = OUTPUT_DIR / f"{safe_word}_{ts}.md"

    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(format_markdown(data), encoding="utf-8")

    latest_json = OUTPUT_DIR / f"{safe_word}_latest.json"
    latest_md = OUTPUT_DIR / f"{safe_word}_latest.md"
    latest_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_md.write_text(format_markdown(data), encoding="utf-8")

    upsert_from_analysis(data)

    return json_path, md_path
