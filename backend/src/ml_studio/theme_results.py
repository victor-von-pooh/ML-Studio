"""
答えの元にする推論の結果と, 選べる答えを決めるモジュール

評価用の行か, 学習に使っていない新しい期間で測った答えがあれば, それで決める. 無け
れば, 推論の結果の判定で決める. 使い分けは decide だけで行い, 画面に出す選択肢と, 確定するときの確認は, どち
らもここの値を使う

1 つ目の問い (前の問いが無い問い) には比べる前のモデルが無いので, 新しいモデル
だけを測る. 2 つ目からの問いでは, 前のモデルも同じ行で測る

まだ言い切れないものは結論にしない. 推論の結果の判定の色と「使ってよいか」の
答えは, 値の名前が同じでも意味が違う (判定の unclear は「差がはっきりしない」,
答えの unclear は「条件付き」) ので, そのまま写さずにここで対応を決める. 測った
答えは, 同じ問いへの答えなのでそのまま使う
"""

import asyncio
import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from hashlib import sha256
from typing import Any, NamedTuple, Optional

from ml_quest import USABLE_NAMES

from ml_studio.names import screen_names
from ml_studio.stages import part_names, read_results, text
from ml_studio.theme_added import since_lost
from ml_studio.theme_borrows import (
    BACK_TO_USABLE,
    NO_LENT,
    NO_LENT_NEXT,
    ONLY_USABLE,
    Lent,
    borrowed_model,
    is_replaced,
    read_lent,
)
from ml_studio.theme_drafts import mapping, short_reason, split_sentences
from ml_studio.theme_looks import LOOKS_KEY, PICKED_KEY
from ml_studio.theme_period import (
    ALONE_PERIOD,
    COMPARED_PERIOD,
    PERIOD_METHOD,
    UNDECIDED_PERIOD,
    is_moving,
    period_of,
    wait_text,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    DATA_METHODS,
    MODEL_KINDS,
    VERDICT_NAMES,
    Evaluation,
    Evidence,
    Question,
    Theme,
    ancestors,
    had_problem,
    is_same_evaluation,
    lineage_digests,
)
from ml_studio.theme_store import (
    Attached,
    StoredTheme,
    ThemeError,
    settled,
)
from ml_studio.theme_units import ROWS, reply_unit, worded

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
NO_POLICY = "この問題には、学習し終えた方策がまだありません。"
NO_POLICY_NEXT = "学習を終えてから、もう一度開いてください。"
NO_CHAIN_NEXT = (
    "推論の段階で段をつないで推論してから、もう一度開いてください。"
)
UNDECIDED_RESULT = "最も新しい推論の結果が「{}」になっています。"
UNDECIDED_ROWS = "{}からは、まだ言い切れません。"
UNDECIDED_CHOICE = "前のモデルと同じ行で比べられていません。"
UNANSWERED = "{}から、答えを求められませんでした。{}"
OPEN_AGAIN = "画面を開き直して、もう一度測ってください。"

# 選べる答えを決めたもの (「...なので、「条件付き」だけを選べます。」と続ける)
RESULT_GROUND = "推論の結果の判定が「{}」"
ROWS_GROUND = "{}が「{}」"

# 評価に取り分けた行で測った結果の呼び方. 前のモデルを測れなかったときは, 同じ
# 行で比べたように書かない
COMPARED_ROWS = "前のモデルと同じ行で測った結果"
ALONE_ROWS = "評価用の行で測った結果"

# 推論の段階の中の, 結果の画面のパスの頭
RESULT_PATH = "/results/"

# 推論の結果を読めないときの, review_state の値
UNREAD_STATE = {"renewed": False, "decidable": True}

# 確定を断るときの文
UNDECIDED = "まだ言い切れないので、答えを確定できません。{}{}"
UNMATCHED = "{}なので、選べる答えは「{}」だけです。"


# 答えを求める問い. 文は答えに関わらないので, 今の問いのものを使う
class Asked(NamedTuple):
    kind: str
    line: Optional[float]
    margin: Optional[float]


# 問題の推論の結果のうち, 答えの元にするもの. result は read_results の項目 (結果が
# 無ければ None), renewed は答えを確定した後に新しい結果が出たか, parted は
# 段に分けた問題か, policy は, 推論の結果の代わりに, 方策を学習した実験を元にするか.
# models は, この問題で作って推論まで済んだモデルごとの項目 (新しい順. result と同じモ
# デルでは result そのもの), patient は, 前に時間内に測り終わらなかったほかのモデルを,
# もう一度待つか, kept は, 覚えている結果だけを使い, 無ければ測らずに断るか. lent は, 前
# の問いで選んだモデルを借りているときの, そのモデルのこと. result はこの問いの問題でなく,
# lent の problem で作ったモデルのものになる. missing は, 借りるはずのモデルが残っていな
# いか
class Source(NamedTuple):
    result: Optional[dict[str, Any]]
    renewed: bool
    parted: bool
    policy: bool = False
    models: tuple[dict[str, Any], ...] = ()
    patient: bool = False
    kept: bool = False
    lent: Optional[Lent] = None
    missing: bool = False

    def origin(self, problem: str) -> str:
        """
        答えの元にするモデルを作った問題を返す関数

        Parameters
        ----------
        problem: str
            答える問いの問題の識別子

        Returns
        ----------
        origin: str
            前の問いで選んだモデルを借りていれば, それを作った問題. ほかは problem
        """
        origin = problem if self.lent is None else self.lent.problem

        return origin


# 評価用の行で測った結果. reply は推論の段階の測る API の返事 (測れなければ None
# で, reason に理由), late は時間内に測り終わらなかったか, passing は時間を置けば
# 測れるかもしれない失敗か (推論の段階が落ちているときなど). 問い方と線が違っても
# 測った結果は同じなので, 答えを求められなかっただけなら reply を残す. refused は,
# 新しいモデルか評価の行の何かが合わないと, 推論の段階が断ったか. 足した列の値を入
# れた行で測ったときは, reply の widened に外した行の数などを足しておく. 1 つ目の問
# いでは, 前のモデルの話を文に出さないように, reply の first を真にしておく. few は,
# 測れる行が少なすぎて測らなかったが, 評価に使う行を除いたデータに替えて学習し直せば
# 比べられるか. sides は, 人が見比べて答える問いの見比べの様子 (theme_sides の
# sides_view の値. 行で測る問いでは None), trials は, 方策を環境で動かして比べる
# 問いの様子 (theme_trials の trials_view の値. ほかの問いでは None). free は, 今の
# 作りでは誰が何をしても測れない問題か. lineup は, この問題で作ったモデルを並べて比べ
# た様子 (theme_candidates の lineup_view の値の view と, どのモデルをどの行で測ったかの
# marks と, 評価の行を学習に使っていて比べられないモデルの apart. モデルが 1 つなら
# None)
class Measured(NamedTuple):
    reply: Optional[dict[str, Any]]
    reason: Optional[str] = None
    late: bool = False
    passing: bool = False
    refused: bool = False
    few: bool = False
    sides: Optional[dict[str, Any]] = None
    trials: Optional[dict[str, Any]] = None
    free: bool = False
    lineup: Optional[dict[str, Any]] = None

    def number(self) -> Optional[str]:
        """
        測った結果の番号を返す関数

        新しいモデルだけでなく, 並べて見せる相手のどれか 1 つでも替わったか,
        測れるかが変わったら, 違う番号になる

        Parameters
        ----------
        None

        Returns
        ----------
        number: Optional[str]
            推論の段階が付けた番号と, 測れない理由から作った番号. 測れて
            いなければ None
        """
        if self.reply is None:
            return None
        rivals = [
            mapping(self.reply.get(key))
            for key in ("other", "current", "simple")
        ]
        looks, picked = [
            self.reply.get(key) for key in (LOOKS_KEY, PICKED_KEY)
        ]
        parts = [
            self.reply["measurement"]["id"],
            self.reply.get("gap_reason"),
            *(
                [
                    mapping(rival.get("measurement")).get("id"),
                    rival.get("candidates"),
                    rival.get("reason"),
                ]
                for rival in rivals
            ),
            # モデルが 1 つなら, 並べる仕組みを入れる前と同じ番号にする
            *([self.lineup["marks"]] if self.lineup else []),
            # 行を足した回数が違えば, 同じ数を測っていても, 言えることが違う
            *([{LOOKS_KEY: looks}] if looks else []),
            # 前の問いで何個から選んだかが違うときも同じ
            *([{PICKED_KEY: picked}] if picked else []),
        ]
        content = json.dumps(parts, ensure_ascii=False).encode()
        number = f"r-{sha256(content).hexdigest()[:32]}"

        return number


# 選べる「使ってよいか」の答えと, 言い切れない理由 (reason は何が足りないか, next
# は次にすること, path は推論の段階の中の結果の画面. 開くものが無ければ None). 言い
# 切れるときの undecided は None. ground は選べる答えを決めたもの, needs_line は
# 「使ってよい」と答えるのに線が要るか, draft は先に選んでおく答え
class Choices(NamedTuple):
    verdicts: tuple[str, ...]
    undecided: Optional[dict[str, Optional[str]]]
    ground: str
    needs_line: bool
    draft: Optional[str]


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
        推論の結果か, 実験の識別子
    """
    latest = question.latest() if question else None
    used = {
        item.id
        for item in (latest.evidence if latest else [])
        if item.id is not None
        and item.kind in MODEL_KINDS
        and item.problem == problem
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
        True. 前の問いで選んだモデルを借りて答えていれば, この問題の結果はいつも新しい.
        答えをまだ確定していないか, 時刻を読めなければ False
    """
    latest = question.latest() if question else None
    if latest is None or not items:
        return False
    if latest.borrowed is not None:
        return True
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

    return with_models(source, found)


def with_models(source: Source, items: Sequence[dict[str, Any]]) -> Source:
    """
    この問題で作ったモデルの並びを, 答えの元にするものに足す関数

    推論し直しただけの結果を別のモデルに数えないように, 推論パッケージごとに 1 つにする

    Parameters
    ----------
    source: Source
        答えの元にするもの
    items: Sequence[dict[str, Any]]
        final_results の項目 (新しい順)

    Returns
    ----------
    added: Source
        models を足したもの. 段に分けた問題か, 推論パッケージの識別子が無ければそのまま
    """
    result = source.result
    if result is None or source.parted or not result.get("bundle_id"):
        return source
    found = {result["bundle_id"]: result}
    for item in items:
        if item.get("bundle_id") and not (item["chain"] or item["part"]):
            found.setdefault(item["bundle_id"], item)
    models = sorted(
        found.values(), key=lambda item: item["created_at"] or "", reverse=True
    )
    added = source._replace(models=tuple(models))

    return added


def pick_model(source: Source, chosen: Optional[str]) -> Optional[Source]:
    """
    答えの元にするものを, 人が並びから選んだモデルに替える関数

    Parameters
    ----------
    source: Source
        答えの元にするもの
    chosen: Optional[str]
        選んだモデルの推論の結果の識別子. 選んでいなければ None

    Returns
    ----------
    picked: Optional[Source]
        選んだモデルに替えたもの. 選んでいなければ source. 並びに無ければ None
    """
    if chosen is None or (source.result and source.result["id"] == chosen):
        return source
    found = next(
        (item for item in source.models if item["id"] == chosen), None
    )
    picked = source._replace(result=found) if found else None

    return picked


async def borrow_source(
    problems: ThemeProblems,
    attached: Attached,
    names: Optional[Mapping[str, str]] = None,
) -> Optional[Source]:
    """
    推論の結果が無い問題の問いで, 前の問いで選んだモデルを, 答えの元にする関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    attached: Attached
        テーマと, 推論の結果が無い問題の付いた問い
    names: Optional[Mapping[str, str]] = None
        今ある問題の名前. まだ読んでいなければ None (借りる問いのときだけ読む)

    Returns
    ----------
    source: Optional[Source]
        選んだモデルの結果を元にするもの. 答えを確定した後に前の問いで選び直していれば,
        新しい結果が出たときと同じに扱う. モデルが残っていなければ, 結果の無いもの. 借り
        ない問いなら None

    Raises
    ----------
    StageError
        問題の設定か推論の段階が答えない場合
    """
    theme, question = attached[0].theme, attached[1]
    model = borrowed_model(theme, question) if theme else None
    if theme is None or model is None:
        return None
    stages = problems.client.for_request(problems.seconds)
    listed = await problems.names() if names is None else names
    found = await read_lent(stages, theme, question, listed)
    if found is None:
        return Source(None, False, False, missing=True)
    result, lent = found
    renewed = is_replaced(question.latest(), model)
    source = Source(result, renewed, False, lent=lent)

    return source


async def read_source(
    problems: ThemeProblems, problem: str, attached: Optional[Attached]
) -> Source:
    """
    問題の推論の結果を読み, 答えの元にするものを選ぶ関数

    前の問いで選んだモデルをそのまま使う問いでは, この問題に推論の結果が無い間だけ, その
    モデルを元にする

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだテーマに無ければ None

    Returns
    ----------
    source: Source
        答えの元にするもの

    Raises
    ----------
    StageError
        問題の設定か推論の段階が答えない場合
    """
    stages = problems.client.for_request(problems.seconds)
    rows, items = await asyncio.gather(
        problems.rows(), read_results(stages, problem, identified=True)
    )
    row = rows.get(problem, {})
    parted = bool(part_names(row.get("parts")))
    question = attached[1] if attached else None
    source = pick_source(problem, items, question, parted)
    if attached is None or parted or source.result is not None:
        return source
    names = {key: text(item.get("name")) or "" for key, item in rows.items()}

    return await borrow_source(problems, attached, names) or source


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


def missing_result(words: tuple[str, str]) -> dict[str, Optional[str]]:
    """
    答えの元にするものが無いときの, 言い切れない理由を作る関数

    Parameters
    ----------
    words: tuple[str, str]
        何が足りないかと, 次にすること

    Returns
    ----------
    undecided: dict[str, Optional[str]]
        Choices の undecided の値 (開くものは無い)
    """
    reason, following = words
    undecided = {"reason": reason, "next": following, "path": None}

    return undecided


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
    badge = screen_names()["level_badges"][level]
    ground, draft = RESULT_GROUND.format(badge), VERDICT_DRAFTS.get(level)
    if level in LEVEL_VERDICTS:
        return Choices(LEVEL_VERDICTS[level], None, ground, True, draft)
    if source.policy and result is None:
        words = (NO_POLICY, NO_POLICY_NEXT)
        return Choices((), missing_result(words), ground, True, None)
    if level == "unknown" and method not in DATA_METHODS:
        return Choices(tuple(VERDICT_NAMES), None, ground, True, draft)
    if result is None:
        words = (
            (NO_CHAIN, NO_CHAIN_NEXT)
            if source.parted
            else (NO_RESULT, NO_RESULT_NEXT)
        )
        words = (NO_LENT, NO_LENT_NEXT) if source.missing else words
        return Choices((), missing_result(words), ground, True, None)
    brief = result.get("brief") or {}
    undecided: dict[str, Optional[str]] = {
        "reason": UNDECIDED_RESULT.format(badge) + short_reason(brief),
        "next": text(brief.get("next")) or "",
        "path": f"{RESULT_PATH}{result['id']}",
    }
    choices = Choices((), undecided, ground, True, None)

    return choices


def is_answered(evidence: Sequence[Evidence]) -> bool:
    """
    測った結果を根拠にした答えかを返す関数

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠

    Returns
    ----------
    answered: bool
        測った結果が 1 つでもあれば True
    """
    answered = any(item.kind == "measurement" for item in evidence)

    return answered


def is_first(theme: Optional[Theme], question: Question) -> bool:
    """
    比べる前のモデルが無く, 1 つ目の問いと同じに答える問いかを返す関数

    問題の無い問いから始めたテーマでは, 前提があっても, 初めて問題を作った問いを 1 つ
    目とみなす. 前の問いと別のものを測る問いも, 値を比べられる前の問いが無いので同じ.
    評価に使う行がどこから来たかは, takes_own_rows で見る

    Parameters
    ----------
    theme: Optional[Theme]
        問いのあるテーマ. 読めなければ None
    question: Question
        問い

    Returns
    ----------
    first: bool
        前提をさかのぼっても, 同じ評価を使い, 問題のある問いが無ければ True. 前の問い
        の問題が消えただけなら False
    """
    if theme is None:
        return not question.premises
    first = not any(
        had_problem(item)
        and is_same_evaluation(theme, question, item.evaluation)
        for item in ancestors(theme, question)
    )

    return first


def takes_own_rows(theme: Optional[Theme], question: Question) -> bool:
    """
    評価に使う行を, この問題のデータから取り分ける問いかを返す関数

    前の問いから評価を引き継ぐか, 前に使った評価を選んだ問いでは, 評価に使う行は前に取
    り分けてあり, この問題には残りの行を渡している. その行を取り直すと, 同じ評価を使う
    ほかの問いの答えまで変わる

    Parameters
    ----------
    theme: Optional[Theme]
        問いのあるテーマ. 読めなければ None
    question: Question
        問い

    Returns
    ----------
    own: bool
        比べる前のモデルが無く (is_first), 問題を作ったときに, 評価に使う行を除いて渡
        した記録も, 除けなかった記録も, データを渡す前に取り分けてあった記録
        (held_digests) も無ければ True
    """
    passed = question.passed
    told = passed is not None and passed.tells_rows()
    used = theme.evaluation(question.evaluation) if theme else None
    # 入れ直したデータから評価に使う行を除けなければ, 除いて渡した記録は消える. 行を取り
    # 分けたのがこの問題のデータでないことは変わらない. 後から行を足しても同じ
    known = question.held_digests or ()
    given = used is not None and not lineage_digests(used).isdisjoint(known)
    own = not told and not given and is_first(theme, question)

    return own


def is_measured(attached: Optional[Attached], source: Source) -> bool:
    """
    評価用の行で測ってから答える問いかを返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだ付いていなければ None
    source: Source
        答えの元にするもの

    Returns
    ----------
    measured: bool
        評価に使う行を取り分けていて, 推論の結果があれば True. ただし, 評価に使
        う行をこの問題のデータから取り分ける問い (takes_own_rows) では, 前に確定
        した答えがあればそれも測ったものであること (測らずに確定した答えは, 今
        までどおり推論の結果の判定で見直す). ほかの問いでは, 残りの行だけを渡し
        た問題であること. 新しい期間で測る評価では行を取り分けないので, 1 つ目の問いの
        前に確定した答えだけを見る. 前の問いで選んだモデルを借りる問いは, 必ず測る
    """
    if attached is None or source.result is None or source.parted:
        return False
    if source.lent is not None:
        return True
    evaluation, question = used_evaluation(*attached), attached[1]
    latest = question.latest()
    reviewed = latest is None or is_answered(latest.evidence)
    if is_moving(evaluation):
        return reviewed or not is_first(attached[0].theme, question)
    made = evaluation.set_aside if evaluation else None
    if made is None:
        return False
    if takes_own_rows(attached[0].theme, question):
        return made.problem == question.problem and reviewed
    measured = question.passed is not None and question.passed.reason is None

    return measured


def gap_reasons(reply: Mapping[str, Any]) -> Optional[list[str]]:
    """
    前のモデルと比べられない理由を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    reasons: Optional[list[str]]
        理由の文の並び (初めの文が理由で, 2 文目からは詳しい訳か次にすること).
        前のモデルと比べられたら None
    """
    gap = mapping(reply.get("gap"))
    if gap.get("value") is not None:
        return None
    reason = reply.get("gap_reason") or gap.get("reason") or ""
    reasons = split_sentences(reason)

    return reasons


def rows_name(reply: Mapping[str, Any]) -> str:
    """
    測った結果の呼び方を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    name: str
        前のモデルと比べられたかで決まる呼び方 (1 つ目の問いでは, 比べた
        ようには書かない)
    """
    names = (COMPARED_ROWS, ALONE_ROWS)
    if period_of(reply) is not None:
        names = (COMPARED_PERIOD, ALONE_PERIOD)
    name = names[0] if gap_reasons(reply) is None else names[1]
    name = worded(name, reply_unit(reply))

    return name


def measured_choices(reply: Mapping[str, Any]) -> Choices:
    """
    前のモデルと同じ行で測った答えから, 選べる答えと言い切れない理由を決める
    関数

    「使ってよいか」では, 測った答えと, それより控えめな答えを選べる. 数に表れ
    ない都合で控えめに答えることはあるが, 測った答えより良くは言えない

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事. answer は, 「使ってよいか」では ML-Quest の
        judge_usable, 「どれにするか」では judge_choice の値

    Returns
    ----------
    choices: Choices
        選べる答え (「どれにするか」では空) と, 言い切れない理由
    """
    answer, name = reply["answer"], rows_name(reply)
    usable = answer["kind"] == "usable"
    level = answer["level"] if usable else answer["answer"]
    ground = ROWS_GROUND.format(name, USABLE_NAMES[level]) if usable else ""
    if level == "unknown":
        undecided = {
            "reason": "".join(
                [UNDECIDED_ROWS.format(name), *answer["reasons"]]
            ),
            "next": "".join([*answer["missing"], wait_text(reply)]),
            "path": None,
        }
        return Choices((), undecided, ground, False, None)
    order = tuple(VERDICT_NAMES)
    verdicts = order[order.index(level) :] if usable else ()
    draft = level if usable else None
    choices = Choices(verdicts, None, ground, False, draft)

    return choices


def lent_choices(measured: Optional[Measured], kind: str) -> Choices:
    """
    前の問いで選んだモデルを評価用の行で測れないか, 答えが出ないときの, 言い切れない理由
    を返す関数

    この問題で作ったモデルと違い, 推論の結果の判定では決めない. 判定は, モデルを選ぶとき
    に見たもので, 評価に使う行が学習に入っていないかも, 選んだ分だけ良く見えていることも
    表れない

    Parameters
    ----------
    measured: Optional[Measured]
        測った結果. まだ測っていなければ None
    kind: str
        問い方

    Returns
    ----------
    choices: Choices
        選べる答えは無く, 理由と次にすること
    """
    undecided: dict[str, Optional[str]] = {"path": None}
    reasons = split_sentences((measured.reason if measured else None) or "")
    if kind == "choose":
        undecided |= {"reason": ONLY_USABLE, "next": BACK_TO_USABLE}
    elif reasons:
        undecided["reason"] = "".join(reasons[:-1] or reasons)
        undecided["next"] = "".join(reasons[1:][-1:])
    else:
        found = mapping(measured.reply) if measured else {}
        why = text(found.get("answer_reason")) or ""
        undecided["reason"] = UNANSWERED.format(rows_name(found), why)
        undecided["next"] = OPEN_AGAIN
    choices = Choices((), undecided, "", False, None)

    return choices


def decide(
    source: Source,
    method: Optional[str],
    measured: Optional[Measured],
    kind: str,
    first: bool = False,
    unit: str = ROWS,
) -> Choices:
    """
    選べる答えと言い切れない理由を, 測った答えか推論の結果の判定から決める関数

    前のモデルと同じ行で測る問いの「どれにするか」は, 比べられなければ言い
    切れない. 推論の結果の判定は, 前のモデルと比べたものではないため. 1 つ目の
    問いの「どれにするか」は, 比べるものを使う人が決めるので, 測った数は見せる
    だけにして, 推論の結果の判定で決める. 測れたのに答えが返らなければ, 測った
    結果と食い違わないように, どの問い方でも推論の結果の判定では決めない. 今の作
    りでは誰が何をしても測れない問題 (measured の free) では, 直せることが無いの
    で, 推論の結果の判定で決める. 前の問いで選んだモデルを借りているときは, 測れなければ
    言い切らない (lent_choices)

    Parameters
    ----------
    source: Source
        答えの元にするもの
    method: Optional[str]
        評価の測り方. 評価が無ければ None
    measured: Optional[Measured]
        評価用の行で測った結果. 測らない問いでは None
    kind: str
        問い方
    first: bool = False
        1 つ目の問いか (is_first の値)
    unit: str = ROWS
        評価に使うデータの数え方

    Returns
    ----------
    choices: Choices
        測った答えがあれば measured_choices, 無ければ choices_of の値
    """
    reply = measured.reply if measured else None
    if reply is not None and reply.get("answer"):
        return measured_choices(reply)
    if source.lent is not None and kind != "describe":
        return lent_choices(measured, kind)
    choices = choices_of(source, method)
    if measured is None or kind == "describe":
        return choices
    if first and kind == "choose":
        return choices
    if measured.free or (reply is None and kind == "usable"):
        return choices
    reasons = (
        gap_reasons(reply)
        if reply is not None
        else split_sentences(measured.reason or "")
    )
    undecided: dict[str, Optional[str]] = {"path": None}
    if kind == "choose" and reasons is not None:
        moving = method == PERIOD_METHOD
        words = worded(UNDECIDED_CHOICE, unit)
        words = UNDECIDED_PERIOD if moving else words
        undecided["reason"] = "".join([words, *reasons[:1]])
        undecided["next"] = "".join(reasons[1:])
    else:
        found = reply or {}
        why = text(found.get("answer_reason")) or ""
        undecided["reason"] = UNANSWERED.format(rows_name(found), why)
        undecided["next"] = OPEN_AGAIN
    unanswered = Choices((), undecided, "", False, None)

    return unanswered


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


def evaluation_rows(
    attached: Optional[Attached], origin: Optional[str] = None
) -> Optional[int]:
    """
    評価に取り分けた行の数を返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだ付いていなければ None
    origin: Optional[str] = None
        測るモデルを作った問題 (Source.origin の値). 渡さなければ, 問いの問題

    Returns
    ----------
    rows: Optional[int]
        行の数. この問いで行を足す前に, 足した列の値を入れられずに外した行も数える (測
        れなかった行として, 理由と一緒に画面に出す). 取り分けていなければ None
    """
    used = used_evaluation(*attached) if attached else None
    if attached is None or used is None or used.set_aside is None:
        return None
    since = since_lost(used.added, attached[1].problem, origin)
    lost = sum(item.lost_rows() for item in since)

    return used.set_aside.evaluation_rows + lost


def undecided_of(
    choices: Choices, kind: str
) -> Optional[dict[str, Optional[str]]]:
    """
    問い方も見て, 答えを言い切れない理由を返す関数

    「どうなっているか」の問いは, 分かったことだけを残すので, いつも確定できる

    Parameters
    ----------
    choices: Choices
        decide の値
    kind: str
        問い方

    Returns
    ----------
    undecided: Optional[dict[str, Optional[str]]]
        Choices の undecided. 言い切れるときは None
    """
    undecided = None if kind == "describe" else choices.undecided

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
    latest = question.latest()
    if latest is None:
        return False
    # 借りたモデルが替わったかは, 推論の段階の次にすることからは分からない
    if review or latest.borrowed is not None:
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
    policy: bool = False,
    borrowed: Optional[Source] = None,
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
        問題の付いたテーマと問い. 付いていなければ None. 問いの評価がまだ決まって
        いなければ, 付いていないときと同じ
    parted: bool
        段に分けた問題か
    policy: bool = False
        items が, 推論の結果でなく, 方策を学習し終えた実験か
    borrowed: Optional[Source] = None
        この問題に推論の結果が無いときの, borrow_source の値

    Returns
    ----------
    state: dict[str, bool]
        renewed (答えを確定した後に新しい結果が出たか) と, decidable (答えの
        元にする結果で, 答えを確定し直せるか. 評価用の行で測ってから答える
        問いは, 開いて測るまで分からないので True)
    """
    attached = settled(attached)
    if attached is None:
        return dict(UNREAD_STATE)
    stored, question = attached
    source = borrowed or pick_source(problem, items, question, parted)
    source = source._replace(policy=policy)
    used = used_evaluation(stored, question)
    choices = decide(
        source, used.method if used else None, None, question.kind
    )
    decidable = (
        is_measured(attached, source)
        or undecided_of(choices, question.kind) is None
    )
    state = {"renewed": source.renewed, "decidable": decidable}

    return state


def check_decided(choices: Choices, kind: str, verdict: Optional[str]) -> None:
    """
    測った答えか推論の結果から言い切れる答えかを確かめる関数

    Parameters
    ----------
    choices: Choices
        decide の値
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
        まだ言い切れない場合と, 選べない答えの場合は 400
    """
    undecided = undecided_of(choices, kind)
    if undecided is not None:
        raise ThemeError(
            400, UNDECIDED.format(undecided["reason"], undecided["next"])
        )
    # ほかの問い方に答えの値が付いていることは, 保存する側が断る
    verdicts = choices.verdicts
    if kind == "usable" and verdict is not None and verdict not in verdicts:
        names = "」「".join(VERDICT_NAMES[item] for item in verdicts)
        raise ThemeError(400, UNMATCHED.format(choices.ground, names))
