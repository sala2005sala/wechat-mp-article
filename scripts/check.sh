#!/usr/bin/env bash
# 微信公众号文章合规校验。
#
# 用法：
#   check.sh <article.html> [--json]                 优先官方 CLI（puppeteer 全规则）
#   check.sh <article.html> --static-only            强制静态检查（无需浏览器）
#   check.sh <article.html> --dedupe <out.html>      清理冗余嵌套并输出
#   check.sh <article.html> --spec-dir <dir>         指定官方仓库目录
#   check.sh <article.html> --project-strict         静态检查 + 一键复制兼容规则
#
# 官方仓库：https://github.com/wechatjs/verify-article-structure-spec
# 目录解析顺序：--spec-dir > $WECHAT_VERIFY_SPEC_DIR > ~/.cache/wechat-verify-spec
#
# 退出码：0 通过 / 1 存在违规 / 2 执行异常（与官方 CLI 一致）。

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ORIG_PWD="$(pwd)"
FILE=""
JSON=0
STATIC_ONLY=0
PROJECT_STRICT=0
DEDUPE_OUT=""
SPEC_DIR="${WECHAT_VERIFY_SPEC_DIR:-}"

usage() {
  sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit 2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --json) JSON=1 ;;
    --static-only) STATIC_ONLY=1 ;;
    --project-strict) PROJECT_STRICT=1 ;;
    --dedupe) shift; DEDUPE_OUT="${1:-}" ;;
    --dedupe=*) DEDUPE_OUT="${1#*=}" ;;
    --spec-dir) shift; SPEC_DIR="${1:-}" ;;
    --spec-dir=*) SPEC_DIR="${1#*=}" ;;
    -h|--help) usage ;;
    --*) echo "未知选项：$1" >&2; exit 2 ;;
    *) [ -z "$FILE" ] && FILE="$1" || { echo "多余参数：$1" >&2; exit 2; } ;;
  esac
  shift
done

[ -z "$FILE" ] && usage
if [ ! -f "$FILE" ]; then
  echo "✗ 文件不存在：$FILE" >&2
  exit 2
fi
FILE_ABS="$(cd "$(dirname "$FILE")" && pwd)/$(basename "$FILE")"

# --project-strict 的规则只有静态引擎实现，强制走静态
if [ "$PROJECT_STRICT" -eq 1 ]; then
  STATIC_ONLY=1
fi

# 定位官方仓库
CLI_DIR=""
for cand in "$SPEC_DIR" "${HOME:-}/.cache/wechat-verify-spec"; do
  [ -z "$cand" ] && continue
  if [ -f "$cand/cli/package.json" ]; then
    CLI_DIR="$cand/cli"
    break
  fi
done

has_cmd() { command -v "$1" >/dev/null 2>&1; }
CLI_READY=0
if [ -n "$CLI_DIR" ] && has_cmd node && has_cmd npm && [ -d "$CLI_DIR/node_modules" ]; then
  CLI_READY=1
fi

TIMEOUT=""
has_cmd timeout && TIMEOUT="timeout 180"

run_static() {
  if ! has_cmd python3; then
    echo "✗ 无 python3，无法执行静态检查" >&2
    exit 2
  fi
  local args=("$SCRIPT_DIR/static_check.py" "$FILE_ABS")
  [ "$JSON" -eq 1 ] && args+=("--json")
  [ "$PROJECT_STRICT" -eq 1 ] && args+=("--project-strict")
  python3 "${args[@]}"
}

# ---------- dedupe ----------
if [ -n "$DEDUPE_OUT" ]; then
  if [ "$CLI_READY" -ne 1 ]; then
    echo "✗ dedupe 需要官方 CLI（Node + cli/node_modules），未找到：${CLI_DIR:-未安装}" >&2
    echo "  安装：git clone https://github.com/wechatjs/verify-article-structure-spec ~/.cache/wechat-verify-spec && cd ~/.cache/wechat-verify-spec/cli && npm install" >&2
    exit 2
  fi
  case "$DEDUPE_OUT" in
    /*) OUT_ABS="$DEDUPE_OUT" ;;
    *) OUT_ABS="$ORIG_PWD/$DEDUPE_OUT" ;;
  esac
  ( cd "$CLI_DIR" && INIT_CWD="$ORIG_PWD" npm run --silent dedupe -- "$FILE_ABS" --out="$OUT_ABS" )
  exit $?
fi

# ---------- 官方 CLI ----------
if [ "$STATIC_ONLY" -eq 0 ] && [ "$CLI_READY" -eq 1 ]; then
  # 优先使用已安装/系统 Chrome，避免 puppeteer 再次下载
  CHROME_BIN=""
  for cand in "${CHROME_PATH:-}" "${PUPPETEER_EXECUTABLE_PATH:-}" \
              /opt/google/chrome/chrome /usr/bin/google-chrome-stable \
              /usr/bin/google-chrome /usr/bin/chromium /usr/bin/chromium-browser; do
    [ -n "$cand" ] && [ -x "$cand" ] && { CHROME_BIN="$cand"; break; }
  done
  extra=()
  [ -n "$CHROME_BIN" ] && extra+=("--executable-path=$CHROME_BIN")

  if [ "$JSON" -eq 1 ]; then
    OUTPUT="$( cd "$CLI_DIR" && INIT_CWD="$ORIG_PWD" $TIMEOUT npm run --silent check -- "$FILE_ABS" --json "${extra[@]+"${extra[@]}"}" )"
  else
    OUTPUT="$( cd "$CLI_DIR" && INIT_CWD="$ORIG_PWD" $TIMEOUT npm run --silent check -- "$FILE_ABS" "${extra[@]+"${extra[@]}"}" )"
  fi
  code=$?

  if [ "$JSON" -eq 1 ]; then
    ok=$(printf '%s' "$OUTPUT" | grep -c '"isValid"' || true)
  else
    ok=$(printf '%s' "$OUTPUT" | grep -c '文章样式检测结果' || true)
  fi

  if [ "$code" -eq 0 ] && [ "$ok" -gt 0 ]; then
    printf '%s\n' "$OUTPUT"
    exit 0
  fi
  if [ "$code" -eq 1 ] && [ "$ok" -gt 0 ]; then
    printf '%s\n' "$OUTPUT"
    exit 1
  fi

  # 官方 CLI 崩溃时上游会吞掉异常并返回 0（stdout 为空），统一降级
  echo "⚠ 官方 CLI 未产出有效结果（退出码 $code，常见于 Chromium 无法启动），降级为静态检查" >&2
  run_static
  exit $?
fi

# ---------- 静态降级 ----------
if [ "$STATIC_ONLY" -eq 0 ]; then
  echo "⚠ 未找到可用的官方 CLI（需 Node + npm install），本次仅执行静态检查" >&2
  echo "  安装：git clone https://github.com/wechatjs/verify-article-structure-spec ~/.cache/wechat-verify-spec && cd ~/.cache/wechat-verify-spec/cli && npm install" >&2
  echo "  静态模式不覆盖：line-height 叠字、height 溢出、width 三类差异" >&2
fi
run_static
