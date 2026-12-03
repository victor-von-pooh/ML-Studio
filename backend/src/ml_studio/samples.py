import argparse
import csv
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Optional

import numpy as np
from ml_eda.synthetic import write_png

# 見本のデータの既定の保存場所 (環境変数 ML_STUDIO_HOME の下の samples か,
# ~/.ml-studio/samples)
HOME_ENV = "ML_STUDIO_HOME"

# 見本のデータの保存場所の目印のファイル (目印の無い保存場所に利用者の
# 同じ名前の物があれば上書きしない)
MARKER = ".ml-studio-samples"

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


# 見本 (ML-Quest の EXAMPLES の鍵) ごとに当てる手元のデータ (保存場所からの
# 相対. 無い見本は当てるデータが無い)
EXAMPLE_DATA = {
    "解約の引き止め": "churn.csv",
    "図形の写真の仕分け (自前の学習)": "shapes",
    "クーポンを配る相手 (効果の見積もり)": "coupons/coupons.csv",
}


# 見本のデータを作る処理の鍵 (ML-Studio の 1 つのプロセスの中で, 同時に開いた見本が
# 同じ保存場所を作り直してぶつからないように, 作る処理を 1 つずつにする)
LOCK = threading.Lock()


class SamplesError(Exception):
    """
    見本のデータを作れない場合のエラー

    Attributes
    ----------
    root: Path
        保存場所
    found: list[str]
        目印の無い保存場所に既にあった物の名前
    """

    def __init__(self, root: Path, found: list[str]) -> None:
        """
        エラーを作る関数

        Parameters
        ----------
        root: Path
            保存場所
        found: list[str]
            目印の無い保存場所に既にあった物の名前

        Returns
        ----------
        None
        """
        self.root = root
        self.found = found
        super().__init__(
            f"{root} に利用者のファイルやフォルダかもしれない {', '.join(found)} が"
            "あるので作りません. 別の場所を指定するか (make samples DIR=場所),"
            " 不要であれば消してから実行してください"
        )


def default_dir() -> Path:
    """
    見本のデータの保存場所を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    path: Path
        ML_STUDIO_HOME の下の samples. 無ければ ~/.ml-studio/samples
    """
    home = os.environ.get(HOME_ENV)
    base = Path(home) if home else Path.home() / ".ml-studio"
    path = base / "samples"

    return path


def write_churn(path: Path) -> None:
    """
    解約の引き止めの見本の表 (80 行) を書く関数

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
    図形の写真の仕分けの見本の画像を種類ごとのフォルダに書く関数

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
    クーポンを配る相手の見本の記録を書く関数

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


def clean_shapes(root: Path) -> None:
    """
    前に作った見本の画像だけを消す関数

    Parameters
    ----------
    root: Path
        shapes のディレクトリ (利用者が足した物は消さない)

    Returns
    ----------
    None
    """
    for kind in ("circle", "square"):
        for image in (root / kind).glob("[0-9][0-9].png"):
            image.unlink()


def write_shapes_again(root: Path) -> None:
    """
    図形の写真の仕分けの見本の画像を作り直す関数

    前に作った見本の画像だけを消してから書く (利用者が足した物は残す)

    Parameters
    ----------
    root: Path
        shapes のディレクトリ

    Returns
    ----------
    None
    """
    clean_shapes(root)
    write_shapes(root)


# 保存場所に作る物の名前と, その物を作る関数 (作る順)
NAMES = ("churn.csv", "shapes", "coupons")
WRITERS: dict[str, Callable[[Path], None]] = {
    "churn.csv": write_churn,
    "shapes": write_shapes_again,
    "coupons": write_coupons,
}


def is_complete(path: Path) -> bool:
    """
    見本の物が保存場所にそろっているかを調べる関数

    Parameters
    ----------
    path: Path
        保存場所の中の物 (churn.csv, shapes, coupons)

    Returns
    ----------
    complete: bool
        そろっているか (表はファイルがあり, 画像は種類ごとに 20 枚, 記録は
        2 つの表がある)
    """
    if path.name == "shapes":
        complete = all(
            len(list((path / kind).glob("[0-9][0-9].png"))) == 20
            for kind in ("circle", "square")
        )
    elif path.name == "coupons":
        complete = all(
            (path / f"{name}.csv").is_file()
            for name in ("coupons", "coupons_trial")
        )
    else:
        complete = path.is_file()

    return complete


def claim(root: Path) -> None:
    """
    保存場所を見本のデータの保存場所にする関数 (LOCK を持って呼ぶ)

    目印のある保存場所はそのまま使い, 目印の無い保存場所に同じ名前の物があれば
    止める. 目印が無ければ作る

    Parameters
    ----------
    root: Path
        保存場所

    Returns
    ----------
    None

    Raises
    ----------
    SamplesError
        目印の無い保存場所に churn.csv, shapes, coupons のどれかがある場合
    """
    if (root / MARKER).exists():
        return
    found = [name for name in NAMES if (root / name).exists()]
    if found:
        raise SamplesError(root, found)
    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text(
        "make samples が作った保存場所 (中のファイルは作り直す)\n",
        encoding="utf-8",
    )


def make_samples(root: Path) -> list[Path]:
    """
    3 つの見本の手元のデータを保存場所に作る関数

    Parameters
    ----------
    root: Path
        保存場所 (無ければ作る). 目印のファイルがある保存場所は作り直し,
        目印が無い保存場所に同じ名前の物があれば何も書かずに止める

    Returns
    ----------
    paths: list[Path]
        作った物 (churn.csv, shapes, coupons)

    Raises
    ----------
    SamplesError
        目印の無い保存場所に churn.csv, shapes, coupons のどれかがある場合
    """
    paths = [root / name for name in NAMES]
    with LOCK:
        claim(root)
        for name in NAMES:
            WRITERS[name](root / name)

    return paths


def prepare_example(
    example: str, root: Optional[Path] = None
) -> Optional[Path]:
    """
    見本に当てる手元のデータを作って場所を返す関数

    当てるデータがある見本では, その見本の物だけを保存場所に作り (目印と
    上書きしない決まりは make_samples と同じ), 場所を返す. 目印のある保存場所に
    その見本の物がそろっていれば作り直さない (推論などで読んでいる最中の
    ファイルを消さないため). 作る処理は LOCK で 1 つずつにする

    Parameters
    ----------
    example: str
        見本の名前 (ML-Quest の EXAMPLES の鍵)
    root: Optional[Path] = None
        保存場所, None の場合は既定 (default_dir)

    Returns
    ----------
    path: Optional[Path]
        見本のデータの絶対の場所. 当てるデータが無い見本は None

    Raises
    ----------
    SamplesError
        目印の無い保存場所に churn.csv, shapes, coupons のどれかがある場合
    OSError
        保存場所に書けない場合
    """
    relative = EXAMPLE_DATA.get(example)
    if relative is None:
        return None
    base = (root or default_dir()).expanduser().resolve()
    name = relative.split("/", 1)[0]
    with LOCK:
        claim(base)
        if not is_complete(base / name):
            WRITERS[name](base / name)
    path = base / relative

    return path


def main() -> None:
    """
    見本のデータを作って場所を出す関数 (make samples)

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    parser = argparse.ArgumentParser(prog="ml-studio-samples")
    parser.add_argument("directory", nargs="?", type=Path, default=None)
    args = parser.parse_args()
    root = (args.directory or default_dir()).expanduser().resolve()
    try:
        paths = make_samples(root)
    except SamplesError as error:
        print(f"作れません: {error}")
        raise SystemExit(1) from error
    print(f"見本のデータを作りました: {root}")
    labels = [
        "解約の引き止め (表)",
        "図形の写真の仕分け (画像のフォルダ)",
        "クーポンを配る相手 (効果の記録と推論用の記録のフォルダ)",
    ]
    for label, path in zip(labels, paths, strict=True):
        print(f"  {label}: {path}")


if __name__ == "__main__":
    main()
