#!/usr/bin/env bash
set -euo pipefail

# codex-multi Installer / 一键安装脚本 (macOS)
# Installs to ~/.local/share/codex-multi and symlinks ~/.local/bin/codex-multi

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Error / 错误: codex-multi only supports macOS / 目前仅支持 macOS." >&2
  exit 1
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_ROOT="${HOME}/.local/share/codex-multi"
BIN_DIR="${HOME}/.local/bin"

echo "==> Installing codex-multi -> ${INSTALL_ROOT} ..."
mkdir -p "${INSTALL_ROOT}/scripts" "${BIN_DIR}"

cp "${SRC_DIR}/codex_multi.py" "${INSTALL_ROOT}/codex_multi.py"
cp "${SRC_DIR}/scripts/generate_icon.swift" "${INSTALL_ROOT}/scripts/generate_icon.swift"
chmod 755 "${INSTALL_ROOT}/codex_multi.py"

ln -sfn "${INSTALL_ROOT}/codex_multi.py" "${BIN_DIR}/codex-multi"
echo "✓ Symlinked CLI -> ${BIN_DIR}/codex-multi"

if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
  ZSHRC="${HOME}/.zshrc"
  EXPORT_LINE='export PATH="$HOME/.local/bin:$PATH"'
  if [[ -f "${ZSHRC}" ]] && grep -Fq '.local/bin' "${ZSHRC}"; then
    echo "• ~/.local/bin is already configured in ~/.zshrc (open a new terminal tab to use codex-multi)."
  else
    echo ""
    echo "Tip / 提示: Add ~/.local/bin to your PATH:"
    echo "  echo '${EXPORT_LINE}' >> ~/.zshrc && source ~/.zshrc"
  fi
fi

# Refresh existing launcher .app bundles automatically on upgrade
PROFILES_JSON="${CODEX_MULTI_HOME:-${HOME}/.codex-profiles}/profiles.json"
if [[ -f "${PROFILES_JSON}" ]]; then
  echo ""
  "${BIN_DIR}/codex-multi" rebuild-apps || true
fi

echo ""
"${BIN_DIR}/codex-multi" doctor || true

echo ""
echo "🎉 Done / 安装完成!"
echo "  • Quick init / 批量初始化 : codex-multi init Primary Acc2 Acc3 Acc4"
echo "  • Check status / 查看状态 : codex-multi status"
echo "  • Launch all / 一键全开   : codex-multi open --all"
echo "  • Zsh Tab completion     : eval \"\$(codex-multi completions zsh)\""
