"""
評価に行を足す前に, 画面に出す目安と, 頼む欄の初めの値を集めるモジュール

足せるかどうかと, 足せない理由は theme_item_words で決める. ここでは, 足せる問いについ
て, あと何件足せばよさそうか, 何回足してあるか, 同じ人や物を表す列にどれを選べるかを返
す. どれも読めなくても行は足せるので, 読めないことで, 測った結果を返せなくはしない
"""

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

from ml_quest import read_columns
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import text
from ml_studio.theme_candidates import Candidates
from ml_studio.theme_columns import target_names
from ml_studio.theme_drafts import mapping
from ml_studio.theme_first import Looked
from ml_studio.theme_folders import is_folder, is_root_table
from ml_studio.theme_needed import Needed, needed_items
from ml_studio.theme_pairs import pair_of
from ml_studio.theme_records import Evaluation, EvaluationData, looks_of
from ml_studio.theme_reports import left_counts
from ml_studio.theme_results import Asked, evaluation_rows, used_evaluation

LOGGER = logging.getLogger(__name__)


def column_names(data: EvaluationData) -> list[str]:
    """
    評価のデータから, 列の名前を読む関数

    Parameters
    ----------
    data: EvaluationData
        評価のデータ

    Returns
    ----------
    names: list[str]
        表の列の名前. フォルダなら, 直下に置いた正解や説明の表の列の名前. 表が無いか, 読
        めなければ空
    """
    place = Path(data.source).expanduser()
    names: dict[str, None] = {}
    try:
        tables = (
            sorted(
                item
                for item in place.iterdir()
                if item.is_file() and is_root_table(item.name)
            )
            if is_folder(data.source)
            else [place]
        )
        for table in tables:
            names.update(dict.fromkeys(map(str, read_columns(table))))
    except Exception as error:
        # (壊れた Excel など, 読む道具ごとに違う例外が出る)
        LOGGER.warning("評価のデータの列を読めません: %r", error)
        return []

    return list(names)


def key_choices(
    evaluation: Evaluation, handoff: Mapping[str, Any]
) -> dict[str, list[str]]:
    """
    同じ人や物を表す列に選べる列と, 初めから選んでおく列を返す関数

    Parameters
    ----------
    evaluation: Evaluation
        今の評価 (行を取り分けたもの)
    handoff: Mapping[str, Any]
        問題の設定の段階が渡す値

    Returns
    ----------
    choices: dict[str, list[str]]
        columns (選べる列の名前. 正解の列は入れない) と, key_columns (前に足したときに選
        んだ列. 足していないか, 選んでいなければ, 学習と評価を分けるのに使った, まとまり
        の列)
    """
    targets = target_names(handoff)
    # 組では, 画像の名前からまとまりへの表で見分けるので, 選べる列が無い
    names = (
        column_names(evaluation.data)
        if evaluation.data and not pair_of(evaluation.data)
        else []
    )
    columns = [name for name in names if name not in targets]
    records = [
        *(item.added for item in evaluation.dropped),
        *evaluation.added,
    ]
    latest = max(records, key=lambda item: item.added_at, default=None)
    group = text(mapping(handoff.get("data")).get("group_column")) or ""
    keys = (latest.key_columns if latest else []) or [group.strip()]
    # 評価に無い列を選ぶと, 推論の段階が断る. 記録に残した名前は, 端の空白を落としてある
    choices = {
        "columns": columns,
        "key_columns": [name for name in columns if name.strip() in keys],
    }

    return choices


def measured_rows(reply: Mapping[str, Any], looked: Looked) -> int:
    """
    今の評価のうち, 測れた行の数を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    looked: Looked
        測って分かったこと

    Returns
    ----------
    rows: int
        画面に出す, 測った行の数と同じ数. 1 より小さくはしない
    """
    total = evaluation_rows(looked.attached) or 0
    rows = max(total - sum(left_counts(reply).values()), 1)

    return rows


async def growth_view(
    candidates: Candidates,
    looked: Looked,
    asked: Asked,
    handoff: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """
    評価に行を足せる問いで, 足す前に画面に出すものを集める関数

    Parameters
    ----------
    candidates: Candidates
        差の幅を求めるもの
    looked: Looked
        測って分かったこと (行を足せると分かったもの)
    asked: Asked
        書きかけの問い方と線と範囲
    handoff: Mapping[str, Any]
        問題の設定の段階が渡す値

    Returns
    ----------
    view: Optional[dict[str, Any]]
        needed (rows は足す件数の目安, small は, 違いが小さすぎて, どれだけ足しても言い
        切れそうにないか. rows が None で small が False なら, 見積もれない), looks
        (結果を見てから行を足した回数), columns と key_columns (key_choices の値), pair
        (画像と領域の組か). 今の評価か, 測った返事が無ければ None
    """
    measured = looked.standing.measured
    evaluation = used_evaluation(*looked.attached) if looked.attached else None
    if evaluation is None or measured is None or measured.reply is None:
        return None
    try:
        rows = measured_rows(measured.reply, looked)
        needed = await needed_items(candidates, measured.reply, asked, rows)
    except (ArithmeticError, LookupError, TypeError, ValueError) as error:
        LOGGER.warning("足す件数を見積もれません: %r", error)
        needed = Needed(None)
    choices = await run_in_threadpool(key_choices, evaluation, handoff)
    view = {
        "needed": needed._asdict(),
        "looks": looks_of(evaluation),
        **choices,
        "pair": pair_of(evaluation.data) is not None,
    }

    return view
