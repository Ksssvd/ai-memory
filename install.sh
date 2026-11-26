#!/usr/bin/env bash
# 把 ai-memory 装进本机的 AI 工具：
#   ~/.claude/skills  → Claude Code（Grok Build 也读这里）
#   ~/.agents/skills  → Codex 等
#   ~/.gemini/skills  → Gemini CLI（装了才放）
# 装法是软链接：以后 git pull 更新这个文件夹，所有工具自动跟着更新。
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/skill/ai-memory"
DIRS=("$HOME/.claude/skills" "$HOME/.agents/skills")
[[ -d "$HOME/.gemini" ]] && DIRS+=("$HOME/.gemini/skills")

for dir in "${DIRS[@]}"; do
  link="$dir/ai-memory"
  mkdir -p "$dir"
  if [[ -L "$link" && "$(readlink "$link")" == "$SRC" ]]; then
    echo "· $link 已是最新"
  elif [[ -e "$link" || -L "$link" ]]; then
    echo "! $link 已存在且指向别处，跳过（请手动处理）" >&2
  else
    ln -s "$SRC" "$link"
    echo "✓ $link → $SRC"
  fi
done

# 已经建过记忆库的，顺手刷新规则
if [[ -f "$HOME/.ai-memory-path" ]]; then
  python3 "$SRC/scripts/setup.py" update
fi

cat <<'MSG'

装好了。打开 Codex、Grok Build 等 AI 工具（默认不对 Claude 开放），说"帮我建一个记忆库"就开始。
注意：请不要移动或删除这个文件夹，各工具是通过它读取的。
MSG
