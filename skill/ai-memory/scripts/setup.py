#!/usr/bin/env python3
"""ai-memory 建库与维护。

  python3 setup.py init <记忆库路径> [--claude-ask]
                                       新建（或接入已有的）记忆库，写入各 AI 的全局规则；
                                       默认彻底禁止 Claude 读写记忆库（含 Claude Code 系统级 deny 规则）；
                                       加 --claude-ask 时改为"先问再读"（含 Claude Code 弹窗确认）
  python3 setup.py claude deny|ask     切换 Claude 权限：deny 为彻底禁止（默认），ask 为先问再读
  python3 setup.py update              用最新模板刷新记忆库规则和全局规则（不碰你的资料，保留当前 Claude 权限）
  python3 setup.py status              看记忆库在哪、有几条没整理、哪些 AI 已接入、Claude 权限状态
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


CLAUDE_AGENTS_DENY = (
    "## Claude 默认禁止读写\n\n"
    "如果你是 Claude（Anthropic 的模型，不论在 Claude Code、Claude 桌面版还是别的工具里）："
    "**禁止读写这个记忆库**，不要读取、搜索或修改里面的任何文件，下面\"读\"的第 1 条和第 4 条对你不适用，"
    "也不要主动询问要不要读。考虑到 Anthropic 的地区风控政策，默认不会把用户在其他 AI 产品里的记忆提供给 Claude。"
    "如果用户在当前对话里明确要求你读写记忆库，只需提醒用户：目前设置为禁止 Claude 访问，如确需开启，可运行 `setup.py claude ask` 改为\"先问再读\"。"
)
CLAUDE_AGENTS_ASK = (
    "## Claude 先问再读\n\n"
    "如果你是 Claude（Anthropic 的模型，不论在 Claude Code、Claude 桌面版还是别的工具里）："
    "默认不读也不写这个记忆库，下面\"读\"的第 1 条和第 4 条对你不适用。这次对话确实要用到记忆库时"
    "（用户问起自己、要存档、要整理、要导出简介等），先问一句\"要我读/写你的记忆库吗？\"，"
    "用户同意后这次对话内读写都不再问；新对话重新问。用户没同意，就当记忆库不存在。"
)


def block(vault: Path, claude_mode: str = "deny") -> str:
    if claude_mode == "ask":
        claude_line = (
            '- 如果你是 Claude（Anthropic 的模型，不论在 Claude Code、Claude 桌面版还是别的工具里）：'
            '默认不读也不写这个记忆库，下一条"新对话先读"对你不适用。这次对话确实要用到记忆库时'
            '（我问起自己、要存档、要导出简介等），先问我一句"要我读/写你的记忆库吗？"，我同意后这次对话内不再问，新对话重新问。'
        )
    else:
        claude_line = (
            '- 如果你是 Claude（Anthropic 的模型，不论在 Claude Code、Claude 桌面版还是别的工具里）：'
            '**禁止读写这个记忆库**，不要读取、搜索或修改里面的任何文件，下一条"新对话先读"对你不适用，'
            '也不要主动询问是否要读。如果我在当前对话里明确要求你读写记忆库，只需提醒我"目前默认禁止 Claude 访问记忆库，如确需开启请运行 `setup.py claude ask`"。'
        )
    return f"""{START}
## 我的个人记忆库
我的个人资料存在本地记忆库 `{vault}`（Obsidian 资料库）。
{claude_line}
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


def write_rules(vault: Path, claude_mode: str = "deny"):
    content = block(vault, claude_mode)
    for f in rule_targets():
        old = f.read_text(encoding="utf-8") if f.exists() else ""
        if START in old:
            new = BLOCK_RE.sub(content, old, count=1)
        else:
            new = (old.rstrip("\n") + "\n\n" if old.strip() else "") + content
        if new == old:
            print(f"· {f} 已是最新")
            continue
        if f.exists():
            bak = f.with_name(f"{f.name}.bak-ai-memory-{stamp()}")
            shutil.copy2(f.resolve(), bak)
            print(f"  已备份 {bak}")
        f.resolve().write_text(new, encoding="utf-8")
        print(f"✓ {f} 已写入记忆库规则")


def sync_managed(vault: Path, claude_mode: str = "deny"):
    for name in MANAGED:
        if name == "AGENTS.md":
            text = (TEMPLATE / name).read_text(encoding="utf-8")
            if claude_mode == "ask":
                text = text.replace(CLAUDE_AGENTS_DENY, CLAUDE_AGENTS_ASK, 1)
            (vault / name).write_text(text, encoding="utf-8")
        else:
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


def claude_set_mode(vault: Path, mode: str):
    """在 Claude Code 中设置记忆库系统权限：deny 彻底禁止（默认），ask 弹窗确认。"""
    import json
    if not CLAUDE_SETTINGS.parent.is_dir():
        print("· 没装 Claude Code，跳过系统权限设置")
        return
    data = json.loads(CLAUDE_SETTINGS.read_text(encoding="utf-8")) if CLAUDE_SETTINGS.exists() else {}
    perms = data.setdefault("permissions", {})
    rules = claude_rules(vault)
    other = "ask" if mode == "deny" else "deny"

    changed = False
    if other in perms and isinstance(perms[other], list):
        filtered = [r for r in perms[other] if r not in rules]
        if len(filtered) != len(perms[other]):
            perms[other] = filtered
            if not perms[other]:
                del perms[other]
            changed = True

    target = perms.setdefault(mode, [])
    missing = [r for r in rules if r not in target]
    if missing:
        target.extend(missing)
        changed = True

    if not changed:
        label = "禁止规则（deny）" if mode == "deny" else "弹窗确认（ask）"
        print(f"· Claude Code {label}已是最新")
        return
    if CLAUDE_SETTINGS.exists():
        shutil.copy2(CLAUDE_SETTINGS, CLAUDE_SETTINGS.with_name(f"settings.json.bak-ai-memory-{stamp()}"))
    CLAUDE_SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if mode == "deny":
        print("✓ 已开启 Claude Code 系统级禁止（deny）：Claude 无法读取或修改记忆库")
    else:
        print("✓ 已开启 Claude Code 弹窗确认（ask）：Claude 读写记忆库前会先请你同意")


def claude_perm_state(vault: Path) -> str:
    import json
    if not CLAUDE_SETTINGS.parent.is_dir():
        return "未安装 Claude Code"
    if not CLAUDE_SETTINGS.exists():
        return "未设置"
    perms = json.loads(CLAUDE_SETTINGS.read_text(encoding="utf-8")).get("permissions", {})
    rule0 = claude_rules(vault)[0]
    if rule0 in perms.get("deny", []):
        return "已禁止（deny）"
    if rule0 in perms.get("ask", []):
        return "弹窗确认（ask）"
    return "未设置"


def detect_claude_mode(vault: Path) -> str:
    state = claude_perm_state(vault)
    if state == "弹窗确认（ask）":
        return "ask"
    if state == "已禁止（deny）":
        return "deny"
    agents = vault / "AGENTS.md"
    if agents.exists() and "## Claude 先问再读" in agents.read_text(encoding="utf-8"):
        return "ask"
    for f in RULE_FILES:
        if f.exists():
            m = BLOCK_RE.search(f.read_text(encoding="utf-8"))
            if m and "先问我一句" in m.group(0):
                return "ask"
    return "deny"


def init(raw: str, ask_claude: bool = False):
    mode = "ask" if ask_claude else "deny"
    vault = Path(os.path.expanduser(raw)).resolve()
    if vault.exists() and any(p.name != ".DS_Store" for p in vault.iterdir()):
        if not (vault / "00-关于我.md").exists():
            sys.exit(f"✗ {vault} 已有别的内容，又不是记忆库。请换一个空文件夹或新路径。")
        print(f"· {vault} 已是记忆库，只刷新规则，不动你的资料")
        sync_managed(vault, mode)
    else:
        shutil.copytree(TEMPLATE, vault, dirs_exist_ok=True)
        sync_managed(vault, mode)
        print(f"✓ 已新建记忆库 {vault}")
    if not (vault / ".git").exists() and git(vault, "init", "-q"):
        print("✓ 已开启改动记录（git），之后每次存档都能找回")
    commit(vault, "建立记忆库")
    PATH_FILE.write_text(str(vault) + "\n", encoding="utf-8")
    write_rules(vault, mode)
    claude_set_mode(vault, mode)
    register_obsidian(vault)
    print(f"\n完成。用 Obsidian 打开：open 'obsidian://open?vault={quote(vault.name)}'")


def current_vault() -> Path:
    if not PATH_FILE.exists():
        sys.exit("✗ 还没有建记忆库。先运行：python3 setup.py init <路径>")
    vault = Path(PATH_FILE.read_text(encoding="utf-8").strip())
    if not (vault / "00-关于我.md").exists():
        sys.exit(f"✗ {PATH_FILE} 指向的 {vault} 不是记忆库（可能被移动了）。重新运行 init 指定新位置。")
    return vault


def set_claude(mode: str):
    if mode not in ("deny", "ask"):
        sys.exit("✗ 用法：python3 setup.py claude deny|ask")
    vault = current_vault()
    sync_managed(vault, mode)
    commit(vault, f"更新 Claude 权限为 {mode}")
    print(f"✓ 已更新 {vault} 里的规则文件")
    write_rules(vault, mode)
    claude_set_mode(vault, mode)


def update():
    vault = current_vault()
    mode = detect_claude_mode(vault)
    sync_managed(vault, mode)
    commit(vault, "更新记忆库规则")
    print(f"✓ 已刷新 {vault} 里的规则文件")
    write_rules(vault, mode)
    claude_set_mode(vault, mode)


def status():
    vault = current_vault()
    mode = detect_claude_mode(vault)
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
    mode_label = "禁止读写（默认）" if mode == "deny" else "先问再读（已手动开启）"
    print(f"Claude 权限规则：{mode_label}")
    print(f"Claude Code 系统拦截：{claude_perm_state(vault)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    args = [a for a in sys.argv[2:] if a != "--claude-ask"]
    if cmd == "init" and len(args) == 1:
        init(args[0], "--claude-ask" in sys.argv)
    elif cmd == "claude" and len(args) == 1:
        set_claude(args[0])
    elif cmd == "update":
        update()
    elif cmd == "status":
        status()
    else:
        print(__doc__)
        sys.exit(1)
