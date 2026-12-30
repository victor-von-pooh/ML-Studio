"""
テーマの評価に使う行を, 次の問いの問題のデータから除くモジュール

問いごとに測るものを替えられるので, 1 つのテーマに, 行を取り分けた評価がいくつもある
ことがある. 次の問いの評価に使う行だけを除くと, ほかの評価に使う行がその問題の学習に
入り, 前の評価に戻ったときに, 学習に使った行で測ることになる. 一度評価に取り分けた行
は, どの順で評価を行き来しても, 後の問題には渡さない

取り分けたときと同じデータなら, 取り分けた残りの行をそのまま渡す. 間の問いで列を足し
てから取り分けたときや, 1 つの問いから 2 つの評価に分かれたときは, 残りの行の表をたど
るだけでは分からないので, 行かファイルの中身で見分けて除く

除けなくても, 次の問いへ進むことは止めない. 除けなかった理由を問いに残す
"""

import logging
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, Optional

from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts
from ml_studio.theme_columns import WRITING_PREFIX, ProblemRows, problem_rows
from ml_studio.theme_folders import folder_contents, is_folder, is_root_table
from ml_studio.theme_models import made_model
from ml_studio.theme_numbers import held_places, write_kept
from ml_studio.theme_pairs import (
    REST_ENDING,
    data_items,
    image_contents,
    pair_name,
    pair_of,
    place_data,
    read_problem,
    repeated_place,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    MAX_TEXT_CHARS,
    Evaluation,
    EvaluationData,
    Passed,
    Question,
    Separated,
    SetAside,
    Theme,
    included_digests,
    same_reading,
)
from ml_studio.theme_rows import (
    PARTED,
    ROWS_LOADER,
    UNFINISHED,
    Handed,
    Unmatched,
    data_digest,
    problem_data,
    problem_file,
    take_rows,
    why_text,
)
from ml_studio.theme_store import StoredTheme, ThemeStore, open_theme
from ml_studio.theme_units import ROWS, data_unit, evaluation_unit, worded

LOGGER = logging.getLogger(__name__)

# 除いた後に残す行の数の下限. 学習, 検証, テストに 8:1:1 で分けても, どれも空になら
# ない数
MIN_REST = 10

# 除けないか, 除けたと言い切れない理由の文. 初めの {} は評価の呼び名 (named の値)
LOST_HELD = "{}に使う行のファイルが、消えたか変わっているので、この問題のデータから除けません。"
UNKNOWN_HELD = "{}に使う行が、この問題のデータに入っているかを見分けられないので、除けません。"
FEW_LEFT = "{}に使う行を除くと、残りが {} 行になって学習できないので、除いていません。"
UNSURE_HELD = (
    "{}に使う行のうち最大 {} 行は、値が変わってこの問題のデータに残っているかもしれませ"
    "んが、見分けられません。"
)
UNREAD_HELD = (
    "前の問題のデータを読めないので、前の評価に使う行が入っているかを確かめられません"
    "でした。"
)
UNTAKEN = "{}に使う行を取り分けられなかったので、この問題のデータから除けませんでした。"
# 問いの評価に使う行を推論の段階が分けられず, ほかの評価に使う行だけを除いたときの文. 除
# けない理由を続ける
KEPT_HELD = "{}に使う {} 行は、除けずに、この問題のデータに残っています。"
# 後から行を足した評価の呼び名に添える言葉
ADDED_NAME = "（後から足した分を含む）"
# どの理由にも続ける, 除けないと困ること
LEFT_IN = "評価に使う行が入ったまま学習したモデルは、その評価では正しく比べられません。"


# 除けないことを表すエラー. words は理由の文, found は, 評価に使う行と同じ行が見つか
# ったか (見つからないか, 見分けられなければ False)
class Undropped(Exception):
    def __init__(self, words: str, found: bool = False):
        super().__init__(words)
        self.words = words
        self.found = found


# 行を除いた後のデータ. rest は残りの行の数, dropped は除いた行の数 (others は, そのう
# ち取り分けたときに評価にも残りの行にも入れなかった行の数). made は, ここで書いたファ
# イルか (取り分けたときの残りの行をそのまま使うなら False). unsure は, 値が変わって残
# っているかもしれない, 評価に使う行の数. 除く行が無ければ, dropped が 0 で, rows は
# 渡したもの
class Cleared(NamedTuple):
    rows: ProblemRows
    rest: int
    dropped: int
    made: bool = False
    others: int = 0
    unsure: int = 0


def named(item: Evaluation) -> str:
    """
    評価を, 文の中での呼び名にする関数

    Parameters
    ----------
    item: Evaluation
        評価

    Returns
    ----------
    name: str
        「評価「名前」」. 決まった名前の付け方 (「解約の引き止め」の評価) のように, 名前
        にもうかぎがあれば, 重ならないように名前のまま. 後から行を足した評価は, 元の評価
        と名前が同じなので, 足したことを添える
    """
    name = item.name if "「" in item.name else f"評価「{item.name}」"
    if item.added:
        name = f"{name}{ADDED_NAME}"

    return name


def left_text(reasons: list[str], unit: str) -> str:
    """
    ほかの評価に使う行を除けない理由と, 困ることを, 1 つの文にする関数

    Parameters
    ----------
    reasons: list[str]
        除けない理由 (1 つはあるもの)
    unit: str
        データの数え方

    Returns
    ----------
    words: str
        MAX_TEXT_CHARS 字までの文. 長ければ理由の終わりを切る
    """
    ending = worded(LEFT_IN, unit)
    words = "".join(reasons)[: MAX_TEXT_CHARS - len(ending)] + ending

    return words


def unsaid(reasons: Sequence[str], said: Optional[str]) -> list[str]:
    """
    除けない理由から, もう書いてあるものを除く関数

    Parameters
    ----------
    reasons: Sequence[str]
        除けない理由
    said: Optional[str]
        問いの記録に残した文 (passed の left). 無ければ None

    Returns
    ----------
    left: list[str]
        同じ文が said に無い理由. 数だけが違うか, 長くて終わりを切ってあれば, 同じ文では
        ないので残す
    """
    # 評価の名前の途中から一致した別の文と取り違えないように, 文の始まりからだけ見る
    text = f"。{said or ''}"
    left = [reason for reason in reasons if f"。{reason}" not in text]

    return left


def is_clear(theme: Theme, made: SetAside, digest: str) -> bool:
    """
    データに, 評価に使う行が入っていないことを, 記録だけで言えるかを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    made: SetAside
        評価に使う行を取り分けた記録
    digest: str
        データの data_digest の値

    Returns
    ----------
    clear: bool
        その行を除いた残りの行か, そこからさらに取り分けた残りの行なら True. 記録だけ
        では分からなければ False
    """
    before = {
        item.set_aside.rest_digest: item.set_aside.original_digest
        for item in theme.evaluations
        if item.set_aside is not None
    }
    apart = {made.rest_digest} | {
        item.separated.rest_digest
        for item in theme.questions
        if item.separated is not None
        and item.separated.set_aside_digest == made.evaluation_digest
    }
    seen: set[str] = set()
    now: Optional[str] = digest
    while now is not None and now not in seen:
        if now in apart:
            return True
        seen.add(now)
        now = before.get(now)

    return False


def held_evaluations(
    theme: Theme, evaluation: Optional[Evaluation]
) -> list[Evaluation]:
    """
    行を取り分けた評価のうち, 問いの評価のほかのものを集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation: Optional[Evaluation]
        問いの評価. まだ決まっていなければ None

    Returns
    ----------
    held: list[Evaluation]
        新しい順の評価. 同じ行を使う評価は 1 つだけにし, 後から行を足した評価があれば,
        その行に全て入っている元の評価は入れない. 問いの評価に行を足した評価は, 足した
        行が問いの評価に無いので入れる
    """
    seen = set(included_digests(evaluation)) if evaluation else set()
    for item in theme.evaluations:
        if item.set_aside is not None:
            own = {item.set_aside.evaluation_digest}
            seen |= included_digests(item) - own
    held = []
    for item in reversed(theme.evaluations):
        made = item.set_aside
        if made is None or item.data is None:
            continue
        if made.evaluation_digest not in seen:
            seen.add(made.evaluation_digest)
            held.append(item)

    return held


def every_evaluation(theme: Theme) -> list[Evaluation]:
    """
    テーマの評価のうち, 使う行の表かフォルダのあるものを全て集める関数

    前の問題から引き継がないデータは, 人が用意した評価のデータと同じこともあるので, 取
    り分けた記録の無い評価も入れる

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    held: list[Evaluation]
        行を取り分けた評価 (held_evaluations の値) と, 人が用意した表かフォルダを使う評
        価. 方策を動かす評価のデータは環境なので入れない
    """
    own = [
        item
        for item in theme.evaluations
        if item.set_aside is None
        and item.data is not None
        and not item.runs_policies()
    ]
    held = [*held_evaluations(theme, None), *own]

    return held


def drop_folder(
    rows: ProblemRows, used: EvaluationData, place: Path
) -> Optional[Cleared]:
    """
    フォルダのデータから, 評価に使うファイルと同じ中身のファイルを全て除く関数

    Parameters
    ----------
    rows: ProblemRows
        データ
    used: EvaluationData
        取り分けた評価に使うデータ
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    cleared: Optional[Cleared]
        除いた後のデータ. 入っていなければ None. 残るものが MIN_REST より少なければ,
        書かずに数だけを返す

    Raises
    ----------
    OSError
        読めないか, 書けない場合
    ValueError
        直下に表のあるフォルダで, 表の行を分けられない場合と, 同じフォルダを 2 度指す
        リンクがある場合と, 画像と領域の組を作れない場合
    """
    data, held, pair = rows.data, data_items(used), pair_of(rows.data)
    contents = (
        image_contents(pair.images)
        if pair
        else folder_contents(Path(data.source).expanduser())
    )
    digests = list(contents.values())
    if not held.intersection(digests):
        return None
    # (組のフォルダの直下の表は, 学習に使わないので読まない)
    if pair is None and any(map(is_root_table, contents)):
        raise ValueError("直下の表の行を分けられません。")
    repeated = repeated_place(data)
    if repeated is not None:
        # (片方の名前だけを置くと, もう片方のクラスが消える)
        raise ValueError(f"同じフォルダを 2 度指しています: {repeated}")
    inside = [digest in held for digest in digests]
    dropped, left = sum(inside), len(inside) - sum(inside)
    if left < MIN_REST:
        return Cleared(rows, left, dropped)
    name = pair_name(data).removesuffix(REST_ENDING)
    target = place / f"{name}{REST_ENDING}"
    placed = place_data(data, target, held)
    rest = EvaluationData(
        source=str(target), loader=data.loader, options=placed.options
    )
    digest = data_digest(rest.source, rest.options) or ""
    cleared = Cleared(
        ProblemRows(rest, digest, rows.targets), placed.items, dropped, True
    )

    return cleared


def drop_table(
    rows: ProblemRows,
    used: EvaluationData,
    made: Optional[SetAside],
    place: Path,
) -> Optional[Cleared]:
    """
    表のデータから, 評価に使う行と同じ行を全て除く関数

    Parameters
    ----------
    rows: ProblemRows
        データ
    used: EvaluationData
        評価に使う行の表
    made: Optional[SetAside]
        取り分けた記録. 人が用意した表を評価に使っていれば None
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    cleared: Optional[Cleared]
        除いた後のデータ. 入っていないと言い切れれば None. 除く行が無いか, 残る行が
        MIN_REST より少なければ, 書かずに数だけを返す

    Raises
    ----------
    OSError
        書けない場合
    ValueError
        表として読めないか, 同じ行かを決められないか, 書いてある文字のまま書けない場合
    """
    held, unsure = held_places(rows.data, used, made, rows.targets)
    dropped = int(held.sum())
    if not dropped and not unsure:
        return None
    left = len(held) - dropped
    if not dropped or left < MIN_REST:
        return Cleared(rows, left, dropped, unsure=unsure)
    place.mkdir(parents=True)
    written = write_kept(rows.data, ~held, place / "rest.csv")
    if written is None:
        raise ValueError("書いてある文字のまま行を取り出せません。")
    rest = EvaluationData(
        source=written.source, loader=ROWS_LOADER, options=written.options
    )
    digest = data_digest(rest.source, rest.options) or ""
    cleared = Cleared(
        ProblemRows(rest, digest, rows.targets),
        left,
        dropped,
        True,
        unsure=unsure,
    )

    return cleared


def drop_rows(
    rows: ProblemRows, item: Evaluation, made: Optional[SetAside], place: Path
) -> Optional[Cleared]:
    """
    データから, 1 つの評価に使う行を全て除く関数

    Parameters
    ----------
    rows: ProblemRows
        データ
    item: Evaluation
        評価
    made: Optional[SetAside]
        行を取り分けた記録. 人が用意した表かフォルダを評価に使っていれば None
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    cleared: Optional[Cleared]
        除いた後のデータ. 入っていないと言い切れれば None

    Raises
    ----------
    Undropped
        除けないか, 除くと学習に使える行が残らない場合
    """
    used, name, unit = item.data, named(item), evaluation_unit(item)
    if used is None:
        return None
    cleared = None
    if (
        made is not None
        and rows.digest == made.original_digest
        and same_reading(rows.data, made.original)
        and data_digest(made.rest.source, made.rest.options)
        == made.rest_digest
    ):
        cleared = Cleared(
            ProblemRows(made.rest, made.rest_digest, rows.targets),
            made.rest_rows,
            made.split_rows() + made.excluded_rows,
            others=made.excluded_rows,
        )
    else:
        # 評価のフォルダは消えていることがあるので, 数え方でも見分ける
        folders = [
            is_folder(rows.data.source),
            is_folder(used.source) or unit != ROWS,
        ]
        digest = data_digest(used.source, used.options)
        # 人が用意したデータは, 消えていると, 表とフォルダのどちらだったか分からない
        known = made is not None or digest is not None
        if folders[0] != folders[1] and known:
            # 表とフォルダに, 同じ件は無い
            return None
        if digest is None or (
            made is not None and digest != made.evaluation_digest
        ):
            raise Undropped(worded(LOST_HELD, unit).format(name))
        try:
            cleared = (
                drop_folder(rows, used, place)
                if folders[0]
                else drop_table(rows, used, made, place)
            )
        except Exception as error:
            # (壊れた Excel など, 読む道具ごとに違う例外が出る)
            LOGGER.warning("評価に使う行を除けません: %s", error)
            shutil.rmtree(place, ignore_errors=True)
            words = worded(UNKNOWN_HELD, unit).format(name)
            raise Undropped(words) from error
    if cleared is not None and cleared.dropped and cleared.rest < MIN_REST:
        shutil.rmtree(place, ignore_errors=True)
        words = worded(FEW_LEFT, unit).format(name, f"{cleared.rest:,}")
        raise Undropped(words, True)

    return cleared


async def hold_source(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
) -> tuple[StoredTheme, Optional[str]]:
    """
    別のものを測る問いへ進む前に, 元の問題の問いの評価に使う行を取り分ける関数

    同じ評価で次へ進むときは, 問いの評価の行として取り分ける (pick_rows). 取り分けない
    まま別の評価へ進むと, 後で元の評価に戻ったときに, 間の問題がその行で学習している

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    found: StoredTheme
        今のテーマ
    question: Question
        まだ問題の無い, 次の問い
    source: str
        引き継ぐ元の問題の識別子

    Returns
    ----------
    held: tuple[StoredTheme, Optional[str]]
        取り分けた後のテーマと, 取り分けられなかった理由. 取り分けるものが無いか, 取り
        分けられれば理由は None

    Raises
    ----------
    ThemeError
        テーマを保存できない場合
    """
    theme = open_theme(found, None)
    asked = next(
        (item for item in theme.questions if item.problem == source), None
    )
    used = theme.evaluation(asked.evaluation) if asked else None
    if (
        asked is None
        or used is None
        or used.id == question.evaluation
        or used.set_aside is not None
        or used.data is None
        or used.method != "fixed"
        # モデルの無い答えには, 後で比べる相手が無い
        or made_model(asked) is None
    ):
        return found, None
    stages = problems.owner.for_request(problems.seconds)
    try:
        try:
            view = await read_problem(stages, source)
        except StageError as error:
            raise Unmatched(UNFINISHED) from error
        if dicts(view.get("parts")):
            raise Unmatched(PARTED)
        data, place = problem_data(view), problem_file(view)
        options = data.options if data else None
        digest = (
            await run_in_threadpool(data_digest, place, options)
            if place
            else None
        )
        await take_rows(problems, store, found, used, source, data, digest)
    except Unmatched as error:
        unit = data_unit(used.data)
        words = worded(UNTAKEN, unit).format(named(used))
        return found, f"{words}{why_text(error.why, unit)}"
    taken = await run_in_threadpool(store.read, found.id)

    return taken, None


def kept_record(
    evaluation: Optional[Evaluation], handed: Handed, cleared: Cleared
) -> Optional[Separated]:
    """
    ほかの評価に使う行も除いて渡したデータを, 問いの評価の残りの行として残す記録を作る
    関数

    取り分けたときの残りの行とは中身が違うので, 残さないと, 問題のデータが後で替わった
    ものと見分けられない

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        問いの評価. まだ決まっていなければ None
    handed: Handed
        問いの評価に使う行だけを除いたときの, 渡すデータと記録
    cleared: Cleared
        ほかの評価に使う行も除いたデータ

    Returns
    ----------
    record: Optional[Separated]
        問いに残す記録. 問いの評価に使う行を除いて渡すのでなければ None
    """
    made = evaluation.set_aside if evaluation else None
    if (
        evaluation is None
        or evaluation.data is None
        or made is None
        or handed.passed is None
        or handed.passed.evaluation_digest is None
    ):
        return None
    record = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=evaluation.data,
        evaluation_digest=made.evaluation_digest,
        rest=cleared.rows.data,
        rest_digest=cleared.rows.digest,
        rest_rows=cleared.rest,
    )
    if handed.separated is not None:
        # 足した列の値を入れた評価の行は, そのまま使える
        names = ("rest", "rest_digest", "rest_rows")
        rest = {name: getattr(record, name) for name in names}
        record = handed.separated.model_copy(update=rest)

    return record


def told_passed(
    passed: Optional[Passed],
    rows: Optional[ProblemRows],
    cleared: Optional[Cleared],
    left: Optional[str],
) -> Optional[Passed]:
    """
    渡したデータの記録に, ほかの評価に使う行のことを足す関数

    Parameters
    ----------
    passed: Optional[Passed]
        問いの評価に使う行の記録. 無ければ None
    rows: Optional[ProblemRows]
        渡すデータ. 読んでいなければ None
    cleared: Optional[Cleared]
        ほかの評価に使う行を除いた後のデータ (rows と同じもの). 除いていなければ None
    left: Optional[str]
        除けなかった理由の文 (left_text の値). 無ければ None

    Returns
    ----------
    told: Optional[Passed]
        足した記録. 渡した記録が無く, 足すことも無ければ None
    """
    if passed is None and cleared is None and left is None:
        return None
    changed: dict[str, object] = {"rest_digest": rows.digest if rows else None}
    if left is not None:
        changed["left"] = left
    if cleared is not None:
        changed["dropped_rows"] = cleared.dropped or None
        if passed is not None and passed.evaluation_digest is not None:
            changed["rest_rows"] = cleared.rest
    told = (passed or Passed()).model_copy(update=changed)

    return told


async def clear_held(
    store: ThemeStore,
    theme: Theme,
    held: list[Evaluation],
    rows: ProblemRows,
    cleared: Optional[Cleared] = None,
    doubts: Optional[list[str]] = None,
    strict: bool = False,
) -> tuple[Optional[Cleared], list[str]]:
    """
    データから, 渡した評価に使う行を全て除く関数

    Parameters
    ----------
    store: ThemeStore
        テーマの記録
    theme: Theme
        テーマ
    held: list[Evaluation]
        評価 (held_evaluations か every_evaluation の値)
    rows: ProblemRows
        データ
    cleared: Optional[Cleared] = None
        rows から, 別の評価に使う行を先に除いてあれば, その後のデータ
    doubts: Optional[list[str]] = None
        渡せば, 同じ行が見つかったのではなく, 入っているかを見分けられないだけの理由を,
        返す代わりにここへ足す
    strict: bool = False
        除けない評価が 1 つでもあれば, 理由を返す代わりに止めるか

    Returns
    ----------
    found: tuple[Optional[Cleared], list[str]]
        除いた後のデータ (除く行が無ければ, 渡した cleared. dropped と others は全ての評
        価の合計) と, 除けなかったか, 除けたと言い切れない理由

    Raises
    ----------
    Undropped
        strict で, 除けない評価がある場合. 途中まで書いた残りの行は消す
    """
    rows = cleared.rows if cleared else rows
    reasons: list[str] = []
    doubts = reasons if doubts is None else doubts
    while True:
        # そこから取り分けたと分かる評価を先に除く. 残りの行の表を続けてたどれるので,
        # 行を見比べずに済む
        held = sorted(
            (
                item
                for item in held
                if item.set_aside is None
                or not is_clear(theme, item.set_aside, rows.digest)
            ),
            key=lambda item: (
                item.set_aside is None
                or item.set_aside.original_digest != rows.digest
            ),
        )
        if not held:
            break
        item, *held = held
        place = store.rows_place(theme.id, WRITING_PREFIX)
        try:
            taken = await run_in_threadpool(
                drop_rows, rows, item, item.set_aside, place
            )
        except Undropped as error:
            if strict:
                if cleared is not None:
                    await run_in_threadpool(drop_written, cleared)
                raise
            (reasons if error.found else doubts).append(error.words)
            continue
        if taken is None:
            continue
        if taken.unsure:
            words = worded(UNSURE_HELD, data_unit(item.data))
            doubts.append(words.format(named(item), f"{taken.unsure:,}"))
        if not taken.dropped:
            continue
        if cleared is not None:
            taken = taken._replace(
                dropped=cleared.dropped + taken.dropped,
                others=cleared.others + taken.others,
            )
            await run_in_threadpool(drop_written, cleared)
        cleared, rows = taken, taken.rows

    return cleared, reasons


def drop_written(cleared: Cleared) -> None:
    """
    書いた残りの行のうち, もう使わないものを消す関数

    Parameters
    ----------
    cleared: Cleared
        行を除いた後のデータ. 取り分けたときの残りの行をそのまま使うものなら, 記録に残
        る表なので消さない

    Returns
    ----------
    None
    """
    if cleared.made:
        place = Path(cleared.rows.data.source).parent
        shutil.rmtree(place, ignore_errors=True)


async def without_held(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
    handed: Handed,
    left: Optional[str] = None,
) -> Handed:
    """
    渡すデータに, テーマのほかの評価に使う行が入っていれば, 全て除く関数

    問いの評価に使う行を除いて渡せないときは, その行も中身で見分けて除く. この問いでは
    比べられなくても, 丸ごと渡すと, 後の問いで同じ評価に戻ったときに, この問題のモデル
    がその行で学習している

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    found: StoredTheme
        今のテーマ
    question: Question
        まだ問題の無い, 次の問い
    source: str
        引き継ぐ元の問題の識別子
    handed: Handed
        問いの評価に使う行だけを除いたか, 除けなかったときの, 渡すデータと記録
    left: Optional[str] = None
        元の問題の評価に使う行を取り分けられなかった理由 (hold_source の値)

    Returns
    ----------
    handed: Handed
        除いたデータと, 除いた行の数と, 除けなかった理由を足した記録
    """
    theme = open_theme(found, None)
    evaluation = theme.evaluation(question.evaluation)
    lost = handed.passed is not None and handed.passed.reason is not None
    held = held_evaluations(theme, None if lost else evaluation)
    asked = next(
        (item for item in theme.questions if item.problem == source), None
    )
    used = theme.evaluation(asked.evaluation) if asked else None
    unit = data_unit(held[0].data) if held else evaluation_unit(used)
    reasons = [left] if left else []
    if not held:
        told = left_text(reasons, unit) if reasons else None
        return handed._replace(
            passed=told_passed(handed.passed, None, None, told)
        )
    rows = await problem_rows(problems, source)
    if rows is not None and handed.data is not None:
        data = handed.data
        digest = await run_in_threadpool(
            data_digest, data.source, data.options
        )
        rows = ProblemRows(data, digest, rows.targets) if digest else None
    if rows is None:
        if not lost:
            reasons.append(worded(UNREAD_HELD, unit))
        told = left_text(reasons, unit) if reasons else None
        return handed._replace(
            passed=told_passed(handed.passed, None, None, told)
        )

    cleared, undropped = await clear_held(store, theme, held, rows)
    reasons.extend(undropped)
    told = left_text(reasons, unit) if reasons else None
    rows = cleared.rows if cleared else rows
    passed = told_passed(handed.passed, rows, cleared, told)
    if cleared is None:
        return handed._replace(passed=passed)
    record = kept_record(evaluation, handed, cleared)
    if record is not None and cleared.made:
        # 記録に残す表は, 消されないフォルダに移す
        cleared = await run_in_threadpool(
            settle_rest, cleared, store.rows_place(theme.id)
        )
        record = record.model_copy(update={"rest": cleared.rows.data})

    return Handed(cleared.rows.data, passed, record)


def settle_rest(cleared: Cleared, place: Path) -> Cleared:
    """
    書いた残りの行を, 記録に残す間は消されないフォルダに移す関数

    Parameters
    ----------
    cleared: Cleared
        書いた残りの行
    place: Path
        移す先のフォルダ (まだ無いもの)

    Returns
    ----------
    settled: Cleared
        場所を替えたもの. 移せなければ, 渡したもの (次の問題は, 渡すときに写すので作れ
        る. 記録の表が後で消えても, 中身の値で見分けられる)
    """
    data = cleared.rows.data
    path = Path(data.source)
    try:
        path.parent.rename(place)
    except OSError as error:
        LOGGER.warning("残りの行を移せません: %s", error)
        return cleared
    moved = data.model_copy(update={"source": str(place / path.name)})
    settled = cleared._replace(rows=cleared.rows._replace(data=moved))

    return settled
