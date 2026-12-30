"""
問題のデータの行が, 前の問題の誰の行かを, 会員番号のような番号の列で見分けるモジ
ュール

行の中身だけで見分けると, 新しく足した行と, 評価に使う行の値が変わったものの区別が
付かない. 番号の列があれば, 番号が前の問題のデータに無い行は新しい行, 評価に使う行と
同じ番号の行は, 値が変わっていても評価に使う行と同じ人 (か物) の行だと分かる

番号は当てにならないことがある. 行の番号は書き出し直すと振り直され, 別の人を指す.
番号が同じ行どうしの中身が近いことと, 新しい番号の行が前の問題の行に近すぎないことを
確かめ, どちらかでも怪しければ使わない. 間違えて見分けるより, 見分けられないと答える
ほうがよい
"""

import os
import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, Optional

import numpy as np
import pandas as pd
from ml_eda import row_digests
from ml_inference.evaluation import (
    EvaluationRows,
    is_dated,
    table_data,
    table_rows,
)
from ml_inference.row_links import loose_key
from ml_inference.set_aside import (
    NotSetAside,
    ReadTable,
    as_csv,
    check_file,
    plain_options,
    side_files,
)
from ml_inference.widen import file_columns, joint_column
from ml_inference.written import is_number

from ml_studio.theme_records import EvaluationData, SetAside
from ml_studio.theme_rows import Written, file_digest

# 番号が同じ行どうしを比べられる行が, これより少なければ信用しない
MIN_SHARED = 30

# 番号が同じ行のほうが, 適当に選んだ行より近い割合の下限. 正しい番号では 0.99 を
# 超え, 途中の人が抜けて振り直した番号では, 抜けた後ろの行の分だけ下がる
MIN_NEARER = 0.98

# 新しい番号の行が, 前の問題の行にどれだけ近いかの上限. 前の問題の行どうしの近さと
# 比べた差 (2 つの分布の差の最大を, 行の数でそろえた値). 更新した行に別の番号が付く
# 表では, 新しい番号の行のすぐ近くに前の問題の行がある
MAX_NEAR = 1.5

# 会員のように, 同じ番号の行を分けずに取り分けた列とみなす, 番号の重なりの数の下限.
# これだけ重なっていれば, たまたま評価に使う側と残りの側に分かれることはない
MIN_REPEATS = 20

# 近さを調べる行の数の上限と下限, 1 度に比べる値の数の目安, 比べる列の数の上限
MOST_ROWS, LEAST_ROWS = 1000, 300
MOST_CELLS = 4_000_000_000
MOST_COLUMNS = 40

# 番号とみなす文字の長さの上限 (これより長い列は, 自由に書いた文かもしれない)
MOST_LETTERS = 40

# 空の値と比べるときに置く, どの値とも離れた数
FAR = -1e6

WHOLE_NUMBER = re.compile(r"-?\d+")

# 日付. 更新した日のように, 同じ人の行でも変わるので, 番号とはみなさない
DATE = re.compile(
    r"(?:19|20)\d\d[-/.年]?(?:0?[1-9]|1[0-2])[-/.月]?(?:0?[1-9]|[12]\d|3[01])日?"
    r"(?:[ t]?\d\d?:?\d\d.*)?"
)

# 番号の列によくある名前の終わり. 並び順がばらばらの整数は, 名前が合うときだけ番号と
# みなす (金額なども, たまたま全て違う値になる)
NUMBER_NAME = re.compile(
    r"(?:id|番号|コード|ナンバー)$|(?:^|[^a-z])(?:no|code|key|number)\.?$"
)


# 読んだ表と, 比べてよい列の名前
class Read(NamedTuple):
    rows: EvaluationRows
    names: list[str]


# 前の問題の行. held は行ごとの, 評価に使う側か (どちらにも入れなかった行も評価に使う
# 側とみなす), whole はどちらにも入れなかった行も含めて全ての行があるか, added は行ごと
# の, 後から集めて評価に足した行か (前の問題のデータには無いが, 評価に使う側に入れる)
class Before(NamedTuple):
    read: Read
    held: np.ndarray
    whole: bool
    added: np.ndarray


# 番号の列. now と before は問題のデータと前の問題の行ごとの番号 (分からなければ
# None), grouped は同じ番号の行を分けずに取り分けた列か
class Numbers(NamedTuple):
    name: str
    now: np.ndarray
    before: np.ndarray
    grouped: bool


def read_data(data: EvaluationData, targets: Sequence[str]) -> Read:
    """
    表を, 行の並びと書かれている文字のまま読む関数

    Parameters
    ----------
    data: EvaluationData
        表の場所と読み方
    targets: Sequence[str]
        正解の列の名前. 学習に使った行は正解を除いて見分けるので, 比べない

    Returns
    ----------
    read: Read
        読んだ表と, 正解と, 読み方の設定で作る列を除いた列の名前

    Raises
    ----------
    ValueError
        表として読めない場合
    """
    options = plain_options(data.options or {})
    rows = table_rows(Path(data.source), options)
    names = [
        name for name in file_columns(rows, options) if name not in targets
    ]

    return Read(rows, names)


def read_before(
    made: SetAside, used: EvaluationData, targets: Sequence[str]
) -> Before:
    """
    前の問題の行を, 評価に使う側と残りの側に分けて読む関数

    元の表は同じ名前で書き換えられることが多いので, ML-Studio が書いた 2 つの表をつ
    なぐ. どちらにも入れなかった行があるときだけ, 元の表が残っていれば代わりに使う. 後
    から評価に足した行は元の表に無いので, 元の表を使うときも足す

    Parameters
    ----------
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    targets: Sequence[str]
        正解の列の名前

    Returns
    ----------
    before: Before
        前の問題の行

    Raises
    ----------
    ValueError
        渡した残りの行の表が替わっているか, 表として読めない場合
    """
    if file_digest(made.rest.source) != made.rest_digest:
        raise ValueError("渡した残りの行の表が替わっています。")
    tables = [read_data(item, targets) for item in (used, made.rest)]
    count = len(tables[0].rows.frame)
    places = np.arange(sum(len(item.rows.frame) for item in tables))
    # 足した行は, 評価に使う行の終わりに並んでいる
    start = count - made.added_rows
    both = Before(
        join_tables(tables),
        places < count,
        not made.excluded_rows,
        (places >= start) & (places < count),
    )
    if both.whole or file_digest(made.original.source) != made.original_digest:
        return both
    original = read_data(made.original, targets)
    joint = joint_table(original, tables[1])
    _, rest = match_rows(joint, len(original.rows.frame))
    added = later_rows(tables[0], start)
    fresh = np.ones(len(added.rows.frame), dtype=bool)
    before = Before(
        join_tables([original, added]),
        np.concatenate([~rest, fresh]),
        True,
        np.concatenate([np.zeros(len(rest), dtype=bool), fresh]),
    )

    return before


def later_rows(read: Read, start: int) -> Read:
    """
    表の途中から後ろの行だけを取り出す関数

    Parameters
    ----------
    read: Read
        表
    start: int
        取り出す初めの行の位置

    Returns
    ----------
    later: Read
        取り出した行. 列は元の表と同じ
    """
    frame, texts = [
        item.iloc[start:].reset_index(drop=True)
        for item in (read.rows.frame, read.rows.texts)
    ]
    later = Read(
        EvaluationRows(frame, read.rows.unit, texts=texts), read.names
    )

    return later


def joint_table(first: Read, second: Read) -> pd.DataFrame:
    """
    2 つの表のどちらにもある列を, 値の書き方をそろえて縦につなぐ関数

    Parameters
    ----------
    first: Read
        先に並べる表
    second: Read
        後ろに並べる表

    Returns
    ----------
    joint: pd.DataFrame
        つないだ表 (推論の段階が同じ行かを決めるときと同じ, 値のそろえ方)
    """
    joint = pd.DataFrame(
        {
            name: joint_column(first.rows, second.rows, name)
            for name in first.names
            if name in second.names
        }
    )

    return joint


def match_rows(
    joint: pd.DataFrame, count: int, held: Optional[np.ndarray] = None
) -> tuple[np.ndarray, np.ndarray]:
    """
    先に並べた表の行ごとに, 同じ中身の行を後ろの表から探す関数

    Parameters
    ----------
    joint: pd.DataFrame
        joint_table の値
    count: int
        先に並べた表の行の数
    held: Optional[np.ndarray] = None
        後ろの表の行ごとの, 印を付ける行か. 渡さなければ全ての行

    Returns
    ----------
    matched: tuple[np.ndarray, np.ndarray]
        同じ中身の行の位置 (無ければ -1. 同じ中身の行が何行もあれば 1 行ずつ組にす
        る) と, 印を付ける行のどれかと同じ中身か. 比べる列が無ければ, どの行とも違
        うとみなす
    """
    pairs = np.full(count, -1)
    if joint.columns.empty:
        return pairs, pairs >= 0
    keys = np.array(row_digests(joint, list(joint.columns)), dtype=object)
    before = keys[count:]
    left = defaultdict(list)
    for place in range(len(before) - 1, -1, -1):
        left[before[place]].append(place)
    for place, key in enumerate(keys[:count]):
        if left.get(key):
            pairs[place] = left[key].pop()
    marked = set(before if held is None else before[held])
    twins = np.array([key in marked for key in keys[:count]], dtype=bool)

    return pairs, twins


def join_tables(tables: Sequence[Read]) -> Read:
    """
    1 つの表から取り分けた表を, 縦につなぐ関数

    Parameters
    ----------
    tables: Sequence[Read]
        取り分けた表

    Returns
    ----------
    joined: Read
        つないだ表 (初めの表にある列だけを比べる)
    """
    frames = [item.rows.frame for item in tables]
    texts = [item.rows.texts for item in tables]
    # 書かれている文字は, 全ての表で分かるときだけ使う
    known = all(len(text.columns) for text in texts)
    rows = EvaluationRows(
        pd.concat(frames, ignore_index=True),
        tables[0].rows.unit,
        texts=pd.concat(texts, ignore_index=True) if known else pd.DataFrame(),
    )
    names = [
        name
        for name in tables[0].names
        if all(name in item.names for item in tables)
    ]

    return Read(rows, names)


def number_values(read: Read, name: str) -> np.ndarray:
    """
    番号の列の値を, 書き方をそろえた文字にする関数

    Parameters
    ----------
    read: Read
        表
    name: str
        列の名前

    Returns
    ----------
    values: np.ndarray
        行ごとの文字 (001 と 1 は同じ. 空の値は None)
    """
    places, words = pd.factorize(read.rows.words(name), use_na_sentinel=False)
    keys = np.array([loose_key(word) for word in words], dtype=object)
    values = keys[places] if len(keys) else keys

    return values


def is_numbering(read: Read, name: str, values: np.ndarray) -> bool:
    """
    全て違う値の列が, 会員番号のような番号の列かを返す関数

    Parameters
    ----------
    read: Read
        表
    name: str
        列の名前
    values: np.ndarray
        number_values の値から, 空の値を除いたもの (表の行の順)

    Returns
    ----------
    numbering: bool
        短い文字の列か, 名前が番号らしいか小さい順に並ぶ整数の列なら True.
        小数と日付の列は False
    """
    if is_dated(read.rows.frame[name]) or all(map(DATE.fullmatch, values)):
        return False
    if all(map(WHOLE_NUMBER.fullmatch, values)):
        plain = unicodedata.normalize("NFKC", name).strip().casefold()
        orders = [int(value) for value in values]
        rising = all(np.diff(np.array(orders, dtype=object)) > 0)
        return rising or NUMBER_NAME.search(plain) is not None
    if is_number(read.rows.frame[name]):
        return False
    numbering = all(len(value) <= MOST_LETTERS for value in values)

    return numbering


def find_numbers(
    now: Read, before: Before, pairs: np.ndarray
) -> Optional[list[Numbers]]:
    """
    前の問題の評価に使う側と残りの側で, 値が 1 つも重ならない番号の列を探す関数

    前の問題のデータに無い番号の列は, 同じ中身の行の番号を写して使う. 評価に使う行が
    全て同じ中身で残っている表でだけ使える. 番号の列かどうかは, 前の問題のデータの行だ
    けで決める. 後から足した行には, 評価に使う人の新しい行が入ることがあり, 番号が重な
    るため

    Parameters
    ----------
    now: Read
        問題のデータ
    before: Before
        前の問題の行
    pairs: np.ndarray
        問題のデータの行ごとの, 同じ中身の前の問題の行の位置 (無ければ -1)

    Returns
    ----------
    found: Optional[list[Numbers]]
        番号の列. 会員のように同じ番号の行を分けずに取り分けた列が, 問題のデータに無
        ければ None (残りの列だけでは, 評価に使う会員の新しい行を見分けられない)
    """
    found = []
    held, matched = before.held, np.flatnonzero(pairs >= 0)
    known = before.read.names
    for name in [*known, *(item for item in now.names if item not in known)]:
        added = name not in known
        if added:
            codes = pd.factorize(now.rows.frame[name])[0]
            if len(np.unique(codes)) < MIN_SHARED:
                continue
            values = np.full(len(held), None, dtype=object)
            values[pairs[matched]] = number_values(now, name)[matched]
            if any(value is None for value in values[held]):
                continue
        else:
            # 番号の書き方をそろえるのは遅いので, 重なる列を先に除く
            codes = pd.factorize(before.read.rows.frame[name])[0]
            if np.isin(codes[held], codes[~held & (codes >= 0)]).any():
                continue
            values = number_values(before.read, name)
        full = np.array([value is not None for value in values])
        if set(values[held & full]) & set(values[~held & full]):
            continue
        first = values[full & ~before.added]
        repeats = len(first) - len(set(first))
        grouped = not added and repeats >= MIN_REPEATS
        if grouped and name not in now.names:
            return None
        if not grouped:
            side = now if added else before.read
            whole = added or bool(full.all())
            sides = [
                values[full & part] for part in (held & ~before.added, ~held)
            ]
            if (
                repeats
                or not whole
                or name not in now.names
                or not all(is_numbering(side, name, item) for item in sides)
            ):
                continue
        found.append(Numbers(name, number_values(now, name), values, grouped))

    return found


def coded_rows(tables: Sequence[Read], names: Sequence[str]) -> np.ndarray:
    """
    表の行を, 差を 0 から 1 で比べられる数の並びにする関数

    Parameters
    ----------
    tables: Sequence[Read]
        縦につなぐ表
    names: Sequence[str]
        比べる列の名前

    Returns
    ----------
    coded: np.ndarray
        行ごと列ごとの数. 数の列は, 適当に選んだ 2 行の差の平均が 1 になる. ほかの
        列は, 値が違えば 1 より離れる
    """
    count = sum(len(item.rows.frame) for item in tables)
    coded = np.zeros((count, len(names)), dtype=np.float32)
    drawn = np.random.default_rng(0).integers(0, max(count, 1), (2, 2000))
    for place, name in enumerate(names):
        columns = [item.rows.frame[name] for item in tables]
        if all(is_number(column) for column in columns):
            values = np.concatenate(
                [
                    column.to_numpy(dtype=float, na_value=np.nan)
                    for column in columns
                ]
            )
            full = np.isfinite(values)
            gaps = np.abs(values[drawn[0]] - values[drawn[1]])
            gaps = gaps[np.isfinite(gaps)]
            gap = float(gaps.mean()) if len(gaps) else 0.0
            start = values[full].min() if full.any() else 0.0
            coded[:, place] = np.where(
                full, (values - start) / (gap or 1), FAR
            )
        else:
            words = pd.concat([item.rows.words(name) for item in tables])
            coded[:, place] = pd.factorize(words, use_na_sentinel=False)[0]

    return coded


def gaps_to(row: np.ndarray, others: np.ndarray) -> np.ndarray:
    """
    1 つの行と, ほかの行の差を求める関数

    Parameters
    ----------
    row: np.ndarray
        coded_rows の 1 行
    others: np.ndarray
        coded_rows の何行か

    Returns
    ----------
    gaps: np.ndarray
        行ごとの, 列の差の平均 (0 なら同じ中身)
    """
    gaps: np.ndarray = np.minimum(np.abs(others - row), 1).mean(axis=1)

    return gaps


def is_kept(numbers: Numbers, now: np.ndarray, before: np.ndarray) -> bool:
    """
    番号が, 前の問題のデータと同じ人の行に付いているかを確かめる関数

    Parameters
    ----------
    numbers: Numbers
        番号の列
    now: np.ndarray
        問題のデータの coded_rows の値
    before: np.ndarray
        前の問題の行の coded_rows の値

    Returns
    ----------
    kept: bool
        番号が同じ行のほうが, 適当に選んだ行より近ければ True
    """
    drawn = np.random.default_rng(0)
    places = pd.Series(np.arange(len(before))).groupby(numbers.before).indices
    shared = np.flatnonzero([value in places for value in numbers.now])
    if len(shared) < MIN_SHARED:
        return False
    nearer = told = 0
    for place in drawn.permutation(shared)[:MOST_ROWS]:
        same = places[numbers.now[place]]
        others = drawn.integers(0, len(before), len(same))
        others = others[~np.isin(others, same)]
        if not len(others):
            continue
        own = gaps_to(now[place], before[same]).min()
        other = gaps_to(now[place], before[others]).min()
        # どちらも同じだけ離れていれば, 何も分からない
        told += own != other
        nearer += own < other
    kept = told >= MIN_SHARED and nearer >= told * MIN_NEARER

    return bool(kept)


def nearest(
    rows: np.ndarray, before: np.ndarray, skipped: Sequence[np.ndarray]
) -> np.ndarray:
    """
    行ごとに, 一番近い前の問題の行までの差を求める関数

    Parameters
    ----------
    rows: np.ndarray
        coded_rows の何行か
    before: np.ndarray
        前の問題の行の coded_rows の値
    skipped: Sequence[np.ndarray]
        行ごとの, 比べない前の問題の行の位置

    Returns
    ----------
    found: np.ndarray
        行ごとの差
    """
    found = np.ones(len(rows))
    for place, row in enumerate(rows):
        gaps = gaps_to(row, before)
        gaps[skipped[place]] = 1
        found[place] = gaps.min()

    return found


def is_apart(
    numbers: Numbers, strange: np.ndarray, now: np.ndarray, before: np.ndarray
) -> bool:
    """
    新しい番号の行が, 前の問題の行の値が変わったものではなさそうかを確かめる関数

    Parameters
    ----------
    numbers: Numbers
        番号の列
    strange: np.ndarray
        問題のデータの行ごとの, 同じ中身の行が前の問題に無いか
    now: np.ndarray
        問題のデータの coded_rows の値
    before: np.ndarray
        前の問題の行の coded_rows の値

    Returns
    ----------
    apart: bool
        前の問題の行どうしより近くに, 前の問題の行が無ければ True
    """
    drawn = np.random.default_rng(0)
    places = pd.Series(np.arange(len(before))).groupby(numbers.before).indices
    fresh = np.flatnonzero(
        strange & np.array([value not in places for value in numbers.now])
    )
    if not len(fresh):
        return True
    most = MOST_CELLS // max(2 * before.size, 1)
    count = min(max(most, LEAST_ROWS), MOST_ROWS)
    fresh = drawn.permutation(fresh)[:count]
    kept = drawn.permutation(len(before))[:count]
    own = [
        places.get(numbers.before[place], np.array([place])) for place in kept
    ]
    none = [np.array([], dtype=int)] * len(fresh)
    first = np.sort(nearest(now[fresh], before, none))
    second = np.sort(nearest(before[kept], before, own))
    marks = np.unique(np.concatenate([first, second]))
    shares = [
        np.searchsorted(item, marks, side="right") / len(item)
        for item in (first, second)
    ]
    near = float(np.max(shares[0] - shares[1]))
    apart = near <= MAX_NEAR * np.sqrt(1 / len(first) + 1 / len(second))

    return bool(apart)


def held_numbers(
    now: Read, before: Before, pairs: np.ndarray, twins: np.ndarray
) -> dict[str, frozenset[str]]:
    """
    評価に使う行と同じ人 (か物) の行を見分けられる, 番号の列と番号を返す関数

    Parameters
    ----------
    now: Read
        問題のデータ
    before: Before
        前の問題の行
    pairs: np.ndarray
        問題のデータの行ごとの, 同じ中身の前の問題の行の位置 (無ければ -1)
    twins: np.ndarray
        問題のデータの行ごとの, 評価に使う側の行のどれかと同じ中身か

    Returns
    ----------
    held: dict[str, frozenset[str]]
        信用できる番号の列の名前から, 評価に使う側の番号への表. 会員のように分けずに
        取り分けた列を初めに並べる. 見分けられなければ空
    """
    found = find_numbers(now, before, pairs) if before.whole else None
    if not found:
        return {}
    apart = {item.name for item in found}
    names = [
        name
        for name in before.read.names
        if name in now.names and name not in apart
    ][:MOST_COLUMNS]
    if not names:
        return {}
    coded = coded_rows([now, before.read], names)
    first, second = coded[: len(pairs)], coded[len(pairs) :]
    held = {}
    for item in sorted(found, key=lambda numbers: not numbers.grouped):
        sure = all(value is not None for value in item.now)
        sure = sure and is_kept(item, first, second)
        if sure and is_apart(item, pairs < 0, first, second):
            values = [*item.before[before.held], *item.now[twins]]
            held[item.name] = frozenset(
                value for value in values if value is not None
            )
        elif item.grouped:
            return {}

    return held


def is_held(read: Read, held: dict[str, frozenset[str]]) -> np.ndarray:
    """
    表の行のうち, 評価に使う行と同じ人 (か物) の行を番号で選ぶ関数

    Parameters
    ----------
    read: Read
        問題のデータか, その一部の行の表
    held: dict[str, frozenset[str]]
        held_numbers の値

    Returns
    ----------
    chosen: np.ndarray
        行ごとの, どれかの列の番号が評価に使う側のものか
    """
    chosen = np.zeros(len(read.rows.frame), dtype=bool)
    for name, numbers in held.items():
        chosen |= [value in numbers for value in number_values(read, name)]

    return chosen


def count_inside(
    now: Read,
    before: Before,
    pairs: np.ndarray,
    held: dict[str, frozenset[str]],
) -> int:
    """
    評価に使う側の行のうち, 同じ人 (か物) の行が問題のデータにあるものを数える関数

    Parameters
    ----------
    now: Read
        問題のデータ
    before: Before
        前の問題の行
    pairs: np.ndarray
        問題のデータの行ごとの, 同じ中身の前の問題の行の位置 (無ければ -1)
    held: dict[str, frozenset[str]]
        held_numbers の値

    Returns
    ----------
    count: int
        同じ中身の行か, 同じ番号の行がある行の数
    """
    inside = np.isin(np.arange(len(before.held)), pairs)
    for name in held:
        if name in before.read.names:
            numbers = set(number_values(now, name))
            inside |= [
                value in numbers for value in number_values(before.read, name)
            ]
    count = int((inside & before.held).sum())

    return count


def held_places(
    data: EvaluationData,
    used: EvaluationData,
    made: Optional[SetAside],
    targets: Sequence[str],
) -> tuple[np.ndarray, int]:
    """
    表の行のうち, 取り分けた評価に使う行と同じものを全て選ぶ関数

    同じ中身の行が何行もあれば, 評価に使う行がどれかは分からないので, 全て選ぶ. 評価に
    使う行が学習に入るより, 学習に使う行が少し減るほうがよいため. 値の変わった行は, 番
    号の列で見分けられるときだけ選ぶ

    Parameters
    ----------
    data: EvaluationData
        調べる表
    used: EvaluationData
        評価に使う行の表
    made: Optional[SetAside]
        取り分けた記録. 人が用意した表を評価に使っていれば None
    targets: Sequence[str]
        正解の列の名前

    Returns
    ----------
    places: tuple[np.ndarray, int]
        行ごとの, 評価に使う行と同じかどうかと, 値が変わって残っているかもしれない, 評
        価に使う行の数. 評価に使う行が同じ中身のまま全て見つかるか, 前の問題に無い行が
        無いか, 番号で見分けられれば 0. 人が用意した表では, 見つからない行を, 値が変わ
        ったせいとは言えないので 0

    Raises
    ----------
    ValueError
        表として読めないか, 2 つの表の列が合わず, 同じ行かを決められない場合
    """
    now, taken = read_data(data, targets), read_data(used, targets)
    names, known = set(now.names), set(taken.names)
    # 片方だけにある列が両方の表にあると, 残りの列が同じでも同じ行とは言えない
    if not names or not (names <= known or known <= names):
        raise ValueError("2 つの表の列が合いません。")
    count = len(now.rows.frame)
    same, held = match_rows(joint_table(now, taken), count)
    if made is None:
        return held, 0
    missing = len(taken.rows.frame) - int((same >= 0).sum())
    try:
        before = read_before(made, used, targets)
    except ValueError:
        # 残りの行の表が消えていても, 同じ中身の行は見分けられる. 前の問題に無い行がど
        # れかは分からないので, 残る行のどれもが, 値の変わったものかもしれない
        return held, min(missing, count - int(held.sum()))
    pairs, twins = match_rows(
        joint_table(now, before.read), count, before.held
    )
    strange = pairs < 0
    if not strange.any():
        return held, 0
    numbers = held_numbers(now, before, pairs, twins)
    held = held | is_held(now, numbers)
    unsure = 0 if numbers else min(missing, int((strange & ~held).sum()))

    return held, unsure


def write_rest(
    data: EvaluationData, held: dict[str, frozenset[str]], target: Path
) -> Optional[Written]:
    """
    表から, 評価に使う行と同じ人 (か物) の行を除いた CSV を書く関数

    Parameters
    ----------
    data: EvaluationData
        問題のデータか, その一部の行の表
    held: dict[str, frozenset[str]]
        held_numbers の値
    target: Path
        書く場所. 元の表と同じなら置き換える

    Returns
    ----------
    written: Optional[Written]
        書いた表. 残る行が無いか, 書いてある文字のまま書けなければ None

    Raises
    ----------
    OSError
        書けない場合
    """
    try:
        kept = ~is_held(read_data(data, ()), held)
    except ValueError:
        return None
    written = write_kept(data, kept, target)

    return written


def write_kept(
    data: EvaluationData, chosen: np.ndarray, target: Path
) -> Optional[Written]:
    """
    表から, 選んだ行だけの CSV を, 書いてある文字のまま書く関数

    Parameters
    ----------
    data: EvaluationData
        元の表
    chosen: np.ndarray
        行ごとの, 書くかどうか
    target: Path
        書く場所. 元の表と同じなら置き換える

    Returns
    ----------
    written: Optional[Written]
        書いた表. 選んだ行が無いか, 書いてある文字のまま書けなければ None

    Raises
    ----------
    OSError
        書けない場合
    """
    options, path = plain_options(data.options or {}), Path(data.source)
    kept = np.flatnonzero(chosen)
    if not len(kept):
        return None
    try:
        read = read_data(data, ())
        loaded = table_data(path, options)
    except ValueError:
        return None
    every = np.ones(len(read.rows.frame), dtype=bool)
    table = ReadTable(
        rows=read.rows,
        data=loaded,
        values=read.rows.frame,
        inputs={},
        order=np.arange(len(every)),
        ready=every,
        learned=~every,
        sure=True,
        missing=0,
    )
    plain, writing = [
        target.with_name(f".{target.name}.{name}")
        for name in ("table", "writing")
    ]
    try:
        if loaded.source["loader"] != "csv":
            table, options = as_csv(table, options, plain)
            path = plain
        places = {"evaluation": kept[:0], "rest": kept}
        raw, fixed = side_files(path, table, options, places, {})["rest"]
        writing.write_bytes(raw)
        check_file(writing, fixed, table, kept, ())
        os.replace(writing, target)
    except (NotSetAside, ValueError):
        return None
    finally:
        for item in (plain, writing):
            item.unlink(missing_ok=True)
    written = Written(str(target), fixed, len(kept))

    return written
