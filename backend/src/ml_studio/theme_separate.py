"""
次の問題のデータに評価に使う行が入っていないかを確かめ, 入っていれば, 除いた残りの
行に替えるモジュール

列を足した表を書き出し直すと, 評価に使う行も入っていることが多い. そのまま学習する
と, その行では前のモデルと比べられなくなる. 学習の前に気付けるように, 問題のデータ
が替わっていたら, 推論の段階に行を分けてもらって, 入っている行の数を知らせる

推論の段階は, 行の中身が全て同じかで見分ける. 評価に使う行の値が変わっていても, 会員
番号のような番号の列で見分けられれば, 一緒に除く (theme_numbers). 見分けられない行が
あれば, 学習しても良くなったとは言い切れないので, そのことも学習の前に知らせる

画像や音声のフォルダと, 画像と正解の領域の組では, ファイルの中身が同じかだけで見分け
る. 分けるのも, ファイルを置き直すだけなので, ここで行う
"""

import asyncio
import json
import logging
import shutil
from collections import defaultdict
from contextlib import suppress
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_inference.evaluation import table_data
from ml_inference.set_aside import plain_options
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts
from ml_studio.theme_columns import (
    KEPT_PREFIX,
    UNFINISHED,
    WRITING_PREFIX,
    Filled,
    ProblemRows,
    Unwidened,
    fill_columns,
    has_added,
    is_separated,
    keep_rows,
    problem_rows,
)
from ml_studio.theme_drafts import mapping, read_settings
from ml_studio.theme_folders import (
    folder_contents,
    is_folder,
    is_root_table,
)
from ml_studio.theme_held import hold_source, without_held
from ml_studio.theme_numbers import write_rest
from ml_studio.theme_pairs import (
    EVALUATION_ENDING,
    IMAGES,
    MASKS,
    REST_ENDING,
    data_items,
    pair_name,
    pair_of,
    place_data,
    sent_options,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    EvaluationData,
    Passed,
    Question,
    Separated,
    SetAside,
    Theme,
    previous_question,
)
from ml_studio.theme_reports import unsure_text
from ml_studio.theme_results import is_first, used_evaluation
from ml_studio.theme_rows import (
    NO_RESULT,
    OTHER_DATA,
    REPLACED,
    ROWS_LOADER,
    SET_ASIDE_SECONDS,
    Handed,
    Unmatched,
    pick_rows,
    problem_file,
    takes_data,
    used_bundle,
    whole,
)
from ml_studio.theme_store import (
    StoredTheme,
    ThemeError,
    ThemeStore,
    open_theme,
)
from ml_studio.theme_traces import Compared, compare_data, compare_folders
from ml_studio.theme_units import ROWS, data_unit, evaluation_unit, worded

LOGGER = logging.getLogger(__name__)

# 使えるデータの列の問い. データを入れ直すと, 表の全ての列で答え直される
COLUMNS_QUESTION = "information.columns"

# 評価に使う行のうち, 問題のデータに同じ行が無いものの理由 (正解だけが違う行を含
# む)
ABSENT = ("corrected", "missing")

# データを替えられないときの文
NOTHING_HELD = "この問題のデータに、評価用の行は入っていません。画面を開き直してください。"
NOT_SEPARATED = (
    "評価用の行を除いたデータに替えられませんでした。ディスクの空きを確かめて"
    "から、もう一度押してください。"
)
# 問題のデータの場所が分からないか読めないので, 評価に使う行が入っているかを言えないと
# きの文. 入っていないときと同じに黙っていると, 入ったまま学習しても気付けない
UNREAD_HELD = (
    "この問題のデータの場所が分からないか、読めないので、評価用の行が入っているかを"
    "確かめられません。入ったまま学習すると、前のモデルと正しく比べられません。問題の"
    "設定で、データを確かめてください。"
)

# 直下に正解の表があるフォルダでは, 表の行も分ける必要があるので, ここでは除かない. そ
# のことと次にすることの文
TABLED_FOLDER = (
    "この問題のデータには、評価用に取り分けた {} 件が入っています。直下に表のある"
    "フォルダからは自動で除けません。前の問題と同じフォルダに戻すと、評価用のデータを"
    "除いて学習できます。"
)

# 画像を塗り分ける問題で, 使う人が決めた画像と領域のフォルダは, 問題のデータを替えて
# も残る. 残ったままだと評価用の画像も学習に入るときの文
OWN_FOLDERS = (
    "評価用の画像を除いたフォルダは作りましたが、学習に使うフォルダを替えられません"
    "でした。前に選んだフォルダのまま学習すると、評価用の画像も学習に入ります。データの"
    "分析で、画像のフォルダを {}、領域のフォルダを {} に替えて、データセットを書き出し"
    "直してください。"
)

# データは替えたのに, 使えるデータの列の答えを戻せなかったときの文
COLUMNS_RESET = (
    "評価用の行は除きましたが、使わないと決めていた列が、使う列に戻っています。"
    "問題の設定の「使えるデータの列はどれですか」で、使う列を選び直してから"
    "学習してください。"
)


# 問題のデータを, 評価に使う行と残りの行に分けた結果. total は初めに取り分けた評価
# に使う行の数, held はそのうち問題のデータに入っている行の数, columns は足した列の
# 名前, others は一緒に除くほかの行の数. 分けられなければ separated は None で,
# reason に理由. unsure は, 新しい行か, 評価に使う行の値が変わったものかを見分けられ
# ない行の数. unit はデータの数え方. replaced は, 引き継いだ残りの行とも, 評価に使う行を
# 除いた後とも違うデータか. unread は, 問題のデータを読めず, 入っているかを確かめられな
# いか
class Found(NamedTuple):
    separated: Optional[Separated]
    total: int
    held: int
    columns: list[str]
    reason: Optional[str] = None
    others: int = 0
    unsure: int = 0
    unit: str = ROWS
    replaced: bool = False
    unread: bool = False


# 評価に使う行を取り分けた問い. used は取り分けた行の表, made は取り分けた記録
class Asked(NamedTuple):
    stored: StoredTheme
    question: Question
    used: EvaluationData
    made: SetAside

    def unit(self) -> str:
        """
        取り分けたデータの数え方を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        unit: str
            data_unit の値
        """
        return data_unit(self.used)


def held_view(found: Optional[Found]) -> dict[str, Any]:
    """
    問題のデータに入っている評価に使う行を, 画面に返す形にする関数

    Parameters
    ----------
    found: Optional[Found]
        分けた結果. 調べるものが無ければ None

    Returns
    ----------
    view: dict[str, Any]
        rows (除ける行の数. 無ければ 0), total (初めに取り分けた行の数),
        others (一緒に除くほかの行の数), rest_rows (除いた後の行の数), columns
        (足した列の名前), reason (足した列があるのに, 評価に使う行に値を入れら
        れない理由か, 評価に使う行をフォルダから除けない理由), unsure (このまま学
        習しても, 良くなったとは言い切れない理由か, 評価に使う行が入っているかを確か
        められない理由と, 次にすること), unit (データの数え方), replaced (引き継い
        だ残りの行とも, 評価に使う行を除いた後とも違うデータか)
    """
    unit = found.unit if found else ROWS
    unsure = (
        unsure_text(found.unsure, unit) if found and found.unsure else None
    )
    if found is not None and found.unread:
        unsure = worded(UNREAD_HELD, unit)
    replaced = found is not None and found.replaced
    if found is None or found.separated is None:
        # 列を足していないなら, 取り分けたままの行で測れるので知らせない. フォルダ
        # では, 除けないまま学習すると測れる件が減るので知らせる
        told = found is not None and (found.columns or found.unit != ROWS)
        reason = found.reason if found and told else None
        return {
            "rows": 0,
            "total": found.total if found else 0,
            "others": 0,
            "rest_rows": 0,
            "columns": found.columns if found else [],
            "reason": reason,
            "unsure": unsure,
            "unit": unit,
            "replaced": replaced,
        }
    view = {
        "rows": found.held,
        "total": found.total,
        "others": found.others,
        "rest_rows": found.separated.rest_rows,
        "columns": found.columns,
        "reason": None,
        "unsure": unsure,
        "unit": unit,
        "replaced": replaced,
    }

    return view


def count_others(data: EvaluationData, kept: int) -> int:
    """
    問題のデータから, 評価に使う行と一緒に除くほかの行を数える関数

    会員ごとにまとめて分けたデータでは, 評価に使う行と同じ会員の行も, 学習に使う
    と評価が正しくなくなるので, 推論の段階が残りの行に入れない

    Parameters
    ----------
    data: EvaluationData
        問題のデータ
    kept: int
        評価に使う行と, 残りの行の数の合計

    Returns
    ----------
    others: int
        行の数. 数えられなければ 0
    """
    options = plain_options(data.options or {})
    try:
        rows = len(table_data(Path(data.source), options).frame)
    except ValueError:
        return 0
    others = max(rows - kept, 0)

    return others


async def compare_rows(
    made: SetAside, used: EvaluationData, rows: ProblemRows
) -> Optional[Compared]:
    """
    問題のデータの行を, 前の問題の行と照らし合わせる関数

    Parameters
    ----------
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    rows: ProblemRows
        問題のデータ

    Returns
    ----------
    compared: Optional[Compared]
        比べた結果. 表を読めなければ None
    """
    try:
        compared = await run_in_threadpool(
            compare_data, rows.data, made, used, rows.targets
        )
    except Exception as error:
        # (壊れた Excel など, 読む道具ごとに違う例外が出る)
        LOGGER.warning("前の問題の行と比べられません: %s", error)
        return None

    return compared


async def split_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    stored: StoredTheme,
    made: SetAside,
    used: EvaluationData,
    rows: ProblemRows,
) -> Found:
    """
    問題のデータを, 評価に使う行と残りの行に分ける関数

    行の中身が同じかは推論の段階に見てもらい, 値の変わった行は番号の列で見分ける. フォ
    ルダは split_folder で分ける

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    stored: StoredTheme
        テーマ
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    rows: ProblemRows
        問題のデータ

    Returns
    ----------
    found: Found
        分けた結果

    Raises
    ----------
    Unmatched
        行を取り分けたモデルが残っていない場合
    StageError
        推論の段階が答えないか, 時間内に終わらない場合
    """
    theme, data = open_theme(stored, None), rows.data
    if is_folder(data.source) or is_folder(used.source):
        await run_in_threadpool(
            store.clear_rows, stored.id, (WRITING_PREFIX, KEPT_PREFIX)
        )
        place = store.rows_place(stored.path.parent.name, WRITING_PREFIX)
        return await run_in_threadpool(split_folder, made, used, rows, place)
    bundle = await used_bundle(problems, theme, made.problem)
    compared = await compare_rows(made, used, rows) or Compared(0)
    numbers = compared.numbers
    unsure = 0 if numbers else compared.strange
    try:
        filled = await fill_columns(
            problems, store, stored, used, data, (bundle, None)
        )
        if numbers:
            filled, numbers = await run_in_threadpool(
                drop_held, filled, numbers
            )
        written = [filled.sides["evaluation"], filled.sides["rest"]]
        files = [Path(side.source) for side in written]
        kept = await run_in_threadpool(keep_rows, filled.place, files)
    except Unwidened as error:
        absent = sum(error.left_out.get(key, 0) for key in ABSENT)
        found = Found(
            None,
            error.total,
            error.total - absent,
            error.columns,
            error.reason,
            unsure=unsure,
        )
        if error.columns or not compared.inside:
            return found
        # 列を足していなければ, 評価に使う行は取り分けたままの表で測れる. 値が変
        # わっていても, 残りの行から除くだけでよい
        place = store.rows_place(stored.path.parent.name, WRITING_PREFIX)
        record = await run_in_threadpool(
            separate_changed, made, used, data, numbers, place
        )
        if record is None:
            return found
        total, held = made.evaluation_rows, compared.inside
    else:
        total = filled.total
        evaluation, rest = [
            EvaluationData(
                source=str(path), loader=ROWS_LOADER, options=side.options
            )
            for side, (path, _) in zip(written, kept, strict=True)
        ]
        counts = {
            key: count for key, count in filled.left_out.items() if count
        }
        # 問題のデータに同じ行が無いか, 正解が違う行は, 番号で見分けられなければ除
        # かずに残る
        held = total - sum(counts.get(key, 0) for key in ABSENT)
        held = max(held, compared.inside if numbers else 0)
        record = Separated(
            set_aside_digest=made.evaluation_digest,
            evaluation=evaluation,
            evaluation_digest=kept[0][1],
            rest=rest,
            rest_digest=kept[1][1],
            rest_rows=written[1].rows,
            left_out=counts,
            columns=filled.columns,
            numbers=list(numbers),
        )
    held = min(held, total)
    others = await run_in_threadpool(
        count_others, data, held + record.rest_rows
    )
    found = Found(
        record, total, held, record.columns, others=others, unsure=unsure
    )

    return found


def split_folder(
    made: SetAside, used: EvaluationData, rows: ProblemRows, place: Path
) -> Found:
    """
    問題のフォルダを, 評価に使うファイルと残りのファイルに分ける関数

    取り分ける前のデータに戻したときは, 取り分けた 2 つのフォルダをそのまま使う. 推論
    の段階がどちらにも入れなかった件 (重複など) まで, 同じに除ける

    Parameters
    ----------
    made: SetAside
        評価に使うデータを取り分けた記録
    used: EvaluationData
        取り分けた評価に使うデータ
    rows: ProblemRows
        問題のデータ
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    found: Found
        分けた結果. 取り分けたデータが残っていないか, フォルダでないものに替わっていれ
        ば, 理由も数も無い結果
    """
    data, unit, total = rows.data, data_unit(used), made.evaluation_rows
    nothing = Found(None, total, 0, [], unit=unit)
    folder = Path(data.source).expanduser()
    original = rows.digest == made.original_digest
    source = made.rest if original else data
    paired = pair_of(data) is not None
    name = pair_name(data).removesuffix(REST_ENDING)
    sides = [
        place / f"{name}{ending}"
        for ending in (EVALUATION_ENDING, REST_ENDING)
    ]
    try:
        compared = compare_folders(data, made, used)
        # (組のフォルダの直下の表は, 学習に使わないので読まない)
        if (
            not original
            and not paired
            and any(map(is_root_table, folder_contents(folder)))
        ):
            words = TABLED_FOLDER.format(f"{compared.inside:,}")
            return nothing._replace(
                reason=words if compared.inside else None,
                unsure=compared.strange,
            )
        place_data(used, sides[0])
        placed = place_data(source, sides[1], data_items(used))
        kept = keep_rows(place, sides)
    except (OSError, ValueError, Unwidened) as error:
        LOGGER.warning("評価用のデータを除けません: %s", error)
        shutil.rmtree(place, ignore_errors=True)
        return nothing
    record = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=used.model_copy(update={"source": str(kept[0][0])}),
        evaluation_digest=kept[0][1],
        rest=EvaluationData(
            source=str(kept[1][0]),
            loader=data.loader,
            options=placed.options,
        ),
        rest_digest=kept[1][1],
        rest_rows=made.rest_rows if original else placed.items,
    )
    found = Found(
        record,
        total,
        total if original else min(compared.inside, total),
        [],
        others=made.excluded_rows if original else 0,
        unsure=compared.strange,
        unit=unit,
    )

    return found


def drop_held(
    filled: Filled, numbers: dict[str, frozenset[str]]
) -> tuple[Filled, dict[str, frozenset[str]]]:
    """
    推論の段階が分けた残りの行から, 評価に使う行と同じ番号の行を除く関数

    Parameters
    ----------
    filled: Filled
        推論の段階が書いた表
    numbers: dict[str, frozenset[str]]
        held_numbers の値

    Returns
    ----------
    dropped: tuple[Filled, dict[str, frozenset[str]]]
        除いた後の表と, 使った番号. 除けなければ, 渡した表のままと空の表

    Raises
    ----------
    Unwidened
        残りの行を書けない場合
    """
    rest = filled.sides["rest"]
    data = EvaluationData(
        source=rest.source, loader=ROWS_LOADER, options=rest.options
    )
    try:
        written = write_rest(data, numbers, Path(rest.source))
    except OSError as error:
        raise Unwidened(UNFINISHED) from error
    if written is None:
        return filled, {}
    sides = {**filled.sides, "rest": written}

    return filled._replace(sides=sides), numbers


def separate_changed(
    made: SetAside,
    used: EvaluationData,
    data: EvaluationData,
    numbers: dict[str, frozenset[str]],
    place: Path,
) -> Optional[Separated]:
    """
    評価に使う行の多くで値が変わっていて, 推論の段階が分けられないデータを, 番号の列
    だけで分ける関数

    Parameters
    ----------
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    data: EvaluationData
        問題のデータ (列を足していないもの)
    numbers: dict[str, frozenset[str]]
        held_numbers の値
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    record: Optional[Separated]
        分けた記録. 評価に使う行は, 取り分けたままの表の写し. 書けなければ None
    """
    held, target = place / "evaluation.csv", place / "rest.csv"
    if has_added(used, data):
        return None
    try:
        place.mkdir(parents=True)
        shutil.copyfile(used.source, held)
        written = write_rest(data, numbers, target)
        if written is None:
            shutil.rmtree(place, ignore_errors=True)
            return None
        kept = keep_rows(place, [held, target])
    except (OSError, Unwidened) as error:
        LOGGER.warning("残りの行を書けません: %s", error)
        shutil.rmtree(place, ignore_errors=True)
        return None
    record = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=EvaluationData(
            source=str(kept[0][0]), loader=ROWS_LOADER, options=used.options
        ),
        evaluation_digest=kept[0][1],
        rest=EvaluationData(
            source=str(kept[1][0]), loader=ROWS_LOADER, options=written.options
        ),
        rest_digest=kept[1][1],
        rest_rows=written.rows,
        numbers=list(numbers),
    )

    return record


def passed_record(record: Separated, held: int) -> Passed:
    """
    評価に使う行を除いて渡したことの記録を作る関数

    Parameters
    ----------
    record: Separated
        除き直した記録
    held: int
        除いた評価に使う行の数

    Returns
    ----------
    passed: Passed
        除いた行と残りの行の数
    """
    passed = Passed(
        evaluation_digest=record.set_aside_digest,
        evaluation_rows=held,
        rest_rows=record.rest_rows,
        excluded_rows=0,
    )

    return passed


def settle_rows(record: Separated, place: Path) -> Separated:
    """
    分けた 2 つの表を, 記録に残す間は消されないフォルダに移す関数

    Parameters
    ----------
    record: Separated
        分けた記録
    place: Path
        移す先のフォルダ (まだ無いもの)

    Returns
    ----------
    settled: Separated
        表の場所を移した先に替えた記録

    Raises
    ----------
    ThemeError
        移せない場合は 500
    """
    evaluation, rest = [
        side.model_copy(update={"source": str(place / Path(side.source).name)})
        for side in (record.evaluation, record.rest)
    ]
    try:
        Path(record.rest.source).parent.rename(place)
    except OSError as error:
        LOGGER.warning("分けた表を移せません: %s", error)
        words = worded(NOT_SEPARATED, data_unit(record.evaluation))
        raise ThemeError(500, words) from error
    settled = record.model_copy(
        update={"evaluation": evaluation, "rest": rest}
    )

    return settled


async def replace_data(
    problems: ThemeProblems, problem: str, rest: EvaluationData
) -> None:
    """
    問題のデータを, 評価に使う行を除いた残りの行に替える関数

    データを入れ直すと, 使えるデータの列の答えが表の全ての列に戻る. 列は変わらない
    ので, 前の答えに戻す. データを替えた後なので, 1 度断られてももう一度送る

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    rest: EvaluationData
        残りの行の表

    Returns
    ----------
    None

    Raises
    ----------
    StageError
        問題の設定の段階が答えないか, 断った場合
    ThemeError
        データは替えたのに, 前の答えに戻せない場合は 502
    """
    stages = problems.owner.for_request(SET_ASIDE_SECONDS)
    path = f"/problems/{problem}"
    before = read_settings(mapping(await stages.get("problem", path)))
    sent = {"path": rest.source, "options": sent_options(rest)}
    after = read_settings(
        mapping(
            await stages.post(
                "problem", f"{path}/data", sent, timeout=SET_ASIDE_SECONDS
            )
        )
    )
    columns = before.answers.get(COLUMNS_QUESTION)
    if columns and columns != after.answers.get(COLUMNS_QUESTION):
        answer = {"id": COLUMNS_QUESTION, "value": columns}
        for _ in range(2):
            with suppress(StageError):
                await stages.put("problem", f"{path}/answers", answer)
                return
        raise ThemeError(502, COLUMNS_RESET)


# 問題のデータに入っている評価に使う行を調べて, 除くもの
class Separating:
    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store
        # 問題の識別子から, 調べたもの (取り分けた行と問題のデータの中身と読み
        # 方) と結果. 大きな表では時間がかかるので, 画面を移るたびには調べない
        self.known: dict[str, tuple[tuple[str, ...], Found]] = {}
        self.looking: defaultdict[str, asyncio.Lock] = defaultdict(
            asyncio.Lock
        )

    async def asked(self, problem: str) -> Optional[Asked]:
        """
        問題の付いた, 評価に使う行を取り分けた問いを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        asked: Optional[Asked]
            問題の付いた問い. 付いていないか, 問いの評価が取り分けた行で測るも
            のでないか, この問題のデータから取り分けたものなら None
        """
        attached = await run_in_threadpool(self.store.attached, problem)
        evaluation = used_evaluation(*attached) if attached else None
        if attached is None or evaluation is None:
            return None
        used, made = evaluation.data, evaluation.set_aside
        # 取り分けた元の問題のデータに評価に使う行が入っているのは当たり前. 取り分け
        # た後に, 人の目で見る評価などに替えていれば, 行では比べない
        if (
            used is None
            or made is None
            or made.problem == problem
            or evaluation.method != "fixed"
        ):
            return None
        asked = Asked(*attached, used, made)

        return asked

    async def look(self, problem: str) -> Optional[Found]:
        """
        問題のデータに, 評価に使う行が入っていないかを調べる関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: Optional[Found]
            分けた結果. 評価に使う行を取り分けていないか, 渡した残りの行のまま
            か, 比べるデータが無ければ None. もう除いたデータでは, 見分けられない
            行の数だけを返す. 問題のデータを読めなければ, unread を真にして返す

        Raises
        ----------
        Unmatched
            行を取り分けたモデルが残っていない場合
        StageError
            推論の段階が答えないか, 時間内に終わらない場合
        """
        if await self.asked(problem) is None:
            return None
        async with self.looking[problem]:
            read = await problem_rows(self.problems, problem)
            # 除くときは記録を先に残すので, データの後に記録を読めば, 替えてい
            # る途中でも, 除いた後のデータを入っていると取り違えない
            asked = await self.asked(problem)
            if asked is None:
                return None
            if read is None:
                return await self.unread(problem, asked.unit())
            stored, question, used, made = asked
            data, digest, _ = read
            if digest == made.rest_digest:
                return None
            options = json.dumps(data.options, sort_keys=True, default=str)
            key = (made.evaluation_digest, digest, options)
            before = self.known.get(problem)
            if before is not None and before[0] == key and is_left(before[1]):
                return before[1]
            if is_separated(question, made, digest):
                found = await left_rows(question, made, used, read)
            else:
                found = await split_rows(
                    self.problems, self.store, stored, made, used, read
                )
                found = found._replace(replaced=True)
            self.known[problem] = (key, found)

        return found

    async def unread(self, problem: str, unit: str) -> Optional[Found]:
        """
        問題のデータを読めなかったときに, 確かめられないことを知らせるかを決める関数

        Parameters
        ----------
        problem: str
            問題の識別子
        unit: str
            評価に使うデータの数え方

        Returns
        ----------
        found: Optional[Found]
            unread を真にした結果. データを入れていないか, 段に分けた問題なら, 比べ
            るデータが無いので None
        """
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            view = mapping(await stages.get("problem", f"/problems/{problem}"))
        except StageError:
            view = {}
        if view and (dicts(view.get("parts")) or problem_file(view) is None):
            return None
        found = Found(None, 0, 0, [], unit=unit, replaced=True, unread=True)

        return found

    async def take(self, problem: str) -> Found:
        """
        問題のデータから評価に使う行を除き, 残りの行に替える関数

        記録を先に残す. 問題のデータと中身が違う記録は使わないので, 替えられな
        かったときは, もう一度押せば続きから進める

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: Found
            除いた行の数と, 替えた後のデータ

        Raises
        ----------
        ThemeError
            除く行が無いか, 問題のデータを読めないか, 利用者が選んだ画像と領域のフォル
            ダが残っていれば 409, 替えられなければ 500 か 502
        """
        asked = await self.asked(problem)
        if asked is None:
            raise ThemeError(409, NOTHING_HELD)
        stored, question = asked.stored, asked.question
        async with self.problems.making[stored.id]:
            try:
                found = await self.look(problem)
            except (Unmatched, StageError) as error:
                words = worded(NOT_SEPARATED, asked.unit())
                raise ThemeError(502, words) from error
            if found is None or found.separated is None:
                reason = found.reason if found else None
                if found is not None and found.unread:
                    reason = worded(UNREAD_HELD, asked.unit())
                raise ThemeError(
                    409, reason or worded(NOTHING_HELD, asked.unit())
                )
            place = self.store.rows_place(stored.id)
            settled = await run_in_threadpool(
                settle_rows, found.separated, place
            )
            try:
                await run_in_threadpool(
                    self.store.separate,
                    stored.id,
                    question.id,
                    problem,
                    settled,
                    passed_record(settled, found.held),
                )
            except BaseException:
                await run_in_threadpool(
                    shutil.rmtree, place, ignore_errors=True
                )
                raise
            try:
                await replace_data(self.problems, problem, settled.rest)
                taken = await takes_data(
                    self.problems, problem, problem, settled.rest
                )
            except StageError as error:
                words = worded(NOT_SEPARATED, asked.unit())
                raise ThemeError(502, words) from error
            if not taken:
                rest = Path(settled.rest.source)
                raise ThemeError(
                    409, OWN_FOLDERS.format(rest / IMAGES, rest / MASKS)
                )

        return found._replace(replaced=False)


async def left_rows(
    question: Question,
    made: SetAside,
    used: EvaluationData,
    rows: ProblemRows,
) -> Found:
    """
    評価に使う行を除いたデータに, 見分けられない行が残っていないかを調べる関数

    Parameters
    ----------
    question: Question
        問題の付いた問い
    made: SetAside
        評価に使う行を取り分けた記録
    used: EvaluationData
        取り分けた評価に使う行の表
    rows: ProblemRows
        問題のデータ

    Returns
    ----------
    found: Found
        除ける行は無いことと, 見分けられない行の数
    """
    record, compared = question.separated, None
    if record is None or not record.numbers:
        compared = await compare_rows(made, used, rows)
    unsure = compared.strange if compared and not compared.numbers else 0

    return Found(None, 0, 0, [], unsure=unsure, unit=data_unit(used))


def is_left(found: Found) -> bool:
    """
    前に分けた表が, 消されずに残っているかを返す関数

    Parameters
    ----------
    found: Found
        前に分けた結果

    Returns
    ----------
    left: bool
        分けられなかった結果か, 2 つの表が残っていれば True
    """
    record = found.separated
    left = record is None or all(
        Path(side.source).exists() for side in (record.evaluation, record.rest)
    )

    return left


async def hand_separated(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
) -> Optional[Handed]:
    """
    列を足したデータの問題から次の問いへ進むときに, 足した列を残したまま, 評価に
    使う行を除いて渡す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    found: StoredTheme
        今のテーマ
    question: Question
        まだ問題の無い, 次の問い
    source: str
        引き継ぐ元の問題の識別子

    Returns
    ----------
    handed: Optional[Handed]
        渡すデータと記録. 行を分けられなければ None
    """
    theme: Theme = open_theme(found, None)
    evaluation = theme.evaluation(question.evaluation)
    made = evaluation.set_aside if evaluation else None
    if evaluation is None or evaluation.data is None or made is None:
        return None
    asked = next(
        (item for item in theme.questions if item.problem == source), None
    )
    read = await problem_rows(problems, source)
    if read is None:
        return None
    if asked is not None and is_separated(asked, made, read.digest):
        # もう残りの行だけなので, 前の問題のデータをそのまま引き継ぐ
        record, rest = asked.separated, None
    else:
        try:
            split = await split_rows(
                problems, store, found, made, evaluation.data, read
            )
        except (Unmatched, StageError):
            return None
        if split.separated is None:
            return None
        place = store.rows_place(theme.id)
        record = await run_in_threadpool(settle_rows, split.separated, place)
        rest = record.rest
    if record is None:
        return None
    absent = sum(record.left_out.get(key, 0) for key in ABSENT)
    passed = passed_record(record, made.evaluation_rows - absent)
    handed = Handed(rest, passed, record)

    return handed


def is_unmodeled(theme: Theme, question: Question) -> bool:
    """
    同じ評価を使う前の問いが, どれもモデルを使わずに答えたものかを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        まだ問題の無い, 次の問い

    Returns
    ----------
    unmodeled: bool
        同じ評価を使い, 問題のある前の問いがあっても (is_first), 比べる相手にするモデ
        ル (previous_question) が無ければ True
    """
    compared = previous_question(theme, question)
    unmodeled = compared is None and not is_first(theme, question)

    return unmodeled


async def hand_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
) -> Handed:
    """
    次の問いの問題に渡すデータと, 問いに残す記録を決める関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    found: StoredTheme
        今のテーマ
    question: Question
        まだ問題の無い, 次の問い
    source: str
        引き継ぐ元の問題の識別子

    Returns
    ----------
    handed: Handed
        pick_rows の値. 前の問題のデータが列を足したものなら hand_separated の
        値. 評価に使う行を除けなければ, 前の問題のデータのまま渡すことと, その理由.
        どれでも, ほかの評価に使う行が入っていれば, それも除く (without_held)

    Raises
    ----------
    ThemeError
        テーマを保存できない場合
    """
    found, left = await hold_source(problems, store, found, question, source)
    handed = Handed(None, None)
    try:
        # 別のものを測る問いには, 除く行を決める評価がまだ無い
        if question.evaluation is not None:
            handed = await pick_rows(problems, store, found, question, source)
    except Unmatched as error:
        theme = open_theme(found, None)
        evaluation = theme.evaluation(question.evaluation)
        unit = evaluation_unit(evaluation)
        why = error.why
        if why == OTHER_DATA and is_unmodeled(theme, question):
            # 評価は, モデルの無い前の問いの問題のデータを指している. 元の問題のデータに
            # 合わせても比べられるようにはならないので, 足りないほうを書く
            why = NO_RESULT
        handed = whole(why, unit)
        if error.why == REPLACED:
            separated = await hand_separated(
                problems, store, found, question, source
            )
            handed = separated or handed
    # 問いの評価に使う行を取り分けると, テーマの記録が替わる
    found = await run_in_threadpool(store.read, found.id)
    handed = await without_held(
        problems, store, found, question, source, handed, left
    )

    return handed
