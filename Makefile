# よく使うコマンドをまとめる. 詳しくは README と docs/GUIDE.md を参照

# 待ち受けるポート (make serve PORT=8800 のように変更)
PORT ?= 8760

# 起動したらトークン付きの URL を既定のブラウザで開く (make serve OPEN=0 で開かない)
OPEN ?= 1

# make serve で ml-studio に足す引数 (スマホとつなぐときは
# ARGS="--mobile --host <Tailscale の IP> --mobile-host <MagicDNS の名前>".
# 同じ名前の環境変数は読まないよう ?= にしない)
ARGS :=

# 開発用のサーバーは変更のたびに作り直されるので, make を実行した間は同じトークンを使用
# (:= で 1 回だけ作る. ?= では参照のたびに作り直され, 表示と起動で値が変わる)
DEV_TOKEN := $(or $(DEV_TOKEN),$(shell python3 -c 'import secrets; print(secrets.token_urlsafe(16))'))

# ML-Studio の環境に足す, モデルの作成・選定の段階の外部のライブラリの部品の extra
# (make setup EXTRAS="timm einops" のように空白で区切る. 既定は無し.
# 選べる名前は make extras-list. 同じ名前の環境変数は読まないよう ?= に
# しない)
EXTRAS :=
comma := ,
empty :=
space := $(empty) $(empty)

# ML-Studio が既定で入れる extra と, EXTRAS からそれを除いた, 入れ直す extra
# (project は ML-CreateArchitecture が出す単独の起動での入れ方に入るので,
# 書いても誤りにせず入れ直さない)
DEFAULT_EXTRA := project
ADDED_EXTRAS = $(strip $(filter-out $(DEFAULT_EXTRA),$(EXTRAS)))

# make update で上げる先のタグ (make update VERSION=v0.1.0 のように渡す.
# 既定は一番新しいタグ. 同じ名前の環境変数は読まないよう ?= にしない)
VERSION :=

.PHONY: doctor doctor-tools check-port setup update extras extras-list advisor dev dev-backend dev-frontend build serve check

# 導入と起動に要るツール (uv, Node.js, pnpm, git) とポートの確認. 足りなければ
# 入れ方を出して止める (scripts/doctor.py. 標準の Python だけで動く)
doctor:
	@python3 scripts/doctor.py --port $(PORT)

# ツールだけの確認 (make setup の頭. ポートは serve の前に確かめる)
doctor-tools:
	@python3 scripts/doctor.py --only tools

# 待ち受けるポートの確認 (make serve の頭)
check-port:
	@python3 scripts/doctor.py --only port --port $(PORT)

# 依存のインストール (先に doctor でツールを確かめ, submodule の中の submodule も
# 取り出す. EXTRAS があれば, その extra も足す)
setup: doctor-tools
	git submodule update --init --recursive
	cd backend && uv sync
	cd frontend && pnpm install
ifneq ($(strip $(EXTRAS)),)
	$(MAKE) extras EXTRAS="$(EXTRAS)"
endif

# ML-Studio を新しいタグのバージョンに更新する (scripts/update.py. 手元に
# コミットしていない変更があれば何も変えずに止まる. タグに切り替えた後, その
# バージョンの make setup で依存と前に足した extra を入れ直す)
update:
	@python3 scripts/update.py$(if $(strip $(VERSION)), --version '$(strip $(VERSION))')

# ML-Studio の環境に ML-CreateArchitecture の extra (ML-ModelControl の同じ名前の
# extra) を足す. 名前が ML-CreateArchitecture と ML-ModelControl の両方の
# extra かを確かめ (project は既定で入っているので入れ直さない. 確認は
# scripts/check_extras.py. ML-Studio の環境の Python で, 環境が無ければ作らずに
# 止める), 入っているライブラリは backend/uv.lock のバージョンのまま (制約) に
# する. 制約は 1 度ファイルに書き, 書けた場合だけ入れる (パイプでは書けな
# くても制約なしで入れてしまうため).
# ML-Studio の pyproject.toml の上書きは ml-modelcontrol を extra 無しに置き換える
# ので, その設定を読まずに (--no-config) 入れる. 前に足した extra は残し,
# uv sync (make setup) で既定に戻る. project を除いて残りが無ければ何も
# 入れない
extras:
	@test -x backend/.venv/bin/python || { echo "ML-Studio の環境がありません. 先に make setup を実行してください"; exit 1; }
	cd backend && .venv/bin/python ../scripts/check_extras.py $(EXTRAS)
ifeq ($(ADDED_EXTRAS),)
	@echo "$(DEFAULT_EXTRA) は既に入っているので, 足す extra はありません"
else
	cd backend && uv export -q --frozen --no-hashes --no-emit-local --no-header --no-annotate -o .venv/extras-constraints.txt && uv pip install --no-config --python .venv --constraints .venv/extras-constraints.txt -e "../ML-CreateArchitecture/ML-ModelControl[$(subst $(space),$(comma),$(ADDED_EXTRAS))]"
endif

# ML-Studio の環境に足せる extra の名前の一覧
extras-list:
	@test -x backend/.venv/bin/python || { echo "ML-Studio の環境がありません. 先に make setup を実行してください"; exit 1; }
	@cd backend && .venv/bin/python ../scripts/check_extras.py --list

# 問題の設定の段階で, 迷った問いの相談に答える LLM (約 3 GB) を入れる. Apple
# silicon の Mac でだけ動く. 前に make extras で足した extra は残す (--inexact).
# make setup をやり直すとライブラリが外れるので, もう一度実行する (LLM は残る)
advisor:
	cd backend && uv sync --inexact --extra advisor && uv run --extra advisor python -m ml_pathfinder.advisor

# 開発用のサーバー (API と画面を並べて起動. 別々の端末なら dev-backend と dev-frontend)
dev:
	$(MAKE) -j2 dev-backend dev-frontend DEV_TOKEN=$(DEV_TOKEN)

dev-backend:
	@echo "画面を開く: http://localhost:5173/api/auth?token=$(DEV_TOKEN)"
	cd backend && ML_STUDIO_TOKEN=$(DEV_TOKEN) uv run uvicorn ml_studio.app:create_app --factory --reload --reload-dir src --reload-dir ../ML-Pathfinder/backend/src --reload-dir ../ML-Fathom/backend/src --reload-dir ../ML-CreateArchitecture/backend/src --reload-dir ../ML-Dashboard/backend/src --reload-dir ../ML-Provide/backend/src --port $(PORT)

dev-frontend:
	cd frontend && API_PORT=$(PORT) pnpm dev

# 画面をビルドしてバックエンドのパッケージに入れる
build:
	cd frontend && pnpm build

# ビルドした画面ごと起動
serve: check-port build
	cd backend && uv run ml-studio --port $(PORT)$(if $(filter 0,$(OPEN)),, --open) $(ARGS)

# lint, 整形のチェック, 型検査, テスト (名前の写しと, リポジトリから作る手引きの表が
# ML-Quest の問いと合うかの確認も含む)
check:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests && uv run pytest -q && uv run python ../scripts/check_names.py && uv run python ../scripts/check_repository_table.py
	cd frontend && pnpm lint && pnpm format:check && pnpm typecheck && pnpm test
