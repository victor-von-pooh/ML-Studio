"""
E2E テストで使う手元のデータを作るスクリプト

ML-Quest のテスト用の問題の設定 (EXAMPLES) のうち, 解約の引き止め (churn.csv),
図形の写真の仕分け (shapes), クーポンを配る相手 (coupons) に当てるデータを
指定の場所に作る. e2e/serve.sh が起動の前に流す (利用者の画面からは使わない)
"""

import argparse
import csv
from pathlib import Path

import numpy as np
from ml_eda.synthetic import write_png

# 効果の見積もりの記録の列
COUPON_COLUMNS = [
    "customer_id",
    "age",
    "visits",
    "region",
    "coupon",
    "used",
    "purchased",
]

# テスト用の問題の設定の名前 (ML-Quest の EXAMPLES の鍵) ごとに当てるデータ
# (作った場所からの相対. e2e の problems.ts の openSample が入れる)
EXAMPLE_DATA = {
    "解約の引き止め": "churn.csv",
    "図形の写真の仕分け (自前の学習)": "shapes",
    "クーポンを配る相手 (効果の見積もり)": "coupons/coupons.csv",
}


def write_churn(path: Path) -> None:
    """
    解約の引き止めの表 (80 行) を書く関数

    Parameters
    ----------
    path: Path
        書く CSV のパス

    Returns
    ----------
    None
    """
    rows = ["member_id,plan,months,inquiries,monthly_fee,churned"]
    for i in range(80):
        kind, months, inquiries = i % 3, 1 + (i * 7) % 36, (i * 5) % 6
        plan = ["basic", "standard", "premium"][kind]
        # 問い合わせが多く, 入って短い会員が解約する
        churned = "yes" if inquiries >= 3 and months < 20 else "no"
        rows.append(
            f"m{i},{plan},{months},{inquiries},{1000 + kind * 500},{churned}"
        )
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def write_shapes(root: Path) -> None:
    """
    図形の写真の仕分けの画像を種類ごとのフォルダに書く関数

    丸と四角を描いた 28x28 の画像を種類ごとに 20 枚. 大きさ, 位置,
    明るさを揺らす. 種は固定

    Parameters
    ----------
    root: Path
        書くディレクトリ (下に circle と square を作る)

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(0)
    yy, xx = np.mgrid[:28, :28]
    for kind in ("circle", "square"):
        (root / kind).mkdir(parents=True, exist_ok=True)
        for index in range(20):
            cy, cx = 13.5 + rng.uniform(-2, 2, size=2)
            size = rng.uniform(6, 9)
            if kind == "circle":
                shape = (yy - cy) ** 2 + (xx - cx) ** 2 <= size**2
            else:
                shape = (abs(yy - cy) <= size) & (abs(xx - cx) <= size)
            image = np.where(
                shape, rng.integers(150, 250), rng.integers(0, 40)
            )
            write_png(root / kind / f"{index:02d}.png", image.astype(np.uint8))


def write_coupons(root: Path) -> None:
    """
    クーポンを配る相手の記録を書く関数

    無作為にクーポンを配った記録 coupons.csv (600 行) と, 推論で使う別の
    記録 coupons_trial.csv (400 行). 配った後に決まる列 used を持つ.
    配ったときの効果は 0.03 に, 来店が 5 回以上なら 0.25, 北の地域なら 0.1
    を足したもの. 種は固定

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    None
    """
    root.mkdir(parents=True, exist_ok=True)
    for name, seed, rows in (("coupons", 1, 600), ("coupons_trial", 2, 400)):
        rng = np.random.default_rng(seed)
        age = rng.uniform(20, 70, rows).round()
        visits = rng.poisson(4, rows)
        region = rng.choice(
            ["north", "south", "west"], rows, p=[0.3, 0.4, 0.3]
        )
        coupon = rng.integers(0, 2, rows)
        lift = 0.03 + 0.25 * (visits >= 5) + 0.1 * (region == "north")
        chance = 0.08 + 0.002 * (age - 20) + lift * coupon
        purchased = (rng.random(rows) < chance).astype(int)
        used = coupon * purchased * (rng.random(rows) < 0.8)
        with (root / f"{name}.csv").open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(COUPON_COLUMNS)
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


def main() -> None:
    """
    指定の場所に 3 つのデータを作る関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    parser = argparse.ArgumentParser(prog="sample_data")
    parser.add_argument("directory", type=Path)
    root = parser.parse_args().directory.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    write_churn(root / "churn.csv")
    write_shapes(root / "shapes")
    write_coupons(root / "coupons")
    print(f"E2E テストのデータを作りました: {root}")


if __name__ == "__main__":
    main()
