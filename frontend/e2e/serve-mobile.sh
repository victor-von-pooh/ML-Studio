#!/usr/bin/env bash
# スマホ用の API 付き (--mobile 相当) の ML-Studio を, 作業用の置き場で起動する (つないでいるスマホの
# 画面の通しのテスト用). --mobile のコマンドは待ち受けを Tailscale の IP に限るので,
# 手元の 127.0.0.1 で動かすために ML-Studio の FastAPI アプリを直に作って起動する.
# 画面は pnpm build で作っておく
set -euo pipefail

cd "$(dirname "$0")"
WORK="$PWD/.work-mobile"
PORT="${E2E_MOBILE_PORT:-8797}"

rm -rf "$WORK"
mkdir -p "$WORK"
cd ../../backend

ML_STUDIO_HOME="$WORK/studio" ML_PATHFINDER_HOME="$WORK/pathfinder" ML_FATHOM_HOME="$WORK/fathom" \
  ML_PATHFINDER_PROJECTS="$WORK/ml-projects" \
  ML_CREATEARCHITECTURE_HOME="$WORK/createarchitecture" ML_CREATEARCHITECTURE_MODULES= \
  ML_DASHBOARD_HOME="$WORK/dashboard" \
  ML_PROVIDE_HOME="$WORK/provide" ML_PROVIDE_UNITS= ML_PROVIDE_PROCEDURES= \
  exec uv run python ../frontend/e2e/serve_mobile.py "$PORT" "$WORK/devices.json"
