#!/usr/bin/env python3
"""列出这台电脑上各 AI 工具存的、关于用户的记忆和规则文件，供"导入"使用。只读，不改任何文件。"""
from pathlib import Path

HOME = Path.home()
SOURCES = [
    ("Claude Code 记忆", HOME / ".claude" / "projects", "*/memory/*.md"),
    ("Claude Code 全局规则", HOME / ".claude", "CLAUDE.md"),
    ("Codex 记忆摘要", HOME / ".codex" / "memories", "memory_summary.md"),
    ("Codex 全局规则", HOME / ".codex", "AGENTS.md"),
    ("Gemini CLI 全局规则", HOME / ".gemini", "GEMINI.md"),
    ("Grok Build 全局规则", HOME / ".grok", "AGENTS.md"),
]

seen = set()
found = 0
for label, base, pattern in SOURCES:
    if not base.is_dir():
        continue
    files = []
    for f in sorted(base.glob(pattern)):
        r = f.resolve()
        if r in seen or not f.is_file():
            continue
        seen.add(r)
        files.append(f)
    if not files:
        continue
    total = sum(f.stat().st_size for f in files)
    print(f"## {label}：{len(files)} 个文件，共 {total // 1024 + 1} KB")
    for f in files:
        print(f"- {f}（{f.stat().st_size // 1024 + 1} KB）")
    found += len(files)

if not found:
    print("这台电脑上没找到其他 AI 的本地记忆文件。")
print("\n网页版和手机 App（ChatGPT、Gemini、豆包、Grok Bot、Muse 等）的记忆存在它们的服务器上，需要用户在那边用导出提问词取出来。")
