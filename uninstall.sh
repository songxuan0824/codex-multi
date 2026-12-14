#!/usr/bin/env bash
set -euo pipefail

# codex-multi 安全卸载脚本 (macOS)
# 默认仅移除命令行文件与桌面启动器图标，完整保留 ~/.codex 与 ~/.codex-profiles 用户数据

INSTALL_ROOT="${HOME}/.local/share/codex-multi"
BIN_LINK="${HOME}/.local/bin/codex-multi"
APPS_DIR="${CODEX_MULTI_APPS_DIR:-${HOME}/Applications/Codex Multi}"
PROFILES_ROOT="${CODEX_MULTI_HOME:-${HOME}/.codex-profiles}"

echo "==> 正在卸载 codex-multi 程序与桌面快捷启动器 ..."

if [[ -L "${BIN_LINK}" || -f "${BIN_LINK}" ]]; then
  rm -f "${BIN_LINK}"
  echo "✓ 已移除命令入口: ${BIN_LINK}"
fi

if [[ -d "${INSTALL_ROOT}" ]]; then
  rm -rf "${INSTALL_ROOT}"
  echo "✓ 已移除程序目录: ${INSTALL_ROOT}"
fi

if [[ -d "${APPS_DIR}" ]]; then
  rm -rf "${APPS_DIR}"
  echo "✓ 已移除桌面启动器目录: ${APPS_DIR}"
fi

echo ""
echo "✅ 卸载完成！"
echo "• 你的主客户端数据 (~/.codex) 未做任何改动。"
if [[ -d "${PROFILES_ROOT}" ]]; then
  echo "• 为防止误删账号凭据，分身配置目录仍保留在: ${PROFILES_ROOT}"
  echo "  如确认不再需要，可手动执行: rm -rf \"${PROFILES_ROOT}\""
fi
