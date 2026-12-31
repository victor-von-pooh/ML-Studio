"""
先に取り分けた行の記録と表を, 問題を付け外した先のフォルダに写すモジュール

評価がまだ決まっていない問題の行は, 問題がテーマに付いているかで置き場所が変わる
(theme_store). 付け外したときに移さないと, 後から集めて足した行も, 結果を見てから測り直
した回数も見えなくなり, 一度も足していないものとして言い切れてしまう

表も一緒に写す. 元のテーマを消しても, 元のフォルダを片付けても, 足した行が残るように
するため. 写し終えるまで元のものは消さないので, 途中で止まっても減らない

ほかの問題から取り分けた評価で測っていた問題では, 行は写さずに, 回数だけを残す. 外した
問題のデータには, その行が無い
"""

import contextlib
import shutil
import uuid
from pathlib import Path
from typing import Any, Optional

from ml_studio.theme_folders import link_file
from ml_studio.theme_records import (
    Dropped,
    Evaluation,
    FirstRows,
    SetAside,
    dropped_records,
    looks_of,
)


def evaluation_rows(
    theme_id: str, evaluation: Evaluation, problem: str
) -> Optional[FirstRows]:
    """
    テーマの評価を, 評価に使う行を取り分けた問題の記録の形にする関数

    問いから外した問題を, テーマに付いていない問題として測るときに, 足した行と回数を引き
    継ぐためのもの. ほかの問題から取り分けた評価の行は, 外した問題のデータを取り分け直し
    た行とは別のものなので, 引き継がない (回数だけを looks_record で残す)

    Parameters
    ----------
    theme_id: str
        テーマの識別子
    evaluation: Evaluation
        テーマの中の評価
    problem: str
        外した問題の識別子

    Returns
    ----------
    rows: Optional[FirstRows]
        評価と同じ行の記録. 別の問題から取り分けた評価か, 一度も行を足していなければ
        None
    """
    made, data = evaluation.set_aside, evaluation.data
    if made is None or data is None or made.problem != problem:
        return None
    if looks_of(evaluation) == 0:
        return None
    rows = FirstRows(
        theme=theme_id,
        evaluation=evaluation.id,
        # 取り分けたモデル (made の bundle) が, 今のモデルとは限らない. どれとも違う値にし
        # て, 次に測るときに, 今のモデルでも同じ取り分け方になるかを必ず確かめる
        bundle=evaluation.id,
        data=data,
        made=made,
        added=evaluation.added,
        dropped=evaluation.dropped,
    )

    return rows


def looks_record(
    theme_id: str, evaluation: Evaluation, problem: str, place: Path
) -> Optional[FirstRows]:
    """
    評価の行を引き継げない問題の, 測り直した回数だけを残す記録を作る関数

    行の表が無いので, 次に測るときは, 必ずその問題のデータから取り分け直す. 取り分け直し
    た行の記録に, 回数が移る

    Parameters
    ----------
    theme_id: str
        テーマの識別子
    evaluation: Evaluation
        テーマの中の評価
    problem: str
        外した問題の識別子
    place: Path
        テーマのフォルダの中の, まだ無い場所. 表が無いことを表す

    Returns
    ----------
    rows: Optional[FirstRows]
        その問題のために足した記録が, 全て dropped に入った記録. 回数だけを数えるので,
        missing は None. 一度も足していなければ None
    """
    dropped = [
        Dropped(added=item.added, missing=None)
        for item in dropped_records(None, evaluation)
        if item.added.problem == problem
    ]
    if not dropped:
        return None
    last = dropped[-1].added
    data = last.data.model_copy(update={"source": str(place)})
    rows = FirstRows(
        theme=theme_id,
        evaluation=evaluation.id,
        bundle=evaluation.id,
        data=data,
        # 取り分けた記録ではないので, 数も中身の値も使われない
        made=SetAside(
            problem=problem,
            original=data,
            original_digest=last.digest,
            evaluation_digest=last.digest,
            rest=data,
            rest_digest=last.digest,
            evaluation_rows=last.added_rows,
            rest_rows=last.added_rows,
            excluded_rows=0,
        ),
        dropped=dropped,
    )

    return rows


def link_folder(source: Path, target: Path) -> None:
    """
    表のフォルダを, 中のファイルをハードリンクにして写す関数

    Parameters
    ----------
    source: Path
        元のフォルダ
    target: Path
        写す先. もうあれば, 前に写し終えたものなので何もしない

    Returns
    ----------
    None

    Raises
    ----------
    OSError
        読めないか, 書けない場合. 写しかけのものは残さない
    """
    if target.exists():
        return
    # 途中で止まったものを, 写し終えたものと取り違えないように, 名前は最後に付ける
    draft = target.with_name(f".linking-{uuid.uuid4().hex}")
    try:
        shutil.copytree(
            source,
            draft,
            copy_function=lambda one, two: link_file(Path(one), Path(two)),
        )
        draft.rename(target)
    except BaseException:
        shutil.rmtree(draft, ignore_errors=True)
        raise


def moved_rows(rows: FirstRows, folder: Path) -> FirstRows:
    """
    先に取り分けた行の表を別のフォルダに写し, 記録の場所をそこに書き直す関数

    Parameters
    ----------
    rows: FirstRows
        取り分けた行 (書き換えない)
    folder: Path
        写す先のテーマのフォルダの中の, 表を置くフォルダ

    Returns
    ----------
    moved: FirstRows
        場所だけを写した先に替えた記録 (まだ書いていない). もうそのフォルダのものなら,
        渡したものと同じ

    Raises
    ----------
    OSError
        表を写せない場合
    """
    theme_id = folder.parent.name
    tables: dict[str, Path] = {}

    def moved_value(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: moved_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [moved_value(item) for item in value]
        if not isinstance(value, str) or rows.theme not in value:
            return value
        parts = Path(value).parts
        for place in range(len(parts) - 2):
            if parts[place : place + 2] == (rows.theme, folder.name):
                name = parts[place + 2]
                tables[name] = Path(*parts[: place + 3])
                return str(folder.joinpath(*parts[place + 2 :]))
        return value

    content = moved_value(rows.model_dump(mode="json"))
    for name, table in tables.items():
        # 消えた表は写せない. 回数は記録に残る
        with contextlib.suppress(FileNotFoundError):
            link_folder(table, folder / name)
    moved = FirstRows.model_validate({**content, "theme": theme_id})

    return moved
