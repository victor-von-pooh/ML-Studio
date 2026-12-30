"""
問題の答えを確定し, 次の問いへ進む API のモジュール

使う人には 1 回の操作に見えるが, 中では, 答えと次の問いをテーマに書くこと,
評価に使う行を取り分けること, 残りの行で次の問いの問題を作ること, 問いと評価を
問題に書くことの 4 つを行う. 書いた文を失わないよう, 先にテーマへ書く. その後で
問題を作れなくても, 答えと次の問いは残り, テーマの画面から問題だけを作り直せる.
作った問題を問いにつなげなければ, 作った問題を消す

問題の無い問いから始めたテーマで初めて作った問題は, 引き継ぐ評価が無いので, テーマに付
いていても, まだ付いていない問題と同じように測る. 何で測るかは, 答えを確定するときに決
まる
"""

import asyncio
import functools
import logging
from collections.abc import Collection, Mapping
from typing import Any, NamedTuple, Optional, Union

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, is_identifier, text
from ml_studio.theme_api import check_evidence, read_view
from ml_studio.theme_begin import (
    BeginInput,
    ChosenLayer,
    Placed,
    begin_from_layer,
    find_layer,
)
from ml_studio.theme_borrows import borrowed_record
from ml_studio.theme_candidates import left_runs, lines_up
from ml_studio.theme_current import is_forecast
from ml_studio.theme_drafts import (
    Settings,
    answer_draft,
    evaluation_draft,
    evidence_drafts,
    gain_decision,
    goal_draft,
    limit_drafts,
    mapping,
    metric_choices,
    metric_draft,
    question_draft,
    read_settings,
    split_sentences,
)
from ml_studio.theme_first import Firsts, Looked, renews
from ml_studio.theme_first_trials import FirstTrials
from ml_studio.theme_growth import (
    added_rows,
    growth_view,
    needed_view,
    source_state,
)
from ml_studio.theme_held import left_text
from ml_studio.theme_item_words import Before, items_view
from ml_studio.theme_items import Items, apart_places
from ml_studio.theme_layers import Layers
from ml_studio.theme_measures import (
    UNKEPT,
    Measures,
    Standing,
    check_answer,
    check_measured,
)
from ml_studio.theme_models import (
    carried_record,
    check_left,
    chosen_previous,
    inherited_record,
    is_reverted,
    nearest_model,
    previous_model,
    renewed_inherited,
    source_model,
    starts_from_policy,
)
from ml_studio.theme_pairs import MASK_KIND, mask_classes, read_problem
from ml_studio.theme_period import (
    PERIOD_METHOD,
    UNCOMPARED_PERIOD,
    UNVERIFIED_PERIOD,
)
from ml_studio.theme_policies import (
    UNCOUNTED,
    PolicyGround,
    environment_note,
    outcome_draft,
    passed_environment,
    policy_evidence,
    policy_question,
    read_policy,
    read_used,
    result_run,
)
from ml_studio.theme_problems import (
    ThemeProblems,
    problem_name,
    problem_start,
)
from ml_studio.theme_records import (
    NEW_EVALUATION,
    AnswerInput,
    Dropped,
    Evaluation,
    EvaluationInput,
    ItemsInput,
    LayerStart,
    MeasureInput,
    NeededInput,
    Passed,
    Question,
    Theme,
    learns_policies,
)
from ml_studio.theme_reports import (
    UNCOMPARED,
    is_improved,
    is_worsened,
    measured_cautions,
    measured_draft,
    red_result,
    report_view,
    untested_dropped,
)
from ml_studio.theme_results import (
    Asked,
    Source,
    evaluation_rows,
    is_first,
    is_measured,
    level_of,
    pick_model,
    read_source,
    rows_name,
    used_evaluation,
)
from ml_studio.theme_rows import (
    UNPASSED,
    Handed,
    Unmatched,
    current_passed,
    has_data,
    has_table,
    problem_data,
    takes_data,
    whole,
)
from ml_studio.theme_separate import (
    hand_rows,
    held_view,
)
from ml_studio.theme_sides import (
    SIDED_NAME,
    fixed_limits,
    is_eyed,
    preferred,
    sided_draft,
    unfit_limits,
    with_fixed,
)
from ml_studio.theme_store import (
    CHANGED_THEME,
    NO_EVALUATION,
    TAKEN_QUESTION,
    Attached,
    StoredTheme,
    ThemeError,
    ThemeStore,
    check_line,
    check_open,
    get_question,
    open_theme,
    settled,
    shown,
)
from ml_studio.theme_trials import (
    answer_of,
    compares,
    is_single,
    is_trial,
    name_of,
    trial_draft,
)
from ml_studio.theme_units import data_unit, worded
from ml_studio.theme_ways import (
    NOT_CHOOSABLE,
    WayInput,
    choose_way,
    retakes_rows,
    start_way,
    way_view,
)

LOGGER = logging.getLogger(__name__)

# 答えの元にする問題を開けないときの文
MISSING_PROBLEM = "この問題は一覧にありません。"
BROKEN_PROBLEM = (
    "この問題のファイルを読めないので、答えを確定できません。問題の設定の"
    "段階で開いて、直し方を確かめてください。"
)

# 画面を開いた後に, 元にする推論の結果が替わったときの文
CHANGED_RESULT = (
    "画面を開いた後に、推論の結果が新しくなりました。画面を開き直して、新しい"
    "結果を見てから答えを確定してください。"
)

# 次の問いの問題を作れないときの文
NO_SOURCE = "引き継ぐ元の問題が残っていないので、次の問いの問題を作れません。"
NOT_MADE = (
    "次の問いの問題を作れませんでした。ディスクの空きと、前の問題のデータが"
    "あるかを確かめてください。"
)
NOT_MADE_BLANK = (
    "この問いの問題を作れませんでした。ディスクの空きを確かめてから、もう一度作って"
    "ください。"
)
NOT_CARRIED = (
    "前の問題の分析の手順を引き継げなかったので、次の問いの問題は作っていませ"
    "ん。少し待ってから、もう一度作ってください。"
)
NOT_SEPARATED = (
    "次の問題で学習に使う画像と領域のフォルダを、評価に使う画像を除いたものに替えられ"
    "なかったので、次の問いの問題は作っていません。前の問題のデータの分析で、画像と"
    "領域のフォルダが残っているかを確かめてから、もう一度作ってください。"
)
LEFT_BEHIND = (
    "次の問いの問題「{}」を作りましたが、問いにつなげませんでした。ホームで"
    "この問題を消してから、もう一度作ってください。"
)


# 新しいモデルを測れないまま線を書いたときに, 限界の下書きに入れる文
UNVERIFIED_LINE = (
    "使ってよい線に届いているかは、評価用の行では確かめていません。"
)

# 測り終えるまでの答えの下書きと選べる答え. 推論の結果の判定で先に埋めると, 測り
# 終えたときに別の答えに替わり, 読んでいた人を戸惑わせる
UNFILLED: dict[str, Any] = {
    "draft": {"answer": "", "verdict": None, "evidence": [], "limits": []},
    "verdicts": (),
    "undecided": None,
    "ground": "",
    "needs_line": False,
    "keeps": False,
    "cautions": (),
    "fixed": (),
    "unfit": (),
    "improved": False,
    "worsened": False,
}


# 答えの下書きを作る元. view は問題の設定の段階が返した問題, attached は問題の
# 付いたテーマと問い (付いていないか, 問いの評価がまだ決まっていなければ None),
# detail は元にした推論の結果, job はその元の実験 (どちらも, 読めなければ空), policy は
# 強化学習で学習した方策の問題で読んだもの (ほかの問題では None で, 方策の問題では
# detail と job が空). origin は, 人が並びから選ぶ前のモデルの推論の結果. 評価に使う行
# と測る項目は, どのモデルを選んでも替わらないように, いつもこちらから決める. placed は,
# 評価がまだ決まっていない問いも含めた, 問題の付いたテーマと問い (付いていなければ
# None)
class Ground(NamedTuple):
    problem: str
    view: dict[str, Any]
    settings: Settings
    attached: Optional[Attached]
    source: Source
    detail: dict[str, Any]
    job: dict[str, Any]
    policy: Optional[PolicyGround] = None
    classes: list[dict[str, str]] = []
    origin: dict[str, Any] = {}
    placed: Optional[Attached] = None

    def evaluation(self) -> Optional[Evaluation]:
        """
        問いが使う評価を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        evaluation: Optional[Evaluation]
            評価. まだテーマに付いていないか, 決まっていなければ None
        """
        found = used_evaluation(*self.attached) if self.attached else None

        return found

    def method(self) -> str:
        """
        評価の測り方を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        method: str
            問いが使う評価の測り方. まだテーマに付いていなければ, 問題の設定
            から作った下書きの測り方
        """
        if self.policy is not None:
            return "environment"
        used = self.evaluation()
        found = (
            used.method if used else evaluation_draft(self.settings)["method"]
        )

        return str(found)

    def unmatched(self) -> Optional[str]:
        """
        前のモデルと同じ行では比べられない理由を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        reason: Optional[str]
            問題を作ったときに, 評価に使う行を除けなかった理由. 除いて渡したか,
            前の問いが無いか, 行で測らない方策の問題か, この問題のデータで学習していな
            いモデルを借りているなら None
        """
        if self.policy is not None or self.attached is None:
            return None
        if self.source.lent is not None:
            return None
        passed = current_passed(
            open_theme(self.attached[0], None), self.attached[1]
        )

        return passed.reason if passed else None

    def compares(self) -> bool:
        """
        前のモデルと比べる問いかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        compared: bool
            1 つ目の問い (まだテーマに付いていない問題も) と, 前の問いで選んだモデルを
            そのまま測る問いなら False
        """
        if self.policy is not None:
            return compares(self.attached)
        if self.source.lent is not None:
            return False
        compared = self.attached is not None and not is_first(
            self.attached[0].theme, self.attached[1]
        )

        return compared

    def tries(self) -> bool:
        """
        方策を環境で動かして答える問いかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        tries: bool
            方策を学習し終えた実験があれば True. まだテーマに付いていない問題では,
            動かす評価の下書きも要る
        """
        if self.attached is None:
            return (
                self.policy is not None and self.policy.evaluation is not None
            )
        tries = is_trial(self.attached, self.source)

        return tries

    def takes(self) -> bool:
        """
        評価に使う行を, これから取り分ける問題かを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        takes: bool
            ファイルかフォルダを固定のデータで測る評価で, 推論の結果があり, まだ
            取り分けていなければ True. 取り分けられるかは, 推論の段階に頼むまで分
            からない
        """
        used = self.evaluation()
        takes = (
            self.method() == "fixed"
            and not (used and used.set_aside)
            and self.source.result is not None
            and not self.source.parted
            and has_data(self.view)
        )

        return takes

    def unit(self) -> str:
        """
        評価に使うデータを数えるときの呼び方を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        unit: str
            data_unit の値. 評価のデータの読み方が分からなければ, この問題のデータ
            で決める
        """
        used = self.evaluation()
        data = used.data if used else None
        if data is None or data.loader is None:
            data = problem_data(self.view)
        unit = data_unit(data)

        return unit

    def moves(self) -> bool:
        """
        学習に使っていない新しい期間で, これから測る問題かを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        moves: bool
            先の期の数を予測する問題を「時間とともに進むデータ」で測る評価で, 推論
            の結果があれば True. 測れるかは, 推論の段階に頼むまで分からない
        """
        moves = (
            self.method() == PERIOD_METHOD
            and self.source.result is not None
            and not self.source.parted
            and is_forecast(self.settings.handoff)
            and has_table(self.view)
        )

        return moves

    def metrics(self) -> list[dict[str, Any]]:
        """
        まだテーマに付いていない問題で, 選べる測る項目を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        metrics: list[dict[str, Any]]
            metric_choices の値. テーマに付いているか, 評価に使う行を取り分ける
            問題でも新しい期間で測る問題でもなければ空
        """
        metrics = (
            metric_choices(self.settings, self.origin, self.classes)
            if self.attached is None and (self.takes() or self.moves())
            else []
        )

        return metrics


def answer_parts(
    ground: Ground, standing: Standing, asked: Asked
) -> dict[str, Any]:
    """
    答えの下書きと, 選べる答えを, 画面に返す形にする関数

    Parameters
    ----------
    ground: Ground
        下書きの元
    standing: Standing
        今の結果から言えること
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    parts: dict[str, Any]
        draft (answer, verdict, evidence, limits の下書き), verdicts (「使って
        よいか」で選べる答え), undecided (「どうなっているか」のほかの問い方
        で, 答えを言い切れない理由. 言い切れるときは None), ground (選べる
        答えを決めたもの), needs_line (「使ってよい」と答えるのに線が要るか),
        keeps (最後に確定した答えの文と根拠が, 今の結果と線でもそのまま使え
        るか), cautions (限界の下書きのうち, 測った結果か測れなかったことに
        ついての注意), fixed (fixed_limits の値. 下書きの limits には入れな
        い), unfit (unfit_limits の値), improved (is_improved の値. 測れてい
        なければ False. 見比べた問いでは, 新しいモデルのほうが良いと言えれば
        True), worsened (前のモデルのほうが良いと言えるか, 前のモデルより得が減っ
        たか)
    """
    choices, measured = standing.choices, standing.measured
    result = ground.source.result
    answer = answer_draft(ground.settings, result)
    origin = ground.source.origin(ground.problem)
    evidence = evidence_drafts(origin, result, ground.job) if result else []
    limits = limit_drafts(ground.detail)
    moving = ground.method() == PERIOD_METHOD
    cautions: list[str] = []
    improved = worsened = False
    if ground.policy is not None and result is not None:
        results = ground.policy.trained.results
        answer = outcome_draft(results)
        if is_single(measured) and ground.policy.counts_success():
            answer += UNCOUNTED
        evidence = [policy_evidence(ground.problem, result, results)]
    if measured is not None and measured.trials is not None:
        if measured.reply is not None:
            answer = trial_draft(measured, asked)
            chosen = answer_of(measured.reply)
            improved, worsened = chosen == "first", chosen == "second"
    elif measured is not None and measured.sides is not None:
        if measured.reply is not None:
            answer = sided_draft(measured, asked.kind)
            chosen = preferred(measured.reply)
            improved, worsened = chosen == "first", chosen == "second"
    elif measured is not None and measured.reply is not None:
        improved = is_improved(measured.reply, asked.kind)
        worsened = is_worsened(measured.reply)
        answer = measured_draft(measured.reply)
        cautions = [
            *red_result(measured.reply, ground.source, ground.detail),
            *measured_cautions(measured.reply),
        ]
        limits = untested_dropped(measured.reply, limits)
    else:
        reason = measured.reason if measured else ground.unmatched()
        # 測れない理由の 2 文目からは, 次にすることなので入れない. 1 つ目の問い
        # には比べる前のモデルが無いので, 比べていないとは書かない
        unit = ground.unit()
        words = UNCOMPARED_PERIOD if moving else worded(UNCOMPARED, unit)
        cautions = (
            [words.format(split_sentences(reason)[0])]
            if reason and ground.compares()
            else []
        )
        lined = asked.kind == "usable" and asked.line is not None
        if measured is not None and lined and "good" in choices.verdicts:
            unverified = worded(UNVERIFIED_LINE, unit)
            cautions.append(UNVERIFIED_PERIOD if moving else unverified)
    if standing.evidence is not None:
        evidence = [standing.evidence, *evidence]
    latest = ground.attached[1].latest() if ground.attached else None
    written = latest.limits if latest else []
    parts = {
        "draft": {
            "answer": answer,
            "verdict": choices.draft,
            "evidence": evidence,
            "limits": list(dict.fromkeys([*cautions, *limits])),
        },
        "verdicts": choices.verdicts,
        "undecided": choices.undecided,
        "ground": choices.ground,
        "needs_line": choices.needs_line,
        "keeps": standing.keeps,
        "cautions": cautions,
        "fixed": fixed_limits(measured, standing.unchecked, standing.looked),
        "unfit": unfit_limits(
            measured,
            standing.unchecked,
            written,
            standing.looked,
            standing.gone,
        ),
        "improved": improved,
        "worsened": worsened,
    }

    return parts


def lent_view(
    source: Source, detail: Mapping[str, Any]
) -> Optional[dict[str, Any]]:
    """
    前の問いで選んだモデルをそのまま測るときに, どのモデルかを画面に返す形にする関数

    Parameters
    ----------
    source: Source
        答えの元にするもの
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答

    Returns
    ----------
    view: Optional[dict[str, Any]]
        problem (モデルを作った問題の id と name), question (モデルを選んだ問いの id と
        text), bundle (推論パッケージの id と name. 読めなければ name は None), result
        (推論の結果の識別子), count (選ぶまでに比べたモデルの数). 借りていなければ None
    """
    lent = source.lent
    if lent is None or source.result is None:
        return None
    view = {
        "problem": {"id": lent.problem, "name": lent.name},
        "question": {"id": lent.chosen.id, "text": lent.chosen.text},
        "bundle": {
            "id": text(detail.get("bundle_id")),
            "name": text(source.result.get("bundle")),
        },
        "result": source.result["id"],
        "count": lent.picked,
    }

    return view


async def create_next(
    problems: ThemeProblems,
    source: str,
    name: str,
    handed: Handed,
    environment: Optional[str] = None,
) -> tuple[str, Handed]:
    """
    次の問いの問題を作る関数

    取り分けた残りの行を問題の設定の段階が読めないときは, 前の問題のデータを
    丸ごと渡して作る

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    source: str
        引き継ぐ元の問題の識別子
    name: str
        作る問題の名前
    handed: Handed
        渡すデータと, 問いに残す記録
    environment: Optional[str] = None
        渡す環境のコピーの場所 (passed_environment の値)

    Returns
    ----------
    created: tuple[str, Handed]
        作った問題の識別子と, 渡したデータと記録

    Raises
    ----------
    ThemeError
        問題を作れなければ 502
    """
    try:
        made = await problems.create(source, name, handed.data, environment)
    except StageError as error:
        if handed.data is None or error.status != 400:
            raise ThemeError(502, NOT_MADE) from error
        given, unit = handed.passed or Passed(), data_unit(handed.data)
        # 比べる前のモデルが無い問いでは, 比べられない理由にはならない
        passed = whole(UNPASSED, unit).passed if given.tells_rows() else None
        if passed is None or given.dropped_rows is not None:
            left = left_text([worded(UNPASSED.reason, unit)], unit)
            passed = (passed or Passed()).model_copy(update={"left": left})
        unpassed = Handed(None, passed, known=handed.known)
        return await create_next(problems, source, name, unpassed, environment)

    return made, handed


async def chosen_run(
    problems: ThemeProblems,
    theme: Theme,
    question: Question,
    names: Collection[str],
    source: str,
) -> Optional[str]:
    """
    次の問いに引き継ぐモデルを学習した実験を探す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        これから問題を作る問い
    names: Collection[str]
        今ある問題の識別子
    source: str
        次の問題の元にした, 前の問題の識別子

    Returns
    ----------
    run: Optional[str]
        <名前>/<日付>/<時刻>. 推論の結果か実験の記録が残っていないか, 学習・評価の段階
        を使わずに学習したモデルか, 前の問題で作ったモデルでなければ None

    Raises
    ----------
    StageError
        推論か学習・評価の段階が答えない場合
    """
    model = source_model(theme, question, names)
    if model is None or model.problem != source:
        return None
    trained = await result_run(problems, model.result)
    run = str(trained["run_id"]) if trained else None

    return run


async def hand_training(
    problems: ThemeProblems,
    theme: Theme,
    question: Question,
    names: Collection[str],
    source: str,
    made: str,
) -> tuple[bool, bool]:
    """
    選んだモデルの定義と学習の設定を次の問題に引き継ぎ, 引き継げなかったかを返す関数

    分析の手順と違い, どちらも無くても雛形から始められるので, 失敗しても問題は残す.
    片方を渡せなくても, もう片方は渡す

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        問題を作った問い
    names: Collection[str]
        今ある問題の識別子
    source: str
        前の問題の識別子
    made: str
        作った問題の識別子

    Returns
    ----------
    uncarried: tuple[bool, bool]
        モデルの定義を引き継げなかったかと, 段階が答えずに学習の設定を渡せなかったか.
        方策を学習する問題では, モデルの段階を開かずに学習すると既定の定義で始まるの
        で, どちらも引き継がずに False を返す
    """
    if learns_policies(theme, question) or starts_from_policy(theme, question):
        return False, False
    carried, passed = False, False
    try:
        run = await chosen_run(problems, theme, question, names, source)
    except StageError as error:
        warn_uncarried("モデルの定義と学習の設定", error)
        return True, True
    try:
        carried = await problems.carry_model(source, made, run)
    except StageError as error:
        warn_uncarried("モデルの定義", error)
    try:
        await problems.carry_settings(source, made, run)
        passed = True
    except StageError as error:
        warn_uncarried("学習の設定", error)

    return not carried, not passed


def warn_uncarried(what: str, error: StageError) -> None:
    """
    段階が答えずに, 次の問題に引き継げなかったことを記録に残す関数

    Parameters
    ----------
    what: str
        引き継げなかったもの
    error: StageError
        段階の失敗

    Returns
    ----------
    None
    """
    LOGGER.warning(
        "%sを次の問題に引き継げません (%s, 状態 %s)",
        what,
        error.stage,
        error.status,
    )


async def make_blank(
    problems: ThemeProblems,
    store: ThemeStore,
    theme: Theme,
    question: Question,
    chosen: Optional[ChosenLayer] = None,
) -> StoredTheme:
    """
    引き継ぐ元の無い問いのために, 新しい問題を作って付ける関数

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録
    theme: Theme
        テーマ
    question: Question
        まだ問題の無いか, 問題の消えた問い
    chosen: Optional[ChosenLayer] = None
        モデルを組む元にする, 前提の答えで選んだ層. 選んでいれば, 層を測ったデータと,
        モデルと層を問題に入れておく

    Returns
    ----------
    stored: StoredTheme
        問題を付けたテーマ. 問いに評価が無ければ, テーマの評価を選んであればその評価に
        する. 選んでいなければ空のままで, 答えを確定するときに決まる

    Raises
    ----------
    ThemeError
        問題を作れなければ 502. 作った後に付けられなければ, 作った問題を消して,
        ThemeStore.attach と同じ状態
    """
    name, choice = problem_name(question), question.evaluation_choice
    try:
        made = await problems.create_blank(name)
    except StageError as error:
        raise ThemeError(502, NOT_MADE_BLANK) from error
    begun, placed = None, Placed()
    if chosen is not None:
        begun, placed = await begin_from_layer(
            problems, store, theme, chosen, made, True
        )
    try:
        stored = await run_in_threadpool(
            functools.partial(
                store.attach,
                theme.id,
                question.id,
                made,
                question.problem,
                passed=placed.passed,
                evaluation=None if choice == NEW_EVALUATION else choice,
                choice=choice,
                known=placed.known,
                begun=begun,
            )
        )
    except ThemeError as error:
        if not await problems.discard(made):
            left = LEFT_BEHIND.format(shown(name))
            raise ThemeError(500, left) from error
        raise

    return stored


async def make_problem(
    problems: ThemeProblems,
    store: ThemeStore,
    theme_id: str,
    question_id: str,
    reuse: bool = False,
    layer: Optional[LayerStart] = None,
) -> StoredTheme:
    """
    まだ問題の無い問いの問題を作り, 問いに付ける関数

    答えとデータは, 前の問いで引き継ぐと選んだモデルを作った問題のものにする
    (problem_start). 前のモデルと次のモデルを同じ行で比べられるように, 評価に
    使う行を除いたデータを渡す (hand_rows). 前の問題で決めた分析の手順と, 選んだ
    モデルの定義と学習の設定も引き継ぐ (hand_training). 引き継がないと, 使う人が変えた
    所のほかにも前のモデルと違う所ができて, 比べた差が何の差か分からなくなる. 問題が
    消えた問いにも, 新しい問題を作って付け直せる

    問いが評価を持たなければ, 選んだものか, 前提をさかのぼって引き継ぐものにする. 前提
    に問題のある問いが 1 つも無ければ, 引き継がずに新しい問題を作る (make_blank). 別の
    ものを測ると選んだ問いは, 評価を決めないまま, 評価を問わず一番近いモデルの問題から
    始める

    前提の答えで選んだ層から組むなら, 答えとデータだけを前の問題から引き継ぎ, 分析の手
    順とモデルの定義と学習の設定は引き継がない. 別のモデルの形に合わせてあるため

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録
    theme_id: str
        テーマの識別子
    question_id: str
        問いの識別子
    reuse: bool = False
        もう問題のある問いを, 断らずにそのまま返すか
    layer: Optional[LayerStart] = None
        モデルを組む元にする, 前提の答えで選んだ層. 選ばなければ None

    Returns
    ----------
    stored: StoredTheme
        問題を付けたテーマ

    Raises
    ----------
    ThemeError
        もう問題があるか, 評価を持たないまま答えを確定しているか, 選んだ層が前提の答え
        に無いか, 引き継ぐ元の問題が消えているか, 作った問題の学習に使うフォルダが, 評
        価に使う画像を除いたものになっていなければ 409, 問いの線が引き継ぐ評価の値と比
        べられなければ 400, 問題を作れないか, 分析の手順を引き継げなければ 502. 作った
        後に失敗したら, 作った問題を消す
    StageError
        問題の一覧を読めない場合
    """
    async with problems.making[theme_id]:
        found = await run_in_threadpool(store.read, theme_id)
        theme = open_theme(found, None)
        question = get_question(theme, question_id)
        names = await problems.names()
        if question.problem in names:
            if reuse:
                return found
            raise ThemeError(409, TAKEN_QUESTION)
        check_open(question)
        chosen = find_layer(theme, question, layer) if layer else None
        start = problem_start(theme, question, names)
        if start is None:
            raise ThemeError(409, NO_SOURCE)
        source, used = start
        if source is None:
            return await make_blank(problems, store, theme, question, chosen)
        passing = used if question.evaluation is None else None
        check_line(theme.evaluation(used), question.line)
        # 消えた問題に引き継いだモデルは, もう比べる相手にしない
        inherited = renewed_inherited(theme, question, names)
        question = question.model_copy(
            update={"inherited": inherited, "evaluation": used}
        )
        name = problem_name(question)
        handed = await hand_rows(problems, store, found, question, source)
        environment = await passed_environment(
            problems, theme, question, names
        )
        made, handed = await create_next(
            problems, source, name, handed, environment
        )
        try:
            # (データを渡したときは, 除いた行の記録が必ずある)
            if handed.passed is not None and not await takes_data(
                problems, made, source, handed.data
            ):
                raise ThemeError(409, NOT_SEPARATED)
            uncarried, unset, begun = False, False, None
            if chosen is not None:
                begun, _ = await begin_from_layer(
                    problems, store, theme, chosen, made, False
                )
            else:
                await problems.carry(source, made)
                uncarried, unset = await hand_training(
                    problems, theme, question, names, source, made
                )
            stored = await run_in_threadpool(
                store.attach,
                theme_id,
                question_id,
                made,
                question.problem,
                handed.passed,
                handed.separated,
                uncarried,
                unset,
                inherited_record(theme, question, names),
                passing,
                question.evaluation_choice,
                handed.known,
                begun,
            )
        except (StageError, ThemeError) as error:
            if not await problems.discard(made):
                left = LEFT_BEHIND.format(shown(name))
                raise ThemeError(500, left) from error
            if isinstance(error, StageError):
                raise ThemeError(502, NOT_CARRIED) from error
            raise
        if question.problem is None:
            # 問題を作り直した問いでは, もう選んである方法を替えない
            stored = await start_way(problems, store, stored, question_id)

    return stored


def add_answer_routes(
    api: FastAPI,
    problems: ThemeProblems,
    store: ThemeStore,
    measures: Measures,
    firsts: Firsts,
    trials: FirstTrials,
    layers: Layers,
) -> None:
    """
    答えを確定する API を, ホームと問題のページの API に足す関数

    Parameters
    ----------
    api: FastAPI
        ホームと問題のページの API (テーマの API を足したもの)
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録
    measures: Measures
        評価用の行で測った結果を受け取るもの
    firsts: Firsts
        まだテーマに付いていない問題のために, 評価に使う行を取り分けるもの
    trials: FirstTrials
        まだテーマに付いていない問題のために, 方策を環境で動かしてもらうもの
    layers: Layers
        問いのために, モデルの層ごとに測ってもらうもの

    Returns
    ----------
    None
    """

    separating = measures.separating
    items = Items(problems, store, measures, firsts)

    async def check_listed(problem: str) -> None:
        """
        問題が一覧にあるかを確かめる関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            一覧に無い問題は 404
        """
        if not is_identifier(problem) or problem not in await problems.names():
            raise ThemeError(404, MISSING_PROBLEM)

    async def read_optional(
        stage: str, name: str, identifier: Optional[str]
    ) -> dict[str, Any]:
        """
        読めなくても答えは書ける, 推論の結果か実験の中身を読む関数

        Parameters
        ----------
        stage: str
            段階の鍵
        name: str
            段階の API のパスの頭 (results か jobs)
        identifier: Optional[str]
            推論の結果か実験のジョブの識別子. 無ければ None

        Returns
        ----------
        body: dict[str, Any]
            段階の応答. 読むものが無いか読めなければ空
        """
        if identifier is None:
            return {}
        stages = problems.client.for_request(problems.seconds)
        try:
            body = mapping(await stages.get(stage, f"/{name}/{identifier}"))
        except StageError:
            return {}

        return body

    async def read_left(problem: str, source: Source) -> int:
        """
        推論していないので, 答えの元に選べない学習の数を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        source: Source
            答えの元にするもの

        Returns
        ----------
        count: int
            left_runs の値. 実験の一覧を読めなければ 0
        """
        stages = problems.client.for_request(problems.seconds)
        try:
            jobs = await stages.get("train", "/jobs")
        except StageError:
            return 0

        return left_runs(jobs, problem, source)

    async def read_classes(detail: Mapping[str, Any]) -> list[dict[str, str]]:
        """
        画像を塗り分けるモデルの, 測るクラスの選択肢を読む関数

        Parameters
        ----------
        detail: Mapping[str, Any]
            推論の段階の GET /results/{識別子} の応答

        Returns
        ----------
        classes: list[dict[str, str]]
            mask_classes の値. 塗り分けた結果でないか, 推論パッケージを読めなければ
            空
        """
        bundle = text(detail.get("bundle_id"))
        if detail.get("output_form") != MASK_KIND or bundle is None:
            return []
        stages = problems.owner.for_request(problems.seconds)
        try:
            body = mapping(await stages.get("infer", f"/bundles/{bundle}"))
        except StageError:
            return []

        return mask_classes(body)

    async def read_ground(
        problem: str, chosen: Optional[str] = None
    ) -> Ground:
        """
        答えの下書きを作る元を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        chosen: Optional[str] = None
            並べたモデルから人が選んだものの, 推論の結果の識別子. 選んでいないか, もう
            並びに無ければ, 初めに選んであるモデルを元にする

        Returns
        ----------
        ground: Ground
            下書きの元

        Raises
        ----------
        ThemeError
            一覧に無い問題は 404, 問題のファイルを読めなければ 409
        StageError
            問題の設定か推論の段階が答えない場合
        """
        await check_listed(problem)
        try:
            stages = problems.owner.for_request(problems.seconds)
            view = await read_problem(stages, problem)
        except StageError as error:
            if error.status is None:
                raise
            raise ThemeError(409, BROKEN_PROBLEM) from error
        placed = await run_in_threadpool(store.attached, problem)
        attached = settled(placed)
        policy = await read_policy(
            problems,
            problem,
            view,
            attached[1] if attached else None,
            used_evaluation(*attached) if attached else None,
        )
        settings = read_settings(view)
        if policy is not None:
            return Ground(
                problem,
                view,
                settings,
                attached,
                policy.source,
                {},
                {},
                policy,
                placed=placed,
            )
        first = await read_source(problems, problem, attached)
        source = pick_model(first, chosen) or first
        result = source.result or {}
        detail, job = await asyncio.gather(
            read_optional("infer", "results", result.get("id")),
            read_optional("train", "jobs", result.get("job")),
        )
        origin = detail
        if first.result is not None and first.result != source.result:
            origin = await read_optional(
                "infer", "results", first.result["id"]
            )
        classes = await read_classes(origin) if attached is None else []
        ground = Ground(
            problem,
            view,
            settings,
            attached,
            source,
            detail,
            job,
            classes=classes,
            origin=origin,
            placed=placed,
        )

        return ground

    async def look_ground(
        problem: str,
        ground: Ground,
        evaluation: Optional[EvaluationInput],
        asked: Asked,
        reuse: bool = False,
        wait: bool = True,
    ) -> Looked:
        """
        評価用の行で測る問いなら測り, 今の結果から言えることを決める関数

        1 つ目の問いでは, まだテーマに付いていないか評価が決まっていないときと, 答え
        を確定した後に学習し直したときに, 評価に使う行を先に取り分ける. 方策の問題
        では, 確かめて残した環境で動かした様子を読む

        Parameters
        ----------
        problem: str
            問題の識別子
        ground: Ground
            下書きの元
        evaluation: Optional[EvaluationInput]
            問いの評価がまだ決まっていない問題の, 書きかけの評価
        asked: Asked
            書きかけの問い方と線
        reuse: bool = False
            覚えている結果があれば, 答えだけを求め直すか
        wait: bool = True
            前に時間内に終わらなかったものを, もう一度待つか

        Returns
        ----------
        looked: Looked
            今の結果から言えることと, 答えを確定するときに評価へ書く行
        """
        attached, source = ground.attached, ground.source
        stored = ground.placed[0] if ground.placed else None
        if attached is None and ground.policy is not None and ground.tries():
            return await trials.look(problem, ground.policy, asked, stored)
        metrics = ground.metrics()
        if metrics and evaluation is not None:
            looked = await firsts.look(
                problem,
                ground.view,
                ground.origin,
                source,
                evaluation,
                metrics,
                asked,
                reuse,
                wait,
                stored,
            )
            return looked
        if attached is not None and renews(attached, source):
            looked = await firsts.look_again(
                problem,
                ground.view,
                ground.origin,
                source,
                attached,
                asked,
                reuse,
                wait,
            )
            return looked
        written = evaluation.method if evaluation else ground.method()
        method = written if attached is None else ground.method()
        standing = await measures.look(
            problem, attached, method, source, asked, reuse, wait
        )
        if attached is None:
            standing = await firsts.counted(
                problem, standing, evaluation, stored
            )
        looked = Looked(standing, attached, None)

        return looked

    @api.get("/problems/{problem}/answer")
    async def get_answer(
        problem: str, chosen: Optional[str] = None
    ) -> dict[str, Any]:
        """
        答えを確定する画面の, 今のテーマと下書きを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        chosen: Optional[str] = None
            並べたモデルから人が選んだものの, 推論の結果の識別子. もう並びに無ければ, 選
            んでいないものとして返す

        Returns
        ----------
        body: dict[str, Any]
            problem (id と name), theme (付いているテーマの theme_view の値.
            付いていなければ None), question (付いている問いの識別子. この問いの
            evaluation が None なら, 何で測るかはまだ決まっておらず, ほかの値はまだテー
            マに付いていない問題と同じ),
            result (答えの元にした推論の結果の id と level (判定の色) と
            bundle (推論したモデルの推論パッケージの識別子). 方策の問題では,
            学習し終えた実験の id だけ. 無ければ None), models (並べて比べるモデル
            の数. 並べない問いでは 1 以下), left_runs (推論していないので並べて選
            べない学習の数. 並べない問いでは 0), lent (前の問いで選んだモデルをそのまま
            測るときの lent_view の値. ほかは None), lends (この問いで選んだモデルを, 次
            の「使ってよいか」の問いで作り直さずに使える測り方か),
            renewed (答えを確定した後に新しい結果が出たか), measures (評価用の
            行で測るか, 見比べてから答える問いか. True なら, 答えの下書きと選
            べる答えは空で, measure_rows が返す), sided (そのうち, 見比べて答
            える問いか), way (前のモデルと比べる方法の選択肢. way_view の値),
            trial (そのうち, 方策を環境で動かして答える問いか),
            policy (学習した方策から答える問題か), environment (まだテー
            マに付いていない方策の問題で, 学習した環境をテーマに残すことの文.
            ほかでは None), compares (前のモデルと比べる問いか), period (学習に
            使っていない新しい期間で測る評価か. 今は測れない問題でも, 画面が線
            を確かめていないことを書くのに使う), rows (評価に取り分けた行の数.
            これから取り分けるか取り直すなら None), unmatched
            (前のモデルと同じ行では比べられない理由),
            previous (次の問いに引き継ぐモデルとして選べる, 前のモデルを作った
            問題の id と name と, そのモデルの推論の結果の result. 無ければ
            None), reverted (is_reverted の値), origin (この答えの根拠にモデルが無
            いときに, この問いと同じものを測る次の問いの問題が始まる, 前のモデルを
            作った問題の id と name. 無ければ None), new_origin (同じときに, 別のも
            のを測る次の問いの問題が始まる, 評価を問わず一番近い前のモデルを作った問
            題の, origin と同じ形のもの), draft (goal, question,
            evaluation と, answer_parts の draft), verdicts, undecided,
            ground, needs_line, keeps, cautions, fixed, unfit, improved,
            worsened (answer_parts の値),
            sets_aside (次の問いへ進むと, 評価に使う行を取り分けるか.
            時間がかかることを画面が先に伝えるため), metrics (問いの評価がまだ
            決まっていない問題で, 選べる測る項目. 決まっていれば空)
        """
        ground = await read_ground(problem, chosen)
        attached, source, settings = (
            ground.attached,
            ground.source,
            ground.settings,
        )
        placed = ground.placed
        method, metrics = ground.method(), ground.metrics()
        sided = await measures.sides.pair(attached, source) is not None
        trial = ground.tries()
        waits = (
            sided or trial or is_measured(attached, source) or bool(metrics)
        )
        lined = waits and not (sided or trial)
        parts = UNFILLED
        if not waits:
            kind = (
                placed[1].kind if placed else question_draft(settings)["kind"]
            )
            asked = Asked(kind, None, None)
            standing = await measures.look(
                problem, attached, method, source, asked
            )
            parts = answer_parts(ground, standing, asked)
        evaluation = evaluation_draft(settings, is_eyed(settings, source))
        gains = gain_decision(settings, ground.detail) is not None
        evaluation["metric"] = metric_draft(
            evaluation["metric"], metrics, gains
        )
        question, kept = question_draft(settings), None
        if ground.policy is not None:
            evaluation = ground.policy.evaluation or evaluation
            question = policy_question(question)
            if ground.policy.evaluation is not None:
                kept = environment_note(ground.policy.trained.simulation)
        previous, reverted = None, False
        origin = new_origin = None
        if placed is not None:
            theme, names = (
                open_theme(placed[0], None),
                await problems.names(),
            )
            # 次の問いは, この問いで引き継いだ記録を見ずに, 一番近い前のモデルから始まる
            unset = placed[1].model_copy(update={"inherited": None})
            origin, new_origin = [
                {"id": item.problem, "name": names[item.problem]}
                if item
                else None
                for item in (
                    source_model(theme, unset, names),
                    nearest_model(theme, unset, names),
                )
            ]
        if attached is not None:
            theme, names = (
                open_theme(attached[0], None),
                await problems.names(),
            )
            model = (
                previous_model(theme, attached[1], names)
                if source.result is not None and source.lent is None
                else None
            )
            if model is not None:
                previous = {
                    "id": model.problem,
                    "name": names[model.problem],
                    "result": model.result,
                }
            if source.result is not None and source.lent is None:
                reverted = is_reverted(theme, attached[1], names)
        body = {
            "problem": {"id": problem, "name": settings.name},
            "theme": (
                await read_view(problems, placed[0]) if placed else None
            ),
            "question": placed[1].id if placed else None,
            "result": (
                {
                    "id": source.result["id"],
                    "level": level_of(source),
                    "bundle": text(ground.detail.get("bundle_id")),
                }
                if source.result
                else None
            ),
            "models": (
                len(source.models)
                if lines_up(source, method == PERIOD_METHOD) and lined
                else 1
            ),
            "left_runs": (
                await read_left(problem, source)
                if source.models and method != PERIOD_METHOD and lined
                else 0
            ),
            "renewed": source.renewed,
            "measures": waits,
            "sided": sided,
            "way": (
                None
                if source.lent
                else way_view(attached, source, ground.detail)
            ),
            "lent": lent_view(source, ground.detail),
            "lends": lined and method == "fixed",
            "trial": trial,
            "policy": source.policy,
            "environment": kept,
            "compares": ground.compares(),
            "period": method == PERIOD_METHOD,
            "rows": (
                None
                if renews(attached, source)
                else evaluation_rows(attached, source.origin(problem))
            ),
            "unit": ground.unit(),
            "unmatched": ground.unmatched(),
            "previous": previous,
            "reverted": reverted,
            "origin": origin,
            "new_origin": new_origin,
            **parts,
            "draft": {
                "goal": goal_draft(settings),
                "question": question,
                "evaluation": evaluation,
                **parts["draft"],
            },
            # 測る問いでは, 次の問いへ進むときにはもう取り分けてある
            "sets_aside": ground.takes() and not waits,
            "metrics": metrics,
        }

        return body

    async def read_before(ground: Ground, looked: Looked) -> Before:
        """
        評価に行を足せるかを決めるのに要るものを集める関数

        Parameters
        ----------
        ground: Ground
            下書きの元
        looked: Looked
            look_ground の値

        Returns
        ----------
        before: Before
            足す前に測って分かったこと
        """
        left = (
            await run_in_threadpool(store.left_records, looked.attached)
            if looked.attached is not None
            else []
        )
        # 評価がまだ決まっていない問いでは, いつでも取り分け直せる
        retakes = ground.attached is None or retakes_rows(
            open_theme(ground.attached[0], None), ground.attached[1]
        )
        apart = await apart_places(
            problems, ground.problem, ground.source, looked
        )
        before = Before(
            ground.placed,
            ground.source,
            ground.method(),
            ground.unmatched(),
            ground.policy is not None,
            ground.unit(),
            looked,
            left,
            retakes,
            apart,
        )

        return before

    async def look_before(
        problem: str,
        body: Union[ItemsInput, MeasureInput],
        asked: Asked,
        kept: bool = False,
    ) -> Before:
        """
        もう測った結果から, 評価に行を足せるかを決めるのに要るものを集める関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: Union[ItemsInput, MeasureInput]
            測ったときに送った evaluation と chosen のあるもの
        asked: Asked
            書きかけの問い方と線と範囲
        kept: bool = False
            覚えている結果だけを使い, 測り直さないか

        Returns
        ----------
        before: Before
            read_before の値

        Raises
        ----------
        ThemeError
            何で測るかがまだ決まっていないのに evaluation が無ければ 400. 覚えている結果
            だけを使うのに, 今の評価で測った結果を覚えていなければ 409
        """
        ground = await read_ground(problem, body.chosen)
        ground = ground._replace(source=ground.source._replace(kept=kept))
        if ground.metrics() and body.evaluation is None:
            raise ThemeError(400, NO_EVALUATION)
        looked = await look_ground(
            problem, ground, body.evaluation, asked, reuse=True
        )
        before = await read_before(ground, looked)

        return before

    @api.post("/problems/{problem}/measurement")
    async def measure_rows(problem: str, body: MeasureInput) -> dict[str, Any]:
        """
        評価用の行で測り, 書きかけの問いへの答えの下書きを返す関数

        見比べて答える問いでは, 測る代わりに見比べた結果を, 方策を動かして答え
        る問いでは, 動かした様子を読む. まだテーマに
        付いていない問題では, 評価に使う行を先に取り分ける. 測れないときも断ら
        ず, 理由と, 推論の結果の判定で決めた下書きを返す

        Parameters
        ----------
        problem: str
            問題の識別子
        body: MeasureInput
            kind, line, margin と, 問いの評価がまだ決まっていない問題では書きかけの
            evaluation, 覚えている結果を使うかの reuse, 並べたモデルから選んだものの
            chosen

        Returns
        ----------
        measured: dict[str, Any]
            measurement (測った結果の番号. 測れなければ None), name (測った
            結果の呼び方. 測れなければ None), reason (測れない理由), report
            (画面に出す report_view の値. 測れないか, 見比べて答える問いなら
            None), sides (見比べの様子. sides_view の値. ほかの問いでは None),
            trials (方策を動かした様子. trials_view の値. ほかの問いでは None),
            lineup (同じ問題で作ったモデルを並べて比べた様子. lineup_view の値. モデ
            ルが 1 つなら None), items (後から集めた行を足せるか. items_view の値),
            growth (足す前に知らせることと, 頼む欄の初めの値. growth_view の値. 足せ
            なければ None), added_rows (今の評価に入っている, 後から足した行の数) と,
            answer_parts の値. 足す件数の目安は estimate_items で頼む
        """
        ground = await read_ground(problem, body.chosen)
        # 開いたときと「もう一度測る」では, 間に合わなかったモデルをもう一度待つ
        ground = ground._replace(
            source=ground.source._replace(patient=not body.reuse)
        )
        asked = Asked(body.kind, body.line, body.margin)
        if ground.metrics() and body.evaluation is None:
            raise ThemeError(400, NO_EVALUATION)
        looked = await look_ground(
            problem, ground, body.evaluation, asked, reuse=body.reuse
        )
        standing, measured = looked.standing, looked.standing.measured
        if measured is None:
            raise ThemeError(409, CHANGED_THEME)
        reply = measured.reply
        rows = evaluation_rows(looked.attached, ground.source.origin(problem))
        sides, name, report = measured.sides, None, None
        if reply is not None and sides is not None:
            name = SIDED_NAME
        elif reply is not None and measured.trials is not None:
            name = name_of(measured)
        elif reply is not None:
            name, report = rows_name(reply), report_view(reply, rows)
        if report is not None and (looked.note or standing.left):
            detail = looked.note or report["detail"] or ""
            report["detail"] = f"{detail}{standing.left}"
        addable = items_view(await read_before(ground, looked), body.kind)
        growth = None
        if addable["reason"] is None:
            growth = await run_in_threadpool(
                growth_view, looked, ground.settings.handoff
            )
        found = {
            "measurement": measured.number(),
            "name": name,
            "reason": measured.reason,
            "separable": measured.few,
            "report": report,
            "sides": sides,
            "trials": measured.trials,
            "lineup": measured.lineup and measured.lineup["view"],
            "items": addable,
            "growth": growth,
            "added_rows": added_rows(looked.attached),
            **answer_parts(ground, standing, asked),
        }

        return found

    @api.post("/problems/{problem}/needed-items")
    async def estimate_items(
        problem: str, body: NeededInput
    ) -> dict[str, Any]:
        """
        まだ言い切れない答えが, あと何件足せば言い切れそうかの目安を返す関数

        測った結果を待たせないように, 測り終えた後に別に頼んでもらう. 測り直しも, 行の取
        り分け直しもしない. ほかの画面で行を足したときなど, 見ていた結果が今のものでなけれ
        ば, 見ているものと合わない目安を出さないように断る. 今のもののままなら, 答えを求め
        直せなくても断らない. 読み直しても同じことが続くため

        Parameters
        ----------
        problem: str
            問題の識別子
        body: NeededInput
            見ていた結果の measurement と, 測ったときに送った kind, line, margin,
            evaluation, chosen

        Returns
        ----------
        view: dict[str, Any]
            needed_view の値. 足せない問いと, 時間を置けば読めるかもしれない失敗で今
            の結果を読めないときは, 見積もれないときと同じ値

        Raises
        ----------
        ThemeError
            見ていた結果が今の評価で測ったものでないか, 起動し直した後などで, 今の評価で
            測った結果を覚えていなければ 409
        """
        asked = Asked(body.kind, body.line, body.margin)
        before = await look_before(problem, body, asked, kept=True)
        measured = before.looked.standing.measured
        # 推論の段階が落ちているときなどは, 見ていた結果が替わったかも分からない
        passing = measured is not None and measured.passing
        number = measured.number() if measured else None
        if number != body.measurement and not passing:
            raise ThemeError(409, UNKEPT)
        addable = items_view(before, body.kind)["reason"] is None
        view = await needed_view(
            measures.candidates, before.looked if addable else None, asked
        )

        return view

    @api.post("/problems/{problem}/evaluation-items")
    async def add_items(problem: str, body: ItemsInput) -> dict[str, Any]:
        """
        言い切れない問いの評価に, 後から集めた行を足す関数

        大きなデータでは, 取り分けと同じくらい時間がかかる. 途中で画面を閉じても足し終
        え, 同じものをもう一度送れば, 足さずに同じ結果を返す. 足せないときも断らず, 評
        価を元のままにして理由を返す. 足した後は, もう一度測ること

        Parameters
        ----------
        problem: str
            問題の識別子
        body: ItemsInput
            data (足すデータの source と options), key_columns (同じ人や物を表す列) と,
            見ていたテーマの revision, 見ていた結果の measurement と, それを測ったとき
            に送った kind, line, margin, evaluation, chosen. 外れた行を足し直すなら,
            left_digest (中身がこの値と違うデータは, どの線でも足さない)

        Returns
        ----------
        view: dict[str, Any]
            outcome_view の値と, source (1 行も足せなかったときの source_state の値. ほか
            は None)
        """
        await check_listed(problem)
        left: list[Dropped] = []

        async def look() -> Before:
            asked = Asked(body.kind, body.line, body.margin)
            before = await look_before(problem, body, asked)
            left.extend(before.left)
            return before

        view = await items.add(problem, body, look)
        view["source"] = (
            None
            if view["added"]
            else await run_in_threadpool(
                source_state, left, body.data, body.left_digest
            )
        )

        return view

    @api.post("/problems/{problem}/side-by-side", status_code=201)
    async def start_sides(
        problem: str, chosen: Optional[str] = None
    ) -> dict[str, Any]:
        """
        前のモデルと新しいモデルが作ったものの見比べを始める関数

        前に始めていれば, その続きを開く

        Parameters
        ----------
        problem: str
            問題の識別子
        chosen: Optional[str] = None
            並べたモデルから人が選んだものの, 推論の結果の識別子. 選んでいないか, もう
            並びに無ければ, 一番新しいモデルを見比べる

        Returns
        ----------
        view: dict[str, Any]
            path (推論の段階の中の, 見比べる画面のパス)
        """
        await check_listed(problem)
        attached = await run_in_threadpool(store.attached, problem)
        source = await read_source(problems, problem, attached)
        source = pick_model(source, chosen) or source
        pair = await measures.sides.pair(attached, source)
        view = {"path": await measures.sides.start(pair)}

        return view

    @api.post("/problems/{problem}/comparison-way")
    async def change_way(problem: str, body: WayInput) -> dict[str, Any]:
        """
        文を作るモデルを, 前のモデルとどう比べて答えるかを選ぶ関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: WayInput
            way (numbers は正解との近さの数字, eye は人の見比べ) と, 見ていた
            テーマの revision

        Returns
        ----------
        view: dict[str, Any]
            way (選んだ方法). 方法を選べない問いは 409
        """
        ground = await read_ground(problem)
        attached = ground.attached
        choices = way_view(attached, ground.source, ground.detail)
        if attached is None or choices is None:
            raise ThemeError(409, NOT_CHOOSABLE)
        await run_in_threadpool(
            choose_way,
            store,
            attached[0].id,
            body.revision,
            attached[1].id,
            body.way,
        )

        return {"way": body.way}

    @api.post("/problems/{problem}/answer", status_code=201)
    async def confirm_answer(
        problem: str, body: AnswerInput
    ) -> dict[str, Any]:
        """
        問題の答えを確定し, 次の問いがあれば, その問題を作る関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: AnswerInput
            question, conclusion (次の問いに引き継ぐモデルの carries を含む),
            next_question と, 見ていたテーマの revision, 推論の結果の result, 並べた
            モデルから選んだものの chosen (選んでいなければ省く),
            同じ行で測った結果の measurement, 前のモデルの推論の結果の previous,
            次の問いの問題も作るかの with_problem (省けば作る). まだテーマに付いて
            いない問題では, revision の代わりに goal と evaluation, テーマに付いてい
            ても問いの evaluation が None なら, revision と evaluation

        Returns
        ----------
        view: dict[str, Any]
            theme (theme_view の値), question (確定した問いの識別子), next
            (次の問いの question と problem の識別子と, 選んだモデルを作り直さずに
            答えられるかの borrows. 次の問いを送らなければ None), failure (答えは
            確定したが, 次の問いの問題を作れなかった理由. 作れたか, 作らないと選んで
            いれば None. 作れなかったか作らないときは next の problem は None で, 問
            いごと消されていれば next も None)
        """
        await check_listed(problem)
        # 見ていた後に変わっていれば, 中身を確かめる前に知らせる (中身の断り方
        # は, 変わる前のテーマを見て書いた人には意味が通らないため)
        placed = await run_in_threadpool(store.attached, problem)
        if placed is not None:
            open_theme(placed[0], body.revision or "")
        elif body.revision is not None:
            raise ThemeError(409, CHANGED_THEME)
        attached = settled(placed)
        needs_line, rows, carried, tried = True, None, None, False
        kept = borrowed = candidates = None
        if body.conclusion is not None:
            question = attached[1] if attached else None
            await check_evidence(problems, question, body.conclusion.evidence)
            # 何で測るかをまだ決めていない問題でも, 問いがあれば層ごとに測れる
            await layers.check(
                placed[0].id if placed else None,
                placed[1] if placed else None,
                body.conclusion.evidence,
            )
            used = used_evaluation(*attached) if attached else body.evaluation
            source = await read_used(problems, problem, attached, used)
            picked = pick_model(source, body.chosen)
            if picked is None or body.result != (
                picked.result and picked.result["id"]
            ):
                raise ThemeError(409, CHANGED_RESULT)
            source = picked
            carried = carried_record(
                attached[0].theme if attached else None,
                question,
                body.conclusion,
                await problems.names() if body.conclusion.carries else (),
                body.previous,
            )
            kind, line, margin = (
                body.question.kind,
                body.question.line,
                body.question.margin,
            )
            asked = Asked(kind, line, margin)
            # 測れなかったのを見て書いた答えなら, もう一度は待たせない
            wait = body.measurement is not None
            if attached is None or renews(attached, source):
                # 取り分けるには, 問題の設定と推論の結果の中身も要る
                ground = (await read_ground(problem, body.chosen))._replace(
                    attached=attached, source=source, placed=placed
                )
                looked = await look_ground(
                    problem, ground, body.evaluation, asked, wait=wait
                )
                standing, rows = looked.standing, looked.rows
                kept = looked.trial
            else:
                standing = await measures.look(
                    problem,
                    attached,
                    used.method if used else None,
                    source,
                    asked,
                    wait=wait,
                )
            check_measured(standing.measured, body.measurement)
            check_answer(standing, kind, body.conclusion)
            conclusion = with_fixed(
                body.conclusion,
                standing.measured,
                standing.unchecked,
                standing.looked,
                standing.gone,
            )
            body = body.model_copy(update={"conclusion": conclusion})
            needs_line = standing.choices.needs_line
            seen = standing.measured
            tried = bool(seen and seen.trials and seen.reply)
            borrowed = borrowed_record(source.lent, source.result)
            candidates = await measures.count_compared(
                attached, source, standing, conclusion.carries
            )
        elif attached is not None:
            question = attached[1]
            check_left(
                question,
                await problems.names() if chosen_previous(question) else (),
                body.previous,
            )
        answered = await run_in_threadpool(
            store.answer,
            problem,
            body,
            needs_line,
            rows=rows,
            carried=carried,
            tried=tried,
            trial=kept,
            borrowed=borrowed,
            candidates=candidates,
        )
        stored = await measures.trials.keep_answered(
            answered.stored, answered.question_id
        )
        failure = None
        if answered.next_id is not None and body.with_problem:
            try:
                stored = await make_problem(
                    problems, store, stored.id, answered.next_id, reuse=True
                )
            except ThemeError as error:
                failure = error.detail
            except StageError:
                failure = NOT_MADE
        if failure is not None:
            # 問題を作っている間に, 別の窓で直されていることがある
            stored = await run_in_threadpool(store.read, stored.id)
        added = (
            stored.theme.question(answered.next_id)
            if stored.theme and answered.next_id
            else None
        )
        following = (
            {
                "question": added.id,
                "problem": added.problem,
                "borrows": added.borrows,
            }
            if added
            else None
        )
        view = {
            "theme": await read_view(problems, stored),
            "question": answered.question_id,
            "next": following,
            "failure": failure,
        }

        return view

    @api.get("/problems/{problem}/evaluation-rows")
    async def get_held_rows(problem: str) -> dict[str, Any]:
        """
        問題のデータに入っている, 評価に使う行の数を返す関数

        大きなデータでは時間がかかるので, 問題のページとは別に読む

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        view: dict[str, Any]
            held_view の値. 行を取り分けたモデルが残っていないか, 推論の段階が
            答えなければ, 入っていないときと同じ
        """
        await check_listed(problem)
        try:
            found = await separating.look(problem)
        except (Unmatched, StageError):
            found = None
        view = held_view(found)

        return view

    @api.post("/problems/{problem}/evaluation-rows")
    async def take_held_rows(problem: str) -> dict[str, Any]:
        """
        問題のデータを, 評価に使う行を除いた残りの行に替える関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        view: dict[str, Any]
            除いた行の held_view の値
        """
        await check_listed(problem)
        view = held_view(await separating.take(problem))

        return view

    @api.post(
        "/themes/{theme_id}/questions/{question_id}/problem", status_code=201
    )
    async def add_problem(
        theme_id: str, question_id: str, body: BeginInput
    ) -> dict[str, Any]:
        """
        まだ問題の無い問いの問題を, 前の問題の答えとデータを引き継いで作る
        関数. 前提をさかのぼっても問題のある問いが無ければ, 問いの文を名前にした新し
        い問題を作る

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: BeginInput
            見ていたテーマの revision と, 前提の答えで選んだ層から組むなら, その層

        Returns
        ----------
        view: dict[str, Any]
            問題を付けたテーマ (theme_view の値)
        """
        found = await run_in_threadpool(store.read, theme_id)
        open_theme(found, body.revision)
        stored = await make_problem(
            problems, store, theme_id, question_id, layer=body.layer
        )
        view = await read_view(problems, stored)

        return view
