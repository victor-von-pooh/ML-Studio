#!/usr/bin/env bash
# 殻の通しのテスト (Playwright) 用に, 作業用の置き場で殻を起動する.
# 画面は pnpm build で作っておく
set -euo pipefail

cd "$(dirname "$0")"
WORK="$PWD/.work"
PORT="${E2E_PORT:-8796}"

# 前回の結果を消し, 5 つの段階の置き場を作業用のディレクトリにし, 手元の起動の
# 設定の自作の部品と手順を読まずに, 決まったトークンで起動
rm -rf "$WORK"
mkdir -p "$WORK"
cd ../../backend

# 3 つの見本の手元のデータ (make samples と同じ作り方. 画像の分類の通しは shapes,
# 効果を見積もるの通しは coupons の下の coupons.csv と coupons_trial.csv を使う)
uv run python -m ml_studio.samples "$WORK"

# 問題の設定の段階は学習のプロジェクトを既定でホームの下 (~/ml-projects) に書き出すので,
# ホームを作業用の場所に替え, 実際のホームに書かない. uv のキャッシュと Python は元の場所を使う
# (替えたホームの下で取得し直さないように). 設定 (uv の uv.toml など) も元のホームの物を読む
UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$(uv python dir)}"
XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
export UV_CACHE_DIR UV_PYTHON_INSTALL_DIR XDG_CONFIG_HOME
mkdir -p "$WORK/home"

HOME="$WORK/home" ML_STUDIO_HOME="$WORK/studio" ML_PATHFINDER_HOME="$WORK/pathfinder" ML_FATHOM_HOME="$WORK/fathom" \
  ML_CREATEARCHITECTURE_HOME="$WORK/createarchitecture" ML_CREATEARCHITECTURE_MODULES= \
  ML_DASHBOARD_HOME="$WORK/dashboard" \
  ML_PROVIDE_HOME="$WORK/provide" ML_PROVIDE_UNITS= ML_PROVIDE_PROCEDURES= \
  ML_STUDIO_TOKEN=e2e-token exec uv run ml-studio --port "$PORT"
