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

# 画像の分類の通し (journey-image.spec.ts) に入れる, 種類ごとのフォルダに分けた小さな画像のフォルダ
# (丸と四角を描いた 28x28 の画像を種類ごとに 20 枚. 大きさ, 位置, 明るさを揺らす. 種は固定)
uv run python - "$WORK" <<'PY'
import sys
from pathlib import Path

import numpy as np
from ml_eda.synthetic import write_png

rng = np.random.default_rng(0)
yy, xx = np.mgrid[:28, :28]
for kind in ("circle", "square"):
    (Path(sys.argv[1]) / "shapes" / kind).mkdir(parents=True)
    for index in range(20):
        cy, cx = 13.5 + rng.uniform(-2, 2, size=2)
        size = rng.uniform(6, 9)
        if kind == "circle":
            shape = (yy - cy) ** 2 + (xx - cx) ** 2 <= size**2
        else:
            shape = (abs(yy - cy) <= size) & (abs(xx - cx) <= size)
        image = np.where(shape, rng.integers(150, 250), rng.integers(0, 40))
        write_png(
            Path(sys.argv[1]) / "shapes" / kind / f"{index:02d}.png",
            image.astype(np.uint8),
        )
PY

# 効果を見積もるの通し (journey-uplift.spec.ts) に入れる, 無作為にクーポンを配った小さな記録
# (coupons.csv 600 行) と, 推論で使う別の記録 (coupons_trial.csv 400 行). 配った後に決まる列 used を
# 持つ. 配ったときの効果は 0.03 に, 来店が 5 回以上なら 0.25, 北の地域なら 0.1 を足したもの. 種は固定
uv run python - "$WORK" <<'PY'
import csv
import sys
from pathlib import Path

import numpy as np

(Path(sys.argv[1]) / "coupons").mkdir()
for name, seed, rows in (("coupons", 1, 600), ("coupons_trial", 2, 400)):
    rng = np.random.default_rng(seed)
    age = rng.uniform(20, 70, rows).round()
    visits = rng.poisson(4, rows)
    region = rng.choice(["north", "south", "west"], rows, p=[0.3, 0.4, 0.3])
    coupon = rng.integers(0, 2, rows)
    lift = 0.03 + 0.25 * (visits >= 5) + 0.1 * (region == "north")
    purchased = (rng.random(rows) < 0.08 + 0.002 * (age - 20) + lift * coupon).astype(int)
    used = coupon * purchased * (rng.random(rows) < 0.8)
    with (Path(sys.argv[1]) / "coupons" / f"{name}.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["customer_id", "age", "visits", "region", "coupon", "used", "purchased"]
        )
        for index in range(rows):
            writer.writerow(
                [
                    f"C{seed}{index:05d}",
                    int(age[index]),
                    int(visits[index]),
                    region[index],
                    int(coupon[index]),
                    int(used[index]),
                    int(purchased[index]),
                ]
            )
PY

ML_PATHFINDER_HOME="$WORK/pathfinder" ML_FATHOM_HOME="$WORK/fathom" \
  ML_CREATEARCHITECTURE_HOME="$WORK/createarchitecture" ML_CREATEARCHITECTURE_MODULES= \
  ML_DASHBOARD_HOME="$WORK/dashboard" \
  ML_PROVIDE_HOME="$WORK/provide" ML_PROVIDE_UNITS= ML_PROVIDE_PROCEDURES= \
  ML_STUDIO_TOKEN=e2e-token exec uv run ml-studio --port "$PORT"
