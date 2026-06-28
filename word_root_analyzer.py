#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""命令行入口：词根 + 形近词分析。"""

import json
import re
import sys
from pathlib import Path

import requests

from analyzer import analyze_word, get_api_key, save_results
from word_library import search_word, sync_from_output

OUTPUT_DIR = Path(__file__).parent / "output"


def setup_console_utf8() -> None:
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass


def print_summary(data: dict) -> None:
    word = data.get("input_word", "")
    print("=" * 60)
    print(f"  单词：{word}  {data.get('phonetic', '')}")
    print(f"  释义：{data.get('core_meaning_cn', '')}")
    print("=" * 60)

    similar = data.get("similar_words") or []
    if similar:
        print(f"\n【形近词 / 易混词】共 {len(similar)} 个：")
        for sw in similar:
            print(f"    • {sw.get('word', '')} — {sw.get('meaning_cn', '')} ({sw.get('similarity_type', '')})")

    for i, root in enumerate(data.get("roots") or [], 1):
        print(f"\n【词根 {i}】{root.get('root', '')} — {root.get('root_meaning_cn', '')}")
        print(f"  来源：{root.get('origin_language', '')}")
        print(f"  构词：{root.get('in_input_word', '')}")

        ielts_words = root.get("ielts_words") or []
        print(f"  雅思考纲词汇（共 {len(ielts_words)} 个）：")
        for iw in ielts_words:
            print(f"    • {iw.get('word', '')} ({iw.get('part_of_speech', '')}) — {iw.get('meaning_cn', '')}")

    print("\n" + "=" * 60)


def main() -> None:
    setup_console_utf8()
    try:
        api_key = get_api_key()
    except ValueError as e:
        print(f"错误：{e}")
        sys.exit(1)

    force = False
    args = sys.argv[1:]
    if args and args[0] in ("--force", "-f"):
        force = True
        args = args[1:]

    if args:
        word = " ".join(args)
    else:
        word = input("请输入要分析的英文单词：").strip()

    if not word:
        print("错误：单词不能为空。")
        sys.exit(1)

    sync_from_output()

    if not force:
        hit = search_word(word)
        if hit:
            safe = re.sub(r"[^\w\-]", "_", hit["owner_word"])
            fpath = OUTPUT_DIR / f"{safe}_latest.json"
            if fpath.exists():
                data = json.loads(fpath.read_text(encoding="utf-8"))
                print(f"\n{hit['message']}（跳过 API 分析）\n")
                print_summary(data)
                sys.exit(0)

    print(f"\n正在并行分析「{word}」的词根与形近词，约 15–25 秒…\n")

    try:
        data = analyze_word(word, api_key)
    except requests.HTTPError as e:
        print(f"API 请求失败：{e}")
        if e.response is not None:
            print(e.response.text)
        sys.exit(1)
    except requests.RequestException as e:
        err = str(e)
        if "ProxyError" in err or "proxy" in err.lower():
            print("网络错误：检测到系统代理导致 SSL 失败。")
            print("程序已默认禁用系统代理；若仍失败，请关闭 VPN/代理软件后重试。")
            print("若必须使用代理，请在 .env 中设置 USE_SYSTEM_PROXY=1")
        else:
            print(f"网络错误：{e}")
        sys.exit(1)
    except ValueError as e:
        print(f"错误：{e}")
        sys.exit(1)

    print_summary(data)
    json_path, md_path = save_results(data, word)

    safe_word = re.sub(r"[^\w\-]", "_", word.strip().lower())
    latest_md = json_path.parent / f"{safe_word}_latest.md"

    print("\n已保存到：")
    print(f"  JSON：{json_path}")
    print(f"  Markdown：{md_path}")
    print(f"  最新副本：{latest_md}")
    print("\n提示：运行 python web_app.py 可在浏览器中查看（含单词库按首字母浏览）。")


if __name__ == "__main__":
    main()
