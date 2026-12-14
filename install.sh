#!/usr/bin/env bash
set -euo pipefail

# codex-multi 一键安装脚本 (macOS)
# 将工具安装至 ~/.local/share/codex-multi 并创建 ~/.local/bin/codex-multi 软链接

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "错误：codex-multi 目前仅支持 macOS。" >&2
  exit 1
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_ROOT="${HOME}/.local/share/codex-multi"
BIN_DIR="${HOME}/.local/bin"

echo "==> 安装 codex-multi 到 ${INSTALL_ROOT} ..."
mkdir -p "${INSTALL_ROOT}/scripts" "${BIN_DIR}"

cp "${SRC_DIR}/codex_multi.py" "${INSTALL_ROOT}/codex_multi.py"
cp "${SRC_DIR}/scripts/generate_icon.swift" "${INSTALL_ROOT}/scripts/generate_icon.swift"
chmod 755 "${INSTALL_ROOT}/codex_multi.py"

ln -sfn "${INSTALL_ROOT}/codex_multi.py" "${BIN_DIR}/codex-multi"
echo "✓ 已创建命令入口: ${BIN_DIR}/codex-multi"

# 检查 ~/.local/bin 是否已在 PATH 中
if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
  ZSHRC="${HOME}/.zshrc"
  EXPORT_LINE='export PATH="$HOME/.local/bin:$PATH"'
  if [[ -f "${ZSHRC}" ]] && grep -Fq '.local/bin' "${ZSHRC}"; then
    echo "• 检测到 ~/.zshrc 已配置 ~/.local/bin，打开新终端窗口即可直接使用 codex-multi。"
  else
    echo ""
    echo "提示：${BIN_DIR} 尚未加入当前终端 PATH，可执行以下命令写入 ~/.zshrc："
    echo "  echo '${EXPORT_LINE}' >> ~/.zshrc && source ~/.zshrc"
  fi
fi

echo ""
"${BIN_DIR}/codex-multi" doctor || true

echo ""
echo "🎉 安装完成！快速上手："
echo "  1. 批量初始化多个账号并生成桌面图标："
echo "     codex-multi init 主号 账号2 账号3 账号4"
echo "  2. 查看所有账号在线状态与登录信息："
echo "     codex-multi status"
echo "  3. 一键错峰打开全部账号窗口："
echo "     codex-multi open --all"
