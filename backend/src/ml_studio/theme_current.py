"""
新しい期間で測るために, 問題の今のデータを読むモジュール

「時間とともに進むデータ」の評価では, 新しい日付の行ほど大事なので, テーマの評価に
書いてあるデータではなく, その問題の今のデータで測る. テーマの評価は書き換えない (書
き換えると, 前の答えに見直しの印が付く). 測るのはほかの評価と同じ theme_measures
で, ここでは, 何を渡すかと, 測れなかったときに答えをどう決めるかだけを決める
"""

from typing import Any, NamedTuple, Optional, Union

from ml_quest import read_columns
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError
from ml_studio.theme_drafts import mapping, read_settings
from ml_studio.theme_models import previous_model
from ml_studio.theme_period import screen_reason
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    Evaluation,
    EvaluationData,
    Question,
    Theme,
)
from ml_studio.theme_results import Measured, is_first
from ml_studio.theme_rows import (
    file_digest,
    has_table,
    problem_data,
)

# 先の期の数を予測する問題の種類
FORECASTING = "forecasting"

# 測れない理由の文. 初めの 2 つは, 使う人が何をしても測れないもの
NOT_FORECAST = (
    "時刻の順に分けた問題で前のモデルと比べられるのは、先の期の数を予測する問題"
    "だけです。"
)
FIRST_NOT_FORECAST = (
    "時刻の順に分けた問題で、新しい期間で測れるのは、先の期の数を予測する問題だけ"
    "です。"
)
NOT_TABLE = "この問題のデータが 1 つの表のファイルではないので、測れません。"
UNREAD_DATA = (
    "この問題の設定に直す所があるか、データを読めないので、測れません。問題の設定"
    "を直してから、もう一度測ってください。"
)
NO_ANSWER = (
    "この問題のデータの場所を読めませんでした。しばらくしてから、もう一度測って"
    "ください。"
)


# 測るのに使う, 問題の今のデータ. evaluation はデータを今のものに替えた評価, digest
# は file_digest の値, forecasts は先の期の数を予測する問題か
class Current(NamedTuple):
    evaluation: Evaluation
    digest: str
    forecasts: bool


def is_forecast(handoff: Any) -> bool:
    """
    先の期の数を予測する問題かを返す関数

    Parameters
    ----------
    handoff: Any
        問題の設定の受け渡しの値 (Settings の handoff)

    Returns
    ----------
    forecasts: bool
        種類が時系列の予測なら True
    """
    task = mapping(mapping(handoff).get("data")).get("task")

    return bool(task == FORECASTING)


async def read_current(
    problems: ThemeProblems, problem: str, evaluation: Evaluation
) -> Union[Current, Measured]:
    """
    問題の今のデータで測る評価を作る関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    evaluation: Evaluation
        テーマに書いてある評価

    Returns
    ----------
    current: Union[Current, Measured]
        測るのに使うもの. データを読めなければ, 測れない理由
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        view = mapping(await stages.get("problem", f"/problems/{problem}"))
    except StageError:
        return Measured(None, NO_ANSWER, passing=True)
    data = problem_data(view)
    if data is None:
        return Measured(None, UNREAD_DATA)
    if not await run_in_threadpool(has_table, view):
        return Measured(None, NOT_TABLE, free=True)
    digest = await run_in_threadpool(file_digest, data.source)
    if digest is None:
        return Measured(None, UNREAD_DATA)
    current = Current(
        evaluation.model_copy(update={"data": data}),
        digest,
        is_forecast(read_settings(view).handoff),
    )

    return current


def added_columns(before: EvaluationData, data: EvaluationData) -> list[str]:
    """
    前の問題のデータに無い列の名前を返す関数

    Parameters
    ----------
    before: EvaluationData
        前の問題のデータ
    data: EvaluationData
        この問題のデータ

    Returns
    ----------
    names: list[str]
        この問題のデータの順の名前. どちらかの列を読めなければ空
    """
    try:
        known, found = (read_columns(item.source) for item in (before, data))
    except Exception:
        # (壊れた Excel など, 読む道具ごとに違う例外が出る)
        return []
    names = [name for name in found if name not in set(known)]

    return names


async def previous_data(
    problems: ThemeProblems, theme: Theme, question: Question
) -> Optional[EvaluationData]:
    """
    前のモデルを作った問題の, 今のデータを返す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    data: Optional[EvaluationData]
        データ. 問題が残っていないか, 読めなければ None
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        model = previous_model(theme, question, await problems.names())
        if model is None:
            return None
        view = await stages.get("problem", f"/problems/{model.problem}")
    except StageError:
        return None
    data = problem_data(mapping(view))

    return data


async def settle(
    problems: ThemeProblems,
    theme: Optional[Theme],
    question: Question,
    current: Current,
    measured: Measured,
) -> Measured:
    """
    新しい期間で測った結果に, 画面に出すことを足す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Optional[Theme]
        問いのあるテーマ
    question: Question
        テーマの中の問い
    current: Current
        測るのに使ったデータ
    measured: Measured
        測った結果

    Returns
    ----------
    settled: Measured
        前の問題のデータに無い列の名前を added に足した結果. 測れなければ, 画面で
        の言い方にした理由. 今の作りでは誰が何をしても測れない問題では, 推論の結
        果の判定で答えられるように free を真にする
    """
    reply = measured.reply
    if reply is None:
        if measured.refused and not current.forecasts:
            first = is_first(theme, question)
            words = FIRST_NOT_FORECAST if first else NOT_FORECAST
            return measured._replace(reason=words, free=True)
        return measured._replace(reason=screen_reason(measured.reason))
    changed = {"gap_reason": screen_reason(reply.get("gap_reason"))}
    data = current.evaluation.data
    if theme is not None and data is not None and reply.get("gap"):
        before = await previous_data(problems, theme, question)
        if before is not None:
            names = await run_in_threadpool(added_columns, before, data)
            return Measured({**reply, **changed, "added": names})

    return Measured({**reply, **changed})
