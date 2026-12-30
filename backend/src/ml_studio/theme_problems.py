"""
テーマの問いと, 問題の設定の段階の問題をつなぐモジュール

問題のファイルは問題の設定の段階のものなので, ML-Studio は直接書かず, 段階の
API を通す. 問いと評価を問題にも書いておくのは, 段階のアプリがテーマを
知らずに, 問題だけを読んで同じ評価で測れるようにするため
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from typing import Any, NamedTuple, Optional, TypeVar

from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp

from ml_studio.stages import (
    STAGE_TIMEOUT,
    THEME_CALLS,
    StageClient,
    StageError,
    dicts,
    is_identifier,
    text,
)
from ml_studio.theme_drafts import mapping
from ml_studio.theme_models import (
    chosen_previous,
    renewed_inherited,
    source_model,
)
from ml_studio.theme_pairs import sent_options
from ml_studio.theme_records import (
    NEW_EVALUATION,
    EvaluationData,
    LayerModel,
    LayerPick,
    Question,
    Theme,
    ancestors,
    asked_evaluation,
    filled,
    had_problem,
    is_same_evaluation,
    made_from_model,
    shared_evaluation,
)
from ml_studio.theme_store import ThemeError

LOGGER = logging.getLogger(__name__)

# テーマを変える関数が返すもの
Changed = TypeVar("Changed")

# 次の問いの問題を作るのに許す秒数. 前の問題のデータをコピーするので, 大きな
# データでも終わるように長くする. 途中で諦めても段階の側は作り続けるので,
# 誰も知らない問題が一覧に残るため. 分析の手順の引き継ぎも, 前の問題のデータの列を
# 読むので同じにする
MAKE_SECONDS = 3600.0

# 問題の名前に使える字数 (問題の設定の段階の上限と同じ)
MAX_PROBLEM_NAME = 80

# 問題に書かない, 問いの項目 (テーマの中だけで使う)
THEME_ONLY = (
    "evaluation",
    "evaluation_choice",
    "problem",
    "premises",
    "kept",
    "conclusions",
    "passed",
    "held_digests",
    "separated",
    "uncarried",
    "uncarried_settings",
    "inherited",
    "begun",
    "episodes",
    "started",
    "reused",
    "borrows",
)


def layer_base(model: LayerModel, layer: LayerPick) -> dict[str, Any]:
    """
    公開のモデルと層を, 問題の設定に書く, 元にする公開のモデルの形にする関数

    Parameters
    ----------
    model: LayerModel
        公開のモデル
    layer: LayerPick
        選んだ層

    Returns
    ----------
    base: dict[str, Any]
        kind, name, revision, layer, rate. 決まっていない項目は None. 測ったときと同じ重み
        を読むように, revision は, 分かっていれば変更の番号にする
    """
    base = {
        "kind": model.kind,
        "name": model.name,
        "revision": model.commit or model.revision,
        "layer": layer.layer,
        "rate": model.rate if model.kind == "audio" else None,
    }

    return base


def problem_name(question: Question) -> str:
    """
    問いの文から, 問題の名前を作る関数

    Parameters
    ----------
    question: Question
        問い

    Returns
    ----------
    name: str
        1 行の MAX_PROBLEM_NAME 字まで. 超えたら切って「…」を付けた文
    """
    name = " ".join(question.text.split())
    if len(name) > MAX_PROBLEM_NAME:
        name = name[: MAX_PROBLEM_NAME - 1] + "…"

    return name


def source_problem(
    theme: Theme, question: Question, names: Mapping[str, str]
) -> Optional[str]:
    """
    次の問いの問題が, 答えとデータを引き継ぐ元の問題を選ぶ関数

    比べる相手にするモデルを作った問題を先に選ぶ. 別の問題から始めると, 使う人が変えた
    所のほかにもデータや設定が違い, 比べた差が何の差か分からなくなる. 前提の側に元が無
    ければ, 枝分かれした問いから選ぶ. まだ答えていない問題から始まると, 何を引き継いだ
    のかが使う人に分からないので, モデルのある問いを先にする

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Mapping[str, str]
        今ある問題の名前

    Returns
    ----------
    source: Optional[str]
        比べる相手にするモデルを作った問題. 比べる相手が無ければ, 評価を問わず一番近い
        モデルを作った問題 (source_model). そのモデルも無ければ, 前提をさかのぼって着
        く一番近い問いの問題. どちらも消えていれば, ほかの問いのうち, 同じ評価で測った
        モデルのあるもの, モデルのあるもの, 残りの順に, 最も後のものの問題. どれも残っ
        ていなければ None
    """
    model = source_model(theme, question, names)
    asked: list[Optional[str]] = [model.problem if model else None]
    for item in ancestors(theme, question):
        chosen = chosen_previous(item)
        asked.extend([chosen.problem if chosen else None, item.problem])
    others = [
        item for item in reversed(theme.questions) if item.id != question.id
    ]
    made = [item for item in others if made_from_model(theme, item)]
    same = [
        item
        for item in made
        if is_same_evaluation(theme, question, item.evaluation)
    ]
    asked.extend(item.problem for item in (*same, *made, *others))
    source = next((item for item in asked if item in names), None)

    return source


# これから付ける問題の始まり方. source は答えとデータを引き継ぐ元の問題で, 引き継がずに
# 新しい問題を作るなら None. evaluation は問いを測る評価で, 答えを確定するときに決める
# なら None (前の問題から始めて, 別のものを測ることもある)
class Start(NamedTuple):
    source: Optional[str]
    evaluation: Optional[str]


def problem_start(
    theme: Theme, question: Question, names: Mapping[str, str]
) -> Optional[Start]:
    """
    まだ問題の無いか, 問題の消えた問いに付ける問題が, 何から始まるかを決める関数

    問いが評価を持たなければ, 選んだものか, 前提をさかのぼって引き継ぐものにする
    (asked_evaluation). 引き継ぐ評価が無いか, 問題が 1 つも作られていなければ, 新しい
    問題を作る. 答えた後に問題を外した問いも, 作られたことがあるとみなす. 新しい問題に
    は, 評価に使う行を除かずに入れられるため. 別のものを測ると選んでいれば, 評価は決め
    ずに, 前提の問題から始める. 選んだ層から, 引き継がずに始めた問題が, 答える前に消え
    た問いでは, 引き継ぐ元が無くても, 同じように新しい問題を作り直せる

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)
    names: Mapping[str, str]
        今ある問題の名前

    Returns
    ----------
    start: Optional[Start]
        始まり方. 引き継ぐ元の問題が消えていて, 作れなければ None
    """
    evaluation = asked_evaluation(theme, question)
    asked = (question, *ancestors(theme, question))
    begun = any(had_problem(item) for item in asked)
    if evaluation is not None:
        begun = begun or any(item.problem for item in theme.questions)
    elif question.evaluation_choice != NEW_EVALUATION:
        begun = False
    if not begun:
        return Start(None, evaluation)
    # 消えた問題に引き継いだモデルでなく, 前の問いの今の答えから作り直す
    inherited = renewed_inherited(theme, question, names)
    fresh = question.model_copy(update={"inherited": inherited})
    source = source_problem(theme, fresh, names)
    again = (
        question.begun is not None
        and question.begun.is_blank()
        and question.latest() is None
    )
    fits = source is not None or again
    start = Start(source, evaluation) if fits else None

    return start


# テーマの問いに付く問題を, 問題の設定の段階の API で読み書きするクラス
class ThemeProblems:
    def __init__(
        self,
        apis: Mapping[str, ASGIApp],
        client: StageClient,
        seconds: float,
        timeout: float = STAGE_TIMEOUT,
    ):
        # 一覧を読むものと, テーマのためだけの API を呼べるもの
        self.client = client
        self.owner = StageClient(apis, timeout, calls=THEME_CALLS)
        self.seconds = seconds
        # 問題を作るのは, テーマごとに 1 つずつ (同じ問いの問題を 2 つ作らない
        # ように. 取り分けに時間がかかるので, ほかのテーマは待たせない)
        self.making: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def rows(self) -> dict[str, dict[str, Any]]:
        """
        今ある問題の一覧を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        rows: dict[str, dict[str, Any]]
            問題の識別子から, 問題の設定の段階の一覧の行への表 (読めない問題
            も含む)

        Raises
        ----------
        StageError
            問題の設定の段階が答えない場合
        """
        stages = self.client.for_request(self.seconds)
        body = await stages.get("problem", "/problems")
        rows = {
            row["id"]: row
            for row in dicts(body)
            if is_identifier(row.get("id"))
        }

        return rows

    async def names(self) -> dict[str, str]:
        """
        今ある問題の名前を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        names: dict[str, str]
            問題の識別子から名前への表 (読めない問題も含む)

        Raises
        ----------
        StageError
            問題の設定の段階が答えない場合
        """
        rows = await self.rows()
        names = {key: text(row.get("name")) or "" for key, row in rows.items()}

        return names

    async def check(self, problems: set[str], missing: str) -> None:
        """
        新しく選んだ問題が今もあるかを確かめる関数

        Parameters
        ----------
        problems: set[str]
            問題の識別子
        missing: str
            無いときの文

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            一覧に無い問題があれば 400
        StageError
            問題の設定の段階が答えない場合 (確かめられないので付けない)
        """
        if problems and not problems <= set(await self.names()):
            raise ThemeError(400, missing)

    async def write(self, theme: Theme) -> None:
        """
        テーマに付いている全ての問題に, 問いと評価を書く関数

        中身が同じ問題は, 段階の側が書かない. 書けなかった問題はログに残して
        進む. 次にテーマを開いたときにもう一度書くので, 使う人の操作は止めない

        Parameters
        ----------
        theme: Theme
            テーマ

        Returns
        ----------
        None
        """
        stages = self.owner.for_request(self.seconds)

        async def write_one(question: Question) -> None:
            evaluation = theme.evaluation(question.evaluation)
            if question.problem is None or evaluation is None:
                return
            content = {
                "id": theme.id,
                "question": filled(question, THEME_ONLY),
                "evaluation": shared_evaluation(evaluation),
            }
            try:
                await stages.put(
                    "problem",
                    f"/problems/{question.problem}/theme",
                    {"theme": content},
                )
            except StageError as error:
                # 消えた問題は, 書く先が無いだけなので残さない
                if error.status != 404:
                    LOGGER.warning(
                        "問題 %s に問いと評価を書けません (状態 %s)",
                        question.problem,
                        error.status,
                    )

        await asyncio.gather(*(write_one(item) for item in theme.questions))

    async def release(self, problems: Iterable[Optional[str]]) -> None:
        """
        テーマから外す問題から, 書いておいた問いと評価を除く関数

        テーマを変える前に呼ぶ. 先に変えると, 除けなかったときに, 付いて
        いないテーマの評価で測り続ける問題が残るため

        Parameters
        ----------
        problems: Iterable[Optional[str]]
            外す問題の識別子 (None は飛ばす)

        Returns
        ----------
        None

        Raises
        ----------
        StageError
            除けない場合 (もう無い問題は飛ばす)
        """
        stages = self.owner.for_request(self.seconds)
        for problem in problems:
            if problem is None:
                continue
            try:
                await stages.put(
                    "problem", f"/problems/{problem}/theme", {"theme": None}
                )
            except StageError as error:
                if error.status != 404:
                    raise

    async def detach(
        self,
        theme: Theme,
        gone: list[Optional[str]],
        change: Callable[[], Changed],
    ) -> Changed:
        """
        問題を外すテーマの操作を, 問題から問いと評価を除いてから行う関数

        Parameters
        ----------
        theme: Theme
            操作の前のテーマ
        gone: list[Optional[str]]
            外す問題の識別子
        change: Callable[[], Changed]
            テーマを変える関数

        Returns
        ----------
        changed: Changed
            change の値

        Raises
        ----------
        StageError
            問いと評価を除けない場合 (テーマは変えていない)
        ThemeError
            change が断った場合 (除いたものは書き戻す)
        """
        await self.release(gone)
        try:
            changed = await run_in_threadpool(change)
        except ThemeError:
            await self.write(theme)
            raise

        return changed

    async def create(
        self,
        source: str,
        name: str,
        data: Optional[EvaluationData] = None,
        environment: Optional[str] = None,
    ) -> str:
        """
        前の問題の答えとデータを引き継いで, 次の問いの問題を作る関数

        Parameters
        ----------
        source: str
            前の問題の識別子
        name: str
            次の問いの問題の名前
        data: Optional[EvaluationData] = None
            前の問題のデータの代わりに渡す表. None なら前の問題のデータを
            引き継ぐ
        environment: Optional[str] = None
            引き継ぐ環境のコピーの場所. None なら, 問題の設定の段階が前の問題の
            一番新しい実験から探す

        Returns
        ----------
        problem: str
            作った問題の識別子

        Raises
        ----------
        StageError
            作れない場合 (段階の側は, 途中で失敗すると何も残さない)
        """
        stages = self.owner.for_request(MAKE_SECONDS)
        sent: dict[str, Any] = {"name": name}
        if data is not None:
            sent["data"] = {"path": data.source, "options": sent_options(data)}
        if environment is not None:
            sent["environment"] = environment
        body: Any = await stages.post(
            "problem",
            f"/problems/{source}/next",
            sent,
            timeout=MAKE_SECONDS,
        )
        problem = body.get("id") if isinstance(body, dict) else None
        if not isinstance(problem, str) or not is_identifier(problem):
            raise StageError("problem")

        return problem

    async def create_blank(self, name: str) -> str:
        """
        引き継ぐ元の無い問いのために, 答えもデータも無い問題を作る関数

        Parameters
        ----------
        name: str
            問題の名前

        Returns
        ----------
        problem: str
            作った問題の識別子

        Raises
        ----------
        StageError
            作れない場合
        """
        stages = self.owner.for_request(self.seconds)
        body = mapping(
            await stages.post("problem", "/problems", {"name": name})
        )
        problem = text(body.get("id"))
        if problem is None or not is_identifier(problem):
            raise StageError("problem")

        return problem

    async def place_data(self, problem: str, data: EvaluationData) -> None:
        """
        問題に, データを入れる関数

        Parameters
        ----------
        problem: str
            問題の識別子
        data: EvaluationData
            データの場所と読み方

        Returns
        ----------
        None

        Raises
        ----------
        StageError
            データを読めない場合と, 段階が答えない場合
        """
        stages = self.owner.for_request(MAKE_SECONDS)
        await stages.post(
            "problem",
            f"/problems/{problem}/data",
            {"path": data.source, "options": sent_options(data)},
            timeout=MAKE_SECONDS,
        )

    async def write_base(
        self, problem: str, model: LayerModel, layer: LayerPick
    ) -> None:
        """
        元にする公開のモデルと層を, 問題の設定に書く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        model: LayerModel
            公開のモデル
        layer: LayerPick
            選んだ層

        Returns
        ----------
        None

        Raises
        ----------
        StageError
            段階が受け取らないか, 答えない場合
        """
        base = {
            key: value
            for key, value in layer_base(model, layer).items()
            if value is not None
        }
        stages = self.owner.for_request(self.seconds)
        await stages.put(
            "problem", f"/problems/{problem}/base", {"base": base}
        )

    async def carried_files(self, source: str, problem: str) -> dict[str, str]:
        """
        引き継ぎを頼むときに段階へ渡す, 2 つの問題のファイルの場所を読む関数

        段階のアプリはテーマを知らないので, 問題どうしのつながりは, ファイルの場所で
        伝える

        Parameters
        ----------
        source: str
            前の問題の識別子
        problem: str
            次の問いの問題の識別子

        Returns
        ----------
        files: dict[str, str]
            path (次の問い) と previous (前の問題)

        Raises
        ----------
        StageError
            問題の設定の段階が答えない場合
        """
        stages = self.owner.for_request(MAKE_SECONDS)
        files = {}
        for key, item in (("path", problem), ("previous", source)):
            body = mapping(
                await stages.get("problem", f"/problems/{item}/owned")
            )
            place = text(body.get("problem_file"))
            if place is None:
                raise StageError("problem")
            files[key] = place

        return files

    async def carry(self, source: str, problem: str) -> None:
        """
        前の問題で決めた分析の手順を, 次の問いの問題で使うように, データの分析の
        段階に頼む関数

        手順をどう重ね, 何を外したかは, 分析を始めるときに段階が決めて画面で伝える

        Parameters
        ----------
        source: str
            前の問題の識別子
        problem: str
            次の問いの問題の識別子

        Returns
        ----------
        None

        Raises
        ----------
        StageError
            段階が答えないか, 手順を写せない場合
        """
        files = await self.carried_files(source, problem)
        stages = self.owner.for_request(MAKE_SECONDS)
        await stages.post(
            "data", "/problems/carry", files, timeout=MAKE_SECONDS
        )

    async def carry_model(
        self, source: str, problem: str, run: Optional[str]
    ) -> bool:
        """
        選んだモデルの定義を, 次の問いの問題の始まりの定義にするように, モデルの作成・
        選定の段階に頼む関数

        Parameters
        ----------
        source: str
            モデルを作った, 前の問題の識別子
        problem: str
            次の問いの問題の識別子
        run: Optional[str]
            モデルを学習した実験 (<名前>/<日付>/<時刻>). 分からなければ None

        Returns
        ----------
        carried: bool
            段階が定義を写せたか. 写せなかった理由は, 段階を開いたときに段階が伝える

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        files = await self.carried_files(source, problem)
        stages = self.owner.for_request(self.seconds)
        body = mapping(
            await stages.post(
                "model", "/problems/carry", {**files, "run": run}
            )
        )
        carried = isinstance(body.get("spec"), dict)

        return carried

    async def carry_settings(
        self, source: str, problem: str, run: Optional[str]
    ) -> None:
        """
        選んだモデルの学習の設定を, 次の問いの問題の始まりの設定にするように, 学習・
        評価の段階に頼む関数

        何を引き継いだかも, 引き継がなかった理由も, 学習を始める画面で段階が伝える

        Parameters
        ----------
        source: str
            モデルを作った, 前の問題の識別子
        problem: str
            次の問いの問題の識別子
        run: Optional[str]
            モデルを学習した実験 (<名前>/<日付>/<時刻>). 分からなければ None

        Returns
        ----------
        None

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        files = await self.carried_files(source, problem)
        stages = self.owner.for_request(self.seconds)
        await stages.post("train", "/problems/carry", {**files, "run": run})

    async def discard(self, problem: str) -> bool:
        """
        作ったばかりで問いにつなげなかった問題を消す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        removed: bool
            残っていなければ True
        """
        stages = self.owner.for_request(self.seconds)
        try:
            await stages.delete("problem", f"/problems/{problem}")
        except StageError as error:
            removed = error.status == 404
        else:
            removed = True

        return removed
