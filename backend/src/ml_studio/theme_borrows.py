"""
前の問いで選んだモデルを, 作り直さずに「使ってよいか」の答えに使うためのモジュール

「どれにするか」で選んだモデルを次の問いで調べるときに, 同じモデルをもう一度作ると, 乱
数などで元のモデルと少し違い, 「選んだモデルを使ってよいか」の答えにならない. 次の問い
の問題は今までどおり作り, その問題に推論の結果が無い間だけ, 選んだモデルの結果を使う.
推論の段階では 1 つの推論パッケージに問題は 1 つなので, 次の問題には付け直さない

- 問題が 2 つ出てくる. 「答える問いの問題」と「モデルを作った問題」 (Lent の problem) を
  取り違えると, 評価に使う行がモデルの学習に入っていても見つけられない. 学習に使った行
  の確かめは, 必ずモデルを作った問題のデータと, その問題の付いた問い (Lent の maker) の
  記録で行う
- 良かったほうを選んだのと同じ評価の行で線と比べると, 値が実際より良く見える. 選ぶまでに
  比べたモデルの数だけ, モデルを並べて選ぶときと同じように幅を広げる
- 使うのは, 前の問いで今選んでいるモデル. 前の問いで選び直せば替わる
"""

from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from typing import Any, NamedTuple, Optional

from ml_studio.stages import StageClient, read_results
from ml_studio.theme_models import chosen_previous, made_model
from ml_studio.theme_records import (
    Borrowed,
    Conclusion,
    Model,
    Question,
    SetAside,
    Theme,
    can_borrow,
    evidence_model,
    previous_question,
)

# 選んだモデルをそのまま使う問いなのに, そのモデルが残っていないときの, 何が足りないか
# と, 次にすることの文
NO_LENT = (
    "前の問いで選んだモデルか、そのモデルを作った問題が消されているので、そのまま使って"
    "は答えられません。"
)
NO_LENT_NEXT = "この問題でモデルを学習し直し、推論まで進めてから、もう一度開いてください。"


# 前の問いで選んだモデルは, 「どれにするか」の答えには使えないことと, 次にすることの文
ONLY_USABLE = "前の問いで選んだモデルをそのまま測っているので、「どれにするか」には答えられません。"
BACK_TO_USABLE = (
    "問い方を「使ってよいか」に戻すか、この問題でモデルを学習し直し、推論まで進めてくだ"
    "さい。"
)


# 前の問いから借りたモデル. problem はモデルを作った問題 (答える問いの問題とは違う) で,
# name はその名前, maker はその問題の付いた問い (問いから外してあれば None). chosen は
# モデルを選んだ前の問い. picked は, 評価用の行で測った値を見て, 選ぶまでに比べたモデルの
# 数
class Lent(NamedTuple):
    problem: str
    name: str
    maker: Optional[Question]
    chosen: Question
    picked: int

    def viewed(self, question: Question, made: SetAside) -> Optional[Question]:
        """
        モデルを作った問題のデータと照らすときに使う, その問題の付いた問いを返す関数

        評価に行を足すと, 問題のデータから評価に使う行を除き直した記録は, 答える問いのもの
        だけが新しくなる. 元のデータが同じなら, どちらの問いの記録も同じことを表す

        Parameters
        ----------
        question: Question
            答える問い
        made: SetAside
            今の評価に使う行を取り分けた記録

        Returns
        ----------
        maker: Optional[Question]
            モデルを作った問題の付いた問い. 除き直した記録が前の評価のものなら, 今の評価の
            行に合う, 答える問いの記録に替える. 付いた問いが無ければ None
        """
        maker, record = self.maker, question.separated
        digest = made.evaluation_digest
        if maker is None or record is None:
            return maker
        old = maker.separated
        if record.set_aside_digest != digest or (
            old is not None and old.set_aside_digest == digest
        ):
            return maker
        viewed = maker.model_copy(update={"separated": record})

        return viewed


def chosen_model(question: Question) -> Optional[Model]:
    """
    問いで今選んでいるモデルを返す関数

    選んだ前のモデルの問題が消えていても, 新しいモデルに替えない. 選んでいないモデルを
    「使ってよいか」と答えてしまうため

    Parameters
    ----------
    question: Question
        答えを確定した問い

    Returns
    ----------
    model: Optional[Model]
        選んだ前のモデル. 選んでいなければ, その問いで作ったモデル
    """
    return chosen_previous(question) or made_model(question)


def borrowed_model(theme: Theme, question: Question) -> Optional[Model]:
    """
    問いの問題に推論の結果が無い間, 代わりに使うモデルを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    model: Optional[Model]
        前の問いで今選んでいるモデル. そのまま使うと選んでいないか, 使えない問いか, この
        問いの問題で作ったモデルでもう答えていれば None (その結果が消えても, 前に答えたの
        とは別のモデルに黙って替えない)
    """
    previous = previous_question(theme, question)
    latest = question.latest()
    remade = (
        latest is not None
        and latest.borrowed is None
        and evidence_model(latest.evidence, question.problem) is not None
    )
    if (
        previous is None
        or remade
        or not question.borrows
        or not can_borrow(theme, question)
    ):
        return None

    return chosen_model(previous)


def borrows_from(
    theme: Theme, question: Question, names: Collection[str]
) -> bool:
    """
    前の問いで選んだモデルで, 今答えられる問いかを, 推論の結果を読まずに返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    borrows: bool
        使うモデル (borrowed_model) があり, 作った問題が残っていれば True. この問いの問題
        に推論の結果があれば, それを使うので当てはまらない
    """
    model = borrowed_model(theme, question)

    return model is not None and model.problem in names


def borrowers(theme: Theme, problem: str) -> list[Question]:
    """
    渡した問題で作ったモデルを, 作り直さずに使っている問いを集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    problem: str
        モデルを作った問題の識別子

    Returns
    ----------
    questions: list[Question]
        問い (テーマに並んだ順). 渡した問題を消すと, 測れなくなる
    """
    questions = [
        item
        for item in theme.questions
        if (model := borrowed_model(theme, item)) is not None
        and model.problem == problem
    ]

    return questions


def borrowed_record(
    lent: Optional[Lent], result: Optional[Mapping[str, Any]]
) -> Optional[Borrowed]:
    """
    借りたモデルを, 答えと一緒に残す記録にする関数

    Parameters
    ----------
    lent: Optional[Lent]
        借りたモデル. 借りていなければ None
    result: Optional[Mapping[str, Any]]
        モデルの推論の結果 (read_results の項目)

    Returns
    ----------
    record: Optional[Borrowed]
        モデルを選んだ問いと, 作った問題と, 推論の結果. 借りていなければ None
    """
    if lent is None or result is None:
        return None
    record = Borrowed(
        question=lent.chosen.id, problem=lent.problem, result=result["id"]
    )

    return record


def is_replaced(latest: Optional[Conclusion], model: Model) -> bool:
    """
    借りたモデルで答えた後に, 前の問いで別のモデルを選び直したかを返す関数

    Parameters
    ----------
    latest: Optional[Conclusion]
        問いの最後の答え. 確定していなければ None
    model: Model
        今借りるモデル

    Returns
    ----------
    replaced: bool
        答えに使ったモデルと違えば True
    """
    kept = latest.borrowed if latest else None
    replaced = kept is not None and (kept.problem, kept.result) != model

    return replaced


async def picked_models(
    stages: StageClient, theme: Theme, question: Question
) -> set[str]:
    """
    問いのモデルを選ぶまでに, 評価用の行で測った値を見て比べたモデルを集める関数

    前の問いで残ったモデルと比べて選んだなら, 前の問いで比べたモデルも入れる. 何度に分け
    て選んでも, 同じ行で測った一番良いものを残したことは変わらないため. 最後の答えだけで
    なく全ての答えを見るので, 結果を消してから確定し直しても, 前に比べたモデルは減らない

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        答えを確定した問い

    Returns
    ----------
    bundles: set[str]
        推論パッケージの識別子. 比べたモデルを残すようになる前の答えでは, 確定するまでに
        推論まで済んだ, その問いの問題のモデル

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    bundles: set[str] = set()
    items: Optional[list[dict[str, Any]]] = None
    for past in question.conclusions:
        if past.candidates is not None:
            bundles.update(past.candidates)
            continue
        if items is None:
            items = (
                await read_results(stages, question.problem, identified=True)
                if question.problem is not None
                else []
            )
        named = {
            item["id"]: str(item["bundle_id"] or item["id"])
            for item in items
            if not (item["chain"] or item["part"])
        }
        bundles.update(
            named[item["id"]]
            for item in items
            if item["id"] in named and made_before(item, past.confirmed_at)
        )
        # 答えの元にしたモデルは, 結果が消えていても 1 つに数える
        answered = evidence_model(past.evidence, question.problem)
        if answered is not None:
            bundles.add(named.get(answered.result, answered.result))
    previous = previous_question(theme, question)
    if previous is not None:
        bundles |= await picked_models(stages, theme, previous)

    return bundles


def made_before(item: Mapping[str, Any], until: datetime) -> bool:
    """
    推論の結果が, 渡した時刻までにできていたかを返す関数

    Parameters
    ----------
    item: Mapping[str, Any]
        read_results の項目
    until: datetime
        時刻

    Returns
    ----------
    made: bool
        できていたか, 時刻を読めなければ True (数を少なく見積もらないため)
    """
    try:
        found = datetime.fromisoformat(item["created_at"] or "")
    except ValueError:
        return True

    # 答えの時刻は秒までなので, 同じ秒にできた結果も数える
    return found.astimezone() < until + timedelta(seconds=1)


async def read_lent(
    stages: StageClient,
    theme: Theme,
    question: Question,
    names: Mapping[str, str],
) -> Optional[tuple[dict[str, Any], Lent]]:
    """
    問いで借りるモデルの, 推論の結果を読む関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Mapping[str, str]
        今ある問題の名前

    Returns
    ----------
    found: Optional[tuple[dict[str, Any], Lent]]
        read_results の項目と, 借りたモデル. 借りない問いか, モデルが残っていなければ None

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    model = borrowed_model(theme, question)
    chosen = previous_question(theme, question)
    if model is None or chosen is None or model.problem not in names:
        return None
    items = await read_results(stages, model.problem, identified=True)
    result = next((item for item in items if item["id"] == model.result), None)
    # 段をつないだ結果と, 1 つの段だけの結果は, 評価用の行では測れない
    if result is None or result["chain"] or result["part"]:
        return None
    maker = next(
        (item for item in theme.questions if item.problem == model.problem),
        None,
    )
    picked = await picked_models(stages, theme, chosen)
    count = max(1, len(picked))
    lent = Lent(model.problem, names[model.problem], maker, chosen, count)

    return result, lent
