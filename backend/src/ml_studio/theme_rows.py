"""
前のモデルが学習に使っていない行を評価に取り分け, 次の問いの問題に渡すデータ
を決めるモジュール

次の問題に前の問題のデータを丸ごと渡すと, 前のモデルのテスト用だった行を次の
モデルが学習に使ってしまい, 2 つのモデルを同じ行で比べられない. 評価に使う行を
テーマのフォルダに取り分け, 残りの行だけを次の問題に渡す. 行を選ぶのは推論の
段階で, ここでは, いつ取り分けるかと, 何を渡すかだけを決める

画像や音声のフォルダも, 画像と正解の領域の組も, 同じ流れで 2 つのフォルダに取り分け
る. このモジュールのコメントと記録の「行」は, フォルダのデータでは 1 件ずつのファイル
(画像と領域の組) を指す

取り分けられなくても, 次の問いへ進むことは止めない. 前の問題のデータを丸ごと
渡し, 同じ行で比べられない理由を問いに残す
"""

import hashlib
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_quest import MEASURE_METHOD_NAMES
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts, is_identifier, text
from ml_studio.theme_drafts import mapping, read_settings
from ml_studio.theme_folders import folder_digest, is_folder
from ml_studio.theme_models import compared_model, made_model
from ml_studio.theme_pairs import (
    MASKS_OPTION,
    find_pair,
    is_pair_problem,
    learned_source,
    pair_digest,
    pair_of,
    read_problem,
)
from ml_studio.theme_period import PERIOD_METHOD, is_moving
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    MAX_TEXT_CHARS,
    Evaluation,
    EvaluationData,
    Model,
    Passed,
    Question,
    Separated,
    SetAside,
    Theme,
    same_reading,
)
from ml_studio.theme_store import (
    CHANGED_EVALUATION,
    StoredTheme,
    ThemeError,
    ThemeStore,
    open_theme,
)
from ml_studio.theme_units import ROWS, data_unit, evaluation_unit, worded

# 取り分けを待つ秒数の上限. 30 万行の表で 20 秒ほどかかり, 時間切れの後にやり
# 直すと前の取り分けが終わるのも待つので, その何倍も長くする.
# 超えたら, 取り分けられなかったときと同じに, データを丸ごと渡して進む
SET_ASIDE_SECONDS = 300.0

# 取り分けた表の読み込みの名前 (推論の段階は, 元の表の種類によらず CSV で書く).
# フォルダを取り分けたときは, 推論の段階が読み込みの名前も返す
ROWS_LOADER = "csv"

# 問題の設定の, データの場所の問いの識別子
DATA_QUESTION = "data.source"

# 消えた推論パッケージを作り直す手順の文 (ボタンの名前は推論の段階のもの)
MAKE_BUNDLE = (
    "推論の段階で、「推論パッケージを足す」の「学習の結果から作る」を選んで、"
    "推論パッケージを作り直してください。"
)

# 取り分けられなかったときに, 次にすることの文. もう一度試せば取り分けられる
# ことがあるとき, 評価のデータの場所が今のデータに合っていないとき, 前の答えの
# 根拠から推論の結果をたどれないとき, その推論パッケージを読めないとき, 前の
# 問題の設定が途中のときの 5 つ. 問題を消すと作ったモデルと推論の結果も消える
# ので, 問題を消して作り直すことは勧めない. 同じ文の次の問いは今ある問いを開く
# (same_following) ので, 文を変えてもらう
TAKE_AGAIN = (
    "前の問いから、今と違う文で次の問いを足し直すと、もう一度取り分けます。"
)
POINT_AGAIN = (
    "答えの測り方で、データの場所を前の問題の今のデータに替えてください。その"
    f"後で{TAKE_AGAIN}"
)
INFER_AGAIN = (
    f"前の問題で推論して、答えを確定し直してください。その後で{TAKE_AGAIN}"
)
MAKE_AGAIN = (
    f"前の問題の{MAKE_BUNDLE}作り直したもので推論し、答えを確定し直してください"
    f"。その後で{TAKE_AGAIN}"
)
FIX_AGAIN = f"前の問題の設定を直してください。その後で{TAKE_AGAIN}"


# 前のモデルと同じ行では比べられない理由と, 次にすること. 使う人が何をしても取り
# 分けられないときは again を None にする. 問いを足し直した後は again を出さない
# (画面が, 足し直した問いがあるかを見て決める) ので, 理由の文には混ぜない
class Why(NamedTuple):
    reason: str
    again: Optional[str] = None


OTHER_METHOD = "「{}」で測る評価では、評価に使う行を取り分けません。"
PARTED = Why("段に分けた問題では、評価に使う行を取り分けられません。")
NOT_FILE = Why(
    "前の問題のデータのファイルかフォルダが見つからないか、読めないので、評価に"
    "使う行を取り分けられません。"
)
UNREAD = Why(
    "前の問題の設定に答えていない問いか直す所があり、データの読み方を確かめ"
    "られません。",
    FIX_AGAIN,
)
OTHER_DATA = Why(
    "評価のデータが、前の問題のデータと違います。",
    POINT_AGAIN,
)
OTHER_READING = Why("評価のデータの読み方が、前の問題の設定と違います。")
NO_RESULT = Why(
    "前の問いの答えの根拠に推論の結果が無いので、前のモデルが学習に使って"
    "いない行が分かりません。",
    INFER_AGAIN,
)
NO_BUNDLE = Why(
    "前の問いの答えの根拠にした推論の結果か、その推論パッケージが残っていない"
    "ので、前のモデルが学習に使っていない行が分かりません。",
    INFER_AGAIN,
)
BROKEN_BUNDLE = Why(
    "前の問題の推論パッケージのファイルが、消えたか壊れているので、前のモデル"
    "が学習に使っていない行が分かりません。",
    MAKE_AGAIN,
)
UNFINISHED = Why("評価に使う行を取り分けられませんでした。", TAKE_AGAIN)
CHANGED = Why(CHANGED_EVALUATION, TAKE_AGAIN)
REPLACED = Why(
    "前の問題のデータが、評価に使う行を取り分けた後に替わったので、評価に使う"
    "行が入っていないかを確かめられません。",
    POINT_AGAIN,
)
LOST_REST = Why(
    "評価に使う行を除いた残りの行のファイルが、消えたか、変わっています。",
    POINT_AGAIN,
)
UNPASSED = Why(
    "評価に使う行を除いた残りの行を、次の問題に渡せませんでした。",
    TAKE_AGAIN,
)

# 今の評価では行を取り分けないが, 前の評価に使う行は除いて渡したことの文
HELD_LEFT = "前の評価に使う {} 行は、渡すデータから除きました。"

# フォルダを取り分けられなかったときに作った問題に残っている理由と, 今の言い方. 今は
# 取り分けられるので, もう一度試せることを伝える
PAST_NOT_FILE = (
    "前の問題のデータが 1 つの表のファイルではないので、評価に使う行を"
    "取り分けられません。"
)
PAST_FOLDER = Why(
    "この問題を作ったときは、フォルダのデータから評価用のデータを取り分けられません"
    "でした。画像や音声の分類と画像の塗り分けなら、今は取り分けられます。",
    TAKE_AGAIN,
)


# 「行」を数え方に合わせて言い換えてよい理由. 推論の段階が返した理由には, 利用者が
# 付けた名前が入っていることがあるので言い換えない
OWN_WHYS = frozenset(
    (
        PARTED,
        NOT_FILE,
        NO_RESULT,
        NO_BUNDLE,
        BROKEN_BUNDLE,
        UNFINISHED,
        CHANGED,
        REPLACED,
        LOST_REST,
        UNPASSED,
    )
)


# 前のモデルと同じ行では比べられないことを表すエラー
class Unmatched(Exception):
    def __init__(self, why: Why):
        super().__init__(why.reason)
        self.why = why


# 次の問いの問題に渡すデータ (None なら前の問題のデータのまま) と, 問いに残す
# 記録. separated は, 前の問いで列を足したデータから評価に使う行を除いて渡すとき
# だけ残す
class Handed(NamedTuple):
    data: Optional[EvaluationData]
    passed: Optional[Passed]
    separated: Optional[Separated] = None


def file_digest(source: str) -> Optional[str]:
    """
    ファイルの中身の sha256 を求める関数

    Parameters
    ----------
    source: str
        ファイルの場所

    Returns
    ----------
    digest: Optional[str]
        16 進の文字列. ファイルでないか, 読めなければ None
    """
    path = Path(source).expanduser()
    try:
        if not path.is_file():
            return None
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
    except (OSError, ValueError):
        return None

    return digest


def problem_file(view: Mapping[str, Any]) -> Optional[str]:
    """
    問題のデータの場所を取り出す関数

    設定に直す所がある問題でも分かるように, 受け渡しの値でなく, 問いの答えを
    読む

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答

    Returns
    ----------
    source: Optional[str]
        データの場所. データを選んでいなければ None
    """
    source = text(read_settings(view).answers.get(DATA_QUESTION))

    return source


def data_digest(
    source: str, options: Optional[Mapping[str, Any]] = None
) -> Optional[str]:
    """
    データの中身を見分ける値を求める関数

    Parameters
    ----------
    source: str
        データのファイルかフォルダの場所
    options: Optional[Mapping[str, Any]] = None
        読み方の設定. 正解の領域を画像と離れたフォルダに置いていれば, その場所が
        入っている

    Returns
    ----------
    digest: Optional[str]
        ファイルなら file_digest, フォルダなら folder_digest, 領域が離れていれば
        pair_digest の値. どちらでもないか, 読めなければ None
    """
    if options and MASKS_OPTION in options:
        pair = find_pair(source, options)
        return pair_digest(pair) if pair else None
    path = Path(source).expanduser()
    try:
        folder = path.is_dir()
    except (OSError, ValueError):
        return None
    digest = folder_digest(path) if folder else file_digest(source)

    return digest


def has_table(view: Mapping[str, Any]) -> bool:
    """
    問題のデータが, 1 つの表のファイルかを返す関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答

    Returns
    ----------
    found: bool
        ファイルがあれば True. 画像のフォルダなどは False
    """
    place = problem_file(view)
    try:
        found = place is not None and Path(place).expanduser().is_file()
    except (OSError, ValueError):
        return False

    return found


def has_data(view: Mapping[str, Any]) -> bool:
    """
    問題のデータが, 評価に使う行を取り分けられるファイルかフォルダかを返す関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答

    Returns
    ----------
    found: bool
        ファイルかフォルダがあれば True. 取り分けられる種類のフォルダかは, 推論の
        段階に頼むまで分からない
    """
    place = problem_file(view)
    found = has_table(view) or (place is not None and is_folder(place))

    return found


def problem_data(view: Mapping[str, Any]) -> Optional[EvaluationData]:
    """
    問題のデータの場所と読み方を取り出す関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答

    Returns
    ----------
    data: Optional[EvaluationData]
        データの場所と読み方. データが無いか, 設定に直す所があって受け渡し
        の値が無ければ None
    """
    handoff = read_settings(view).handoff
    source = mapping(mapping(handoff.get("data")).get("source"))
    try:
        data = EvaluationData.model_validate(
            {key: source.get(key) for key in ("source", "loader", "options")}
        )
    except ValidationError:
        return None

    return data


# 推論の段階が書いた表かフォルダの, 場所と読み方と, 行の数と, 読み込みの名前 (値の
# 確かめは SetAside に任せる)
class Written(NamedTuple):
    source: str
    options: Any
    rows: Any
    loader: Any = ROWS_LOADER


# 取り分けた 2 つの表と, どちらにも入れなかった行の数
class Sides(NamedTuple):
    evaluation: Written
    rest: Written
    excluded: Any


def written_rows(value: Any, place: Path) -> Optional[Written]:
    """
    推論の段階が書いた表かフォルダの, 場所と読み方と行の数を取り出す関数

    Parameters
    ----------
    value: Any
        応答の evaluation か rest
    place: Path
        書くように頼んだフォルダ

    Returns
    ----------
    rows: Optional[Written]
        場所と読み方と行の数. 頼んだフォルダの中に無ければ None
    """
    side = mapping(value)
    source = text(side.get("path"))
    if source is None:
        return None
    path = Path(source)
    if not path.exists() or path.resolve().parent != place:
        return None
    rows = Written(
        source,
        side.get("options"),
        side.get("rows"),
        side.get("loader") or ROWS_LOADER,
    )

    return rows


def is_changed(data: EvaluationData, digest: str) -> bool:
    """
    取り分けたフォルダが, 消えたか変わったかを返す関数

    フォルダでは, 画像を 1 枚足しても消しても, 推論の段階は残ったものでそのまま測れ
    てしまう. 取り分けたときと違うもので測った数を答えにしないように, 測る前に確か
    める. 表のファイルでは, 推論の段階が測るときに確かめる

    Parameters
    ----------
    data: EvaluationData
        取り分けたデータ
    digest: str
        取り分けたときの data_digest の値

    Returns
    ----------
    changed: bool
        フォルダで取り分けたデータの中身が違えば True. 表では False
    """
    changed = (
        data_unit(data) != ROWS
        and data_digest(data.source, data.options) != digest
    )

    return changed


async def used_bundle(
    problems: ThemeProblems, theme: Theme, problem: str
) -> str:
    """
    渡した問題で作り, 答えの根拠にしたモデルの推論パッケージを探す関数

    評価に使う行を取り分けるモデルなので, その問いで前のモデルを引き継ぐと選んで
    いても, その問題で作ったモデルを返す

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    problem: str
        引き継ぐ元の問題の識別子

    Returns
    ----------
    bundle: str
        推論パッケージの識別子

    Raises
    ----------
    Unmatched
        答えの根拠に推論の結果が無いか, 結果が残っていない場合
    """
    asked = next(
        (item for item in theme.questions if item.problem == problem), None
    )
    bundle = await model_bundle(problems, made_model(asked) if asked else None)

    return bundle


async def answer_model(
    problems: ThemeProblems, theme: Theme, question: Question
) -> Optional[Model]:
    """
    問いで比べる相手にする, 前のモデルを探す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    model: Optional[Model]
        compared_model の値

    Raises
    ----------
    Unmatched
        前のモデルの問題が残っているかを確かめられない場合
    """
    try:
        names = await problems.names()
    except StageError as error:
        raise Unmatched(UNFINISHED) from error
    model = compared_model(theme, question, names)

    return model


async def answer_bundle(
    problems: ThemeProblems, theme: Theme, question: Question
) -> str:
    """
    問いで比べる相手にする前のモデルの, 推論パッケージを探す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    bundle: str
        推論パッケージの識別子

    Raises
    ----------
    Unmatched
        used_bundle と同じ場合と, answer_model と同じ場合
    """
    model = await answer_model(problems, theme, question)
    bundle = await model_bundle(problems, model)

    return bundle


async def model_bundle(problems: ThemeProblems, model: Optional[Model]) -> str:
    """
    モデルの推論の結果から, 推論パッケージを探す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    model: Optional[Model]
        モデル. 答えの根拠に推論の結果が無ければ None

    Returns
    ----------
    bundle: str
        推論パッケージの識別子

    Raises
    ----------
    Unmatched
        used_bundle と同じ場合
    """
    if model is None:
        raise Unmatched(NO_RESULT)
    stages = problems.client.for_request(problems.seconds)
    try:
        body = mapping(await stages.get("infer", f"/results/{model.result}"))
    except StageError as error:
        gone = error.status == 404
        raise Unmatched(NO_BUNDLE if gone else UNFINISHED) from error
    bundle = text(body.get("bundle_id"))
    if bundle is None or not is_identifier(bundle):
        raise Unmatched(NO_BUNDLE)

    return bundle


async def is_broken(problems: ThemeProblems, bundle: str) -> bool:
    """
    登録してある推論パッケージのファイルが, 消えたか壊れているかを返す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    bundle: str
        推論パッケージの識別子

    Returns
    ----------
    broken: bool
        推論の段階が読めないと答えたら True. 答えなければ, 分からないので
        False
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        body = mapping(await stages.get("infer", f"/bundles/{bundle}"))
    except StageError:
        return False
    broken = body.get("ok") is False

    return broken


async def input_columns(
    problems: ThemeProblems, bundle: str
) -> Optional[list[str]]:
    """
    モデルが入力に使う列の名前を読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    bundle: str
        推論パッケージの識別子

    Returns
    ----------
    names: Optional[list[str]]
        分析の手順を通した後の, 学習に使った順の名前. 文や画像を受け取るモデルと, 推論の
        段階が答えないときは None
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        body = mapping(await stages.get("infer", f"/bundles/{bundle}"))
    except StageError:
        return None
    found = mapping(body.get("description")).get("features")
    names = [str(name) for name in found] if isinstance(found, list) else []

    return names or None


async def write_sides(
    problems: ThemeProblems, bundle: str, data: EvaluationData, place: Path
) -> Sides:
    """
    推論の段階に, 評価に使う行と残りの行を書いてもらう関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    bundle: str
        前のモデルの推論パッケージの識別子
    data: EvaluationData
        前の問題のデータ
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    sides: Sides
        書いた 2 つの表と, どちらにも入れなかった行の数

    Raises
    ----------
    Unmatched
        取り分けられない場合と, 待つ時間の上限を超えた場合
    """
    stages = problems.owner.for_request(SET_ASIDE_SECONDS)
    sent: dict[str, Any] = {"source": data.source, "directory": str(place)}
    if data.options is not None:
        sent["options"] = data.options
    try:
        body = mapping(
            await stages.post(
                "infer",
                f"/bundles/{bundle}/set-aside",
                sent,
                timeout=SET_ASIDE_SECONDS,
            )
        )
    except StageError as error:
        # 400 の文は, データか推論パッケージの何が合わないかを人に伝える文.
        # ただし, 失敗したのにフォルダがあるときは, 書き出す場所が埋まってい
        # たことを伝える文. これとほかの失敗は, 使う人に直せることが無いので
        # 決まった文にする
        why, detail = UNFINISHED, text(error.detail)
        if error.status == 404:
            why = NO_BUNDLE
        elif error.status == 400 and detail and not place.exists():
            # ファイルが消えたときの段階の文には, 長い場所だけがあって直し方
            # が無い
            broken = await is_broken(problems, bundle)
            why = BROKEN_BUNDLE if broken else Why(detail, TAKE_AGAIN)
        raise Unmatched(why) from error
    reason = text(body.get("reason"))
    if reason:
        raise Unmatched(Why(reason))
    evaluation = written_rows(body.get("evaluation"), place)
    rest = written_rows(body.get("rest"), place)
    if evaluation is None or rest is None:
        raise Unmatched(UNFINISHED)
    sides = Sides(evaluation, rest, body.get("excluded"))

    return sides


async def cut_rows(
    problems: ThemeProblems,
    bundle: str,
    problem: str,
    data: EvaluationData,
    used: EvaluationData,
    digest: str,
    place: Path,
) -> tuple[EvaluationData, SetAside]:
    """
    問題のデータから評価に使う行を取り分けて書き, その記録を作る関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    bundle: str
        学習に使った行を見分ける推論パッケージの識別子
    problem: str
        データのある問題の識別子
    data: EvaluationData
        問題のデータ
    used: EvaluationData
        評価に書いてあるデータ (取り分ける前のデータとして記録に残す)
    digest: str
        データの data_digest の値
    place: Path
        書くフォルダ (まだ無いもの)

    Returns
    ----------
    cut: tuple[EvaluationData, SetAside]
        評価に使う行の表と, 取り分けた記録

    Raises
    ----------
    Unmatched
        取り分けられない場合
    """
    sides = await write_sides(problems, bundle, data, place)
    try:
        rows, rest = (
            EvaluationData(
                source=side.source, loader=side.loader, options=side.options
            )
            for side in (sides.evaluation, sides.rest)
        )
        rows_digest, rest_digest = [
            await run_in_threadpool(data_digest, item.source, item.options)
            for item in (rows, rest)
        ]
        made = SetAside(
            problem=problem,
            original=used,
            original_digest=digest,
            # 読めなければ空になり, 記録の形に合わないので使わない
            evaluation_digest=rows_digest or "",
            rest=rest,
            rest_digest=rest_digest or "",
            evaluation_rows=sides.evaluation.rows,
            rest_rows=sides.rest.rows,
            excluded_rows=sides.excluded,
        )
    except ValidationError as error:
        raise Unmatched(UNFINISHED) from error

    return rows, made


async def take_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    evaluation: Evaluation,
    source: str,
    data: Optional[EvaluationData],
    digest: Optional[str],
) -> SetAside:
    """
    前の問題のデータから評価に使う行を取り分け, テーマに記録する関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    found: StoredTheme
        今のテーマ
    evaluation: Evaluation
        次の問いが使う, まだ取り分けていない評価
    source: str
        引き継ぐ元の問題の識別子
    data: Optional[EvaluationData]
        引き継ぐ元の問題のデータ (problem_data の値)
    digest: Optional[str]
        データの data_digest の値

    Returns
    ----------
    made: SetAside
        取り分けた記録

    Raises
    ----------
    Unmatched
        取り分ける場合に当てはまらないか, 取り分けられない場合
    ThemeError
        テーマを保存できない場合
    """
    used = evaluation.data
    if evaluation.method != "fixed" or used is None:
        name = MEASURE_METHOD_NAMES[evaluation.method]
        raise Unmatched(Why(OTHER_METHOD.format(name)))
    if digest is None:
        raise Unmatched(NOT_FILE)
    if data is None:
        raise Unmatched(UNREAD)
    # 問題ごとにデータをコピーするので, 場所が違っても中身が同じことがある
    same = data.source == used.source or digest == await run_in_threadpool(
        data_digest, used.source, used.options
    )
    if not same:
        raise Unmatched(OTHER_DATA)
    # 読み方の書いていない評価 (テーマの画面で場所だけを替えたもの) は, 前の
    # 問題と同じ読み方で読む
    if used.loader is None and not used.options:
        used = EvaluationData(
            source=used.source, loader=data.loader, options=data.options
        )
    if not same_reading(data, used):
        raise Unmatched(OTHER_READING)

    theme = open_theme(found, None)
    bundle = await used_bundle(problems, theme, source)
    await run_in_threadpool(store.clear_rows, theme.id)
    place = store.rows_place(theme.id)
    try:
        rows, made = await cut_rows(
            problems, bundle, source, data, used, digest, place
        )
        await run_in_threadpool(
            store.set_aside, theme.id, evaluation, rows, made
        )
    except BaseException as error:
        # 記録に残らない表は, もう使われないので置いておかない
        await run_in_threadpool(shutil.rmtree, place, ignore_errors=True)
        if isinstance(error, ThemeError) and error.status in (404, 409):
            raise Unmatched(CHANGED) from error
        raise

    return made


async def pick_rows(
    problems: ThemeProblems,
    store: ThemeStore,
    found: StoredTheme,
    question: Question,
    source: str,
) -> Handed:
    """
    評価に使う行を除いた, 次の問いの問題に渡すデータを選ぶ関数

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
        渡すデータと, 行の数の記録

    Raises
    ----------
    Unmatched
        評価に使う行を除いて渡せない場合
    ThemeError
        テーマを保存できない場合
    """
    evaluation = open_theme(found, None).evaluation(question.evaluation)
    if evaluation is None:
        raise Unmatched(UNFINISHED)
    stages = problems.owner.for_request(problems.seconds)
    try:
        view = await read_problem(stages, source)
    except StageError as error:
        raise Unmatched(UNFINISHED) from error
    if dicts(view.get("parts")):
        raise Unmatched(PARTED)
    if is_moving(evaluation):
        # 新しい期間は測るときに選ぶので, 前の問題のデータを丸ごと渡す
        return Handed(None, None)
    data, place = problem_data(view), problem_file(view)
    options = data.options if data else None
    digest = (
        await run_in_threadpool(data_digest, place, options) if place else None
    )

    made = evaluation.set_aside
    if made is None:
        made = await take_rows(
            problems, store, found, evaluation, source, data, digest
        )
    elif digest == made.rest_digest:
        # もう残りの行だけなので, 前の問題のデータをそのまま引き継ぐ
        return Handed(None, passed_rows(made))
    elif digest != made.original_digest:
        raise Unmatched(REPLACED)
    elif data is None:
        raise Unmatched(UNREAD)
    elif not same_reading(data, made.original):
        raise Unmatched(REPLACED)
    rest = await run_in_threadpool(
        data_digest, made.rest.source, made.rest.options
    )
    if rest != made.rest_digest:
        raise Unmatched(LOST_REST)
    handed = Handed(made.rest, passed_rows(made))

    return handed


async def without_held(
    problems: ThemeProblems, theme: Theme, source: str, handed: Handed
) -> Handed:
    """
    丸ごと渡すデータに, テーマのほかの評価に使う行が入っていれば除く関数

    問いごとに評価を替えられるので, 今の評価では行を取り分けなくても, 前の評価に使う
    行を渡すと, その行で学習してしまい, 前の評価に戻ったときに比べられなくなる

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    source: str
        引き継ぐ元の問題の識別子
    handed: Handed
        データを丸ごと渡す記録 (whole の値)

    Returns
    ----------
    handed: Handed
        元の問題のデータが, どれかの評価の行を取り分ける前のものなら, 残りの行を渡す
        記録. 違うか, 残りの行が消えているか, 確かめられなければ, 渡されたまま
    """
    stages = problems.owner.for_request(problems.seconds)
    try:
        view = await read_problem(stages, source)
    except StageError:
        return handed
    data, place = problem_data(view), problem_file(view)
    if data is None or place is None or handed.passed is None:
        return handed
    digest = await run_in_threadpool(data_digest, place, data.options)
    for item in reversed(theme.evaluations):
        made = item.set_aside
        if (
            made is None
            or digest != made.original_digest
            or not same_reading(data, made.original)
        ):
            continue
        rest = await run_in_threadpool(
            data_digest, made.rest.source, made.rest.options
        )
        if rest == made.rest_digest:
            left = HELD_LEFT.format(made.evaluation_rows)
            told = worded(left, data_unit(made.original))
            reason = f"{handed.passed.reason}{told}"[:MAX_TEXT_CHARS]
            passed = handed.passed.model_copy(update={"reason": reason})
            return Handed(made.rest, passed)

    return handed


async def takes_data(
    problems: ThemeProblems,
    problem: str,
    source: str,
    data: Optional[EvaluationData],
) -> bool:
    """
    画像を塗り分ける問題が, 渡したデータの画像と領域で学習するかを確かめる関数

    学習に使うフォルダは, 問題に入れたデータの場所と別に決まっている. 元のフォルダを
    指したままだと, 評価に使う画像も学習に入ってしまう

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        確かめる問題の識別子
    source: str
        引き継いだ元の問題の識別子
    data: Optional[EvaluationData]
        渡したデータ. None なら, 元の問題のデータをそのまま引き継いだ

    Returns
    ----------
    taken: bool
        学習に使う画像と領域が, 渡したデータと違えば False. 塗り分ける問題でなけれ
        ば, 確かめずに True

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    stages = problems.owner.for_request(problems.seconds)
    if data is None:
        given = await read_problem(stages, source)
        if not is_pair_problem(given):
            return True
        data = problem_data(given)
    elif pair_of(data) is None:
        return True
    found = await learned_source(stages, problem)
    if data is None or found is None:
        return False
    passed, used = [
        await run_in_threadpool(data_digest, place, options)
        for place, options in (
            (data.source, data.options),
            (found["source"], found["options"]),
        )
    ]
    taken = passed is not None and passed == used

    return taken


def passed_rows(made: SetAside) -> Passed:
    """
    評価に使う行を除いて渡したことの記録を作る関数

    Parameters
    ----------
    made: SetAside
        取り分けた記録

    Returns
    ----------
    passed: Passed
        除いた評価に使う行と, 渡した残りの行と, どちらにも入れなかった行
        の数
    """
    passed = Passed(
        evaluation_digest=made.evaluation_digest,
        evaluation_rows=made.evaluation_rows,
        rest_rows=made.rest_rows,
        excluded_rows=made.excluded_rows,
    )

    return passed


def current_passed(theme: Theme, question: Question) -> Optional[Passed]:
    """
    問題を作ったときに渡したデータの記録のうち, 今も当てはまるものを返す関数

    新しい期間で測れるようになる前に作った問題には, 行を取り分けないので比べられない
    という理由が残っている. 今は比べられるので, 画面には出さない. フォルダを取り分けら
    れるようになる前に作った問題には, 次にすることを足す

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    passed: Optional[Passed]
        記録. 無いか, もう当てはまらなければ None
    """
    passed, used = question.passed, theme.evaluation(question.evaluation)
    if passed is None:
        return None
    if passed.reason == PAST_NOT_FILE and evaluation_unit(used) != ROWS:
        again = {"reason": PAST_FOLDER.reason, "again": PAST_FOLDER.again}
        return passed.model_copy(update=again)
    if not is_moving(used):
        return passed
    stale = OTHER_METHOD.format(MEASURE_METHOD_NAMES[PERIOD_METHOD])
    found = None if passed.reason == stale else passed

    return found


def why_text(why: Why, unit: str) -> str:
    """
    前のモデルと同じ行では比べられない理由を, データの数え方に合わせる関数

    Parameters
    ----------
    why: Why
        理由と, 次にすること
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    reason: str
        理由の文. 推論の段階が返した理由は, そのまま
    """
    reason = worded(why.reason, unit) if why in OWN_WHYS else why.reason

    return reason


def whole(why: Why, unit: str = ROWS) -> Handed:
    """
    前の問題のデータを丸ごと渡すことと, その理由を返す関数

    Parameters
    ----------
    why: Why
        前のモデルと同じ行では比べられない理由と, 次にすること
    unit: str = ROWS
        評価に使うデータの数え方

    Returns
    ----------
    handed: Handed
        渡すデータと記録
    """
    reason = why_text(why, unit)[:MAX_TEXT_CHARS]
    passed = Passed(reason=reason, again=why.again)
    handed = Handed(None, passed)

    return handed
