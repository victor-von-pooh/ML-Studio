"""
評価に行を足す前に, 画面に出す目安と, 頼む欄の初めの値を集めるモジュール

足せるかどうかと, 足せない理由は theme_item_words で決める. ここでは, 足せる問いについ
て, 何回足してあるか, 同じ人や物を表す列にどれを選べるか, あと何件足せばよさそうかを返
す. どれも読めなくても行は足せるので, 読めないことで, 測った結果を返せなくはしない. 目
安は, 幅を求め直すのと, 足りない結果を読むのに時間がかかるので, 測った結果とは別に頼ん
でもらう

次にすることは, 1 つの所だけが言う. 件数を増やすかは, 目安を見て決めるものなので, 測っ
た答えに付いている「増やすと、はっきりすることがあります」の文は, 目安を出す画面では外す
"""

import logging
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Optional

from ml_quest import read_columns
from ml_quest.conclusion import (
    SET_MARGIN,
    WIDE_DIFFERENCE,
    WIDE_GUARD,
    WIDE_LINE,
)
from ml_quest.measurement import NO_GAP

from ml_studio import theme_rejudge
from ml_studio.stages import text
from ml_studio.theme_candidates import MORE_ROWS, Candidates
from ml_studio.theme_columns import target_names
from ml_studio.theme_drafts import mapping, split_sentences
from ml_studio.theme_first import Looked
from ml_studio.theme_folders import is_folder, is_root_table
from ml_studio.theme_looks import LENT_KEY
from ml_studio.theme_needed import MAX_TIMES, Needed, needed_items
from ml_studio.theme_pairs import pair_of
from ml_studio.theme_records import (
    Dropped,
    Evaluation,
    EvaluationData,
    looks_of,
)
from ml_studio.theme_reports import left_counts
from ml_studio.theme_results import Asked, evaluation_rows, used_evaluation
from ml_studio.theme_rows import data_digest
from ml_studio.theme_store import Attached
from ml_studio.theme_units import reply_unit, worded

LOGGER = logging.getLogger(__name__)

# 言い切るのに足りないもののうち, 件数を増やすように勧めるもの. どれも, 終わりの文で勧
# め, その前の文で理由を言う
GROWING = (
    WIDE_LINE,
    WIDE_GUARD,
    WIDE_DIFFERENCE,
    NO_GAP,
    theme_rejudge.WIDE_LINE,
    MORE_ROWS,
)


def is_growing(missing: str, unit: str) -> bool:
    """
    言い切るのに足りないものの文が, 件数を増やすように勧めるものかを返す関数

    Parameters
    ----------
    missing: str
        答えの missing の 1 つ
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    growing: bool
        GROWING の 1 つに, しきい値の名前を入れたものと同じか
    """
    growing = any(
        re.fullmatch(
            re.escape(worded(words, unit)).replace(r"\{name\}", ".+"), missing
        )
        for words in GROWING
    )

    return growing


def other_steps(answer: Mapping[str, Any], unit: str) -> str:
    """
    言い切るのに足りないものから, 件数を増やすように勧める文だけを外す関数

    Parameters
    ----------
    answer: Mapping[str, Any]
        測った答え
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    steps: str
        言い切れない訳と, ほかの次にすること. 無ければ空
    """
    kept = [
        "".join(split_sentences(words)[:-1])
        if is_growing(words, unit)
        else words
        for words in answer.get("missing") or []
    ]
    steps = "".join(kept)

    return steps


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
    origin = text(reply.get(LENT_KEY))
    total = evaluation_rows(looked.attached, origin) or 0
    rows = max(total - sum(left_counts(reply).values()), 1)

    return rows


def source_state(
    left: Sequence[Dropped], data: EvaluationData, mark: Optional[str] = None
) -> Optional[str]:
    """
    外れた行を足し直せなかったときに, 選んだデータが, 前に足したものかを返す関数

    ファイルを移したのか, 書き直したのかで, 直し方が違うため

    Parameters
    ----------
    left: Sequence[Dropped]
        外れた記録
    data: EvaluationData
        足すように頼まれたデータ
    mark: Optional[str] = None
        足し直すように頼まれた行の, 前に足したデータの中身の値. 新しいデータなら None

    Returns
    ----------
    state: Optional[str]
        gone (見つからないか, 読めない), other (足し直す行のデータと中身が違う. mark が無け
        れば, 外れた行のある, どのデータとも違う), same (中身は同じ). mark も外れた行も無け
        れば, 比べるものが無いので None
    """
    digests = {item.added.source_digest for item in left if item.missing}
    if mark is not None:
        digests = {mark}
    if not digests:
        return None
    digest = data_digest(data.source, data.options)
    if digest is None:
        return "gone"
    state = "same" if digest in digests else "other"

    return state


def added_rows(attached: Optional[Attached]) -> int:
    """
    今の評価に入っている, 後から足した行の数を返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだ付いていなければ None

    Returns
    ----------
    rows: int
        足した行の数の和から, 後で足したときに引き継がなかった分を引いた数. 足していなけ
        れば 0
    """
    evaluation = used_evaluation(*attached) if attached else None
    rows = sum(
        item.added_rows - item.lost_added_rows
        for item in (evaluation.added if evaluation else [])
    )

    return rows


def growth_view(
    looked: Looked, handoff: Mapping[str, Any]
) -> Optional[dict[str, Any]]:
    """
    評価に行を足せる問いで, 足す前に画面に出すものを集める関数

    Parameters
    ----------
    looked: Looked
        測って分かったこと (行を足せると分かったもの)
    handoff: Mapping[str, Any]
        問題の設定の段階が渡す値

    Returns
    ----------
    view: Optional[dict[str, Any]]
        next (件数を増やすことのほかに, 次にすること. other_steps の値), widens (気にし
        ない差の範囲を決めると, 言い切れることがあるか), looks (結果を見てから行を足した
        回数), columns と key_columns (key_choices の値), pair (画像と領域の組か). 今の
        評価か, 測った返事が無ければ None
    """
    measured = looked.standing.measured
    evaluation = used_evaluation(*looked.attached) if looked.attached else None
    if evaluation is None or measured is None or measured.reply is None:
        return None
    answer = mapping(measured.reply.get("answer"))
    view = {
        "next": other_steps(answer, reply_unit(measured.reply)),
        "widens": SET_MARGIN in (answer.get("missing") or []),
        "looks": looks_of(evaluation),
        **key_choices(evaluation, handoff),
        "pair": pair_of(evaluation.data) is not None,
    }

    return view


async def needed_view(
    candidates: Candidates, looked: Optional[Looked], asked: Asked
) -> dict[str, Any]:
    """
    あと何件足せば言い切れそうかの目安を, 画面に返す形にする関数

    Parameters
    ----------
    candidates: Candidates
        差の幅を求めるもの
    looked: Optional[Looked]
        測って分かったこと. 行を足せない問いでは None
    asked: Asked
        書きかけの問い方と線と範囲

    Returns
    ----------
    view: dict[str, Any]
        rows (足す件数の目安), small (今の件数の times 倍に増やしても, 言い切れない見込
        みか. rows が None で small が False なら, 見積もれない), times (何倍まで探した
        か)
    """
    measured = looked.standing.measured if looked else None
    needed = Needed(None)
    if looked and measured and measured.reply is not None:
        try:
            rows = measured_rows(measured.reply, looked)
            needed = await needed_items(
                candidates, measured.reply, asked, rows
            )
        except Exception:
            # (目安が無くても行は足せるので, 何が起きても見積もれなかったことにする)
            LOGGER.exception("足す件数を見積もれません")
    view = {**needed._asdict(), "times": MAX_TIMES}

    return view
