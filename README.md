<div align="center">

# codex-multi

**OpenAI Codex / ChatGPT 桌面客户端多账号同屏并行管理工具 (macOS)**  
**Multi-Account Parallel Desktop Launcher & Live Session-Sharing Manager for OpenAI Codex (macOS)**

[![Platform](https://img.shields.io/badge/Platform-macOS%2013%2B-blue?logo=apple)](#)
[![Runtime](https://img.shields.io/badge/Dependencies-Zero%20(System%20Python%20%2B%20Swift)-success)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

<p>
  <a href="#zh-cn"><b>🇨🇳 简体中文文档</b></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#en"><b>🇺🇸 English Documentation</b></a>
</p>

</div>

---

<a id="zh-cn"></a>

## 🇨🇳 简体中文文档

`codex-multi` 是一套专为 macOS 版 **OpenAI Codex / ChatGPT 桌面客户端**（`/Applications/ChatGPT.app` 或 `/Applications/Codex.app`）设计的轻量级多账号同时登录与同屏并发操作工具。

无需篡改或重签名官方应用包（**100% 保留 Apple 官方代码签名与自动更新**，零第三方依赖，仅使用 macOS 自带 `python3` 与 `swift`），即可在一台 Mac 上同时打开 **5+ 个不同账号的 Codex 桌面窗口**，并实时共享同一套本地项目、历史对话记录、`AGENTS.md` 规则与 `skills` 技能库。

### ✨ 核心亮点

1. **官方底层三参数完整隔离**：
   同时注入 `CODEX_HOME`、`CODEX_ELECTRON_USER_DATA_PATH` 与 `--user-data-dir`。每个账号拥有独立的单实例锁（`SingletonLock`）、登录凭据（`auth.json`）与窗口状态，彻底解决常规双开命令在最新版客户端失效或串窗口的问题。
2. **只隔离账号，不割裂项目与历史（支持双模式）**：
   - **默认实时共享模式**：利用 Codex 官方底层 `sqlite_home`（SQLite 多进程 WAL 并发读写）+ 核心目录软链接，所有窗口**实时共享全部本地项目列表、历史对话记录（`sessions/`）、SSH 远程主机配置、`AGENTS.md`、`skills` 与 `rules`**。A 账号额度耗尽时，直接在 B 账号窗口点开同一条本地对话即可无缝接力！
   - **无损会话自动归并**：已有分身开启共享前，自动把分身目录内的存量 `.jsonl` 会话与数据库记录无损合并回主库，杜绝历史丢失。
   - **防重复定时任务**：自动暂停分身索引库中的后台定时任务（`automations`），防止同一任务被多个窗口重复触发。
   - **独立历史模式（`--isolated-history`）**：适合「公司工作号 vs 个人号」需要彻底隔离项目列表与对话记录的场景。
3. **原生高清彩色角标 `.app` + 零权限精准切窗口 + 一键分屏**：
   - 自动提取原版高清图标，通过 macOS 原生 `AppKit` 编译出带不同颜色和文字角标的启动应用（如 `Codex - 主号.app`、`Codex - 账号2.app` 以及 `Codex - 一键全开.app`）。
   - **兼作多窗口切换器**：当 5 个窗口同时运行、程序坞里全是相同图标分不清谁是谁时，**再次点击对应的 `Codex - xxx.app`**（无需任何辅助功能权限弹窗）即可直接把该账号所属的窗口切到屏幕最前。
   - **自动网格分屏（`codex-multi tile`）**：一键将所有运行中的 Codex 窗口自动平铺为双栏 / `2×2` 四宫格 / `3×2` 六宫格。
4. **跨网络残留锁自愈（Stale Lock Auto-Heal）**：
   MacBook 切换家庭/公司/校园 Wi-Fi（导致 DHCP 主机名变更）或意外断电后，Chromium 常因残留 `SingletonLock` 报 *"profile in use on another computer"* 无法启动。`codex-multi` 在确认无存活进程后会自动清理孤儿锁，永不卡死。
5. **隐私安全与中英双语 CLI**：
   - 分身目录与配置强制 `0700` / `0600` 权限；`status` 默认对邮箱中间字符脱敏（防截图泄密）并自动告警多窗口误登同一账号；
   - CLI 根据系统语言自动切换**简体中文 / English**（也可通过 `CODEX_MULTI_LANG=zh|en` 手动指定），内置 Zsh / Bash Tab 自动补全。

### 📦 一键安装

- **环境要求**：macOS 13.0+，已安装官方 Codex / ChatGPT 桌面端，系统自带 `python3` 与 Xcode Command Line Tools（`swift`、`iconutil`）。

```bash
git clone https://github.com/songxuan0824/codex-multi.git
cd codex-multi
./install.sh
```

> 安装脚本会将工具安装至 `~/.local/share/codex-multi` 并链接到 `~/.local/bin/codex-multi`（安装后即使删除克隆目录也不影响使用）。若想开启终端 **Tab 自动补全**，可在 `~/.zshrc` 中加入：
> ```bash
> eval "$(codex-multi completions zsh)"
> ```

### 🚀 3 步快速上手

1. **批量初始化全部账号并生成桌面图标**（第 1 个名字绑定现有主客户端 `~/.codex`，其余自动创建独立分身）：
   ```bash
   codex-multi init 主号 账号2 账号3 账号4
   ```
   *推荐：打开访达 `~/Applications`，将生成的 **`Codex Multi`** 文件夹直接拖到程序坞（Dock）右侧作为快捷应用栈。*

2. **逐个完成首次 OAuth 登录（仅需一次）**：
   为避免多个窗口同时抢占本地回调端口（`127.0.0.1:1455`），首次请**开一个、登完一个、再开下一个**（建议配合浏览器无痕窗口登录不同账号）：
   ```bash
   codex-multi open 账号2   # 弹窗登录完成后再执行下一条
   codex-multi open 账号3
   codex-multi open 账号4
   ```

3. **核对状态与日常一键全开**：
   ```bash
   codex-multi status       # 查看各窗口 PID、历史共享状态与登录邮箱（自动检测是否登重号）
   codex-multi open --all   # 以后开机双击「Codex - 一键全开.app」或执行此命令
   codex-multi tile         # （可选）将所有已打开的窗口自动按屏幕网格平铺分屏
   ```

### 🛠 命令速查表

| 命令 | 说明 |
| --- | --- |
| `codex-multi status` | 查看全部账号的运行 PID、共享健康度与脱敏邮箱（加 `--full-email` 显示完整邮箱） |
| `codex-multi open <名称\|序号>` | 启动指定账号窗口；**若已在运行，则直接将该账号窗口切到最前** |
| `codex-multi open --all` | 错峰一键拉起所有尚未运行的账号窗口（已开着的保持不动） |
| `codex-multi tile` | 将当前所有运行中的 Codex 窗口自动按屏幕网格平铺（双栏 / 四宫格 / 六宫格） |
| `codex-multi quit <名称\|序号>` | 平滑关闭指定分身窗口，不影响其他并行账号（`--all` 关闭全部分身） |
| `codex-multi add <名称>` | 新增分身（可选 `--badge 角标`、`--color "#0891B2"`、`--isolated-history`） |
| `codex-multi rename <旧名> <新名>` | 重命名账号并自动重绘对应的桌面 `.app` 图标（无需重新登录） |
| `codex-multi remove <名称>` | 移除分身启动器（默认保留本地目录防误删，加 `--purge` 彻底删除数据） |
| `codex-multi sync-config` | 修改主账号 `config.toml` 或项目列表后，一键同步设置与侧边栏缓存到所有分身 |
| `codex-multi rebuild-apps` | 重新编译生成 `~/Applications/Codex Multi/` 下的所有高清角标图标 |
| `codex-multi doctor` | 检查本机客户端路径、系统工具链、清理残留死锁并校验 `PATH` |
| `codex-multi completions zsh` | 输出 Zsh / Bash Tab 自动补全脚本 |

### 💡 多账号并发最佳实践

- **同仓库并发写代码请开 `Worktree`**：不要让两个窗口直接在同一个本地文件夹路径并发改代码（会争抢 `.git/index.lock`）；在输入框上方选择 **Worktree（独立工作树）** 即可让多个号在同一 Git 仓库安全并行开发。
- **单条对话只做「接力」，不要同时双写**：共享历史方便 A 号额度用完后在 B 号点开同一条对话继续跑，但不要在 A 号仍在流式输出时同时用 B 号往同一条对话发消息。
- **不要再点传统单窗口切换器**：传统切换器切号时会发送退出整个 `com.openai.codex` 的指令，多开后各窗口已常驻各自账号，无需再切换。
- **卸载**：执行 `./uninstall.sh` 即可移除命令与启动器图标，原有 `~/.codex` 数据不受任何影响。

---

<a id="en"></a>

## 🇺🇸 English Documentation

`codex-multi` is a lightweight, zero-dependency multi-account parallel launcher and live session-sharing manager for the **OpenAI Codex / ChatGPT macOS desktop app** (`/Applications/ChatGPT.app` or `/Applications/Codex.app`).

Without modifying or re-signing the official app bundle (**100% preserving Apple's code signature and official auto-updates**, built purely on macOS native `python3` and `swift`), you can run **5+ independent Codex desktop accounts side-by-side** while seamlessly sharing your local projects, conversation history, `AGENTS.md` instructions, and `skills`.

### ✨ Why `codex-multi`?

Most existing "Codex account switchers" simply overwrite the single global `~/.codex/auth.json`, meaning only **one** account can run at a time. Meanwhile, naive `CODEX_HOME` one-liners fail on recent desktop releases due to Electron's `userData` single-instance lock, or open with an empty sidebar missing all your local projects and conversation history.

`codex-multi` solves every pain point of parallel multi-account workflows:

1. **True Official 3-Parameter Process Isolation**:
   Passes `CODEX_HOME`, `CODEX_ELECTRON_USER_DATA_PATH`, and `--user-data-dir` together so every account gets an isolated `SingletonLock`, independent credentials (`auth.json`), and independent window state.
2. **Isolate Accounts, Not Your Local Projects & History (Dual Modes)**:
   - **Live Shared Mode (Default)**: Leverages Codex's built-in `sqlite_home` (multi-process SQLite WAL concurrency) + targeted symlinks so all windows **share your local projects, conversation rollouts (`sessions/`), SSH remote hosts, `AGENTS.md`, `skills`, and `rules` in real time**. When Account A hits its quota limit, simply click the exact same local conversation in Account B's window and continue right where you left off!
   - **Duplicate Cron Protection**: Automatically pauses background cron `automations` in secondary catalog copies so scheduled tasks never fire 5 times.
   - **Isolated History Mode (`--isolated-history`)**: Keep projects and conversation history strictly separated (e.g., strict Work vs. Personal boundaries).
3. **Retina Color-Badged `.app` Launchers, Instant Window Focus & Auto-Grid Tiling**:
   - Extracts the official high-res app icon and uses native macOS `AppKit` to compile distinct color-badged launcher apps (`Codex - Primary.app`, `Codex - Acc2.app`, `Codex - Open All.app`) under `~/Applications/Codex Multi/`.
   - **Doubles as a Window Switcher**: When 5 identical Codex icons are running in your Dock, **clicking `Codex - Acc2.app` again** instantly brings that exact account's window to the foreground (zero Accessibility permission prompts required).
   - **Auto-Grid Tiling (`codex-multi tile`)**: Arrange all running Codex windows into a clean side-by-side / `2×2` / `3×2` grid in one command.
4. **Stale `SingletonLock` Auto-Healing**:
   Switching Wi-Fi networks on a MacBook (changing DHCP hostnames) or recovering from a power loss often leaves dangling Chromium `SingletonLock` symlinks (*"profile appears to be in use on another computer"*). `codex-multi` verifies live PIDs and auto-cleans orphaned locks before launch.
5. **Privacy-First & Bilingual CLI**:
   - Enforces `0700` / `0600` permissions on profile directories and configs; masks emails in `codex-multi status` by default (safe for sharing screenshots) and warns if two windows accidentally signed into the same OpenAI account.
   - Automatically adapts CLI output to **English** or **Simplified Chinese** based on your locale (override anytime via `CODEX_MULTI_LANG=en|zh`), with built-in Zsh / Bash tab completion.

### 📦 Installation

- **Requirements**: macOS 13.0+ (Apple Silicon & Intel), official Codex / ChatGPT desktop app installed, system `python3` and Xcode Command Line Tools (`swift`, `iconutil`).

```bash
git clone https://github.com/songxuan0824/codex-multi.git
cd codex-multi
./install.sh
```

> The installer places a self-contained copy in `~/.local/share/codex-multi` and links `~/.local/bin/codex-multi`. To enable **Zsh Tab Completion**, add this line to `~/.zshrc`:
> ```bash
> eval "$(codex-multi completions zsh)"
> ```

### 🚀 Quick Start (3 Steps)

1. **Initialize all profiles and generate badged macOS apps in one command** (the first name binds to your existing `~/.codex` primary client untouched; remaining names create isolated profiles):
   ```bash
   codex-multi init Primary Work Pro2 Pro3
   ```
   *Tip: Drag `~/Applications/Codex Multi` onto the right side of your macOS Dock as a folder stack for 1-click launching & window switching.*

2. **Sign into each new profile once (one window at a time)**:
   Because local OAuth callbacks temporarily listen on `127.0.0.1:1455`, complete browser sign-in for one window before clicking sign-in on the next (using an incognito browser window avoids cookie reuse):
   ```bash
   codex-multi open Work   # Complete OAuth sign-in, then open the next
   codex-multi open Pro2
   codex-multi open Pro3
   ```

3. **Check status & launch everything anytime**:
   ```bash
   codex-multi status      # Inspect running PIDs, sharing health & signed-in accounts
   codex-multi open --all  # Stagger-launch all accounts (or click "Codex - Open All.app")
   codex-multi tile        # (Optional) Tile all running Codex windows into a screen grid
   ```

### 🛠 CLI Reference

| Command | Description |
| --- | --- |
| `codex-multi status` | Show running PIDs, history-sharing health, and masked emails (`--full-email` to unmask) |
| `codex-multi open <name\|index>` | Launch the profile window, or **focus its existing window** if already running |
| `codex-multi open --all` | Stagger-launch all stopped profile windows while leaving running windows untouched |
| `codex-multi tile` | Arrange all running Codex windows into a clean screen grid (2-col / 2×2 / 3×2) |
| `codex-multi quit <name\|index>` | Gracefully close a specific profile window without affecting other accounts (`--all` for all isolated) |
| `codex-multi add <name>` | Add a new profile (options: `--badge TEXT`, `--color "#0891B2"`, `--isolated-history`) |
| `codex-multi rename <old> <new>` | Rename an existing profile and rebuild its `.app` launcher (no re-login needed) |
| `codex-multi remove <name>` | Remove a profile's launcher (preserves local data by default; pass `--purge` to delete data) |
| `codex-multi sync-config` | Sync `config.toml` preferences and sidebar project state from primary to all profiles |
| `codex-multi rebuild-apps` | Regenerate all Retina color-badged `.app` bundles in `~/Applications/Codex Multi/` |
| `codex-multi doctor` | Check app paths, system tools, auto-clean stale locks, and verify `PATH` |
| `codex-multi completions zsh` | Print Zsh / Bash tab-completion script |

### 💡 Parallel Concurrency Best Practices

- **Use `Worktree` mode when editing the same Git repo concurrently**: Never point two running agents directly at the exact same working tree path (to avoid `.git/index.lock` collisions and file overwrites). Select **Worktree** mode in Codex so each account works on an isolated git worktree branch.
- **Hand off individual threads sequentially**: Shared history makes seamless quota handoffs effortless (Account A stops -> open the same thread in Account B), but avoid sending prompts to the *exact same thread ID* from two windows simultaneously while one is streaming.
- **Uninstall cleanly**: Run `./uninstall.sh` to remove the CLI symlink and launcher `.app` bundles; your `~/.codex` data is never modified, and `~/.codex-profiles` is preserved unless manually deleted.

---

## 🧪 Running Tests / 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## 📄 License / 开源协议

Released under the [MIT License](./LICENSE).
