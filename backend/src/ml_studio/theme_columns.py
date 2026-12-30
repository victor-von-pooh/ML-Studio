"""
次の問いで列を足しても前のモデルと同じ行で測れるように, 取り分けた評価の行に,
次の問題のデータから足した列の値を入れてもらうモジュール

同じ行を探すのと, 新しいモデルが学習に使った行を外すのは推論の段階. ここでは,
いつ頼むかと, 書いてもらった表をどこに置くかだけを決める
"""

import codecs
import csv
import hashlib
import io
import logging
import re
import shutil
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, Optional

import pandas as pd
from ml_quest import read_columns
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts, text
from ml_studio.theme_drafts import mapping, read_settings
from ml_studio.theme_numbers import Read, read_data
from ml_studio.theme_pairs import read_recorded
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    Added,
    EvaluationData,
    Question,
    Separated,
    SetAside,
)
from ml_studio.theme_rows import (
    ROWS_LOADER,
    SET_ASIDE_SECONDS,
    Written,
    data_digest,
    file_digest,
    problem_data,
    written_rows,
)
from ml_studio.theme_store import StoredTheme, ThemeStore

LOGGER = logging.getLogger(__name__)

# 書いてもらっている間と, 書き終えた後のフォルダの名前の頭. テーマの記録には
# 残さない (消えても, 同じ中身をもう一度書いてもらえる)
WRITING_PREFIX = "widening-"
KEPT_PREFIX = "columns-"

# 列の値を入れられない理由の文
UNFINISHED = (
    "評価用の行に、足した列の値を入れられませんでした。しばらくしてから、"
    "もう一度測ってください。"
)

# 推論の段階が書く理由の中の, 値か書き方が前のデータと違う列の名前
CHANGED_COLUMN = re.compile(r"列「(.+)」の値か書き方が前のデータと違います。")


# 問題の今のデータ. digest は data_digest の値, targets は正解の列の名前
class ProblemRows(NamedTuple):
    data: EvaluationData
    digest: str
    targets: tuple[str, ...]


# 足した列の値を入れた評価の行. rows は表の行の数, total は元の評価の行の数,
# left_out は外した行の理由ごとの数 (learned は新しいモデルが学習に使った行,
# undecided は同じ行を 1 つに決められない行, corrected は正解だけが問題のデータと
# 違う行, missing は問題のデータに無い行), columns は足した列の名前
class Widened(NamedTuple):
    data: EvaluationData
    rows: int
    total: int
    left_out: dict[str, int]
    columns: list[str]


# 行を足す前に, 列の値を入れられずに外した行. left_out は理由ごとの数, columns は足した
# 列の名前, data は外す前の評価の行に, 後から足した行をつないだ表 (残った行の偏りを見る
# のに使う. 書けなければ None で, 偏りは分からないことになる)
class Lost(NamedTuple):
    left_out: dict[str, int]
    columns: list[str]
    data: Optional[EvaluationData]


# 推論の段階が書いた表. place は書いてもらったフォルダ, sides は evaluation (足し
# た列の値を入れた評価の行) と, 学習の前に頼んだときの rest (残りの行) の表. ほか
# は Widened と同じ
class Filled(NamedTuple):
    place: Path
    sides: dict[str, Written]
    total: int
    left_out: dict[str, int]
    columns: list[str]


# 足した列の値を入れられないことを表すエラー. reason は画面の文, total と
# left_out と columns は, 同じ行を探した所まで進んだときの値 (進んでいなければ 0
# と空)
class Unwidened(Exception):
    def __init__(
        self,
        reason: str,
        total: int = 0,
        left_out: Optional[dict[str, int]] = None,
        columns: Optional[list[str]] = None,
    ):
        super().__init__(reason)
        self.reason = reason
        self.total = total
        self.left_out = left_out or {}
        self.columns = columns or []


def counts_of(body: Mapping[str, Any]) -> dict[str, int]:
    """
    推論の段階の返事から, 外した行の理由ごとの数を取り出す関数

    推論の段階は, 正解だけが違う行も無い行 (missing) に数える. 正解を直しただけ
    のデータに「無い」と書くと何のことか分からないので, 分けて数える

    Parameters
    ----------
    body: Mapping[str, Any]
        返事 (left_out と corrected)

    Returns
    ----------
    counts: dict[str, int]
        理由から行の数への表 (数でない値は除く)
    """
    counts = {
        key: count
        for key, count in mapping(body.get("left_out")).items()
        if isinstance(count, int)
    }
    corrected = body.get("corrected")
    if isinstance(corrected, int) and corrected:
        counts["corrected"] = corrected
        counts["missing"] = counts.get("missing", 0) - corrected

    return counts


def changed_column(reason: Optional[str]) -> Optional[str]:
    """
    推論の段階の理由から, 値か書き方が前のデータと違う列の名前を取り出す関数

    Parameters
    ----------
    reason: Optional[str]
        足した列の値を入れられない理由

    Returns
    ----------
    column: Optional[str]
        列の名前. 1 つの列のせいだと書いていなければ None
    """
    found = CHANGED_COLUMN.search(reason or "")
    column = found[1] if found else None

    return column


def target_names(handoff: Mapping[str, Any]) -> tuple[str, ...]:
    """
    問題の設定の段階が渡す値から, 正解の列の名前を読む関数

    Parameters
    ----------
    handoff: Mapping[str, Any]
        問題の設定の段階が渡す値

    Returns
    ----------
    targets: tuple[str, ...]
        正解の列の名前. 決まっていなければ空
    """
    data = mapping(handoff.get("data"))
    names = [*(data.get("targets") or []), data.get("target")]
    targets = tuple(dict.fromkeys(str(name) for name in names if name))

    return targets


async def problem_rows(
    problems: ThemeProblems, problem: str
) -> Optional[ProblemRows]:
    """
    問題の今のデータの, 場所と読み方と, 中身の値と, 正解の列の名前を返す関数

    答えていない問いがあっても, データを入れてあれば返す

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    rows: Optional[ProblemRows]
        問題のデータ. 段に分けた問題か, データを読めないか, 読み方が分からなけれ
        ば None
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        view = await read_recorded(stages, problem)
    except StageError:
        return None
    data = problem_data(view)
    if data is None or dicts(view.get("parts")):
        return None
    digest = await run_in_threadpool(data_digest, data.source, data.options)
    if digest is None:
        return None
    rows = ProblemRows(data, digest, target_names(read_settings(view).handoff))

    return rows


def has_added(before: EvaluationData, data: EvaluationData) -> bool:
    """
    問題のデータに, 評価に使う行に無い列があるかを返す関数

    Parameters
    ----------
    before: EvaluationData
        評価に使う行の表
    data: EvaluationData
        次の問題のデータ

    Returns
    ----------
    added: bool
        列の名前を読めて, 足した列が無いと分かったときだけ False
    """
    try:
        known, names = (
            set(read_columns(item.source)) for item in (before, data)
        )
    except Exception:
        # (壊れた Excel など, 読む道具ごとに違う例外が出る)
        return True
    added = not names <= known

    return added


def is_separated(question: Question, made: SetAside, digest: str) -> bool:
    """
    問題のデータが, 評価に使う行を除き直した残りの行のままかを返す関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    made: SetAside
        評価に使う行を取り分けた記録
    digest: str
        問題のデータの data_digest の値

    Returns
    ----------
    separated: bool
        問いに残した記録が, 今の評価に使う行と今のデータのものなら True
    """
    record = question.separated
    separated = (
        record is not None
        and record.set_aside_digest == made.evaluation_digest
        and record.rest_digest == digest
    )

    return separated


def is_rest(question: Question, made: SetAside, digest: str) -> bool:
    """
    問題のデータが, 評価に使う行を除いて渡した残りの行のままかを返す関数

    ほかの評価に使う行も一緒に除いて渡すと, 取り分けたときの残りの行とは中身が違う

    Parameters
    ----------
    question: Question
        テーマの中の問い
    made: SetAside
        評価に使う行を取り分けた記録
    digest: str
        問題のデータの data_digest の値

    Returns
    ----------
    rest: bool
        残りの行のままか, そこから行だけを除いたものなら True. 列を足したデータや, 値
        の変わった行を除いたデータから書き直したものなら False
    """
    record = question.separated
    rest = digest == made.rest_digest or (
        record is not None
        and is_separated(question, made, digest)
        and record.evaluation_digest == made.evaluation_digest
        and not (record.columns or record.numbers)
    )

    return rest


def saved_rows(record: Separated, total: int) -> Optional[Widened]:
    """
    除き直したときに書いた, 足した列の値を入れた評価の行を返す関数

    Parameters
    ----------
    record: Separated
        除き直した記録
    total: int
        初めに取り分けた評価の行の数

    Returns
    ----------
    saved: Optional[Widened]
        評価の行. ファイルが消えたか変わっていれば None
    """
    if file_digest(record.evaluation.source) != record.evaluation_digest:
        return None
    saved = Widened(
        record.evaluation,
        total - sum(record.left_out.values()),
        total,
        dict(record.left_out),
        list(record.columns),
    )

    return saved


async def fill_columns(
    problems: ThemeProblems,
    store: ThemeStore,
    stored: StoredTheme,
    used: EvaluationData,
    data: EvaluationData,
    bundles: tuple[str, Optional[str]],
) -> Filled:
    """
    推論の段階に, 評価に使う行へ足した列の値を入れてもらう関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    stored: StoredTheme
        テーマ
    used: EvaluationData
        評価に使う行の表
    data: EvaluationData
        次の問題のデータ
    bundles: tuple[str, Optional[str]]
        評価の行を取り分けたモデルと, 新しいモデルの, 推論パッケージの識別子.
        新しいモデルが None なら学習の前とみなし, 残りの行も書いてもらう

    Returns
    ----------
    filled: Filled
        書いてもらった表

    Raises
    ----------
    Unwidened
        同じ行を決められないなどで入れられない場合
    StageError
        推論の段階が答えないか, 時間内に終わらない場合
    """
    # 測っている間に, 同じテーマの次の問いで行を取り分けていることがある
    await run_in_threadpool(
        store.clear_rows, stored.id, (WRITING_PREFIX, KEPT_PREFIX)
    )
    place = store.rows_place(stored.path.parent.name, WRITING_PREFIX)
    sent = {
        "evaluation": used.source,
        "evaluation_options": used.options,
        "source": data.source,
        "options": data.options,
        "learned_bundle": bundles[1],
        "directory": str(place),
    }
    stages = problems.owner.for_request(SET_ASIDE_SECONDS)
    try:
        body = mapping(
            await stages.post(
                "infer",
                f"/bundles/{bundles[0]}/widen-evaluation",
                {key: value for key, value in sent.items() if value},
                timeout=SET_ASIDE_SECONDS,
            )
        )
    except StageError as error:
        # 400 の文は, データの何が合わないかを人に伝える文. ただし失敗したのに
        # フォルダがあるときは, 使う人に直せることが無いので決まった文にする
        detail = text(error.detail)
        if error.status != 400:
            raise
        shown = detail and not place.exists()
        raise Unwidened(str(detail) if shown else UNFINISHED) from error

    total, counts = body.get("total"), counts_of(body)
    columns = [str(name) for name in body.get("columns") or []]
    if not isinstance(total, int):
        raise Unwidened(UNFINISHED)
    reason = text(body.get("reason"))
    if reason:
        raise Unwidened(reason, total, counts, columns)
    sides = {}
    for name in ("evaluation",) if bundles[1] else ("evaluation", "rest"):
        side = written_rows(body.get(name), place)
        if side is None:
            raise Unwidened(UNFINISHED)
        sides[name] = side
    filled = Filled(place, sides, total, counts, columns)

    return filled


async def widen_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    stored: StoredTheme,
    used: EvaluationData,
    data: EvaluationData,
    bundles: tuple[str, str],
) -> Widened:
    """
    学習した後に, 足した列の値を入れた評価の行を用意する関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    stored: StoredTheme
        テーマ
    used: EvaluationData
        評価に使う行の表
    data: EvaluationData
        次の問題のデータ
    bundles: tuple[str, str]
        評価の行を取り分けたモデルと, 新しいモデルの, 推論パッケージの識別子

    Returns
    ----------
    widened: Widened
        足した列の値を入れた評価の行

    Raises
    ----------
    Unwidened
        fill_columns と同じ場合と, 書いてもらった表を読めない場合
    StageError
        fill_columns と同じ場合
    """
    filled = await fill_columns(problems, store, stored, used, data, bundles)
    written = filled.sides["evaluation"]
    ((kept, _),) = await run_in_threadpool(
        keep_rows, filled.place, [Path(written.source)]
    )
    widened = Widened(
        EvaluationData(
            source=str(kept), loader=ROWS_LOADER, options=written.options
        ),
        filled.total - sum(filled.left_out.values()),
        filled.total,
        filled.left_out,
        filled.columns,
    )

    return widened


def keep_rows(place: Path, files: list[Path]) -> list[tuple[Path, str]]:
    """
    書いた表かフォルダを, 中身で決まる名前のフォルダに移す関数

    画面を開いたときと答えを確定するときに, それぞれ書いてもらう. 推論の段階は
    表の場所も見て同じ測定かを見分けるので, 中身が同じなら同じ場所にする

    Parameters
    ----------
    place: Path
        書いてもらったフォルダ
    files: list[Path]
        その中の表かフォルダ

    Returns
    ----------
    kept: list[tuple[Path, str]]
        移した後の表の場所と, data_digest の値 (files の順)

    Raises
    ----------
    Unwidened
        表を読めないか, 移せない場合
    """
    digests = [data_digest(str(file)) or "" for file in files]
    if "" in digests:
        raise Unwidened(UNFINISHED)
    name = (
        digests[0]
        if len(digests) == 1
        else hashlib.sha256("".join(digests).encode()).hexdigest()
    )
    folder = place.with_name(f"{KEPT_PREFIX}{name[:32]}")
    kept = [
        (folder / file.name, digest)
        for file, digest in zip(files, digests, strict=True)
    ]
    try:
        if all(data_digest(str(path)) == digest for path, digest in kept):
            shutil.rmtree(place, ignore_errors=True)
            # 使っている間は, 使われていないものとして消されないようにする
            folder.touch()
        else:
            shutil.rmtree(folder, ignore_errors=True)
            place.rename(folder)
    except OSError as error:
        shutil.rmtree(place, ignore_errors=True)
        raise Unwidened(UNFINISHED) from error

    return kept


def read_checked(data: EvaluationData, digest: str) -> Read:
    """
    記録したときのままの表を, 書かれている文字のまま読む関数

    Parameters
    ----------
    data: EvaluationData
        表
    digest: str
        記録したときの, 中身の値

    Returns
    ----------
    read: Read
        読んだ表

    Raises
    ----------
    ValueError
        表が消えたか替わっているか, 書かれている文字が分からない場合
    """
    if file_digest(data.source) != digest:
        raise ValueError("評価の表が替わっています。")
    read = read_data(data, ())
    if read.rows.texts.empty:
        raise ValueError("書かれている文字が分からない表です。")

    return read


def write_whole(
    first: Added, tables: Sequence[pd.DataFrame], target: Path
) -> EvaluationData:
    """
    外す前の評価の行の終わりに, 後から足した行を続けた CSV を書く関数

    元の表は書き直さず, 終わりに行を続けるだけにする. 読み方の設定が, 元の表のものの
    まま使える

    Parameters
    ----------
    first: Added
        列の値を入れられない行を外して, 行を足した記録
    tables: Sequence[pd.DataFrame]
        続ける行の, 書かれている文字の表. 元の表に無い列は書かない
    target: Path
        書く場所 (フォルダはもうあること)

    Returns
    ----------
    data: EvaluationData
        書いた表

    Raises
    ----------
    OSError
        書けない場合
    ValueError
        元の表を読めないか, 読み直すと書いた文字と違う場合
    """
    data = first.evaluation_data
    before = read_checked(data, first.evaluation_digest).rows.texts
    options = data.options or {}
    # 空の欄は, 空の文字と欠損のどちらで読まれても同じものとして扱う
    joined = pd.concat(
        [before, *(table.reindex(columns=before.columns) for table in tables)],
        ignore_index=True,
    )
    whole = joined.astype(object).fillna("")
    text = io.StringIO()
    writer = csv.writer(
        text, delimiter=str(options.get("sep") or ","), lineterminator="\n"
    )
    writer.writerows(whole.iloc[len(before) :].to_numpy().tolist())
    raw = Path(data.source).expanduser().read_bytes()
    ending = b"" if raw.endswith(b"\n") else b"\n"
    # 途中に続ける行には, 文字コードの印を付けない
    encoding = codecs.lookup(str(options.get("encoding") or "utf-8")).name
    added = text.getvalue().encode(encoding.removesuffix("-sig"))
    target.write_bytes(raw + ending + added)
    written = data.model_copy(update={"source": str(target)})
    after = read_data(written, ()).rows.texts
    if not after.astype(object).fillna("").equals(whole):
        raise ValueError("書いた表を読み直すと, 元の文字と違います。")

    return written


def lost_rows(since: Sequence[Added], place: Path) -> Lost:
    """
    行を足す前に外した行の数と, 外す前の行をつないだ表を用意する関数

    Parameters
    ----------
    since: Sequence[Added]
        since_lost の値 (空でないもの)
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    lost: Lost
        外した行
    """
    counts = Counter[str]()
    for item in since:
        counts.update(item.lost)
    left_out, columns = dict(counts), list[str]()
    first = since[0]
    try:
        old = read_data(first.evaluation_data, ()).names
        reads = [read_checked(item.data, item.digest) for item in since]
        names = dict.fromkeys(name for read in reads for name in read.names)
        columns = [name for name in names if name not in old]
        tables = [
            read.rows.texts.tail(item.added_rows)
            for read, item in zip(reads, since, strict=True)
        ]
        place.mkdir(parents=True)
        whole = write_whole(first, tables, place / "evaluation.csv")
        ((kept, _),) = keep_rows(place, [Path(whole.source)])
    except (LookupError, OSError, ValueError, Unwidened) as error:
        LOGGER.warning("外す前の評価の行をつなげません: %s", error)
        shutil.rmtree(place, ignore_errors=True)
        return Lost(left_out, columns, None)
    data = whole.model_copy(update={"source": str(kept)})

    return Lost(left_out, columns, data)
