"""
E2E テストで使う手元のデータを作るスクリプト

ML-Quest のテスト用の問題の設定 (EXAMPLES) のうち, 解約の引き止め (churn.csv),
図形の写真の仕分け (shapes. 後から集めた画像は shapes_later), クーポンを配る
相手 (coupons) に当てるデータと, 音声の分類の通しに使う音声 (tones),
文字起こしの通しに使う音声と正解の文 (speech), 時間の区間の通しに使う音声と区間の表 (beeps), 翻訳の通しに使う
元の文と訳 (文のフォルダ sentences と, 1 行に並べた表 pairs.csv),
画像の説明文の通しに使う画像と説明文 (captions), 雑音の除去の通しに使う
雑音の入った音声と雑音の無い音声 (noisy), 塗り分けの通しに使う画像と領域
(regions) を指定の場所に作る. e2e/serve.sh が起動の前に流す
(利用者の画面からは使わない)
"""

import argparse
import csv
import wave
from pathlib import Path

import numpy as np
from ml_eda.synthetic import write_image_masks, write_png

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


def write_shapes(root: Path, seed: int = 0, count: int = 20) -> None:
    """
    図形の写真の仕分けの画像を種類ごとのフォルダに書く関数

    丸と四角を描いた 28x28 の画像. 大きさ, 位置, 明るさを揺らす

    Parameters
    ----------
    root: Path
        書くディレクトリ (下に circle と square を作る)
    seed: int = 0
        乱数の種. 替えると, 同じ種類の違う画像になる
    count: int = 20
        種類ごとの枚数

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:28, :28]
    for kind in ("circle", "square"):
        (root / kind).mkdir(parents=True, exist_ok=True)
        for index in range(count):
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


def write_tones(root: Path) -> None:
    """
    音の高さで分ける音声の分類の音声を, 高さごとのフォルダに書く関数

    低い音 (220 Hz) と高い音 (880 Hz) の正弦波に雑音を足した 8 kHz,
    16 bit, 1 チャンネルの音声を高さごとに 12 件. 長さ, 位相, 音量を揺らす.
    種は固定. 8 kHz にするのは, データの分析の段階で学習済みのモデルの周波数
    (16 kHz) にそろえる手順を通すため

    Parameters
    ----------
    root: Path
        書くディレクトリ (下に low と high を作る)

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(0)
    rate = 8000
    for kind, pitch in (("low", 220.0), ("high", 880.0)):
        (root / kind).mkdir(parents=True, exist_ok=True)
        for index in range(12):
            frames = int(rate * rng.uniform(0.6, 1.0))
            times = np.arange(frames) / rate
            tone = rng.uniform(0.3, 0.6) * np.sin(
                2 * np.pi * pitch * times + rng.uniform(0, np.pi)
            )
            noisy = np.clip(tone + rng.normal(0, 0.02, frames), -1, 1)
            samples = (noisy * 32767).astype("<i2")
            with wave.open(str(root / kind / f"{index:02d}.wav"), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                out.writeframes(samples.tobytes())


def write_speech(root: Path) -> None:
    """
    音の高さを書き起こす文字起こしの音声と, 正解の文の表を書く関数

    低い音 (220 Hz) に「low」, 高い音 (880 Hz) に「high」の文を付ける.
    音声は write_tones と同じ作り方の 8 kHz, 16 bit, 1 チャンネルで, 1 つの
    フォルダに 24 件並べ, 正解の文は metadata.csv (file_name, text) に書く
    (ML-EDA の音声のフォルダの読み込みが, 正解の表として読む形). 種は固定

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(1)
    rate = 8000
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for index in range(24):
        text, pitch = ("low", 220.0) if index % 2 == 0 else ("high", 880.0)
        frames = int(rate * rng.uniform(0.6, 1.0))
        times = np.arange(frames) / rate
        tone = rng.uniform(0.3, 0.6) * np.sin(
            2 * np.pi * pitch * times + rng.uniform(0, np.pi)
        )
        noisy = np.clip(tone + rng.normal(0, 0.02, frames), -1, 1)
        samples = (noisy * 32767).astype("<i2")
        name = f"{index:02d}.wav"
        with wave.open(str(root / name), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(samples.tobytes())
        rows.append([name, text])
    write_text_table(root, rows)


# 時間の区間の通しの, 件の番号の余りごとの区間 (ラベル, 始まりの秒, 終わりの
# 秒). 2 つの音が重なる件と, 区間の無い件もある (ML-Quest の
# tests/test_segments_assembly.py の合成の音声と同じ作り)
BEEP_PATTERNS = [
    [("high", 0.2, 0.6)],
    [("low", 0.4, 0.9)],
    [("high", 0.1, 0.5), ("low", 0.3, 0.8)],
    [],
    [("low", 0.6, 0.95)],
]

# 時間の区間の通しの, ラベルごとの音の高さ (Hz)
BEEP_PITCHES = {"low": 300.0, "high": 1200.0}


def write_beeps(root: Path) -> None:
    """
    低い音と高い音が鳴る区間を持つ音声と, 区間の表を書く関数

    1 秒の 8 kHz, 16 bit, 1 チャンネルの音声を 24 件, 1 つのフォルダに並べ,
    BEEP_PATTERNS の区間に正弦波を鳴らして, 全体に小さな雑音を足す. 区間は
    segments.csv (file_name, start, end, label. ML-EDA が区間の正解として
    読む形) に 1 行 1 区間で書く. 区間の無い件は表に行を書かない. 種は固定

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(2)
    rate = 8000
    root.mkdir(parents=True, exist_ok=True)
    times = np.arange(rate) / rate
    rows = []
    for index in range(24):
        name = f"{index:02d}.wav"
        values = rng.normal(0, 0.02, rate)
        for label, start, end in BEEP_PATTERNS[index % len(BEEP_PATTERNS)]:
            inside = (times >= start) & (times < end)
            volume = rng.uniform(0.3, 0.5)
            phase = rng.uniform(0, np.pi)
            tone = np.sin(2 * np.pi * BEEP_PITCHES[label] * times + phase)
            values += inside * volume * tone
            rows.append([name, start, end, label])
        samples = (np.clip(values, -1, 1) * 32767).astype("<i2")
        with wave.open(str(root / name), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(samples.tobytes())
    with (root / "segments.csv").open(
        "w", encoding="utf-8", newline=""
    ) as file:
        writer = csv.writer(file)
        writer.writerow(["file_name", "start", "end", "label"])
        writer.writerows(rows)


# 雑音の除去の通しの, 正解の表で雑音の無い音声を指す列の名前と, 雑音の無い
# 音声を置くフォルダの名前
CLEAN_COLUMN = "clean"
CLEAN_FOLDER = "clean"


def write_noisy(root: Path) -> None:
    """
    雑音の入った音声と, 雑音の無い正解の音声を書く関数

    1 秒の 8 kHz, 16 bit, 1 チャンネルの音声を 24 件書く. 雑音の無い音声は
    高さと大きさの違う正弦波で, CLEAN_FOLDER の下に置く. 雑音の入った音声は
    それに白色雑音を足したもので, フォルダの直下に置く. 正解の表
    metadata.csv の file_name の列が雑音の入った音声を, CLEAN_COLUMN の列が
    雑音の無い音声 (フォルダからの相対パス) を指す. 種は固定

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(3)
    rate = 8000
    (root / CLEAN_FOLDER).mkdir(parents=True, exist_ok=True)
    times = np.arange(rate) / rate
    rows = []
    for index in range(24):
        name = f"{index:02d}.wav"
        pitch = rng.uniform(200, 800)
        clean = rng.uniform(0.3, 0.6) * np.sin(
            2 * np.pi * pitch * times + rng.uniform(0, np.pi)
        )
        noisy = clean + rng.normal(0, 0.1, rate)
        for path, values in (
            (root / CLEAN_FOLDER / name, clean),
            (root / name, noisy),
        ):
            samples = (np.clip(values, -1, 1) * 32767).astype("<i2")
            with wave.open(str(path), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                out.writeframes(samples.tobytes())
        rows.append([name, f"{CLEAN_FOLDER}/{name}"])
    write_text_table(root, rows, CLEAN_COLUMN)


# 翻訳の通しの元の文 (かな) と訳 (英語). 勧める同梱の例
# (Helsinki-NLP/opus-mt-ja-en) と同じく日本語を英語に訳す.
# sample_seq2seq_models.py の小さな翻訳のモデルの語彙は, 英小文字と, この
# 元の文に出るかなを持つ
SENTENCE_PAIRS = [
    ("いぬ", "dog"),
    ("ねこ", "cat"),
    ("みず", "water"),
    ("おやすみ", "good night"),
]

# 画像の説明文の通しの色と説明文 (丸の色を言う)
CAPTION_COLORS = [
    ("red ball", (220, 30, 30)),
    ("blue ball", (30, 30, 220)),
]


def write_text_table(
    root: Path, rows: list[list[str]], column: str = "text"
) -> None:
    """
    フォルダの正解の文の表 metadata.csv (file_name と正解の文の列) を書く関数

    Parameters
    ----------
    root: Path
        書くディレクトリ
    rows: list[list[str]]
        ファイルの名前と正解の文の組
    column: str
        正解の文の列の名前

    Returns
    ----------
    None
    """
    with (root / "metadata.csv").open(
        "w", encoding="utf-8", newline=""
    ) as file:
        writer = csv.writer(file)
        writer.writerow(["file_name", column])
        writer.writerows(rows)


def write_sentences(root: Path) -> None:
    """
    翻訳の元の文を 1 件 1 ファイルで書き, 訳を正解の文の表に書く関数

    SENTENCE_PAIRS を順に 24 件並べる. 元の文のファイルは 1 行で, 末尾を
    改行で終える (ML-EDA の文のフォルダの読み込みが末尾の改行を落とす形).
    訳の列は translation にする (文のフォルダの読み込みが元の文を text の
    列に入れるので, 同じ名前にすると読み込みが止まる)

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    None
    """
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for index in range(24):
        source, target = SENTENCE_PAIRS[index % len(SENTENCE_PAIRS)]
        name = f"{index:02d}.txt"
        (root / name).write_text(source + "\n", encoding="utf-8")
        rows.append([name, target])
    write_text_table(root, rows, "translation")


def write_pairs(path: Path) -> None:
    """
    翻訳の元の文と訳を, 1 行に 1 組ずつ並べた表を書く関数

    中身と件数は文のフォルダ (write_sentences) と同じ. 文でない番号の列も
    置く

    Parameters
    ----------
    path: Path
        書くファイル

    Returns
    ----------
    None
    """
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["number", "source", "translation"])
        for index in range(24):
            writer.writerow(
                [index, *SENTENCE_PAIRS[index % len(SENTENCE_PAIRS)]]
            )


def write_captions(root: Path) -> None:
    """
    色の違う丸の画像を 1 件 1 ファイルで書き, 説明文を正解の文の表に書く関数

    32x32 の RGB の画像を 24 枚. 丸の色は CAPTION_COLORS を順に使い,
    大きさと位置を揺らす. 種は固定

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    None
    """
    rng = np.random.default_rng(2)
    yy, xx = np.mgrid[:32, :32]
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for index in range(24):
        text, color = CAPTION_COLORS[index % len(CAPTION_COLORS)]
        cy, cx = 15.5 + rng.uniform(-3, 3, size=2)
        size = rng.uniform(7, 11)
        shape = (yy - cy) ** 2 + (xx - cx) ** 2 <= size**2
        image = np.full((32, 32, 3), 245, dtype=np.uint8)
        image[shape] = color
        name = f"{index:02d}.png"
        write_png(root / name, image)
        rows.append([name, text])
    write_text_table(root, rows)


def main() -> None:
    """
    指定の場所にテストのデータを全て作る関数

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
    # 後から集めた画像 (評価に足す通しで使う)
    write_shapes(root / "shapes_later", seed=1, count=60)
    write_coupons(root / "coupons")
    write_tones(root / "tones")
    write_speech(root / "speech")
    write_beeps(root / "beeps")
    write_sentences(root / "sentences")
    write_pairs(root / "pairs.csv")
    write_captions(root / "captions")
    write_noisy(root / "noisy")
    # 円か四角を 1 つ置いた画像と, 円を 1, 四角を 2 で塗った領域の組
    write_image_masks(root / "regions", count=40, size=(32, 32))
    print(f"E2E テストのデータを作りました: {root}")


if __name__ == "__main__":
    main()
