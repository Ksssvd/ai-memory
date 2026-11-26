#!/usr/bin/env python3
"""ai-memory 建库与维护。

  python3 setup.py init <记忆库路径> [--claude-ask]
                                       新建（或接入已有的）记忆库，写入各 AI 的全局规则；
                                       加 --claude-ask 时，Claude Code 读写记忆库前会弹窗请你同意
  python3 setup.py update              用最新模板刷新记忆库规则和全局规则（不碰你的资料）
  python3 setup.py status              看记忆库在哪、有几条没整理、哪些 AI 已接入
"""
import datetime
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

HOME = Path.home()
SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "vault-template"
PATH_FILE = HOME / ".ai-memory-path"
# 由安装程序维护、更新时覆盖的文件；其余文件都是用户资料，永不覆盖
MANAGED = ["AGENTS.md", "CLAUDE.md"]
# 各 AI 工具的全局规则文件（工具目录存在才处理）
RULE_FILES = [
    HOME / ".codex" / "AGENTS.md",   # Codex
    HOME / ".claude" / "CLAUDE.md",  # Claude Code
    HOME / ".gemini" / "GEMINI.md",  # Gemini CLI
    HOME / ".grok" / "AGENTS.md",    # Grok Build
]
START, END = "<!-- ai-memory:start -->", "<!-- ai-memory:end -->"
BLOCK_RE = re.compile(re.escape(START) + r".*?" + re.escape(END) + r"\n?", re.S)


def block(vault: Path) -> str:
    return f"""{START}
## 我的个人记忆库
我的个人资料存在本地记忆库 `{vault}`（Obsidian 资料库）。
- 如果你是 Claude（Anthropic 的模型，不论在 Claude Code、Claude 桌面版还是别的工具里）：默认不读也不写这个记忆库，下一条"新对话先读"对你不适用。这次对话确实要用到记忆库时（我问起自己、要存档、要导出简介等），先问我一句"要我读/写你的记忆库吗？"，我同意后这次对话内不再问，新对话重新问。
- 每次新对话（Claude 除外），在第一次回答之前，先用读文件工具实际打开 `{vault}/00-关于我.md`（不要只凭这段说明回答），用它理解我，不用向我复述。读不到本地文件就跳过。
- 名字以"私密-"开头的文件夹（身体、财务）不主动读，我在当前对话里明确要求时才读。
- 对话里出现值得长期记住的、关于我本人的新信息时，收尾时用一句话问我要不要存档。
- 写入记忆库时不写我的住址、所在城市、地区、国家、工作地点，以及我任职、求职、合作的公司名称，除非我在当前对话里明确要求。
- 存档、整理、导入、导出简介，按 ai-memory skill 做；没有这个 skill 时按 `{vault}/AGENTS.md` 做。
{END}
"""


def stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def imports_of(f: Path) -> list:
    """CLAUDE.md 风格的 @路径 引用。"""
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("@") and len(line) > 1:
            out.append(Path(os.path.expanduser(line[1:].strip())).resolve())
    return out


def rule_targets() -> list:
    """返回需要写入规则块的文件；软链接和 @引用 指向同一份的只写一次。"""
    present = [f for f in RULE_FILES if f.parent.is_dir()]
    real = {f.resolve() for f in present}
    targets, seen = [], set()
    for f in present:
        r = f.resolve()
        if r in seen:
            continue
        if f.exists() and any(i in real and i != r for i in imports_of(f)):
            print(f"· {f} 引用了另一份规则文件，跳过")
            continue
        seen.add(r)
        targets.append(f)
    return targets


def write_rules(vault: Path):
    for f in rule_targets():
        old = f.read_text(encoding="utf-8") if f.exists() else ""
        if START in old:
            new = BLOCK_RE.sub(block(vault), old, count=1)
        else:
            new = (old.rstrip("\n") + "\n\n" if old.strip() else "") + block(vault)
        if new == old:
            print(f"· {f} 已是最新")
            continue
        if f.exists():
            bak = f.with_name(f"{f.name}.bak-ai-memory-{stamp()}")
            shutil.copy2(f.resolve(), bak)
            print(f"  已备份 {bak}")
        f.resolve().write_text(new, encoding="utf-8")
        print(f"✓ {f} 已写入记忆库规则")


def sync_managed(vault: Path):
    for name in MANAGED:
        shutil.copy2(TEMPLATE / name, vault / name)


def git(vault: Path, *args) -> bool:
    if not shutil.which("git"):
        return False
    r = subprocess.run(["git", "-C", str(vault), *args], capture_output=True, text=True)
    return r.returncode == 0


def commit(vault: Path, msg: str):
    if (vault / ".git").exists():
        git(vault, "add", "-A")
        git(vault, "commit", "-q", "-m", msg)


def register_obsidian(vault: Path):
    """把记忆库加进 Obsidian 的资料库列表（obsidian:// 链接打不开没登记过的文件夹）。"""
    import json, secrets, time
    cfg = next((p for p in [
        HOME / "Library" / "Application Support" / "obsidian" / "obsidian.json",  # macOS
        HOME / ".config" / "obsidian" / "obsidian.json",                          # Linux
    ] if p.exists()), None)
    if not cfg:
        print("· 没找到 Obsidian，跳过登记（装了 Obsidian 后可用「打开文件夹作为仓库」选这个文件夹）")
        return
    data = json.loads(cfg.read_text(encoding="utf-8"))
    vaults = data.setdefault("vaults", {})
    if any(v.get("path") == str(vault) for v in vaults.values()):
        print("· Obsidian 里已有这个资料库")
        return
    shutil.copy2(cfg, cfg.with_name(f"{cfg.name}.bak-ai-memory-{stamp()}"))
    vaults[secrets.token_hex(8)] = {"path": str(vault), "ts": int(time.time() * 1000)}
    cfg.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print("✓ 已登记到 Obsidian（Obsidian 正开着的话，退出重开后在资料库列表里能看到）")


CLAUDE_SETTINGS = HOME / ".claude" / "settings.json"


def claude_rules(vault: Path) -> list:
    # Edit 规则覆盖所有写文件的工具，不用另加 Write
    return [f"Read(/{vault}/**)", f"Edit(/{vault}/**)", f"Bash(*{vault.name}*)"]


def claude_ask(vault: Path):
    """让 Claude Code 每次碰记忆库都弹窗确认（跳过确认模式下也生效）。"""
    import json
    if not CLAUDE_SETTINGS.parent.is_dir():
        print("· 没装 Claude Code，跳过弹窗确认")
        return
    data = json.loads(CLAUDE_SETTINGS.read_text(encoding="utf-8")) if CLAUDE_SETTINGS.exists() else {}
    ask = data.setdefault("permissions", {}).setdefault("ask", [])
    missing = [r for r in claude_rules(vault) if r not in ask]
    if not missing:
        print("· Claude Code 弹窗确认已开启")
        return
    if CLAUDE_SETTINGS.exists():
        shutil.copy2(CLAUDE_SETTINGS, CLAUDE_SETTINGS.with_name(f"settings.json.bak-ai-memory-{stamp()}"))
    ask.extend(missing)
    CLAUDE_SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("✓ 已开启 Claude Code 弹窗确认：Claude 读写记忆库前会先请你同意")


def claude_ask_on(vault: Path) -> bool:
    import json
    if not CLAUDE_SETTINGS.exists():
        return False
    ask = json.loads(CLAUDE_SETTINGS.read_text(encoding="utf-8")).get("permissions", {}).get("ask", [])
    return claude_rules(vault)[0] in ask


def init(raw: str, ask_claude: bool = False):
    vault = Path(os.path.expanduser(raw)).resolve()
    if vault.exists() and any(p.name != ".DS_Store" for p in vault.iterdir()):
        if not (vault / "00-关于我.md").exists():
            sys.exit(f"✗ {vault} 已有别的内容，又不是记忆库。请换一个空文件夹或新路径。")
        print(f"· {vault} 已是记忆库，只刷新规则，不动你的资料")
        sync_managed(vault)
    else:
        shutil.copytree(TEMPLATE, vault, dirs_exist_ok=True)
        print(f"✓ 已新建记忆库 {vault}")
    if not (vault / ".git").exists() and git(vault, "init", "-q"):
        print("✓ 已开启改动记录（git），之后每次存档都能找回")
    commit(vault, "建立记忆库")
    PATH_FILE.write_text(str(vault) + "\n", encoding="utf-8")
    write_rules(vault)
    if ask_claude:
        claude_ask(vault)
    register_obsidian(vault)
    print(f"\n完成。用 Obsidian 打开：open 'obsidian://open?vault={quote(vault.name)}'")


def current_vault() -> Path:
    if not PATH_FILE.exists():
        sys.exit("✗ 还没有建记忆库。先运行：python3 setup.py init <路径>")
    vault = Path(PATH_FILE.read_text(encoding="utf-8").strip())
    if not (vault / "00-关于我.md").exists():
        sys.exit(f"✗ {PATH_FILE} 指向的 {vault} 不是记忆库（可能被移动了）。重新运行 init 指定新位置。")
    return vault


def update():
    vault = current_vault()
    sync_managed(vault)
    commit(vault, "更新记忆库规则")
    print(f"✓ 已刷新 {vault} 里的规则文件")
    write_rules(vault)


def status():
    vault = current_vault()
    inbox = [p for p in (vault / "01-新增记录").glob("*.md")]
    log = (vault / "整理日志.md").read_text(encoding="utf-8")
    dates = re.findall(r"^\|\s*(\d{4}-\d{2}-\d{2})", log, re.M)
    print(f"记忆库：{vault}")
    print(f"待整理的新记录：{len(inbox)} 条")
    print(f"最后整理：{dates[-1] if dates else '还没整理过'}")
    for f in RULE_FILES:
        if not f.parent.is_dir():
            continue
        on = f.exists() and (
            START in f.read_text(encoding="utf-8")
            or any(i.exists() and START in i.read_text(encoding="utf-8") for i in imports_of(f))
        )
        print(f"{f}：{'已接入' if on else '未接入'}")
    print(f"Claude Code 弹窗确认：{'已开启' if claude_ask_on(vault) else '未开启'}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    args = [a for a in sys.argv[2:] if a != "--claude-ask"]
    if cmd == "init" and len(args) == 1:
        init(args[0], "--claude-ask" in sys.argv)
    elif cmd == "update":
        update()
    elif cmd == "status":
        status()
    else:
        print(__doc__)
        sys.exit(1)
