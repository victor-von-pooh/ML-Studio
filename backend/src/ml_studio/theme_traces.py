"""
新しいモデルが学習に使った行が, 評価に使う行に混ざっていないと言い切れるかを確か
めるモジュール

推論の段階は, 学習に使った行を, 全ての列の値が同じかで見分ける. 契約月数が 1 つ進
んだ表のように, 同じ人の行でも値が変わっていれば, 学習に使っていても見分けられず
に「使っていない」と数える. 混ざっていないと言い切るのは, 次の 2 つがどちらも成り
立つときだけにする. どの測り方で測った結果も, 同じ条件に通す (Measures.traced)

- 問題の今のデータが, モデルの学習した表のままである
- 今のデータの行が, 評価に使う行を取り分けた前の問題の行とどれも合うか, 合わない行が
  どれも新しい行だと, 会員番号のような番号の列で見分けられる. 評価に使う行が全て見つ
  かっても, 値の変わった同じ人の行がほかにあるかもしれないので, 言い切らない

画像や音声のフォルダも同じ 2 つを確かめる. 1 つ目は, 学習に使ったものが全て今のフォル
ダにあるかを, 推論の段階に中身で確かめてもらう. 2 つ目もファイルの中身で見分けるので,
前の問題に無いファイルが 1 つでもあれば言い切らない

後から評価に足した行は, 足すときに照らしたモデルの学習データと同じ人の行を除いてあるが,
評価に前からいる人の行は入っている. 照らしていないモデルが, 評価に使う行を学習に使って
いれば, 足した行の中に, 学習に使った行と同じ人の行があるかもしれない. 2 つとも成り立っ
ていても言い切らない (Tracing.shares_people)
"""

import json
import shutil
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any, NamedTuple, Optional

import pandas as pd
from ml_inference.folder_sides import EDITED as EDITED_FOLDER
from ml_inference.folder_sides import EDITED_COLUMNS
from ml_inference.set_aside import EDITED as EDITED_TABLE
from ml_inference.widen import EDITED, NO_COLUMNS, differing_column
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, text
from ml_studio.theme_added import is_checked_model
from ml_studio.theme_columns import (
    KEPT_PREFIX,
    WRITING_PREFIX,
    ProblemRows,
    Unwidened,
    fill_columns,
    is_separated,
    problem_rows,
)
from ml_studio.theme_drafts import mapping
from ml_studio.theme_folders import is_folder, is_trained_on, keeps_groups
from ml_studio.theme_models import compared_model
from ml_studio.theme_numbers import (
    count_inside,
    held_numbers,
    is_held,
    joint_table,
    match_rows,
    read_before,
    read_data,
)
from ml_studio.theme_pairs import data_items, is_pair_learned, pair_of
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    Added,
    EvaluationData,
    Model,
    Question,
    SetAside,
    previous_question,
)
from ml_studio.theme_reports import (
    HELD_ROWS,
    KEEP_UNADDED,
    TAKE_HELD,
    keep_text,
    learned_count,
    untraced_reply,
    untraced_text,
)
from ml_studio.theme_results import Measured, used_evaluation
from ml_studio.theme_rows import (
    UNFINISHED,
    Unmatched,
    data_digest,
    write_sides,
)
from ml_studio.theme_store import Attached, StoredTheme, ThemeStore
from ml_studio.theme_units import ROWS, reply_unit

# 推論の段階が取り分けられないと断る理由のうち, 学習に使ったものが問題のデータに足りない
# ことを表すもの. {} には列の名前などが入る
LOST_LEARNED = (EDITED_FOLDER, EDITED_COLUMNS, EDITED_TABLE)


# 問題のデータと, 前の問題の行を比べた結果. strange は前の問題のどの行とも合わない行の
# 数, column は値か書き方が前の問題と違う列の名前 (1 つに決まらなければ None),
# numbers は held_numbers の値 (番号で見分けられなければ空), held は番号で見分けた, 値
# の変わった評価に使う行の数, inside は評価に使う行のうち, 同じ人 (か物) の行が問題の
# データにあるものの数
class Compared(NamedTuple):
    strange: int
    column: Optional[str] = None
    numbers: dict[str, frozenset[str]] = {}
    held: int = 0
    inside: int = 0


def changed_name(
    joint: pd.DataFrame, count: int, unmatched: int
) -> Optional[str]:
    """
    先に並べた表と後ろの表で, 値か書き方の違う列を探す関数

    Parameters
    ----------
    joint: pd.DataFrame
        joint_table の値
    count: int
        先に並べた表の行の数
    unmatched: int
        そのうち, 後ろの表に同じ行が無いものの数

    Returns
    ----------
    name: Optional[str]
        その列を除くと, 同じ行の無かった行の半分以上に同じ行が見つかる列. 1 つに
        決まらなければ None
    """
    if joint.columns.empty:
        return None
    name = text(differing_column(joint, count))
    if name is None:
        return None
    pairs, _ = match_rows(joint.drop(columns=name), count)
    changed = name if int((pairs < 0).sum()) * 2 <= unmatched else None

    return changed


def compare_folders(
    data: EvaluationData, made: SetAside, used: EvaluationData
) -> Compared:
    """
    問題のフォルダのファイルを, 評価に使うデータを取り分けた前の問題のファイルと照
    らし合わせる関数

    同じ中身のファイルかだけで見分ける. 評価に使う画像の大きさや明るさを変えたもの
    は, 新しい画像と見分けられないので, 前の問題に無いものとして数える. 画像と正解の
    領域の組では, 画像だけを見る

    Parameters
    ----------
    data: EvaluationData
        問題のデータ
    made: SetAside
        評価に使うデータを取り分けた記録
    used: EvaluationData
        取り分けた評価に使うデータ

    Returns
    ----------
    compared: Compared
        比べた結果. strange は前の問題に無いファイルの数, inside は問題のデータに入っ
        ている評価に使うファイルの数

    Raises
    ----------
    OSError
        読めないファイルがある場合
    ValueError
        問題のデータか, 取り分けたデータがフォルダでない場合
    """
    places = [data.source, used.source, made.rest.source]
    if not all(is_folder(place) for place in places):
        raise ValueError("フォルダのデータではありません。")
    now, held, rest = map(data_items, (data, used, made.rest))
    known = held | rest
    # どちらの側にも入れなかった件は, 取り分ける前のデータにだけある
    before = made.original
    if data_digest(before.source, before.options) == made.original_digest:
        known |= data_items(before)
    compared = Compared(len(now - known), inside=len(now & held))

    return compared


def compare_data(
    data: EvaluationData,
    made: SetAside,
    used: EvaluationData,
    targets: Sequence[str],
) -> Compared:
    """
    問題のデータを, 評価に使う行を取り分けた前の問題のデータと照らし合わせる関数

    Parameters
    ----------
    data: EvaluationData
        問題のデータ
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表かフォルダ
    targets: Sequence[str]
        正解の列の名前

    Returns
    ----------
    compared: Compared
        フォルダなら compare_folders, 表なら compare_tables の値

    Raises
    ----------
    OSError
        読めないファイルがある場合
    ValueError
        表かフォルダとして読めない場合
    """
    if is_folder(data.source) or is_folder(used.source):
        return compare_folders(data, made, used)
    compared = compare_tables(data, made, used, targets)

    return compared


def compare_tables(
    data: EvaluationData,
    made: SetAside,
    used: EvaluationData,
    targets: Sequence[str],
) -> Compared:
    """
    問題のデータの行を, 評価に使う行を取り分けた前の問題の行と照らし合わせる関数

    Parameters
    ----------
    data: EvaluationData
        問題のデータ
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    targets: Sequence[str]
        正解の列の名前

    Returns
    ----------
    compared: Compared
        比べた結果. column は, 言い切れないときだけ探す

    Raises
    ----------
    ValueError
        表として読めない場合
    """
    now, before = read_data(data, targets), read_before(made, used, targets)
    joint, count = joint_table(now, before.read), len(now.rows.frame)
    pairs, twins = match_rows(joint, count, before.held)
    strange = pairs < 0
    total = int(strange.sum())
    if not total:
        return Compared(0)
    numbers = held_numbers(now, before, pairs, twins)
    if not numbers:
        return Compared(total, changed_name(joint, count, total))
    held = int((strange & is_held(now, numbers)).sum())
    inside = count_inside(now, before, pairs, numbers)
    compared = Compared(total, None, numbers, held, inside)

    return compared


def is_sure(compared: Compared) -> bool:
    """
    評価に使う行のどれとも, 値の変わった同じ人の行が問題のデータに無いと言い切れ
    るかを返す関数

    Parameters
    ----------
    compared: Compared
        比べた結果

    Returns
    ----------
    sure: bool
        前の問題に無い行が無いか, どれも新しい行だと番号で見分けられれば True
    """
    sure = compared.strange == 0 or (
        bool(compared.numbers) and not compared.held
    )

    return sure


def numbered_reply(
    reply: dict[str, Any], compared: Compared
) -> dict[str, Any]:
    """
    番号の列で行を見分けたときに, その列の名前を測る API の返事に足す関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事
    compared: Compared
        比べた結果

    Returns
    ----------
    numbered: dict[str, Any]
        numbered に列の名前を足した返事. 番号を使っていなければそのまま
    """
    name = next(iter(compared.numbers), None)
    numbered = {**reply, "numbered": name} if name else reply

    return numbered


def is_lost(reason: str) -> bool:
    """
    学習に使ったものが問題のデータに足りないという, 推論の段階の断りかを返す関数

    Parameters
    ----------
    reason: str
        評価に使う行を取り分けられない理由

    Returns
    ----------
    lost: bool
        LOST_LEARNED のどれかの, 名前が入る所までと同じ文で始まれば True
    """
    heads = tuple(words.partition("{}")[0] for words in LOST_LEARNED)
    lost = reason.startswith(heads)

    return lost


def untraced_rows(
    reply: dict[str, Any], compared: Optional[Compared]
) -> Measured:
    """
    評価に使う行と同じ人の行を学習に使っていないと言い切れないときの, 測った結果を
    作る関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事
    compared: Optional[Compared]
        比べた結果. 比べられなければ None

    Returns
    ----------
    untraced: Measured
        言い切れないことの印と, 次にすることを足した結果. 評価に使う行と同じ人の行が
        あると分かれば, 除いて学習し直せるようにする
    """
    unit = reply_unit(reply)
    note, advice = None, keep_text(unit)
    if compared is not None and compared.held:
        advice = TAKE_HELD
        note = HELD_ROWS.format(
            next(iter(compared.numbers)), f"{compared.held:,}"
        )
    elif compared is not None:
        note = untraced_text(compared.strange, compared.column, unit)
        advice = advice if unit == ROWS else KEEP_UNADDED
    untraced = Measured(
        untraced_reply(reply, note, advice), few=advice == TAKE_HELD
    )

    return untraced


# 学習に使った行を見分けられるかを確かめ, 結果を問題ごとに覚えておくもの (大きな表で
# は時間がかかるので, 画面を開くたびには確かめ直さない)
class Tracing:
    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store
        # 問題と推論パッケージの識別子と, 確かめたデータから, 学習した表のままか. いくつも
        # 並べて比べるモデルも, 取り分ける前と後の両方の表で見るモデルも, 線を直すたびに確
        # かめ直さないように, 全て覚える
        self.learned: dict[tuple[str, ...], bool] = {}
        # 問題の識別子から, 比べたもの (取り分けた行と問題のデータ) と結果
        self.compared: dict[str, tuple[tuple[str, ...], Compared]] = {}
        # 問題と推論パッケージの識別子から, 確かめた問題のデータと, keeps_learned の値
        self.found: dict[
            tuple[str, str], tuple[tuple[str, ...], Optional[bool]]
        ] = {}

    def remember(
        self, problem: str, bundle: str, rows: ProblemRows, learned: bool
    ) -> None:
        """
        問題の今のデータが, モデルの学習した表のままかを覚える関数

        Parameters
        ----------
        problem: str
            問題の識別子
        bundle: str
            新しいモデルの推論パッケージの識別子
        rows: ProblemRows
            問題の今のデータ
        learned: bool
            学習した表のままか

        Returns
        ----------
        None
        """
        self.learned[problem, bundle, *rows_key(rows)] = learned

    async def is_learned(
        self,
        problem: str,
        stored: StoredTheme,
        used: EvaluationData,
        rows: ProblemRows,
        bundles: tuple[str, str],
    ) -> Optional[bool]:
        """
        問題の今のデータが, モデルの学習した表のままかを確かめる関数

        推論の段階は, 評価に使う行に列の値を入れる前に, 学習に使った行が全て今の
        データにあるかを確かめる. 列を足していないデータでも, そこまでは進む

        Parameters
        ----------
        problem: str
            問題の識別子
        stored: StoredTheme
            テーマ
        used: EvaluationData
            取り分けた評価に使う行の表
        rows: ProblemRows
            問題の今のデータ
        bundles: tuple[str, str]
            評価の行を取り分けたモデルと, 新しいモデルの, 推論パッケージの識別子

        Returns
        ----------
        learned: Optional[bool]
            学習した後に替わっていれば False. 学習に使った行の記録と比べられない
            か, 推論の段階が答えなければ None
        """
        before = self.learned.get((problem, bundles[1], *rows_key(rows)))
        if before is not None:
            return before
        if is_folder(rows.data.source):
            # 名前と更新時刻が同じでも, 中身の違うことがある. 取り分けられない作り方のモデ
            # ルだけを, 記録か名前と更新時刻で見分ける
            with suppress(StageError):
                keeps = await self.keeps_learned(
                    problem, stored, rows, bundles[1]
                )
                if keeps is None:
                    keeps = await self.is_trained(bundles[1], rows)
                if keeps is not None:
                    self.remember(problem, bundles[1], rows, keeps)
                return keeps
            return None
        try:
            filled = await fill_columns(
                self.problems, self.store, stored, used, rows.data, bundles
            )
        except StageError:
            return None
        except Unwidened as error:
            # 足した列の名前は, 学習に使った行を確かめた後に決まる
            passed = error.reason == NO_COLUMNS or bool(error.columns)
            if not passed and error.reason != EDITED:
                return None
        else:
            passed = True
            await run_in_threadpool(
                shutil.rmtree, filled.place, ignore_errors=True
            )
        self.remember(problem, bundles[1], rows, passed)

        return passed

    async def is_learned_whole(
        self,
        problem: str,
        stored: StoredTheme,
        used: EvaluationData,
        rows: ProblemRows,
        bundles: tuple[str, str],
    ) -> Optional[bool]:
        """
        評価に使う行を取り分ける前のデータのままで, モデルが学習したかを確かめる関数

        学習に使った行の記録と比べられない表でも, 取り分けられれば, 学習に使ったものが全
        てあったと分かる

        Parameters
        ----------
        problem: str
            問題の識別子
        stored: StoredTheme
            テーマ
        used: EvaluationData
            取り分けた評価に使う行の表
        rows: ProblemRows
            中身が取り分ける前のままのデータ
        bundles: tuple[str, str]
            is_learned と同じ

        Returns
        ----------
        learned: Optional[bool]
            is_learned と同じ
        """
        learned = await self.is_learned(problem, stored, used, rows, bundles)
        if learned is not None or is_folder(rows.data.source):
            return learned
        with suppress(StageError):
            learned = await self.keeps_learned(
                problem, stored, rows, bundles[1]
            )

        return learned

    async def keeps_learned(
        self,
        problem: str,
        stored: StoredTheme,
        rows: ProblemRows,
        bundle: str,
    ) -> Optional[bool]:
        """
        モデルが学習に使った行やファイルが, 問題のデータに全てあるかを, 中身で確かめる関
        数

        推論の段階は, 評価に使う行を取り分けるときに, 学習に使ったものが全てあるかを確か
        める. フォルダでも, 名前や更新時刻ではなく, 学習のときの前処理をかけた後の中身で
        見る. 取り分けたものは使わずに消す

        Parameters
        ----------
        problem: str
            問題の識別子
        stored: StoredTheme
            テーマ
        rows: ProblemRows
            問題のデータ
        bundle: str
            モデルの推論パッケージの識別子

        Returns
        ----------
        keeps: Optional[bool]
            取り分けられれば True. 学習に使ったものが足りなければ False. 取り分けられない
            訳がほかにあれば None (取り分けられない作り方のモデルか, 学習に使ったものは全
            てあるのに, 評価に使えるものが残らない)

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        """
        key, before = self.found.get((problem, bundle), (None, None))
        if key == rows_key(rows):
            return before
        await run_in_threadpool(
            self.store.clear_rows, stored.id, (WRITING_PREFIX, KEPT_PREFIX)
        )
        place = self.store.rows_place(stored.path.parent.name, WRITING_PREFIX)
        keeps: Optional[bool] = True
        try:
            await write_sides(self.problems, bundle, rows.data, place)
        except Unmatched as error:
            if error.__cause__ is not None or error.why == UNFINISHED:
                raise StageError("infer") from error
            keeps = False if is_lost(error.why.reason) else None
        finally:
            await run_in_threadpool(shutil.rmtree, place, ignore_errors=True)
        self.found[problem, bundle] = (rows_key(rows), keeps)

        return keeps

    async def dataset_place(self, bundle: str) -> Optional[Path]:
        """
        推論パッケージの中の, 学習に使ったデータセットの場所を返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子

        Returns
        ----------
        place: Optional[Path]
            フォルダ. 推論の段階が答えないか, 場所を返さなければ None
        """
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            body = mapping(await stages.get("infer", f"/bundles/{bundle}"))
        except StageError:
            return None
        package = text(body.get("path"))
        place = Path(package) / "dataset" if package is not None else None

        return place

    async def shares_people(
        self,
        added: Sequence[Added],
        model: Model,
        bundle: str,
        measurement: Any,
    ) -> bool:
        """
        後から足した行に, モデルが学習に使った行と同じ人や物の行があるかもしれないかを返
        す関数

        評価に使う行を 1 つも学習に使っていないモデルは, 足すときに照らした残りの行だけ
        で学習しているので, 照らしたモデルと同じに扱う

        Parameters
        ----------
        added: Sequence[Added]
            行を足した記録 (Evaluation の added)
        model: Model
            モデル
        bundle: str
            モデルの推論パッケージの識別子
        measurement: Any
            モデルを測った結果

        Returns
        ----------
        shares: bool
            足すときに照らしていないモデルが, 評価に使う行を学習に使っていて, 同じ人や物
            を表す列があれば True. 列があるかが分からないときも True
        """
        unseen = [
            item for item in added if not is_checked_model([item], *model)
        ]
        if not unseen or not learned_count(measurement):
            return False
        if any(item.key_columns for item in unseen):
            return True
        # まとまりで分けて学習したモデルのまとまりの列は, 選ばなくても足すときに見ている
        names = {one.bundle for item in unseen for one in item.models}
        for name in sorted({bundle, *names}):
            place = await self.dataset_place(name)
            keeps = (
                await run_in_threadpool(keeps_groups, place) if place else None
            )
            if keeps is not False:
                return True

        return False

    async def is_trained(
        self, bundle: str, rows: ProblemRows
    ) -> Optional[bool]:
        """
        問題の今のフォルダが, モデルの学習したフォルダのままかを確かめる関数

        Parameters
        ----------
        bundle: str
            新しいモデルの推論パッケージの識別子
        rows: ProblemRows
            問題の今のデータ

        Returns
        ----------
        trained: Optional[bool]
            is_trained_on か is_pair_learned の値. 推論の段階が答えなければ
            None
        """
        dataset, pair = await self.dataset_place(bundle), pair_of(rows.data)
        if dataset is None:
            return None
        if pair is not None:
            return await run_in_threadpool(
                is_pair_learned, dataset, pair, rows.digest
            )
        trained = await run_in_threadpool(
            is_trained_on, dataset, Path(rows.data.source).expanduser()
        )

        return trained

    async def compare(
        self,
        question: Question,
        made: SetAside,
        used: EvaluationData,
        rows: ProblemRows,
    ) -> Optional[Compared]:
        """
        問題のデータの行を, 評価に使う行を取り分けた前の問題の行と照らし合わせる
        関数

        Parameters
        ----------
        question: Question
            問題の付いた問い
        made: SetAside
            評価に使う行を取り分けた記録
        used: EvaluationData
            取り分けた評価に使う行の表
        rows: ProblemRows
            問題の今のデータ

        Returns
        ----------
        compared: Optional[Compared]
            比べた結果. 表を読めなければ None
        """
        # 渡した残りの行は, 前の問題の行だけでできている. 後から評価に足した行とも, 足
        # すときに照らしてある (theme_added)
        if rows.digest == made.rest_digest:
            return Compared(0)
        record = question.separated
        if (
            record is not None
            and record.numbers
            and is_separated(question, made, rows.digest)
        ):
            # 評価に使う行と同じ人の行は, 番号で見分けて全て除いてある
            return Compared(
                0, None, dict.fromkeys(record.numbers, frozenset())
            )
        key = (made.evaluation_digest, *rows_key(rows), *rows.targets)
        before = self.compared.get(question.id)
        if before is not None and before[0] == key:
            return before[1]
        try:
            compared = await run_in_threadpool(
                compare_data, rows.data, made, used, rows.targets
            )
        except Exception:
            # (壊れた Excel など, 読む道具ごとに違う例外が出る)
            return None
        self.compared[question.id] = (key, compared)

        return compared

    async def doubt_previous(
        self, attached: Attached, bundles: tuple[str, str], measured: Measured
    ) -> Measured:
        """
        前のモデルが, 評価に使う行を学習に使っていないと言い切れなければ, 測った結果
        に印を付ける関数

        前の問いを「条件付き」で終えたモデルは, 評価に使う行を覚えていることがある.
        そのまま比べると, 前のモデルが実際より良く見える

        Parameters
        ----------
        attached: Attached
            テーマと, 問題の付いた問い
        bundles: tuple[str, str]
            評価の行を取り分けたモデルと, 前のモデルの, 推論パッケージの識別子
        measured: Measured
            測った結果

        Returns
        ----------
        doubted: Measured
            言い切れなければ previous_untraced を真にした結果
        """
        stored, question = attached
        evaluation = used_evaluation(stored, question)
        reply, theme = measured.reply, stored.theme
        if reply is None or evaluation is None or theme is None:
            return measured
        made, used = evaluation.set_aside, evaluation.data
        if made is None or used is None:
            return measured
        previous = previous_question(theme, question)
        if previous is None or not mapping(reply.get("other")).get(
            "measurement"
        ):
            return measured
        sure = False
        with suppress(StageError):
            names = await self.problems.names()
            model = compared_model(theme, question, names)
            if model is None:
                return measured
            # 行を取り分けたモデルが学習に使った行は, 取り分けるときに除いてある. 後か
            # ら足した行は, 足すときに照らしたモデルでだけ同じことが言える
            if model.problem == made.problem and is_checked_model(
                evaluation.added, model.problem, model.result
            ):
                return measured
            asked = next(
                (
                    item
                    for item in theme.questions
                    if item.problem == model.problem
                ),
                None,
            )
            rows = await problem_rows(self.problems, model.problem)
            if asked is not None and rows is not None:
                learned = await self.is_learned(
                    model.problem, stored, used, rows, bundles
                )
                compared = await self.compare(asked, made, used, rows)
                sure = bool(learned and compared and is_sure(compared))
            if sure:
                sure = not await self.shares_people(
                    evaluation.added,
                    model,
                    bundles[1],
                    mapping(reply["other"])["measurement"],
                )
        if sure:
            return measured

        return measured._replace(reply={**reply, "previous_untraced": True})


def rows_key(rows: ProblemRows) -> tuple[str, str]:
    """
    問題のデータが前と同じかを見分ける値を返す関数

    Parameters
    ----------
    rows: ProblemRows
        問題のデータ

    Returns
    ----------
    key: tuple[str, str]
        中身の値と, 読み方
    """
    options = json.dumps(rows.data.options, sort_keys=True, default=str)

    return rows.digest, options
