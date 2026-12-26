"""
答えの元にする推論の結果と, その判定で選べる答えを決めるモジュール

まだ言い切れないものは結論にしない. 推論の結果の判定の色と「使ってよいか」の
答えは, 値の名前が同じでも意味が違う (判定の unclear は「差がはっきりしない」,
答えの unclear は「条件付き」) ので, そのまま写さずにここで対応を決める. 画面に
出す選択肢と, 確定するときの確認は, どちらもここの値を使う
"""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple, Optional

from ml_studio.names import screen_names
from ml_studio.stages import part_names, read_results, text
from ml_studio.theme_drafts import short_reason
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    DATA_METHODS,
    VERDICT_NAMES,
    Evaluation,
    Question,
)
from ml_studio.theme_store import Attached, StoredTheme, ThemeError

# データで測る問いで, 判定の色ごとに選べる「使ってよいか」の答え. ここに無い色
# (差がはっきりしない, 判定できない) では, どの答えも言い切れない. 良い結果でも,
# 線に届いているかは確かめていないので, 使ってよいとは決めつけない
LEVEL_VERDICTS = {
    "good": tuple(VERDICT_NAMES),
    "bad": ("bad",),
}

# 判定の色ごとの, 先に選んでおく答え
VERDICT_DRAFTS = {"good": "unclear", "bad": "bad"}

# 答えを確定できない理由と, 次にすることの文
NO_RESULT = "この問題には、推論の結果がまだありません。"
NO_RESULT_NEXT = "推論まで進めてから、もう一度開いてください。"
NO_CHAIN = "この問題には、段をつないだ推論の結果がまだありません。"
NO_CHAIN_NEXT = (
    "推論の段階で段をつないで推論してから、もう一度開いてください。"
)
UNDECIDED_RESULT = "最も新しい推論の結果が「{}」になっています。"

# 推論の段階の中の, 結果の画面のパスの頭
RESULT_PATH = "/results/"

# 推論の結果を読めないときの, review_state の値
UNREAD_STATE = {"renewed": False, "decidable": True}

# 確定を断るときの文
UNDECIDED = "推論の結果からはまだ言い切れないので、答えを確定できません。{}{}"
UNMATCHED = "推論の結果の判定が「{}」なので、選べる答えは「{}」だけです。"


# 問題の推論の結果のうち, 答えの元にするもの. result は read_results の項目 (結果が
# 無ければ None), renewed は答えを確定した後に新しい結果が出たか, parted は
# 段に分けた問題か
class Source(NamedTuple):
    result: Optional[dict[str, Any]]
    renewed: bool
    parted: bool


# 元にした結果から選べる「使ってよいか」の答えと, 言い切れない理由 (reason は何が
# 足りないか, next は次にすること, path は推論の段階の中の結果の画面. 結果が無ければ
# None). 言い切れるときの undecided は None
class Choices(NamedTuple):
    verdicts: tuple[str, ...]
    undecided: Optional[dict[str, Optional[str]]]


def final_results(
    items: Sequence[dict[str, Any]], parted: bool
) -> list[dict[str, Any]]:
    """
    推論の結果のうち, 問題の最終の答えになるものだけを返す関数

    段に分けた問題では, 1 つの段だけの結果は最終の答えではないので除く

    Parameters
    ----------
    items: Sequence[dict[str, Any]]
        read_results の項目
    parted: bool
        段に分けた問題か

    Returns
    ----------
    found: list[dict[str, Any]]
        items と同じ順の項目
    """
    found = [item for item in items if item["chain"] or not parted]

    return found


def used_results(problem: str, question: Optional[Question]) -> set[str]:
    """
    最後に確定した答えが根拠にした, この問題の推論の結果を集める関数

    Parameters
    ----------
    problem: str
        問題の識別子
    question: Optional[Question]
        問題の付いた問い. まだテーマに無ければ None

    Returns
    ----------
    used: set[str]
        推論の結果の識別子
    """
    latest = question.latest() if question else None
    used = {
        item.id
        for item in (latest.evidence if latest else [])
        if item.kind == "result" and item.problem == problem
    }

    return used


def is_renewed(
    problem: str,
    items: Sequence[Mapping[str, Any]],
    question: Optional[Question],
) -> bool:
    """
    答えを確定した後に, 新しい推論の結果が出たかを返す関数

    Parameters
    ----------
    problem: str
        問題の識別子
    items: Sequence[Mapping[str, Any]]
        final_results の項目 (新しい順)
    question: Optional[Question]
        問題の付いた問い. まだテーマに無ければ None

    Returns
    ----------
    renewed: bool
        最も新しい結果が, 最後の答えの根拠に無く, 確定より後にできていれば
        True. 答えをまだ確定していないか, 時刻を読めなければ False
    """
    latest = question.latest() if question else None
    if latest is None or not items:
        return False
    newest = items[0]
    if newest["id"] in used_results(problem, question):
        return False
    try:
        made = datetime.fromisoformat(newest["created_at"] or "")
    except ValueError:
        return False
    renewed = made.astimezone() > latest.confirmed_at

    return renewed


def pick_source(
    problem: str,
    items: Sequence[dict[str, Any]],
    question: Optional[Question],
    parted: bool,
) -> Source:
    """
    推論の結果から, 答えの元にするものを選ぶ関数

    確定した答えがあり, その後に新しい結果が出ていなければ, 答えの根拠にした
    結果を選ぶ. ほかは最も新しい結果を選ぶ

    Parameters
    ----------
    problem: str
        問題の識別子
    items: Sequence[dict[str, Any]]
        read_results の項目 (新しい順)
    question: Optional[Question]
        問題の付いた問い. まだテーマに無ければ None
    parted: bool
        段に分けた問題か

    Returns
    ----------
    source: Source
        答えの元にするもの
    """
    found = final_results(items, parted)
    renewed = is_renewed(problem, found, question)
    used = set() if renewed else used_results(problem, question)
    kept = next((item for item in found if item["id"] in used), None)
    newest = found[0] if found else None
    source = Source(kept or newest, renewed, parted)

    return source


async def read_source(
    problems: ThemeProblems, problem: str, question: Optional[Question]
) -> Source:
    """
    問題の推論の結果を読み, 答えの元にするものを選ぶ関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    question: Optional[Question]
        問題の付いた問い. まだテーマに無ければ None

    Returns
    ----------
    source: Source
        答えの元にするもの

    Raises
    ----------
    StageError
        問題の設定か推論の段階が答えない場合
    """
    rows, items = await asyncio.gather(
        problems.rows(),
        read_results(problems.client.for_request(problems.seconds), problem),
    )
    row = rows.get(problem, {})
    parted = bool(part_names(row.get("parts")))
    source = pick_source(problem, items, question, parted)

    return source


def level_of(source: Source) -> str:
    """
    元にした推論の結果の判定の色を返す関数

    Parameters
    ----------
    source: Source
        答えの元にするもの

    Returns
    ----------
    level: str
        good, unclear, bad, unknown のどれか. 結果か判定が無ければ unknown
    """
    brief = (source.result or {}).get("brief") or {}
    level = text(brief.get("level")) or "unknown"

    return level


def choices_of(source: Source, method: Optional[str]) -> Choices:
    """
    元にした推論の結果の判定から, 選べる答えと言い切れない理由を決める関数

    人の目や環境で確かめる評価は, 推論の結果だけでは判定できないことが多い.
    判定が無いときは, 確かめた本人が 3 つから選ぶ

    Parameters
    ----------
    source: Source
        答えの元にするもの
    method: Optional[str]
        評価の測り方. 評価が無ければ None

    Returns
    ----------
    choices: Choices
        選べる答えと, 言い切れない理由
    """
    level, result = level_of(source), source.result
    if level in LEVEL_VERDICTS:
        return Choices(LEVEL_VERDICTS[level], None)
    if level == "unknown" and method not in DATA_METHODS:
        return Choices(tuple(VERDICT_NAMES), None)
    if result is None:
        words = (
            (NO_CHAIN, NO_CHAIN_NEXT)
            if source.parted
            else (NO_RESULT, NO_RESULT_NEXT)
        )
        return Choices(
            (), {"reason": words[0], "next": words[1], "path": None}
        )
    brief = result.get("brief") or {}
    badge = screen_names()["level_badges"][level]
    choices = Choices(
        (),
        {
            "reason": UNDECIDED_RESULT.format(badge) + short_reason(brief),
            "next": text(brief.get("next")) or "",
            "path": f"{RESULT_PATH}{result['id']}",
        },
    )

    return choices


def used_evaluation(
    stored: StoredTheme, question: Question
) -> Optional[Evaluation]:
    """
    問いが使う評価を返す関数

    Parameters
    ----------
    stored: StoredTheme
        問いのあるテーマ
    question: Question
        問い

    Returns
    ----------
    evaluation: Optional[Evaluation]
        評価. テーマを読めないか評価が無ければ None
    """
    theme = stored.theme
    evaluation = theme.evaluation(question.evaluation) if theme else None

    return evaluation


def undecided_of(
    source: Source, method: Optional[str], kind: str
) -> Optional[dict[str, Optional[str]]]:
    """
    問い方も見て, 元にした推論の結果から答えを言い切れない理由を返す関数

    「どうなっているか」の問いは, 分かったことだけを残すので, いつも確定できる

    Parameters
    ----------
    source: Source
        答えの元にするもの
    method: Optional[str]
        評価の測り方. 評価が無ければ None
    kind: str
        問い方

    Returns
    ----------
    undecided: Optional[dict[str, Optional[str]]]
        Choices の undecided. 言い切れるときは None
    """
    undecided = (
        None if kind == "describe" else choices_of(source, method).undecided
    )

    return undecided


def needs_results(
    problem: str,
    question: Question,
    review: bool,
    progress: Optional[Mapping[str, Any]],
) -> bool:
    """
    一覧で, 問題のページと同じことを勧めるのに, 推論の結果まで読むかを決める
    関数

    推論まで済んだ問題では, 推論の段階の次にすることが, 最も新しい結果の画面を
    指す (段に分けた問題では, 段をつないだ結果). その結果が答えの根拠にあれば,
    答えた後に新しい結果は出ていないので読まない. ほかの所を指していれば,
    答えの見直しより先に段階を進めるので読まない

    Parameters
    ----------
    problem: str
        問題の識別子
    question: Question
        問題の付いた問い
    review: bool
        答えの元にしたものが変わり, 見直しが必要か. 必要なら, 確定し直せるか
        を知るために必ず読む
    progress: Optional[Mapping[str, Any]]
        推論の段階の進み (next を入れて読んだもの). 読めなければ None

    Returns
    ----------
    needed: bool
        読むか. まだ答えていない問いは読まない
    """
    if question.latest() is None:
        return False
    if review:
        return True
    step = (progress or {}).get("next") or {}
    path = text(step.get("path")) or ""
    newest = path.removeprefix(RESULT_PATH)
    needed = path.startswith(RESULT_PATH) and newest not in used_results(
        problem, question
    )

    return needed


def review_state(
    problem: str,
    items: Sequence[dict[str, Any]],
    attached: Optional[Attached],
    parted: bool,
) -> dict[str, bool]:
    """
    問題のページに出す, 答えを見直すかどうかの値を作る関数

    Parameters
    ----------
    problem: str
        問題の識別子
    items: Sequence[dict[str, Any]]
        read_results の項目 (新しい順)
    attached: Optional[Attached]
        問題の付いたテーマと問い. 付いていなければ None
    parted: bool
        段に分けた問題か

    Returns
    ----------
    state: dict[str, bool]
        renewed (答えを確定した後に新しい結果が出たか) と, decidable (答えの
        元にする結果で, 答えを確定し直せるか)
    """
    if attached is None:
        return dict(UNREAD_STATE)
    stored, question = attached
    source = pick_source(problem, items, question, parted)
    used = used_evaluation(stored, question)
    undecided = undecided_of(
        source, used.method if used else None, question.kind
    )
    state = {"renewed": source.renewed, "decidable": undecided is None}

    return state


def check_decided(
    source: Source, method: Optional[str], kind: str, verdict: Optional[str]
) -> None:
    """
    元にした推論の結果から言い切れる答えかを確かめる関数

    Parameters
    ----------
    source: Source
        答えの元にするもの
    method: Optional[str]
        評価の測り方. 評価が無ければ None
    kind: str
        問い方
    verdict: Optional[str]
        「使ってよいか」の答え. ほかの問い方では None

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        結果が無いか言い切れない判定の場合と, 判定に合わない答えの場合は 400
    """
    undecided = undecided_of(source, method, kind)
    if undecided is not None:
        raise ThemeError(
            400, UNDECIDED.format(undecided["reason"], undecided["next"])
        )
    verdicts = choices_of(source, method).verdicts
    if kind != "describe" and verdict is not None and verdict not in verdicts:
        names = "」「".join(VERDICT_NAMES[item] for item in verdicts)
        badge = screen_names()["level_badges"][level_of(source)]
        raise ThemeError(400, UNMATCHED.format(badge, names))
