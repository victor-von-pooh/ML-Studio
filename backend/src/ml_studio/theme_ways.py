"""
文を作る課題で, 前のモデルと比べる方法を選ぶモジュール

正解の文との近さを数字で測るか, 2 つのモデルの文を人が見比べるかは, 問いごとに選
べる. 選んだ方法は, 問いが使う評価に残す. 今の評価を直すと, それを使う前の問いの答え
にも見直しの印が付くので, 同じ行を使う評価をもう 1 つ足し, 問いが使う評価を替える

初めは, 前の問いと同じ評価 (数字) を使う. 問題の設定で, 正解か学習の手がかりを人の好
みと答えた課題だけは, 見比べから始める
"""

from collections.abc import Mapping
from itertools import takewhile
from typing import Any, Literal, Optional

from fastapi.concurrency import run_in_threadpool

from ml_studio.stages import StageError, number, read_results, text
from ml_studio.theme_drafts import (
    Settings,
    goal_draft,
    mapping,
    number_text,
    read_settings,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    DATA_METHODS,
    EYE_METRIC,
    MAX_TEXT_CHARS,
    Evaluation,
    Metric,
    Question,
    Seen,
    Theme,
    added_digests,
    ancestors,
    first_split,
    is_added_pair,
    lineage_digests,
    previous_question,
    same_data,
)
from ml_studio.theme_reports import shown_metric
from ml_studio.theme_results import (
    Source,
    takes_own_rows,
    used_evaluation,
)
from ml_studio.theme_store import (
    Attached,
    StoredTheme,
    ThemeError,
    ThemeStore,
    get_question,
    new_id,
)

# 比べる方法 (numbers は正解との近さの数字, eye は人の見比べ)
Way = Literal["numbers", "eye"]

# 見比べられる, 推論パッケージの種類と出力の形 (推論の段階の値)
TEXT = "text"

# 見比べる評価の名前の終わりに付けるもの
EYE_SUFFIX = "（見比べ）"

# 問題の設定で, 正解の出どころと学習の手がかりを聞く問いと, 人の好みを表す答え
JUDGED_KEYS = ("ml.parts.0.target.source", "ml.parts.0.clues")
JUDGED = "human"

# 方法を選べないときの文
NOT_CHOOSABLE = "この問いでは、前のモデルと比べる方法を選べません。"
NO_NUMBERS = (
    "このテーマには、正解との近さを数字で測る評価がありません。テーマの画面で"
    "評価を足すと選べます。"
)

# 見比べで確かめていない目標の, 答えの限界の文
GOAL_UNCHECKED = "課題の設定に書いた目標「{}」に届いているかは、見比べでは確かめていません。"
LINE_UNCHECKED = (
    "使ってよい線に決めた「{}」に届いているかは、見比べでは確かめていません。"
)


# 比べる方法を選ぶときに送る項目
class WayInput(Seen):
    way: Way


def way_of(evaluation: Evaluation) -> Way:
    """
    評価で比べる方法を返す関数

    Parameters
    ----------
    evaluation: Evaluation
        問いが使う評価

    Returns
    ----------
    way: Way
        人の目で見る評価なら eye, ほかは numbers
    """
    way: Way = "eye" if evaluation.method == "human" else "numbers"

    return way


def way_evaluation(
    theme: Theme, evaluation: Evaluation, way: Way
) -> Optional[Evaluation]:
    """
    同じ行を, 選んだ方法で比べる評価を探す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation: Evaluation
        問いが使う評価
    way: Way
        選んだ方法

    Returns
    ----------
    found: Optional[Evaluation]
        今の評価がその方法ならそのもの, でなければテーマの中の評価. 無ければ None
    """
    methods = ("human",) if way == "eye" else DATA_METHODS
    found = next(
        (
            item
            for item in (evaluation, *theme.evaluations)
            if item.method in methods and same_data(item.data, evaluation.data)
        ),
        None,
    )

    return found


def numbers_evaluation(
    theme: Theme, evaluation: Evaluation
) -> Optional[Evaluation]:
    """
    見比べる評価に行を足した後に, 数字で比べる方法に戻すための評価を作る関数

    足した行のある, 数字で測る評価はテーマに無い. 測る項目は足す前の評価から, 行は今の
    評価から取る

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation: Evaluation
        問いが使う評価

    Returns
    ----------
    made: Optional[Evaluation]
        テーマに足す評価. 今の評価と同じ行を足した所が一番長いものから作り, 同じなら新
        しいものを使う. 元の評価が同じで, 数字で測るものが無ければ None
    """

    def shared(item: Evaluation) -> int:
        pairs = zip(
            added_digests(item), added_digests(evaluation), strict=False
        )
        return len([*takewhile(lambda pair: pair[0] == pair[1], pairs)])

    found = [
        item
        for item in reversed(theme.evaluations)
        if item.method in DATA_METHODS and is_added_pair(item, evaluation)
    ]
    if not found:
        return None
    rows = ("data", "set_aside", "added", "dropped")
    base, grown = max(found, key=shared), evaluation.model_copy(deep=True)
    made = base.model_copy(
        deep=True,
        update={
            "id": new_id(),
            **{name: getattr(grown, name) for name in rows},
        },
    )
    # 数字で測る元の評価に足したものにする. 見比べる評価に足したままだと, 元の評価で測っ
    # た前の問いと, 比べられる組にならない
    origin = first_split(base)
    if origin is not None and made.added:
        made.added[0].evaluation = origin[0]

    return made


def sharing_questions(theme: Theme, question: Question) -> list[Question]:
    """
    問いと同じ行で比べる問いを集める関数

    見比べる評価は, 数字で測る評価と同じ行を使う. 後から行を足した評価にも, 元の評価の
    行が入っている. 評価が別でも, 行を取り直すと比べられなくなる

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    sharing: list[Question]
        同じ評価か, 同じ行の評価を使う問い (その問いも含む)
    """
    used = theme.evaluation(question.evaluation)
    # 評価の無い問いどうしは, 同じ行を使っているわけではない
    if used is None:
        return [question]
    data = used.data
    shared = {used.id} | {
        item.id
        for item in theme.evaluations
        if (data is not None and same_data(item.data, data))
        or is_added_pair(item, used)
    }
    sharing = [item for item in theme.questions if item.evaluation in shared]

    return sharing


def drops_rows(item: Question, digests: frozenset[str], earlier: bool) -> bool:
    """
    問いの問題のデータから, 評価に使う行を除いてあるかもしれないかを返す関数

    Parameters
    ----------
    item: Question
        問い
    digests: frozenset[str]
        評価に使う行の中身の値 (lineage_digests の値)
    earlier: bool
        行を取り分けた問いから, 前提をさかのぼって着く問いか

    Returns
    ----------
    drops: bool
        問題にデータを渡したときに, その行がもう取り分けてあれば True. 記録の無い問題
        (held_digests が None) では分からないので, テーマのデータを使っていそうな問い
        (passed か前提がある) のうち, 前提の側でないものを True とする
    """
    if item.problem is None:
        return False
    if item.held_digests is not None:
        return not digests.isdisjoint(item.held_digests)
    drops = not earlier and bool(item.passed or item.premises)

    return drops


def retakes_rows(theme: Theme, question: Question) -> bool:
    """
    学習し直したときに, 問いの評価に使う行を取り直してよいかを返す関数

    同じ評価の問いが続くと, その答えまで変わる. 評価が別でも, 今の行を除いて渡した問題
    があれば, 取り直した行がそのまま学習に入っていることになる

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    retakes: bool
        この問題のデータから取り分ける問い (takes_own_rows) で, 同じ行で比べる問いも,
        今の行を除いてあるかもしれない問題のある問い (drops_rows) も, ほかに無ければ
        True
    """
    if not takes_own_rows(theme, question):
        return False
    used = theme.evaluation(question.evaluation)
    digests = lineage_digests(used) if used else frozenset()
    before = {item.id for item in ancestors(theme, question)}
    dropped = bool(digests) and any(
        drops_rows(item, digests, item.id in before)
        for item in theme.questions
        if item.id != question.id
    )
    retakes = not dropped and len(sharing_questions(theme, question)) == 1

    return retakes


def way_view(
    attached: Optional[Attached], source: Source, detail: Mapping[str, Any]
) -> Optional[dict[str, Any]]:
    """
    前のモデルと比べる方法の選択肢を, 画面に返す形にする関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだ付いていなければ None
    source: Source
        答えの元にするもの
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答

    Returns
    ----------
    view: Optional[dict[str, Any]]
        now (今の方法) と numbers (数字で比べる方法を選べるか). 文から文を作る
        モデルを前のモデルと比べる問いでないか, 評価のデータが無ければ None. 答
        えを確定した後も, 答えと方法が食い違わないように None
    """
    if attached is None or source.result is None or source.parted:
        return None
    stored, question = attached
    used = used_evaluation(stored, question)
    if (
        stored.theme is None
        or used is None
        or used.data is None
        or question.latest() is not None
        or source.result.get("kind") != TEXT
        or detail.get("output_form") != TEXT
        or previous_question(stored.theme, question) is None
    ):
        return None
    numbers = way_evaluation(
        stored.theme, used, "numbers"
    ) or numbers_evaluation(stored.theme, used)
    view = {"now": way_of(used), "numbers": numbers is not None}

    return view


def eye_evaluation(evaluation: Evaluation) -> Evaluation:
    """
    同じ行を使う, 見比べる評価を作る関数

    Parameters
    ----------
    evaluation: Evaluation
        数字で測る評価

    Returns
    ----------
    made: Evaluation
        行の取り分けの記録も同じ評価. 測る項目は人の目で見た良さで, 数字のしきい値
        と測る条件は持たない
    """
    name = evaluation.name[: MAX_TEXT_CHARS - len(EYE_SUFFIX)] + EYE_SUFFIX
    made = evaluation.model_copy(
        deep=True,
        update={
            "id": new_id(),
            "name": name,
            "metric": Metric.model_validate(EYE_METRIC),
            "guards": [],
            "method": "human",
            "conditions": None,
        },
    )

    return made


def line_before(
    theme: Theme, question: Question, evaluation: Evaluation
) -> Optional[float]:
    """
    前の問いで, 同じ評価の値に決めた線を探す関数

    線は測る項目の値なので, 後から行を足した評価でも, 測る項目が同じならそのまま使える

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    evaluation: Evaluation
        数字で測る評価

    Returns
    ----------
    line: Optional[float]
        一番近い前の問いの線. 無ければ None
    """
    seen = {question.id}
    before = previous_question(theme, question)
    while before is not None and before.id not in seen:
        used = theme.evaluation(before.evaluation)
        same = used is not None and (
            used.id == evaluation.id
            or (
                is_added_pair(used, evaluation)
                and used.metric == evaluation.metric
            )
        )
        if same and before.line is not None:
            return before.line
        seen.add(before.id)
        before = previous_question(theme, before)

    return None


def choose_way(
    store: ThemeStore,
    theme_id: str,
    revision: str,
    question_id: str,
    way: Way,
) -> StoredTheme:
    """
    前のモデルと比べる方法を替え, 問いに残す関数

    線と気にしない差の範囲は測る項目の値なので, 見比べる評価には引き継がない. 数字
    に戻したときは, 前の問いの線を入れ直す

    Parameters
    ----------
    store: ThemeStore
        テーマの記録
    theme_id: str
        テーマの識別子
    revision: str
        見ていたテーマのバージョン
    question_id: str
        問いの識別子
    way: Way
        選んだ方法

    Returns
    ----------
    stored: StoredTheme
        直したテーマ

    Raises
    ----------
    ThemeError
        評価のデータが無いか, 答えを確定した問いか, 数字で測る評価が無ければ
        409. ほかは ThemeStore.change と同じ場合
    """

    def edit(theme: Theme) -> None:
        question = get_question(theme, question_id)
        used = theme.evaluation(question.evaluation)
        if used is None or used.data is None or question.latest() is not None:
            raise ThemeError(409, NOT_CHOOSABLE)
        found = way_evaluation(theme, used, way)
        if found is None:
            found = (
                numbers_evaluation(theme, used)
                if way == "numbers"
                else eye_evaluation(used)
            )
            if found is None:
                raise ThemeError(409, NO_NUMBERS)
            theme.evaluations.append(found)
        if found.id == question.evaluation:
            return
        before = question.model_copy()
        question.evaluation = found.id
        store.carry_looks(theme, question, before)
        question.margin = None
        question.line = (
            line_before(theme, question, found) if way == "numbers" else None
        )

    stored = store.change(theme_id, revision, edit)

    return stored


def prefers_eye(settings: Settings) -> bool:
    """
    作った文の良し悪しを, 人が決める課題かを返す関数

    Parameters
    ----------
    settings: Settings
        問題の設定

    Returns
    ----------
    prefers: bool
        文を作る問題で, 正解の出どころか学習の手がかりに人の好みを答えていれば
        True
    """
    given = [settings.answers.get(key) for key in JUDGED_KEYS]
    judged = any(
        JUDGED in value if isinstance(value, list) else value == JUDGED
        for value in given
    )
    part = mapping(settings.handoff.get("part"))
    prefers = judged and part.get("target_kind") == TEXT

    return prefers


async def start_way(
    problems: ThemeProblems,
    store: ThemeStore,
    stored: StoredTheme,
    question_id: str,
) -> StoredTheme:
    """
    問題を作ったばかりの問いで, 初めに選んでおく方法を決める関数

    前の問いで方法を選んでいれば, その評価を引き継いでいるので替えない. 決められなく
    ても数字のまま始められるので, 失敗しても問題は残す

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    stored: StoredTheme
        問題を付けたテーマ
    question_id: str
        問いの識別子

    Returns
    ----------
    stored: StoredTheme
        人が良し悪しを決める課題で, まだ方法を選んでいなければ, 見比べる評価に替
        えたテーマ. ほかはそのまま
    """
    theme = stored.theme
    question = theme.question(question_id) if theme else None
    if theme is None or question is None or question.inherited is None:
        return stored
    used = theme.evaluation(question.evaluation)
    if (
        used is None
        or used.data is None
        or way_evaluation(theme, used, "eye") is not None
    ):
        return stored
    before = question.inherited
    try:
        stages = problems.owner.for_request(problems.seconds)
        view = mapping(
            await stages.get("problem", f"/problems/{before.problem}")
        )
        if not prefers_eye(read_settings(view)):
            return stored
        results = await read_results(
            problems.client.for_request(problems.seconds), before.problem
        )
        # (文字起こしのように, 文でないものから文を作るモデルは見比べられない)
        if not any(
            item["id"] == before.result and item.get("kind") == TEXT
            for item in results
        ):
            return stored
        stored = await run_in_threadpool(
            choose_way, store, stored.id, stored.revision, question_id, "eye"
        )
    except (StageError, ThemeError):
        return stored

    return stored


def unchecked_goals(
    theme: Theme,
    question: Question,
    evaluation: Evaluation,
    settings: Settings,
) -> tuple[str, ...]:
    """
    見比べでは確かめていない目標の文を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        見比べて答える問い
    evaluation: Evaluation
        見比べる評価
    settings: Settings
        問いの問題の設定

    Returns
    ----------
    goals: tuple[str, ...]
        課題の設定に書いた目指す値と, 同じ行を数字で測る評価に決めた線の文. どちら
        も無ければ空
    """
    goals = []
    named = text(settings.answers.get("issue.kpi.name"))
    if named and number(settings.answers.get("issue.kpi.target")) is not None:
        goals.append(GOAL_UNCHECKED.format(goal_draft(settings)))
    measured = way_evaluation(theme, evaluation, "numbers")
    line = line_before(theme, question, measured) if measured else None
    if measured is not None and line is not None:
        end = "以上" if measured.metric.better == "higher" else "以下"
        name = shown_metric(measured.metric.name)
        goals.append(
            LINE_UNCHECKED.format(f"{name} が {number_text(line)} {end}")
        )

    return tuple(goals)
