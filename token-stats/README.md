# Token Stats — 多工具 AI Token 用量统计

统计你本机上 **Claude Code / Codex CLI / WorkBuddy / DuMate（千帆桌面）** 这几个 AI 编程工具的 token 消耗，生成两种可视化报告：

- `token_stats.py` — 网页仪表盘（日/周/月趋势、模型分布、按工具分布、24 小时活跃度热力图）
- `token_calendar.py` — 月历视图，逐日查看用量与模型/工具构成

纯 Python 标准库实现，不需要装任何第三方包，双击 / 命令行跑一下就生成本地 HTML 文件并自动用浏览器打开。

## 支持的工具与数据来源

| 工具 | 数据位置 | 平台 |
|---|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` | 跨平台 |
| Codex CLI | `~/.codex/sessions/`、`~/.codex/archived_sessions/` | 跨平台 |
| WorkBuddy | `~/.workbuddy/projects/**/*.jsonl` | 跨平台 |
| DuMate（千帆桌面） | `%APPDATA%/qianfan-desktop-app/.../opencode.db`（SQLite） | 仅 Windows |

DuMate 底层跑的是 [opencode](https://github.com/sst/opencode)，用量数据存在本地 SQLite 数据库里，目前只在 Windows 版客户端里验证过路径；其余三个来源都是基于 `Path.home()` 解析，Windows / macOS / Linux 都能用。某个来源在本机不存在时会自动跳过，不会报错。

## 用法

```bash
# 生成仪表盘（默认统计全部 4 个来源，自动打开浏览器）
python token_stats.py

# 生成月历视图
python token_calendar.py
```

### 常用参数

```bash
# 只看某几个工具（逗号分隔，名字见上表）
python token_stats.py --sources "Claude Code,Codex"

# 仪表盘支持按日期筛选
python token_stats.py --since 2026-06-01 --until 2026-06-30

# 日历可以指定初始显示的月份
python token_calendar.py --month 2026-06

# 不自动打开浏览器 / 指定输出文件路径
python token_stats.py --no-open -o ./report.html
```

## 依赖

- Python 3.8+
- 无需 `pip install` 任何东西（用到的 `sqlite3`、`json`、`pathlib` 等都是标准库）

## 文件说明

- `token_sources.py` — 数据采集层，负责扫描四个来源并归一化成统一的记录格式，两个可视化脚本都依赖它，**三个文件需要放在同一目录下**
- `token_stats.py` — 仪表盘生成脚本
- `token_calendar.py` — 月历生成脚本

## 隐私说明

所有统计都在本地完成，只读取你本机磁盘上已有的会话记录，不会上传任何数据，也不需要联网。
