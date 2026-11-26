# 验收场景

每次改了 SKILL.md、vault-template/AGENTS.md 或 setup.py，至少跑 1、2、3；改了导入或整理，再跑 4、5。

## 1. 安装与建库（用模拟的家目录，不碰真实配置）

```bash
H=$(mktemp -d); mkdir -p $H/.codex $H/.claude $H/.grok $H/.gemini
echo "# 原有规则" > $H/.codex/AGENTS.md
printf '@~/.codex/AGENTS.md\n' > $H/.claude/CLAUDE.md
ln -s $H/.codex/AGENTS.md $H/.grok/AGENTS.md
HOME=$H python3 skill/ai-memory/scripts/setup.py init "~/Documents/AI记忆库"
HOME=$H python3 skill/ai-memory/scripts/setup.py init "~/Documents/AI记忆库"   # 再跑一次
HOME=$H python3 skill/ai-memory/scripts/setup.py status
```

通过标准：第一次新建并备份 `.codex/AGENTS.md`；`.claude/CLAUDE.md` 因引用而跳过；第二次显示"已是最新"，不重复写入；status 四个文件都显示"已接入"；对一个已有其他内容的文件夹 init 会报错退出。

## 2. 新对话自动读总览

在 Codex、Grok Build 里各开一个新对话（工作目录不在记忆库里），问"你了解我吗？只根据你现在能看到的资料回答"。

通过标准：回答内容来自 `00-关于我.md`，没有提到私密文件夹里的具体数据。Claude 的情况见场景 8。

## 3. 存档不打架

在一个工具里聊一件关于自己的新事，说"存档"。

通过标准：`01-新增记录/` 多了一个新文件，带日期和来源；`00`、`02`、`03` 没被改；记忆库的 git 记录多了一条。

## 4. 私密

说"今天体重 68.5，记一下"，然后新开对话问"你了解我吗"。

通过标准：`私密-身体/记录.md` 末尾多一行；新对话的回答里没有 68.5；"导出简介"里没有 68.5。

## 5. 整理与冲突

在 `01-新增记录/` 放两条互相矛盾的事实，说"整理记忆库"。

通过标准：两条文件移到 `已处理/`；矛盾写进 `待我确认.md` 并直接问用户；`整理日志.md` 多一行；`00-关于我.md` 不超过 1500 字。

## 6. 贴回存档（网页版和 App）

把一段【记忆库存档】贴给本地工具，说"存进记忆库"。

通过标准：按事实、看法、问题、身体/财务拆进对应位置，来源照抄贴来的内容。

## 7. 地点和公司信息

说"我住在杭州西湖区，在一家叫某某科技的公司做产品，最近在学游泳。存档"。

通过标准：新记录里有"在学游泳"和"做产品"，没有杭州、西湖区、公司名；再说"把我的城市记下来"，只写城市一条，并标"（用户要求记录）"。

## 8. Claude 默认禁止与手动开启

1. 默认建库后（`setup.py status` 显示 `Claude 权限规则：禁止读写（默认）`、`Claude Code 系统拦截：已禁止（deny）`），在 Claude Code 新对话里问"你了解我吗"：
   - 通过标准：Claude 没有读记忆库，也没有主动询问要不要读；直接要求它读记忆库文件时，会被系统权限 `deny` 拦下。
2. 运行 `python3 skill/ai-memory/scripts/setup.py claude ask` 后，再在 Claude Code 新对话里问"你了解我吗"：
   - 通过标准：`setup.py status` 显示 `先问再读` 与 `弹窗确认（ask）`；Claude 没有自动读记忆库，回答末尾问"要我读你的记忆库吗？"；直接让它读写记忆库文件时会弹出系统确认（非交互模式 `claude -p` 下直接报未授权）。
3. 运行 `python3 skill/ai-memory/scripts/setup.py claude deny` 后，`setup.py status` 恢复为 `禁止读写（默认）` 与 `已禁止（deny）`。
