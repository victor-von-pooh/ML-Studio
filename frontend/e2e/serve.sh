#!/usr/bin/env bash
# ML-Studio の E2E テスト (Playwright) 用に, 作業用の保存場所で ML-Studio を起動する.
# 画面は pnpm build で作っておく
set -euo pipefail

cd "$(dirname "$0")"
WORK="$PWD/.work"
PORT="${E2E_PORT:-8796}"

# 前回の結果を消し, 5 つの段階の保存場所を作業用のディレクトリにし, 手元の起動の
# 設定の自作の部品と手順を読まずに, 決まったトークンで起動
rm -rf "$WORK"
mkdir -p "$WORK"
cd ../../backend

# 5 つの段階の保存場所とテストのデータは全てホームの下に置く (画面は場所をホームの下だけ ~ にして出すので,
# ホームの外に置くと e2e や撮った画面に全体のパスが出る). ホームは $WORK/home
HOME_DIR="$WORK/home"
mkdir -p "$HOME_DIR"

# テスト用の問題の設定に入れる手元のデータ (表の通しは churn.csv, 画像の分類の通しは shapes,
# 効果の見積もりの通しは coupons の下の coupons.csv と coupons_trial.csv, 音声の分類の通しは tones,
# 文字起こしの通しは speech, 時間の区間の通しは beeps, 翻訳の通しは sentences と pairs.csv, 画像の説明文の通しは
# captions, 雑音の除去の通しは noisy, 画像の塗り分けの通しは regions を使う)
uv run python tests/sample_data.py "$HOME_DIR/data"
# 2 つのモデルが作った画像の見比べで使う, 学習しない小さなモデルの定義と重み
uv run python ../ML-Provide/frontend/e2e/make_images.py "$HOME_DIR/data/denoiser"

# 音声の分類と文字起こしの通しで使う小さな Whisper (tokenizer を含む) と, CTC で文字起こしをする通しと
# 時間の区間の通しで使う小さな wav2vec2 と, 翻訳と画像の説明文の通しで使う小さなモデルを, ホームの下の
# Hugging Face のキャッシュに置き, ネットワークに出ずに名前で読む
# (transformers が無ければ置かない. 手元の HF_HOME とキャッシュは使わない)
HF_HOME="$HOME_DIR/.cache/huggingface"
HF_HUB_OFFLINE=1
export HF_HOME HF_HUB_OFFLINE
uv run python tests/sample_audio_model.py "$HF_HOME/hub"
uv run python tests/sample_seq2seq_models.py "$HF_HOME/hub"
# 2 つのモデルが作った文の見比べで使う, 渡す文と, 上の小さな翻訳のモデルの重みだけを替えた 2 つ
uv run python tests/sample_text_models.py "$HOME_DIR/data/texts"

# 問題の設定の段階は学習のプロジェクトを既定でホームの下 (~/ml-projects) に書き出すので,
# ホームを作業用の場所に替え, 実際のホームに書かない. uv のキャッシュと Python は元の場所を使う
# (替えたホームの下で取得し直さないように). 設定 (uv の uv.toml など) も元のホームの物を読む.
# Playwright は FORCE_COLOR を渡すので, パスに色の制御文字が混ざらないように色を付けずに出す
UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir --color never)}"
UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$(uv python dir --color never)}"
XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
export UV_CACHE_DIR UV_PYTHON_INSTALL_DIR XDG_CONFIG_HOME

HOME="$HOME_DIR" ML_STUDIO_HOME="$HOME_DIR/.ml-studio" ML_PATHFINDER_HOME="$HOME_DIR/.ml-pathfinder" \
  ML_PATHFINDER_PROJECTS= \
  ML_FATHOM_HOME="$HOME_DIR/.ml-fathom" \
  ML_CREATEARCHITECTURE_HOME="$HOME_DIR/.ml-createarchitecture" ML_CREATEARCHITECTURE_MODULES= \
  ML_DASHBOARD_HOME="$HOME_DIR/.ml-dashboard" \
  ML_PROVIDE_HOME="$HOME_DIR/.ml-provide" ML_PROVIDE_UNITS= ML_PROVIDE_PROCEDURES= \
  ML_STUDIO_TOKEN=e2e-token exec uv run ml-studio --port "$PORT"
