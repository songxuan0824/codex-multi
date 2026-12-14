# codex-multi：OpenAI Codex 桌面端多账号同屏并行管理工具 (macOS)

`codex-multi` 是一套专为 macOS 版 **OpenAI Codex / ChatGPT 桌面客户端**（`/Applications/ChatGPT.app` 或 `/Applications/Codex.app`）设计的轻量级多账号同时登录与并发操作工具。

无需修改或重签名官方应用包（**100% 保留 Apple 官方签名与自动更新**，零第三方运行时依赖，仅使用 macOS 自带 `python3` 与 `swift`），即可在一台 Mac 上同时打开 **5+ 个独立账号的 Codex 桌面窗口**，并实时共享同一套本地项目、历史对话记录、`AGENTS.md` 规则与 `skills` 技能库。

---

## ✨ 为什么需要它？

市面上常见的「Codex 账号切换器」底层只是覆盖全局唯一的 `~/.codex/auth.json`，同一时刻只能用 1 个账号，多开会互相顶掉登录态；而网上普通的 `CODEX_HOME` 双开命令在最新版客户端中会因缺少 Electron `userData` 锁隔离与数据库共享，导致**无法多开**或**新窗口丢失所有本地项目与历史对话**。

`codex-multi` 解决了多账号并行开发的全部核心痛点：

1. **官方三参数完整进程隔离**：同时注入 `CODEX_HOME`、`CODEX_ELECTRON_USER_DATA_PATH` 与 `--user-data-dir`，每个账号拥有独立的单实例锁（`SingletonLock`）、登录凭据（`auth.json`）与窗口尺寸/分屏位置记忆。
2. **只隔离账号，不割裂项目与本地历史（支持切换）**：
   - **默认共享模式**：利用 Codex 官方底层 `sqlite_home`（SQLite 多进程 WAL 并发模式）+ 核心目录软链接，所有窗口**实时共享全部本地项目列表、历史对话记录（`sessions/`）、SSH 远程服务器配置、`AGENTS.md`、`skills` 与 `rules`**。A 账号配额用尽时，直接在 B 账号窗口点开同一条本地对话即可无缝接力！
   - **独立历史模式（`--isolated-history`）**：适合「工作号 vs 个人号」需要彻底隔离会话与项目列表的场景。
   - **防重复定时任务**：自动暂停分身窗口索引库中的后台定时任务（`automations`），避免同一任务被 5 个窗口重复触发。
3. **原生高清彩色角标 `.app` 图标 + 精准窗口聚焦**：
   - 自动提取官方原版图标，通过 macOS 原生 `AppKit` 渲染出带不同颜色和文字角标的启动应用（如 `Codex - 主号.app`、`Codex - 账号2.app` 以及 `Codex - 一键全开.app`）。
   - **兼作多窗口切换器**：当 5 个窗口同时运行、程序坞里全是相同图标分不清谁是谁时，**再次点击对应的 `Codex - xxx.app`**（无需任何辅助功能隐私权限弹窗）即可直接将该账号所属的窗口切到屏幕最前。
4. **隐私与安全设计**：
   - 仓库零硬编码个人信息；分身目录强制 `0700` / `0600` 权限；
   - `codex-multi status` 默认对邮箱脱敏展示（防截图泄密），并自动检测多个分身是否误登了同一个 OpenAI 账号。

---

## 📦 环境要求与一键安装

- **系统要求**：macOS 13.0+（Apple Silicon / Intel 均支持）
- **依赖要求**：已安装官方 Codex / ChatGPT 桌面客户端，系统自带 `python3` 与 Xcode Command Line Tools（`swift`、`iconutil`）

```bash
git clone https://github.com/songxuan0824/codex-multi.git
cd codex-multi
./install.sh
```

> 安装脚本会将工具安装至 `~/.local/share/codex-multi` 并链接到 `~/.local/bin/codex-multi`（安装后即使删除克隆源码目录也不影响使用）。如果 `~/.local/bin` 尚未加入 `PATH`，按终端提示将其写入 `~/.zshrc` 即可。

---

## 🚀 快速上手（3 步搞定多账号同屏）

### 第 1 步：一条命令初始化全部账号并生成桌面图标

假设你有 4 个账号（第 1 个名字绑定你现有的主客户端 `~/.codex`，完全保留现有状态；后面 3 个自动创建独立分身）：

```bash
codex-multi init 主号 账号2 账号3 账号4
```

执行后会在 `~/Applications/Codex Multi/` 下自动生成带彩色角标的独立启动器与 **`Codex - 一键全开.app`**。
💡 **推荐操作**：在访达中打开 `~/Applications`，把 **`Codex Multi`** 文件夹直接拖到 macOS 程序坞（Dock）右侧作为应用栈，随时一键点选。

### 第 2 步：依次完成各分身的首次登录（仅需一次）

为了避免多个窗口同时在本地抢占同一个 OAuth 浏览器回调端口（`127.0.0.1:1455`），首次登录时请**开一个、登完一个、再开下一个**（建议配合浏览器的**无痕窗口**登录不同账号，防止浏览器自动复用上一个号的 Cookie）：

```bash
codex-multi open 账号2   # 在弹出的窗口完成登录
codex-multi open 账号3   # 在弹出的窗口完成登录
codex-multi open 账号4   # 在弹出的窗口完成登录
```

### 第 3 步：核对状态，日常一键全开

```bash
# 查看所有账号的运行 PID、历史共享状态与登录邮箱（自动提示是否有两个窗口登重号）
codex-multi status

# 以后每次开机，双击「Codex - 一键全开.app」或执行：
codex-multi open --all
```

---

## 🛠 常用命令速查

| 命令 | 说明 |
| --- | --- |
| `codex-multi status` | 查看全部账号的运行状态（PID）、共享健康度与脱敏登录身份（加 `--full-email` 显示完整邮箱） |
| `codex-multi open <名称\|序号>` | 启动指定账号窗口；**若已在运行，则直接把该账号的窗口切到屏幕最前** |
| `codex-multi open --all` | 错峰一键拉起所有尚未运行的账号窗口（已开着的窗口保持不动） |
| `codex-multi quit <名称\|序号>` | 精准平滑关闭某一个分身窗口，不影响其他正在跑任务的并行账号 |
| `codex-multi quit --all` | 一键关闭所有分身窗口（默认保留主客户端，加 `--include-primary` 全部关闭） |
| `codex-multi add <名称>` | 随时扩容新增分身（可选 `--badge 角标`、`--color "#0891B2"`、`--isolated-history`） |
| `codex-multi rename <旧名> <新名>` | 重命名账号并自动重绘对应的桌面 `.app` 启动图标 |
| `codex-multi remove <名称>` | 移除分身启动器（默认保留本地目录防误删，加 `--purge` 彻底删除分身数据） |
| `codex-multi sync-config` | 修改主账号 `config.toml` 或新增项目后，一键同步设置与侧边栏缓存到所有分身 |
| `codex-multi rebuild-apps` | 重新编译生成 `~/Applications/Codex Multi/` 下的所有高清角标图标 |
| `codex-multi doctor` | 检查本机客户端路径、系统工具链与 `PATH` 环境 |

---

## 💡 进阶提示与避坑指南

1. **多个账号同时修改同一个本地 Git 仓库时**：
   请勿让两个窗口直接在同一个本地文件夹（同一工作区）并发改代码，否则会争抢 `.git/index.lock` 或互相覆盖未提交文件。在 Codex 窗口底部模式中选择 **Worktree（独立工作树）** 模式，即可让多个账号在同一仓库的不同工作树上安全并行开发。
2. **与旧版单窗口切换器（如 `CodexProfileSwitcher`）混用注意**：
   传统切换器在切号时会发送退出整个 `com.openai.codex` 的指令。使用 `codex-multi` 多开并行后，各账号已常驻各自窗口，日常请勿再点击传统切换器切号，以免将所有并行窗口一并关闭。
3. **不要在 AI Agent 的临时沙盒终端内代点启动**：
   部分 AI 编程工具的命令沙盒会注入仅存活几秒的临时 `HTTP_PROXY` / `SSL_CERT_FILE`，在沙盒内调用 `open` 会导致新窗口继承失效代理而一直显示「重连」。日常请直接在访达 / 程序坞点击 `.app` 图标，或在 macOS 自带「终端 / iTerm」中执行 `codex-multi open`。
4. **多窗口接力同一条对话时**：
   当账号 A 配额耗尽、准备用账号 B 接力同一条本地会话时，建议先让账号 A 窗口停止生成或切到其他页面，再在账号 B 窗口打开该会话继续提问，避免两个窗口同时往同一个会话写入。

---

## 🧹 卸载方式

```bash
./uninstall.sh
```

卸载脚本仅清理 `~/.local/bin/codex-multi`、`~/.local/share/codex-multi` 及 `~/Applications/Codex Multi/` 启动器图标，**绝不触碰你原有的 `~/.codex` 数据**，并默认保留 `~/.codex-profiles` 以防误删凭据。

---

## 📄 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
