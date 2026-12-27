"""
次の問いで列を足しても前のモデルと同じ行で測れるように, 取り分けた評価の行に,
次の問題のデータから足した列の値を入れてもらうモジュール

同じ行を探すのと, 新しいモデルが学習に使った行を外すのは推論の段階. ここでは,
いつ頼むかと, 書いてもらった表をどこに置くかだけを決める
"""

import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_quest import read_columns
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import EvaluationData, SetAside
from ml_studio.theme_rows import (
    ROWS_LOADER,
    SET_ASIDE_SECONDS,
    file_digest,
    problem_data,
    written_rows,
)
from ml_studio.theme_store import StoredTheme, ThemeStore

# 書いてもらっている間と, 書き終えた後のフォルダの名前の頭. テーマの記録には
# 残さない (消えても, 同じ中身をもう一度書いてもらえる)
WRITING_PREFIX = "widening-"
KEPT_PREFIX = "columns-"

# 列の値を入れられない理由の文
UNFINISHED = (
    "評価用の行に、足した列の値を入れられませんでした。しばらくしてから、"
    "もう一度測ってください。"
)


# 足した列の値を入れた評価の行. rows は表の行の数, total は元の評価の行の数,
# left_out は外した行の理由ごとの数 (learned は新しいモデルが学習に使った行,
# undecided は同じ行を 1 つに決められない行, corrected は正解だけが問題のデータと
# 違う行, missing は問題のデータに無い行), columns は足した列の名前
class Widened(NamedTuple):
    data: EvaluationData
    rows: int
    total: int
    left_out: dict[str, int]
    columns: list[str]


# 足した列の値を入れられないことを表すエラー. reason は画面の文, total と
# left_out は, 同じ行を探した所まで進んだときの数 (進んでいなければ 0 と空)
class Unwidened(Exception):
    def __init__(
        self,
        reason: str,
        total: int = 0,
        left_out: Optional[dict[str, int]] = None,
    ):
        super().__init__(reason)
        self.reason = reason
        self.total = total
        self.left_out = left_out or {}


def counts_of(body: Mapping[str, Any]) -> dict[str, int]:
    """
    推論の段階の返事から, 外した行の理由ごとの数を取り出す関数

    推論の段階は, 正解だけが違う行も無い行 (missing) に数える. 正解を直しただけ
    のデータに「無い」と書くと何のことか分からないので, 分けて数える

    Parameters
    ----------
    body: Mapping[str, Any]
        返事 (left_out と corrected)

    Returns
    ----------
    counts: dict[str, int]
        理由から行の数への表 (数でない値は除く)
    """
    counts = {
        key: count
        for key, count in mapping(body.get("left_out")).items()
        if isinstance(count, int)
    }
    corrected = body.get("corrected")
    if isinstance(corrected, int) and corrected:
        counts["corrected"] = corrected
        counts["missing"] = counts.get("missing", 0) - corrected

    return counts


async def added_data(
    problems: ThemeProblems, problem: str, made: SetAside
) -> Optional[EvaluationData]:
    """
    次の問題のデータを, 渡した残りの行から替わっているときだけ返す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        次の問題の識別子
    made: SetAside
        評価に使う行を取り分けた記録

    Returns
    ----------
    data: Optional[EvaluationData]
        データの場所と読み方. 残りの行のままか, 1 つのファイルでないか,
        読み方が分からなければ None (足した列は無いものとする)
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        view = mapping(await stages.get("problem", f"/problems/{problem}"))
    except StageError:
        return None
    data = problem_data(view)
    if data is None:
        return None
    digest = await run_in_threadpool(file_digest, data.source)
    found = None if digest in (None, made.rest_digest) else data

    return found


def has_added(before: EvaluationData, data: EvaluationData) -> bool:
    """
    問題のデータに, 評価に使う行に無い列があるかを返す関数

    Parameters
    ----------
    before: EvaluationData
        評価に使う行の表
    data: EvaluationData
        次の問題のデータ (added_data の値)

    Returns
    ----------
    added: bool
        列の名前を読めて, 足した列が無いと分かったときだけ False
    """
    try:
        known, names = (
            set(read_columns(item.source)) for item in (before, data)
        )
    except Exception:
        # (壊れた Excel など, 読む道具ごとに違う例外が出る)
        return True
    added = not names <= known

    return added


async def widen_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    stored: StoredTheme,
    used: EvaluationData,
    data: EvaluationData,
    bundles: tuple[str, str],
) -> Widened:
    """
    推論の段階に, 評価に使う行へ足した列の値を入れてもらう関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    stored: StoredTheme
        テーマ
    used: EvaluationData
        評価に使う行の表
    data: EvaluationData
        次の問題のデータ (added_data の値)
    bundles: tuple[str, str]
        前のモデルと新しいモデルの, 推論パッケージの識別子

    Returns
    ----------
    widened: Widened
        足した列の値を入れた評価の行

    Raises
    ----------
    Unwidened
        同じ行を決められないなどで入れられない場合
    StageError
        推論の段階が答えないか, 時間内に終わらない場合
    """
    # 測っている間に, 同じテーマの次の問いで行を取り分けていることがある
    await run_in_threadpool(
        store.clear_rows, stored, (WRITING_PREFIX, KEPT_PREFIX)
    )
    place = store.rows_place(stored.path.parent.name, WRITING_PREFIX)
    sent = {
        "evaluation": used.source,
        "evaluation_options": used.options,
        "source": data.source,
        "options": data.options,
        "learned_bundle": bundles[1],
        "directory": str(place),
    }
    stages = problems.owner.for_request(SET_ASIDE_SECONDS)
    try:
        body = mapping(
            await stages.post(
                "infer",
                f"/bundles/{bundles[0]}/widen-evaluation",
                {key: value for key, value in sent.items() if value},
                timeout=SET_ASIDE_SECONDS,
            )
        )
    except StageError as error:
        # 400 の文は, データの何が合わないかを人に伝える文. ただし失敗したのに
        # フォルダがあるときは, 使う人に直せることが無いので決まった文にする
        detail = text(error.detail)
        if error.status != 400:
            raise
        shown = detail and not place.exists()
        raise Unwidened(str(detail) if shown else UNFINISHED) from error

    total, counts = body.get("total"), counts_of(body)
    if not isinstance(total, int):
        raise Unwidened(UNFINISHED)
    reason = text(body.get("reason"))
    if reason:
        raise Unwidened(reason, total, counts)
    written = written_rows(body.get("evaluation"), place)
    if written is None:
        raise Unwidened(UNFINISHED)
    kept = await run_in_threadpool(keep_rows, place, Path(written.source))
    widened = Widened(
        EvaluationData(
            source=str(kept), loader=ROWS_LOADER, options=written.options
        ),
        total - sum(counts.values()),
        total,
        counts,
        [str(name) for name in body.get("columns") or []],
    )

    return widened


def keep_rows(place: Path, file: Path) -> Path:
    """
    書いてもらった表を, 中身で決まる名前のフォルダに移す関数

    画面を開いたときと答えを確定するときに, それぞれ書いてもらう. 推論の段階は
    表の場所も見て同じ測定かを見分けるので, 中身が同じなら同じ場所にする

    Parameters
    ----------
    place: Path
        書いてもらったフォルダ
    file: Path
        その中の表

    Returns
    ----------
    kept: Path
        移した後の表の場所

    Raises
    ----------
    Unwidened
        表を読めないか, 移せない場合
    """
    digest = file_digest(str(file))
    if digest is None:
        raise Unwidened(UNFINISHED)
    kept = place.with_name(f"{KEPT_PREFIX}{digest[:32]}")
    try:
        if file_digest(str(kept / file.name)) == digest:
            shutil.rmtree(place, ignore_errors=True)
            # 使っている間は, 使われていないものとして消されないようにする
            kept.touch()
        else:
            shutil.rmtree(kept, ignore_errors=True)
            place.rename(kept)
    except OSError as error:
        shutil.rmtree(place, ignore_errors=True)
        raise Unwidened(UNFINISHED) from error

    return kept / file.name
