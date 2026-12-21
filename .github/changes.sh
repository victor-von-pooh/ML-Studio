#!/usr/bin/env bash
# 変えたファイルから, CI で流すジョブを決めるスクリプト
#
# 変えたファイルのパスを標準入力で 1 行に 1 つ受け取り, 流すジョブを
# 「ジョブ=true」, 飛ばすジョブを「ジョブ=false」の行で出す. --all を渡すと
# 全てのジョブを true にする (main への push のとき). CI の changes のジョブが
# この出力を GITHUB_OUTPUT に書き, 他のジョブはその値を見て飛ばすかを決める.
# どのファイルでどのジョブを流したかは標準エラーに出す.
# 手元では次のように確かめられる
#   printf 'README.md\n' | bash .github/changes.sh
#   git diff --name-only --no-renames origin/main... | bash .github/changes.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# 決めるジョブ (docs のジョブは, どの PR でも流すのでここに無い)
JOBS="backend frontend e2e journey"

# 1 つのファイルで流すジョブを出す. all は全てのジョブ, 何も出さないのは
# 文書だけ (飛ばしてよい) の意味
jobs_for() {
  case "$1" in
    # CI とスクリプト, 依存, 共通の部品を変えたら全てを流す
    .github/* | scripts/* | Makefile | .gitmodules | parts/*) echo all; return ;;
    *.lock | *pnpm-lock.yaml | *pyproject.toml | *package.json) echo all; return ;;
    # テストとビルドが読む文書 (chapters.test.ts が読む章の題と,
    # 画面が読むロゴとエミルの絵, brand.test.ts が比べるアイコン)
    docs/TUTORIAL.md | docs/brand/*) echo frontend e2e journey; return ;;
    # 表を ML-Quest の問いと比べる手引き (check_repository_table.py は backend のジョブ)
    docs/REPOSITORY.md) echo backend; return ;;
    # 文書
    docs/* | LICENSE) return ;;
    backend/*) echo backend e2e journey; return ;;
    # frontend も check_names.py (backend のジョブ) が走査する
    frontend/*) echo backend frontend e2e journey; return ;;
  esac
  # 上の階の md (README.md, TODO.md, CLAUDE.md など) は文書
  if [[ $1 != */* && $1 == *.md ]]; then
    return
  fi
  # 決まりに無い場所は, 念のため全てを流す
  echo all
}

all=false
selected=" "
if [ "${1:-}" = --all ]; then
  all=true
else
  # submodule のバージョンを変えた PR は全てを流す
  submodules=" $(git config -f .gitmodules --get-regexp '\.path$' 2>/dev/null \
    | awk '{print $2}' | tr '\n' ' ' || true)"
  while IFS= read -r path || [ -n "$path" ]; do
    [ -n "$path" ] || continue
    case "$submodules" in
      *" $path "*) jobs=all ;;
      *) jobs=$(jobs_for "$path") ;;
    esac
    echo "$path: ${jobs:-(文書だけ)}" >&2
    for job in $jobs; do
      [ "$job" = all ] && all=true
      selected="$selected$job "
    done
  done
fi

for job in $JOBS; do
  value=false
  if $all; then
    value=true
  else
    case "$selected" in *" $job "*) value=true ;; esac
  fi
  echo "$job=$value"
done
