#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 Web 界面：词根分析 + 形近词 + 鼠标悬浮中文释义。"""

from __future__ import annotations

import json
import mimetypes
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from batch_service import analyze_batch, parse_word_list
from word_library import get_count, group_by_letter, letter_index, list_words, sync_from_output

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
PORT = 8765


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        content = path.read_bytes()
        mime, _ = mimetypes.guess_type(str(path))
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _serve_index(self) -> None:
        sync_from_output()
        html_path = STATIC_DIR / "index.html"
        html = html_path.read_text(encoding="utf-8")
        bootstrap = {
            "total": get_count(),
            "letters": letter_index(),
            "groups": group_by_letter(),
            "letter": "all",
        }
        payload = json.dumps(bootstrap, ensure_ascii=False)
        bootstrap_script = f'<script id="library-bootstrap" type="application/json">{payload}</script>'
        if 'id="library-bootstrap"' in html:
            html = re.sub(
                r'<script id="library-bootstrap"[^>]*>.*?</script>\s*',
                bootstrap_script + "\n",
                html,
                count=1,
                flags=re.DOTALL,
            )
        else:
            html = html.replace("<script src=\"/static/app.js", bootstrap_script + "\n  <script src=\"/static/app.js")
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            self._serve_index()
            return

        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            self._send_file(STATIC_DIR / rel)
            return

        if path == "/api/history":
            items = list_words()[-30:][::-1]
            self._send_json({"items": [{"word": w["word"], "meaning_cn": w.get("meaning_cn", "")} for w in items]})
            return

        if path == "/api/library":
            qs = parse_qs(parsed.query)
            letter = (qs.get("letter") or ["all"])[0].strip().lower() or "all"
            sync_from_output()
            payload: dict = {
                "total": get_count(),
                "letters": letter_index(),
                "letter": letter,
            }
            if letter == "all":
                payload["groups"] = group_by_letter()
            else:
                payload["words"] = list_words(letter)
            self._send_json(payload)
            return

        if path == "/api/search":
            qs = parse_qs(parsed.query)
            word = (qs.get("word") or [""])[0].strip()
            if not word:
                self._send_json({"error": "缺少 word 参数"}, 400)
                return
            sync_from_output()
            result = search_word(word)
            if result:
                self._send_json(result)
            else:
                self._send_json({"found": False, "query": word.strip().lower()})
            return

        if path == "/api/load":
            qs = parse_qs(parsed.query)
            word = (qs.get("word") or [""])[0].strip().lower()
            if not word:
                self._send_json({"error": "缺少 word 参数"}, 400)
                return
            safe = re.sub(r"[^\w\-]", "_", word)
            fpath = BASE_DIR / "output" / f"{safe}_latest.json"
            if not fpath.exists():
                self._send_json({"error": "未找到历史记录"}, 404)
                return
            data = json.loads(fpath.read_text(encoding="utf-8"))
            self._send_json(data)
            return

        self.send_error(404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path not in ("/api/analyze", "/api/analyze-batch"):
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json({"error": "无效 JSON"}, 400)
            return

        force = bool(payload.get("force"))
        raw_words = payload.get("words")
        if isinstance(raw_words, list) and raw_words:
            words = parse_word_list(" ".join(str(w) for w in raw_words))
        else:
            word_text = str(payload.get("word", "")).strip()
            words = parse_word_list(word_text)

        if not words:
            self._send_json({"error": "请至少输入一个有效英文单词"}, 400)
            return

        try:
            sync_from_output()
            api_key = get_api_key()

            if len(words) == 1 and path == "/api/analyze":
                result = analyze_batch(words, api_key, force=force)["results"][0]
                if not result.get("ok"):
                    self._send_json({"error": result.get("error", "分析失败")}, 502)
                    return
                resp: dict = {
                    "ok": True,
                    "data": result["data"],
                    "library": {"total": get_count()},
                }
                if result.get("from_cache"):
                    resp["from_cache"] = True
                    resp["search"] = result.get("search")
                else:
                    safe = re.sub(r"[^\w\-]", "_", words[0].lower())
                    resp["saved"] = {
                        "json": str(BASE_DIR / "output" / f"{safe}_latest.json"),
                    }
                self._send_json(resp)
                return

            batch_result = analyze_batch(words, api_key, force=force)
            self._send_json(batch_result)
        except requests.HTTPError as e:
            detail = e.response.text if e.response is not None else str(e)
            self._send_json({"error": f"API 请求失败: {e}", "detail": detail}, 502)
        except requests.RequestException as e:
            msg = str(e)
            if "ProxyError" in msg or "proxy" in msg.lower():
                msg = "系统代理导致连接失败，请关闭 VPN/代理后重试"
            self._send_json({"error": msg}, 502)
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
        except Exception as e:
            self._send_json({"error": f"未知错误: {e}"}, 500)


def main() -> None:
    if not STATIC_DIR.exists():
        raise SystemExit("缺少 static 目录")

    synced = sync_from_output()
    if synced:
        print(f"已从 output/ 同步 {synced} 个单词到单词库")

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"雅思词根分析 Web 已启动：{url}")
    print("分析完成后自动收录至左侧单词库")
    print("请重启本程序以加载最新代码（Ctrl+C 停止后重新运行）")
    print("按 Ctrl+C 停止\n")

    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
        server.shutdown()


if __name__ == "__main__":
    main()
