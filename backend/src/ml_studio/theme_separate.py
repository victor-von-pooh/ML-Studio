"""
次の問題のデータに評価に使う行が入っていないかを確かめ, 入っていれば, 除いた残りの
行に替えるモジュール

列を足した表を書き出し直すと, 評価に使う行も入っていることが多い. そのまま学習する
と, その行では前のモデルと比べられなくなる. 学習の前に気付けるように, 問題のデータ
が替わっていたら, 推論の段階に行を分けてもらって, 入っている行の数を知らせる
"""

import asyncio
import json
import logging
import shutil
from collections import defaultdict
from contextlib import suppress
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_inference.evaluation import table_data
from ml_inference.set_aside import plain_options
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError
from ml_studio.theme_columns import (
    Unwidened,
    fill_columns,
    is_rest,
    is_separated,
    keep_rows,
    problem_rows,
)
from ml_studio.theme_drafts import mapping, read_settings
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    EvaluationData,
    Passed,
    Question,
    Separated,
    SetAside,
    Theme,
)
from ml_studio.theme_results import used_evaluation
from ml_studio.theme_rows import (
    REPLACED,
    ROWS_LOADER,
    SET_ASIDE_SECONDS,
    Handed,
    Unmatched,
    pick_rows,
    used_bundle,
    whole,
)
from ml_studio.theme_store import (
    StoredTheme,
    ThemeError,
    ThemeStore,
    open_theme,
)

LOGGER = logging.getLogger(__name__)

# 使えるデータの列の問い. データを入れ直すと, 表の全ての列で答え直される
COLUMNS_QUESTION = "information.columns"

# 評価に使う行のうち, 問題のデータに同じ行が無いものの理由 (正解だけが違う行を含
# む)
ABSENT = ("corrected", "missing")

# データを替えられないときの文
NOTHING_HELD = "この問題のデータに、評価用の行は入っていません。画面を開き直してください。"
NOT_SEPARATED = (
    "評価用の行を除いたデータに替えられませんでした。ディスクの空きを確かめて"
    "から、もう一度押してください。"
)
# データは替えたのに, 使えるデータの列の答えを戻せなかったときの文
COLUMNS_RESET = (
    "評価用の行は除きましたが、使わないと決めていた列が、使う列に戻っています。"
    "問題の設定の「使えるデータの列はどれですか」で、使う列を選び直してから"
    "学習してください。"
)


# 問題のデータを, 評価に使う行と残りの行に分けた結果. total は初めに取り分けた評価
# に使う行の数, held はそのうち問題のデータに入っている行の数, columns は足した列の
# 名前, others は一緒に除くほかの行の数. 分けられなければ separated は None で,
# reason に理由
class Found(NamedTuple):
    separated: Optional[Separated]
    total: int
    held: int
    columns: list[str]
    reason: Optional[str] = None
    others: int = 0


# 評価に使う行を取り分けた問い. used は取り分けた行の表, made は取り分けた記録
class Asked(NamedTuple):
    stored: StoredTheme
    question: Question
    used: EvaluationData
    made: SetAside


def held_view(found: Optional[Found]) -> dict[str, Any]:
    """
    問題のデータに入っている評価に使う行を, 画面に返す形にする関数

    Parameters
    ----------
    found: Optional[Found]
        分けた結果. 調べるものが無ければ None

    Returns
    ----------
    view: dict[str, Any]
        rows (除ける行の数. 無ければ 0), total (初めに取り分けた行の数),
        others (一緒に除くほかの行の数), rest_rows (除いた後の行の数), columns
        (足した列の名前), reason (足した列があるのに, 評価に使う行に値を入れら
        れない理由)
    """
    if found is None or found.separated is None:
        # 列を足していないなら, 取り分けたままの行で測れるので知らせない
        reason = found.reason if found and found.columns else None
        return {
            "rows": 0,
            "total": found.total if found else 0,
            "others": 0,
            "rest_rows": 0,
            "columns": found.columns if found else [],
            "reason": reason,
        }
    view = {
        "rows": found.held,
        "total": found.total,
        "others": found.others,
        "rest_rows": found.separated.rest_rows,
        "columns": found.columns,
        "reason": None,
    }

    return view


def count_others(data: EvaluationData, kept: int) -> int:
    """
    問題のデータから, 評価に使う行と一緒に除くほかの行を数える関数

    会員ごとにまとめて分けたデータでは, 評価に使う行と同じ会員の行も, 学習に使う
    と評価が正しくなくなるので, 推論の段階が残りの行に入れない

    Parameters
    ----------
    data: EvaluationData
        問題のデータ
    kept: int
        評価に使う行と, 残りの行の数の合計

    Returns
    ----------
    others: int
        行の数. 数えられなければ 0
    """
    options = plain_options(data.options or {})
    try:
        rows = len(table_data(Path(data.source), options).frame)
    except ValueError:
        return 0
    others = max(rows - kept, 0)

    return others


async def split_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    stored: StoredTheme,
    made: SetAside,
    used: EvaluationData,
    data: EvaluationData,
) -> Found:
    """
    推論の段階に, 問題のデータを評価に使う行と残りの行に分けてもらう関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    stored: StoredTheme
        テーマ
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    data: EvaluationData
        問題のデータ

    Returns
    ----------
    found: Found
        分けた結果

    Raises
    ----------
    Unmatched
        行を取り分けたモデルが残っていない場合
    StageError
        推論の段階が答えないか, 時間内に終わらない場合
    """
    theme = open_theme(stored, None)
    bundle = await used_bundle(problems, theme, made.problem)
    try:
        filled = await fill_columns(
            problems, store, stored, used, data, (bundle, None)
        )
        written = [filled.sides["evaluation"], filled.sides["rest"]]
        files = [Path(side.source) for side in written]
        kept = await run_in_threadpool(keep_rows, filled.place, files)
    except Unwidened as error:
        absent = sum(error.left_out.get(key, 0) for key in ABSENT)
        held = error.total - absent
        return Found(None, error.total, held, error.columns, error.reason)
    evaluation, rest = [
        EvaluationData(
            source=str(path), loader=ROWS_LOADER, options=side.options
        )
        for side, (path, _) in zip(written, kept, strict=True)
    ]
    counts = {key: count for key, count in filled.left_out.items() if count}
    # 問題のデータに同じ行が無いか, 正解が違う行は, 除かずに残る
    held = filled.total - sum(counts.get(key, 0) for key in ABSENT)
    record = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=evaluation,
        evaluation_digest=kept[0][1],
        rest=rest,
        rest_digest=kept[1][1],
        rest_rows=written[1].rows,
        left_out=counts,
        columns=filled.columns,
    )
    others = await run_in_threadpool(
        count_others, data, held + written[1].rows
    )
    found = Found(record, filled.total, held, filled.columns, others=others)

    return found


def passed_record(record: Separated, held: int) -> Passed:
    """
    評価に使う行を除いて渡したことの記録を作る関数

    Parameters
    ----------
    record: Separated
        除き直した記録
    held: int
        除いた評価に使う行の数

    Returns
    ----------
    passed: Passed
        除いた行と残りの行の数
    """
    passed = Passed(
        evaluation_digest=record.set_aside_digest,
        evaluation_rows=held,
        rest_rows=record.rest_rows,
        excluded_rows=0,
    )

    return passed


def settle_rows(record: Separated, place: Path) -> Separated:
    """
    分けた 2 つの表を, 記録に残す間は消されないフォルダに移す関数

    Parameters
    ----------
    record: Separated
        分けた記録
    place: Path
        移す先のフォルダ (まだ無いもの)

    Returns
    ----------
    settled: Separated
        表の場所を移した先に替えた記録

    Raises
    ----------
    ThemeError
        移せない場合は 500
    """
    evaluation, rest = [
        side.model_copy(update={"source": str(place / Path(side.source).name)})
        for side in (record.evaluation, record.rest)
    ]
    try:
        Path(record.rest.source).parent.rename(place)
    except OSError as error:
        LOGGER.warning("分けた表を移せません: %s", error)
        raise ThemeError(500, NOT_SEPARATED) from error
    settled = record.model_copy(
        update={"evaluation": evaluation, "rest": rest}
    )

    return settled


async def replace_data(
    problems: ThemeProblems, problem: str, rest: EvaluationData
) -> None:
    """
    問題のデータを, 評価に使う行を除いた残りの行に替える関数

    データを入れ直すと, 使えるデータの列の答えが表の全ての列に戻る. 列は変わらない
    ので, 前の答えに戻す. データを替えた後なので, 1 度断られてももう一度送る

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    rest: EvaluationData
        残りの行の表

    Returns
    ----------
    None

    Raises
    ----------
    StageError
        問題の設定の段階が答えないか, 断った場合
    ThemeError
        データは替えたのに, 前の答えに戻せない場合は 502
    """
    stages = problems.owner.for_request(SET_ASIDE_SECONDS)
    path = f"/problems/{problem}"
    before = read_settings(mapping(await stages.get("problem", path)))
    sent = {"path": rest.source, "options": rest.options}
    after = read_settings(
        mapping(
            await stages.post(
                "problem", f"{path}/data", sent, timeout=SET_ASIDE_SECONDS
            )
        )
    )
    columns = before.answers.get(COLUMNS_QUESTION)
    if columns and columns != after.answers.get(COLUMNS_QUESTION):
        answer = {"id": COLUMNS_QUESTION, "value": columns}
        for _ in range(2):
            with suppress(StageError):
                await stages.put("problem", f"{path}/answers", answer)
                return
        raise ThemeError(502, COLUMNS_RESET)


# 問題のデータに入っている評価に使う行を調べて, 除くもの
class Separating:
    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store
        # 問題の識別子から, 調べたもの (取り分けた行と問題のデータの中身と読み
        # 方) と結果. 大きな表では時間がかかるので, 画面を移るたびには調べない
        self.known: dict[str, tuple[tuple[str, ...], Found]] = {}
        self.looking: defaultdict[str, asyncio.Lock] = defaultdict(
            asyncio.Lock
        )

    async def asked(self, problem: str) -> Optional[Asked]:
        """
        問題の付いた, 評価に使う行を取り分けた問いを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        asked: Optional[Asked]
            問題の付いた問い. 付いていないか, 問いの評価が行を取り分けたもの
            でないか, この問題のデータから取り分けたものなら None
        """
        attached = await run_in_threadpool(self.store.attached, problem)
        evaluation = used_evaluation(*attached) if attached else None
        if attached is None or evaluation is None:
            return None
        used, made = evaluation.data, evaluation.set_aside
        # 取り分けた元の問題のデータに評価に使う行が入っているのは当たり前
        if used is None or made is None or made.problem == problem:
            return None
        asked = Asked(*attached, used, made)

        return asked

    async def look(self, problem: str) -> Optional[Found]:
        """
        問題のデータに, 評価に使う行が入っていないかを調べる関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: Optional[Found]
            分けた結果. 評価に使う行を取り分けていないか, もう除いたデータか,
            問題のデータを読めなければ None

        Raises
        ----------
        Unmatched
            行を取り分けたモデルが残っていない場合
        StageError
            推論の段階が答えないか, 時間内に終わらない場合
        """
        if await self.asked(problem) is None:
            return None
        async with self.looking[problem]:
            read = await problem_rows(self.problems, problem)
            # 除くときは記録を先に残すので, データの後に記録を読めば, 替えてい
            # る途中でも, 除いた後のデータを入っていると取り違えない
            asked = await self.asked(problem)
            if read is None or asked is None:
                return None
            stored, question, used, made = asked
            data, digest, _ = read
            if is_rest(question, made, digest):
                return None
            options = json.dumps(data.options, sort_keys=True, default=str)
            key = (made.evaluation_digest, digest, options)
            before = self.known.get(problem)
            if before is not None and before[0] == key and is_left(before[1]):
                return before[1]
            found = await split_rows(
                self.problems, self.store, stored, made, used, data
            )
            self.known[problem] = (key, found)

        return found

    async def take(self, problem: str) -> Found:
        """
        問題のデータから評価に使う行を除き, 残りの行に替える関数

        記録を先に残す. 問題のデータと中身が違う記録は使わないので, 替えられな
        かったときは, もう一度押せば続きから進める

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: Found
            除いた行の数と, 替えた後のデータ

        Raises
        ----------
        ThemeError
            除く行が無ければ 409, 替えられなければ 500 か 502
        """
        asked = await self.asked(problem)
        if asked is None:
            raise ThemeError(409, NOTHING_HELD)
        stored, question = asked.stored, asked.question
        async with self.problems.making[stored.id]:
            try:
                found = await self.look(problem)
            except (Unmatched, StageError) as error:
                raise ThemeError(502, NOT_SEPARATED) from error
            if found is None or found.separated is None:
                reason = found.reason if found else None
                raise ThemeError(409, reason or NOTHING_HELD)
            place = self.store.rows_place(stored.id)
            settled = await run_in_threadpool(
                settle_rows, found.separated, place
            )
            try:
                await run_in_threadpool(
                    self.store.separate,
                    stored.id,
                    question.id,
                    problem,
                    settled,
                    passed_record(settled, found.held),
                )
            except BaseException:
                await run_in_threadpool(
                    shutil.rmtree, place, ignore_errors=True
                )
                raise
            try:
                await replace_data(self.problems, problem, settled.rest)
            except StageError as error:
                raise ThemeError(502, NOT_SEPARATED) from error

        return found


def is_left(found: Found) -> bool:
    """
    前に分けた表が, 消されずに残っているかを返す関数

    Parameters
    ----------
    found: Found
        前に分けた結果

    Returns
    ----------
    left: bool
        分けられなかった結果か, 2 つの表が残っていれば True
    """
    record = found.separated
    left = record is None or all(
        Path(side.source).is_file()
        for side in (record.evaluation, record.rest)
    )

    return left


async def hand_separated(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
) -> Optional[Handed]:
    """
    列を足したデータの問題から次の問いへ進むときに, 足した列を残したまま, 評価に
    使う行を除いて渡す関数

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
    handed: Optional[Handed]
        渡すデータと記録. 行を分けられなければ None
    """
    theme: Theme = open_theme(found, None)
    evaluation = theme.evaluation(question.evaluation)
    made = evaluation.set_aside if evaluation else None
    if evaluation is None or evaluation.data is None or made is None:
        return None
    asked = next(
        (item for item in theme.questions if item.problem == source), None
    )
    read = await problem_rows(problems, source)
    if read is None:
        return None
    data, digest, _ = read
    if asked is not None and is_separated(asked, made, digest):
        # もう残りの行だけなので, 前の問題のデータをそのまま引き継ぐ
        record, rest = asked.separated, None
    else:
        try:
            split = await split_rows(
                problems, store, found, made, evaluation.data, data
            )
        except (Unmatched, StageError):
            return None
        if split.separated is None:
            return None
        place = store.rows_place(theme.id)
        record = await run_in_threadpool(settle_rows, split.separated, place)
        rest = record.rest
    if record is None:
        return None
    absent = sum(record.left_out.get(key, 0) for key in ABSENT)
    passed = passed_record(record, made.evaluation_rows - absent)
    handed = Handed(rest, passed, record)

    return handed


async def hand_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
) -> Handed:
    """
    次の問いの問題に渡すデータと, 問いに残す記録を決める関数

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
    handed: Handed
        pick_rows の値. 前の問題のデータが列を足したものなら hand_separated の
        値. 評価に使う行を除けなければ, 前の問題のデータのまま渡すことと, その
        理由

    Raises
    ----------
    ThemeError
        テーマを保存できない場合
    """
    try:
        handed = await pick_rows(problems, store, found, question, source)
    except Unmatched as error:
        handed = whole(error.why)
        if error.why == REPLACED:
            separated = await hand_separated(
                problems, store, found, question, source
            )
            handed = separated or handed

    return handed
