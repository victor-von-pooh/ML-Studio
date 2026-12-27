"""
新しいモデルが学習に使った行が, 評価に使う行に混ざっていないと言い切れるかを確か
めるモジュール

推論の段階は, 学習に使った行を, 全ての列の値が同じかで見分ける. 契約月数が 1 つ進
んだ表のように, 同じ人の行でも値が変わっていれば, 学習に使っていても見分けられず
に「使っていない」と数える. 混ざっていないと言い切るのは, 次の 2 つがどちらも成り
立つときだけにする. どの測り方で測った結果も, 同じ条件に通す (Measures.traced)

- 問題の今のデータが, モデルの学習した表のままである
- 今のデータの行が, 評価に使う行を取り分けた元の表の行とどれも合うか, 評価に使う
  行が全て見つかる. 元の表に無い行と, 見つからない評価の行が両方あるときは, 同じ
  人の値が変わっただけかもしれない
"""

import json
import shutil
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, Optional

import pandas as pd
from ml_eda import row_digests
from ml_inference.evaluation import EvaluationRows, table_rows
from ml_inference.set_aside import plain_options
from ml_inference.widen import (
    EDITED,
    NO_COLUMNS,
    differing_column,
    file_columns,
    joint_column,
)
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, text
from ml_studio.theme_columns import (
    ProblemRows,
    Unwidened,
    fill_columns,
    is_separated,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import EvaluationData, Question, SetAside
from ml_studio.theme_rows import file_digest
from ml_studio.theme_store import StoredTheme, ThemeStore


# 問題のデータと, 評価に使う行を取り分けた元の表の行を比べた結果. strange は元の表
# のどの行とも合わない行の数 (元の表が残っていなければ None), lost は見つからない
# 評価の行の数, column は値か書き方が元の表と違う列の名前 (1 つに決まらなければ
# None)
class Compared(NamedTuple):
    strange: Optional[int]
    lost: int
    column: Optional[str]


# 読んだ表と, 比べてよい列の名前
class Read(NamedTuple):
    rows: EvaluationRows
    names: list[str]


def read_data(data: EvaluationData, targets: Sequence[str]) -> Read:
    """
    表を, 行の並びと書かれている文字のまま読む関数

    Parameters
    ----------
    data: EvaluationData
        表の場所と読み方
    targets: Sequence[str]
        正解の列の名前. 学習に使った行は正解を除いて見分けるので, 比べない

    Returns
    ----------
    read: Read
        読んだ表と, 正解と, 読み方の設定で作る列を除いた列の名前

    Raises
    ----------
    ValueError
        表として読めない場合
    """
    options = plain_options(data.options or {})
    rows = table_rows(Path(data.source), options)
    names = [
        name for name in file_columns(rows, options) if name not in targets
    ]

    return Read(rows, names)


def joint_table(first: Read, second: Read) -> pd.DataFrame:
    """
    2 つの表のどちらにもある列を, 値の書き方をそろえて縦につなぐ関数

    Parameters
    ----------
    first: Read
        先に並べる表
    second: Read
        後ろに並べる表

    Returns
    ----------
    joint: pd.DataFrame
        つないだ表 (推論の段階が同じ行かを決めるときと同じ, 値のそろえ方)
    """
    joint = pd.DataFrame(
        {
            name: joint_column(first.rows, second.rows, name)
            for name in first.names
            if name in second.names
        }
    )

    return joint


def count_unmatched(
    joint: pd.DataFrame, count: int, without: Optional[str] = None
) -> int:
    """
    先に並べた表の行のうち, 後ろの表に同じ行が無いものを数える関数

    同じ中身の行が何行もあれば, 数まで比べる. 値の変わった行が, たまたまほかの人
    の行と同じになっても, 後ろの表より多い分を数えられる

    Parameters
    ----------
    joint: pd.DataFrame
        joint_table の値
    count: int
        先に並べた表の行の数
    without: Optional[str] = None
        比べない列の名前

    Returns
    ----------
    unmatched: int
        行の数. 比べる列が無ければ count
    """
    names = [name for name in joint.columns if name != without]
    if not names:
        return count
    keys = row_digests(joint, names)
    left = Counter(keys[:count]) - Counter(keys[count:])

    return left.total()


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
    if name is None or count_unmatched(joint, count, name) * 2 > unmatched:
        return None

    return name


def compare_tables(
    data: EvaluationData,
    original: Optional[EvaluationData],
    used: EvaluationData,
    targets: Sequence[str],
    lost: Optional[int] = None,
) -> Compared:
    """
    問題のデータの行を, 評価に使う行を取り分けた元の表の行と照らし合わせる関数

    Parameters
    ----------
    data: EvaluationData
        問題のデータ
    original: Optional[EvaluationData]
        取り分けた元の表. 残っていなければ None
    used: EvaluationData
        取り分けた評価に使う行の表
    targets: Sequence[str]
        正解の列の名前
    lost: Optional[int] = None
        評価に使う行を除いたデータでは, 除くときに見つからなかった評価の行の数.
        除いていなければ None で, 表を読んで数える

    Returns
    ----------
    compared: Compared
        比べた結果. column は, 元の表が残っていて, 言い切れないときだけ探す

    Raises
    ----------
    ValueError
        表として読めない場合
    """
    now = read_data(data, targets)
    strange, column, count = None, None, len(now.rows.frame)
    joint = pd.DataFrame()
    if original is not None:
        joint = joint_table(now, read_data(original, targets))
        strange = count_unmatched(joint, count)
        if not strange:
            return Compared(0, lost or 0, None)
    if lost is None:
        held = read_data(used, targets)
        lost = count_unmatched(joint_table(held, now), len(held.rows.frame))
    if strange and lost:
        column = changed_name(joint, count, strange)

    return Compared(strange, lost, column)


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
        元の表に無い行が無いか, 評価に使う行が全て見つかれば True
    """
    sure = 0 in (compared.strange, compared.lost)

    return sure


# 学習に使った行を見分けられるかを確かめ, 結果を問題ごとに覚えておくもの (大きな表で
# は時間がかかるので, 画面を開くたびには確かめ直さない)
class Tracing:
    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store
        # 問題の識別子から, 確かめたもの (推論パッケージと問題のデータ) と, 学習し
        # た表のままか
        self.learned: dict[str, tuple[tuple[str, ...], bool]] = {}
        # 問題の識別子から, 比べたもの (取り分けた行と問題のデータ) と結果
        self.compared: dict[str, tuple[tuple[str, ...], Compared]] = {}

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
        self.learned[problem] = ((bundle, *rows_key(rows)), learned)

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
        key, before = self.learned.get(problem, (None, None))
        if key == (bundles[1], *rows_key(rows)):
            return before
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

    async def compare(
        self,
        question: Question,
        made: SetAside,
        used: EvaluationData,
        rows: ProblemRows,
    ) -> Optional[Compared]:
        """
        問題のデータの行を, 評価に使う行を取り分けた元の表の行と照らし合わせる関数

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
        # 渡した残りの行は, 元の表の行だけでできている
        if rows.digest == made.rest_digest:
            return Compared(0, made.evaluation_rows, None)
        record, lost = question.separated, None
        if record is not None and is_separated(question, made, rows.digest):
            lost = record.left_out.get("missing", 0)
            if not lost:
                return Compared(None, 0, None)
        key = (made.evaluation_digest, *rows_key(rows), *rows.targets)
        before = self.compared.get(question.id)
        if before is not None and before[0] == key:
            return before[1]
        source = made.original.source
        digest = await run_in_threadpool(file_digest, source)
        kept = digest is not None and digest == made.original_digest
        try:
            compared = await run_in_threadpool(
                compare_tables,
                rows.data,
                made.original if kept else None,
                used,
                rows.targets,
                lost,
            )
        except Exception:
            # (壊れた Excel など, 読む道具ごとに違う例外が出る)
            return None
        self.compared[question.id] = (key, compared)

        return compared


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
