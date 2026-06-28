#!/usr/bin/env python3
"""关闭占用指定端口的进程（Windows）。"""
import subprocess
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765

result = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, encoding="gbk", errors="ignore")
pids: set[str] = set()
for line in result.stdout.splitlines():
    if f":{PORT}" not in line or "LISTENING" not in line:
        continue
    parts = line.split()
    if parts:
        pids.add(parts[-1])

if not pids:
    print(f"端口 {PORT} 无占用进程")
    sys.exit(0)

for pid in pids:
    if pid == "0":
        continue
    r = subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True, text=True)
    print(r.stdout or r.stderr or f"已结束 PID {pid}")
