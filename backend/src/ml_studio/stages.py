"""
段階のアプリの API を中から呼び, 問題の進捗と推論の結果をまとめるモジュール

スマホ用の API (/api/mobile/v1) と, ホームと問題のページの API
(/api/studio) が同じ関数を使う (スマホと Mac の画面で, 同じ問題の状態が
食い違わないようにするため)
"""

import asyncio
import contextlib
import logging
import re
import unicodedata
from collections.abc import Mapping
from typing import Any, Optional
from urllib.parse import quote

import httpx
from ml_quest.verdict import TITLES as VERDICT_TITLES
from starlette.types import ASGIApp

from ml_studio.names import STAGE_WORDS, kind_name

LOGGER = logging.getLogger(__name__)

# パスの識別子 ({problem}, {job}, {bundle} と, 段階が返した値) の形
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")

# 実験の名前の長さの上限 (UTF-8 のバイト数. 学習の側は名前をディレクトリの
# 名前に使い, ディレクトリの名前の上限が 255 バイトのため)
MAX_RUN_NAME_BYTES = 255

# パスに入れた実験の名前の形. 名前はユーザーが付ける (日本語や空白も入る) ので,
# 英数字と _.~- 以外の文字を %XX に符号化して入れる.
# 符号化した後の文字は英数字と _.~- と %XX だけにする. 区切りの / は通さず,
# 名前が . か .. のときも通さない. 符号化した形の / と \ と NUL (%2F, %5C,
# %00) と, 符号化した . だけの名前 (%2E%2E など) も通さない. 1 バイトが
# 1 文字か 1 つの %XX になるので, 繰り返しの上限はバイト数の上限と同じ
RUN_NAME_PIECE = (
    r"(?!(?:\.|%2E){1,2}/)(?![^/]*%(?:2F|5C|00))"
    rf"(?:[A-Za-z0-9_.~-]|%[0-9A-F]{{2}}){{1,{MAX_RUN_NAME_BYTES}}}"
)

# 結果の job の形. 学習・評価の段階がジョブに付ける識別子と同じ 12 桁の
# 16 進数
RESULT_JOB = re.compile(r"[0-9a-f]{12}")

# 段階の鍵ごとの名前 (502 の文に使う). 正は parts/stage-names.json で,
# パッケージの中のコピーから読む
STAGE_NAMES: dict[str, str] = STAGE_WORDS["stages"]

# 段階の API の 1 回の呼び出しに許す秒数
STAGE_TIMEOUT = 10.0

# 起動してから一度も呼び終えていないエンドポイントの呼び出しで, 1 回の上限に
# 掛ける数
# (段階の最初の呼び出しは torch や ML-Found を読み込むので遅いため)
FIRST_CALL_FACTOR = 2.0

# 推論の呼び出し (POST) に許す秒数 (学習済みのモデルの初回は重みを読むため)
PREDICT_TIMEOUT = 120.0

# 1 つの要求で段階の API を同時に呼ぶ数の上限
MAX_CONCURRENT = 8

# 呼んでよい段階の API のパス (段階の鍵, メソッド, パス). 段階のパスの
# 識別子の所は IDENTIFIER の形だけ
_ID = IDENTIFIER.pattern
ALLOWED_CALLS: list[tuple[Optional[str], str, re.Pattern[str]]] = [
    ("problem", "GET", re.compile(r"/problems")),
    (None, "GET", re.compile(r"/progress")),
    ("train", "GET", re.compile(r"/jobs")),
    ("train", "GET", re.compile(rf"/jobs/{_ID}")),
    (
        "train",
        "GET",
        re.compile(
            rf"/projects/{_ID}/runs/{RUN_NAME_PIECE}/{_ID}/{_ID}/history"
        ),
    ),
    (
        "train",
        "GET",
        re.compile(
            rf"/projects/{_ID}/runs/{RUN_NAME_PIECE}/{_ID}/{_ID}/results"
        ),
    ),
    ("infer", "GET", re.compile(r"/bundles")),
    ("infer", "GET", re.compile(rf"/chains/{_ID}")),
    ("infer", "GET", re.compile(r"/results")),
    ("infer", "GET", re.compile(rf"/results/{_ID}")),
    ("infer", "GET", re.compile(rf"/results/{_ID}/rows")),
    ("infer", "POST", re.compile(rf"/bundles/{_ID}/predict")),
    ("train", "POST", re.compile(rf"/jobs/{_ID}/stop")),
    ("train", "POST", re.compile(rf"/jobs/{_ID}/rerun")),
]

# 問題を消すときだけ呼んでよい段階の API のパス (形は ALLOWED_CALLS と同じ).
# 問題と一緒に消える物を数える API と, 消す API. ホームの消す操作の StageClient だけが使い, スマホ用の
# API と問題のページの読み出しからは呼べないように表を分ける
OWNED_CALLS: list[tuple[Optional[str], str, re.Pattern[str]]] = [
    ("problem", "GET", re.compile(rf"/problems/{_ID}/owned")),
    ("problem", "DELETE", re.compile(rf"/problems/{_ID}")),
    ("data", "POST", re.compile(r"/problems/owned(?:/delete)?")),
    ("model", "POST", re.compile(r"/problems/owned/delete")),
    ("train", "POST", re.compile(r"/problems/owned(?:/delete)?")),
    ("infer", "POST", re.compile(r"/problems/owned(?:/delete)?")),
]

# テーマの問いと問題をつなぐときだけ呼んでよい段階の API のパス (形は
# ALLOWED_CALLS と同じ). 次の問いの問題を作る API と, 前の問題で決めた分析の手順と,
# 選んだモデルの定義と学習の設定を引き継ぐ 3 つの段階の API (と, 問題のファイルの場所
# を読む API) と, 問いと評価を問題に書く API と, 途中で失敗したときに作った問題を消す API と, 推論
# パッケージを読む API と, 前のモデルが学習に使っていない行を評価に取り分ける API と,
# 取り分けた行で測る API と, 評価に使う行を除いたデータに替えて, 使う列の答えを元に戻
# す 2 つの API と, 2 つのモデルの見比べを始める API と読む API と, 方策を学習した環境
# のコピーを読む API と作る API と, 学習の設定を比べるために実験を読む API と, 2 つの
# 方策を動かす API と読む API と止める API と, モデルの層ごとに測る API と読む API と
# 止める API と消す API と, 後から集めた行を評価に足す API
THEME_CALLS: list[tuple[Optional[str], str, re.Pattern[str]]] = [
    ("problem", "GET", re.compile(rf"/problems/{_ID}")),
    ("problem", "GET", re.compile(rf"/problems/{_ID}/owned")),
    ("problem", "POST", re.compile(r"/problems")),
    ("problem", "POST", re.compile(rf"/problems/{_ID}/next")),
    ("problem", "PUT", re.compile(rf"/problems/{_ID}/theme")),
    ("problem", "PUT", re.compile(rf"/problems/{_ID}/base")),
    ("problem", "POST", re.compile(rf"/problems/{_ID}/data")),
    ("problem", "PUT", re.compile(rf"/problems/{_ID}/answers")),
    ("problem", "DELETE", re.compile(rf"/problems/{_ID}")),
    ("data", "POST", re.compile(r"/problems/carry")),
    ("model", "POST", re.compile(r"/problems/carry")),
    ("train", "POST", re.compile(r"/problems/carry")),
    ("infer", "GET", re.compile(rf"/bundles/{_ID}")),
    ("infer", "POST", re.compile(rf"/bundles/{_ID}/set-aside")),
    ("infer", "POST", re.compile(rf"/bundles/{_ID}/widen-evaluation")),
    ("infer", "POST", re.compile(rf"/bundles/{_ID}/measure")),
    ("infer", "POST", re.compile(r"/measurements/answer")),
    ("infer", "POST", re.compile(r"/evaluations/add-items")),
    ("infer", "GET", re.compile(r"/side-by-side")),
    ("infer", "POST", re.compile(r"/side-by-side")),
    ("infer", "GET", re.compile(rf"/measurements/{_ID}")),
    ("infer", "POST", re.compile(r"/layer-measurements")),
    ("infer", "GET", re.compile(rf"/layer-measurements/{_ID}")),
    ("infer", "POST", re.compile(rf"/layer-measurements/{_ID}/stop")),
    ("infer", "DELETE", re.compile(rf"/layer-measurements/{_ID}")),
    (
        "train",
        "GET",
        re.compile(
            rf"/projects/{_ID}/runs/{RUN_NAME_PIECE}/{_ID}/{_ID}/simulation"
        ),
    ),
    (
        "train",
        "POST",
        re.compile(
            rf"/projects/{_ID}/runs/{RUN_NAME_PIECE}/{_ID}/{_ID}/simulation"
        ),
    ),
    (
        "train",
        "GET",
        re.compile(rf"/projects/{_ID}/runs/{RUN_NAME_PIECE}/{_ID}/{_ID}"),
    ),
    ("train", "POST", re.compile(r"/policy-measurements")),
    ("train", "GET", re.compile(rf"/policy-measurements/{_ID}")),
    ("train", "POST", re.compile(rf"/policy-measurements/{_ID}/stop")),
]

# 進みの状態と, 結果の要約の `verdict` (この結果の判定) の値
PROGRESS_STATES = {
    "skip",
    "blocked",
    "running",
    "stale",
    "partial",
    "done",
    "none",
}
VERDICTS = {"reliable", "unreliable", "unknown"}

# 結果の要約の `level` (この結果の判定の色. good: 緑, unclear: 黄, bad: 赤,
# unknown: 灰. 無いか知らない値は unknown にする. バッジの色と語はこの値
# から決め, verdict からは決めない. 黄と灰がどちらも unknown のため)
BRIEF_LEVELS = {"good", "unclear", "bad", "unknown"}

# 元の実験の判定の level の値 (good: 緑, unclear: 黄, bad: 赤. 灰の
# unknown と知らない値は null にする)
EXPERIMENT_LEVELS = {"good", "unclear", "bad"}

# 段に分けた問題で, 段ごとに読む段階 (推論の段階は段を選ばない) と,
# 済んだとみなす進みの状態
PART_STAGES = ("problem", "data", "model", "train")
SETTLED_STATES = frozenset({"done", "skip"})

# 段の名前の字数の上限
MAX_PART_CHARS = 100

# 元の実験の判定の reason の字数の上限
MAX_REASON_CHARS = 200


# 段階の API が答えられなかったことを表すエラー (段階の鍵と, 段階が返した
# 状態の数。呼べなかったときは None)
class StageError(Exception):
    def __init__(
        self,
        stage: str,
        status: Optional[int] = None,
        detail: Optional[str] = None,
        late: bool = False,
    ):
        super().__init__(stage)
        self.stage = stage
        self.status = status
        # 段階が返した文 (画面の文に添えると決めた所でだけ使い, 他は載せない)
        self.detail = detail
        # 時間内に返事が無かったか (すぐに失敗したなら偽)
        self.late = late


# ML-Studio が mount した段階の API を, 中から ASGI で呼んで集めるクラス
# (呼べるのは作ったときに渡した表 (既定は ALLOWED_CALLS) のエンドポイントだけ.
# ネットワークとポートは通らない)
class StageClient:
    def __init__(
        self,
        apis: Mapping[str, ASGIApp],
        timeout: float = STAGE_TIMEOUT,
        limit: Optional[asyncio.Semaphore] = None,
        deadline: Optional[float] = None,
        finished: Optional[set[tuple[str, str, int]]] = None,
        calls: Optional[
            list[tuple[Optional[str], str, re.Pattern[str]]]
        ] = None,
    ):
        # 段階の鍵ごとの API と, 1 回の呼び出しの秒数の上限
        self.apis = apis
        self.timeout = timeout
        # 呼んでよいエンドポイントの表 (None なら ALLOWED_CALLS)
        self.calls = ALLOWED_CALLS if calls is None else calls
        # 1 つの要求の中で同時に呼ぶ数の上限と, 要求の全体の期限
        # (イベントループの時刻. どちらも None なら置かない)
        self.limit = limit
        self.deadline = deadline
        # 一度呼び終えたエンドポイント (段階, メソッド, ALLOWED_CALLS の番号).
        # for_request で作るものとも共有する
        self.finished = finished if finished is not None else set()

    def for_request(self, seconds: float) -> "StageClient":
        """
        1 つの要求のための, 同時に呼ぶ数と全体の時間を絞ったものを作る関数

        段階の呼び出しは全て 1 つの Semaphore (MAX_CONCURRENT) を通り,
        期限を過ぎた呼び出しは段階を呼ばずに StageError にする. 1 回の
        呼び出しの秒数も期限までの残りに縮める. 一度呼び終えたエンドポイントの記録は
        元のものと共有する

        Parameters
        ----------
        seconds: float
            要求の全体に許す秒数

        Returns
        ----------
        stages: StageClient
            同じ段階の API を呼ぶ, 絞ったもの
        """
        stages = StageClient(
            self.apis,
            self.timeout,
            asyncio.Semaphore(MAX_CONCURRENT),
            asyncio.get_running_loop().time() + seconds,
            self.finished,
            self.calls,
        )

        return stages

    async def get(
        self,
        stage: str,
        path: str,
        params: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        """
        段階の API のパスを GET で呼び, JSON を返す関数

        Parameters
        ----------
        stage: str
            段階の鍵 (problem, data, model, train, infer)
        path: str
            段階の API のパス (mount の頭を除いた形)
        params: Optional[dict[str, str]] = None
            クエリ
        timeout: Optional[float] = None
            この呼び出しの秒数の上限, None の場合は既定 (一度も呼び終えて
            いないエンドポイントは既定の FIRST_CALL_FACTOR 倍)

        Returns
        ----------
        body: Any
            段階が返した JSON

        Raises
        ----------
        StageError
            段階が落ちた, 時間の上限を超えた, 2xx 以外か JSON でないものを返した
            場合 (status は段階が返した状態)
        """
        body = await self.call(
            "GET", stage, path, params=params, timeout=timeout
        )

        return body

    async def post(
        self,
        stage: str,
        path: str,
        payload: dict[str, Any],
        timeout: float = PREDICT_TIMEOUT,
    ) -> Any:
        """
        段階の API のパスを POST で呼び, JSON を返す関数

        Parameters
        ----------
        stage: str
            段階の鍵
        path: str
            段階の API のパス (mount の頭を除いた形)
        payload: dict[str, Any]
            送る JSON
        timeout: float = PREDICT_TIMEOUT
            この呼び出しの秒数の上限

        Returns
        ----------
        body: Any
            段階が返した JSON

        Raises
        ----------
        StageError
            get と同じ場合
        """
        body = await self.call(
            "POST", stage, path, payload=payload, timeout=timeout
        )

        return body

    async def put(
        self,
        stage: str,
        path: str,
        payload: dict[str, Any],
        timeout: Optional[float] = None,
    ) -> Any:
        """
        段階の API のパスを PUT で呼び, JSON を返す関数

        Parameters
        ----------
        stage: str
            段階の鍵
        path: str
            段階の API のパス (mount の頭を除いた形)
        payload: dict[str, Any]
            送る JSON
        timeout: Optional[float] = None
            この呼び出しの秒数の上限, None の場合は get と同じ既定

        Returns
        ----------
        body: Any
            段階が返した JSON

        Raises
        ----------
        StageError
            get と同じ場合
        """
        body = await self.call(
            "PUT", stage, path, payload=payload, timeout=timeout
        )

        return body

    async def delete(
        self,
        stage: str,
        path: str,
        params: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        """
        段階の API のパスを DELETE で呼び, JSON を返す関数

        Parameters
        ----------
        stage: str
            段階の鍵
        path: str
            段階の API のパス (mount の頭を除いた形)
        params: Optional[dict[str, str]] = None
            クエリ
        timeout: Optional[float] = None
            この呼び出しの秒数の上限, None の場合は get と同じ既定

        Returns
        ----------
        body: Any
            段階が返した JSON (本文の無い 204 は None)

        Raises
        ----------
        StageError
            get と同じ場合
        """
        body = await self.call(
            "DELETE", stage, path, params=params, timeout=timeout
        )

        return body

    async def call(
        self,
        method: str,
        stage: str,
        path: str,
        params: Optional[dict[str, str]] = None,
        payload: Optional[dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        """
        表にある段階の API のパスを呼び, JSON を返す関数

        Parameters
        ----------
        method: str
            GET, POST, PUT, DELETE のどれか
        stage: str
            段階の鍵
        path: str
            段階の API のパス
        params: Optional[dict[str, str]] = None
            クエリ
        payload: Optional[dict[str, Any]] = None
            送る JSON
        timeout: Optional[float] = None
            秒数の上限, None の場合は既定 (一度も呼び終えていないエンドポイントは
            既定の FIRST_CALL_FACTOR 倍)

        Returns
        ----------
        body: Any
            段階が返した JSON (本文の無い 204 は None)

        Raises
        ----------
        StageError
            get と同じ場合
        """
        # 表に無いエンドポイントは呼ばない (ML-Studio の確認を通らない呼び出しのため)
        # (表は作ったときに渡したもの. 既定は ALLOWED_CALLS)
        index = next(
            (
                index
                for index, (key, verb, pattern) in enumerate(self.calls)
                if key in (None, stage)
                and verb == method
                and pattern.fullmatch(path) is not None
            ),
            None,
        )
        if index is None or stage not in self.apis:
            raise AssertionError(
                f"呼べない段階のパスです: {method} {stage} {path}"
            )
        # 起動してから一度も呼び終えていないエンドポイントは, 既定の上限を
        # 延ばす (段階の最初の呼び出しはライブラリを読み込むので遅いため)
        route = (stage, method, index)
        started = False
        transport = httpx.ASGITransport(app=self.apis[stage])
        try:
            async with contextlib.AsyncExitStack() as stack:
                if self.limit is not None:
                    await stack.enter_async_context(self.limit)
                seconds = timeout or self.timeout
                if timeout is None and route not in self.finished:
                    seconds = self.timeout * FIRST_CALL_FACTOR
                if self.deadline is not None:
                    left = self.deadline - asyncio.get_running_loop().time()
                    if left <= 0:
                        raise TimeoutError
                    seconds = min(seconds, left)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://stage"
                ) as client:
                    started = True
                    response = await asyncio.wait_for(
                        client.request(
                            method, path, params=params, json=payload
                        ),
                        seconds,
                    )
        except Exception as error:
            # 段階の自由な文は載せないので, 型の名前だけを記録
            LOGGER.warning(
                "段階 %s の API を呼べません: %s", stage, type(error).__name__
            )
            # 呼んだ後の失敗と時間切れも終わったエンドポイントにする
            # (止まった段階で毎回長く待たせないため)
            # 期限を過ぎて呼ばなかったものは含めない
            if started:
                self.finished.add(route)
            late = isinstance(error, TimeoutError)
            raise StageError(stage, late=late) from error
        self.finished.add(route)
        if response.status_code >= 300:
            detail = None
            try:
                found = response.json().get("detail")
            except (ValueError, AttributeError):
                found = None
            if isinstance(found, str):
                detail = found
            raise StageError(stage, response.status_code, detail)
        if response.status_code == 204:
            return None
        try:
            body = response.json()
        except ValueError as error:
            raise StageError(stage) from error

        return body


def is_identifier(value: Any) -> bool:
    """
    パスの識別子の形 (英数字と - と _ の 1 字から 128 字) かを調べる関数

    Parameters
    ----------
    value: Any
        調べる値

    Returns
    ----------
    valid: bool
        文字列で形に合うかどうか
    """
    valid = isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None

    return valid


def is_run_name(value: Any) -> bool:
    """
    実験の名前としてパスに入れてよいかを調べる関数

    学習の側 (ML-Found の check_experiment_name) が断る名前 (空, . と ..,
    / か \\ を含む名前) に加えて, 制御文字とサロゲートを含む名前と,
    UTF-8 で 255 バイトを超える名前も断る (全角の空白と絵文字は通す)

    Parameters
    ----------
    value: Any
        調べる値

    Returns
    ----------
    valid: bool
        文字列で, 実験の名前として使える形かどうか
    """
    valid = (
        isinstance(value, str)
        and value not in ("", ".", "..")
        and "/" not in value
        and "\\" not in value
        and not any(unicodedata.category(c) in ("Cc", "Cs") for c in value)
        and len(value.encode("utf-8")) <= MAX_RUN_NAME_BYTES
    )

    return valid


def run_api_path(project: Any, run_id: Any) -> Optional[str]:
    """
    学習・評価の段階の, 実験のパスを作る関数

    実験の名前は, 英数字と _.~- 以外の文字を %XX に符号化して入れる
    (日本語の名前も通し, 名前の中の ? や # でパスの意味を変えないため).
    段階の API のパスと, 画面の行き先の両方に使う

    Parameters
    ----------
    project: Any
        学習のプロジェクトの識別子
    run_id: Any
        <名前>/<日付>/<時刻> の形の実験の ID

    Returns
    ----------
    path: Optional[str]
        /projects/<プロジェクト>/runs/<名前>/<日付>/<時刻>. 実験が無いか,
        形が合わなければ None
    """
    pieces = run_id.split("/") if isinstance(run_id, str) else []
    if (
        not is_identifier(project)
        or len(pieces) != 3
        or not is_run_name(pieces[0])
        or not all(is_identifier(piece) for piece in pieces[1:])
    ):
        return None
    name = quote(pieces[0], safe="")
    path = f"/projects/{project}/runs/{name}/{pieces[1]}/{pieces[2]}"

    return path


def number(value: Any) -> Optional[float]:
    """
    数だけを通す関数 (真偽値と文字列は通さない)

    Parameters
    ----------
    value: Any
        調べる値

    Returns
    ----------
    result: Optional[float]
        数ならその値, でなければ None
    """
    result = (
        value
        if (isinstance(value, (int, float)) and not isinstance(value, bool))
        else None
    )

    return result


def text(value: Any) -> Optional[str]:
    """
    文字列だけを通す関数

    Parameters
    ----------
    value: Any
        調べる値

    Returns
    ----------
    result: Optional[str]
        文字列ならその値, でなければ None
    """
    result = value if isinstance(value, str) else None

    return result


def part_name(value: Any) -> Optional[str]:
    """
    段の名前を, 文字で空でないときだけ字数の上限で切って返す関数

    Parameters
    ----------
    value: Any
        段階が返した段の名前

    Returns
    ----------
    name: Optional[str]
        段の名前 (MAX_PART_CHARS 字まで). 文字でないか空なら None
    """
    name = value[:MAX_PART_CHARS] if isinstance(value, str) and value else None

    return name


def part_names(value: Any) -> list[str]:
    """
    問題の一覧の parts を段の名前の並びにする関数

    Parameters
    ----------
    value: Any
        問題の設定の段階が返した parts

    Returns
    ----------
    names: list[str]
        段の名前の並び. 2 つ以上の段の名前がそろうときだけ並びを返し,
        段が 1 つか形が違えば空
    """
    items = value if isinstance(value, list) else []
    names = [name for item in items if (name := part_name(item)) is not None]
    if len(names) < 2 or len(names) != len(items):
        return []

    return names


def overall_progress(
    parts: list[tuple[str, Optional[dict[str, Any]]]],
) -> Optional[dict[str, Any]]:
    """
    段ごとの進みから, 段を選ばない 1 つの段階の進みを決める関数

    段の順で最初に済んでいない段 (done でも skip でもない段) の進みにし,
    全ての段が済んでいれば最後の段の進みにする. summary の頭に段の名前を
    付ける

    Parameters
    ----------
    parts: list[tuple[str, Optional[dict[str, Any]]]]
        段の名前と, その段の進み (読めなければ None) の組の並び (段の順)

    Returns
    ----------
    progress: Optional[dict[str, Any]]
        選んだ段の進み. 選んだ段の進みが読めなければ None
    """
    if not parts:
        return None
    chosen = next(
        (
            pair
            for pair in parts
            if pair[1] is None or pair[1]["state"] not in SETTLED_STATES
        ),
        parts[-1],
    )
    name, picked = chosen
    if picked is None:
        return None
    summary = f"「{name}」の段: {picked['summary']}"
    progress = {**picked, "summary": summary}

    return progress


def pick_chain(chain: Any) -> Optional[dict[str, Any]]:
    """
    推論の段階の結果の chain から, 最終の答えを決める段と段の名前だけを
    取り出す関数

    Parameters
    ----------
    chain: Any
        推論の段階の結果の chain (段をつないだ結果の記録)

    Returns
    ----------
    picked: Optional[dict[str, Any]]
        final (最終の答えを決める段の名前) と parts (段の名前の並び).
        段をつないだ結果でないか形が違えば None
    """
    if not isinstance(chain, dict):
        return None
    final = part_name(chain.get("final"))
    links = chain.get("parts")
    names = [
        part_name(link.get("id")) if isinstance(link, dict) else None
        for link in (links if isinstance(links, list) else [])
    ]
    if final is None or not names or None in names:
        return None
    picked = {"final": final, "parts": names}

    return picked


def bundle_parts(body: Any) -> dict[str, str]:
    """
    推論の段階の段のつなぎから, 推論パッケージの識別子と段の名前の対応を
    作る関数

    段ごとの候補のうち, その段の学習のプロジェクトから作った推論パッケージ
    (from_part が真) を, その段に当てる. 2 つの段に当たれば後の段

    Parameters
    ----------
    body: Any
        推論の段階の GET /chains/{problem} の応答

    Returns
    ----------
    parts: dict[str, str]
        推論パッケージの識別子から段の名前への対応 (読めなければ空)
    """
    parts: dict[str, str] = {}
    links = body.get("parts") if isinstance(body, dict) else None
    for link in dicts(links):
        name = part_name(link.get("id"))
        if name is None:
            continue
        for choice in dicts(link.get("choices")):
            if choice.get("from_part") is True and isinstance(
                choice.get("id"), str
            ):
                parts[choice["id"]] = name

    return parts


def dicts(body: Any) -> list[dict[str, Any]]:
    """
    段階の返した並びから, 辞書の項目だけを取り出す関数

    Parameters
    ----------
    body: Any
        段階が返した JSON

    Returns
    ----------
    items: list[dict[str, Any]]
        並びの中の辞書 (並びでなければ空)
    """
    items = [
        item
        for item in (body if isinstance(body, list) else [])
        if isinstance(item, dict)
    ]

    return items


def pick_next(value: Any) -> Optional[dict[str, Any]]:
    """
    段階の進みの next (次にすること) を label, detail, path と part に組み直す
    関数. part は段に分けた問題で, 次にすることが指す段の名前 (開いている段の
    こともある. 画面は次にすることの帯の題に, この段の名前を出す)

    Parameters
    ----------
    value: Any
        段階の GET /progress の応答の next

    Returns
    ----------
    picked: Optional[dict[str, Any]]
        label, detail (無ければ空の文字), path (/ で始まる文字でなければ
        None) と, 段の名前があれば part (part_name と同じく, 字数の上限で切る).
        label が空でない文字でなければ None
    """
    if not isinstance(value, dict):
        return None
    label = text(value.get("label"))
    if not label:
        return None
    path = text(value.get("path"))
    picked = {
        "label": label,
        "detail": text(value.get("detail")) or "",
        "path": path if path is not None and path.startswith("/") else None,
    }
    part = part_name(value.get("part"))
    if part is not None:
        picked["part"] = part

    return picked


def pick_progress(
    body: Any, with_next: bool = False
) -> Optional[dict[str, Any]]:
    """
    段階の進みを state, summary, back (と next) の形に組み直す関数

    Parameters
    ----------
    body: Any
        段階の GET /progress の応答
    with_next: bool = False
        next (次にすること) も返すか. スマホ用の API は返さない

    Returns
    ----------
    progress: Optional[dict[str, Any]]
        state, summary, back (with_next が真なら next も). 読めなければ
        None
    """
    if not isinstance(body, dict) or body.get("state") not in PROGRESS_STATES:
        return None
    back = body.get("back")
    progress = {
        "state": body["state"],
        "summary": text(body.get("summary")) or "",
        "back": back if back in STAGE_NAMES else None,
    }
    if with_next:
        progress["next"] = pick_next(body.get("next"))

    return progress


def pick_brief(brief: Any) -> Optional[dict[str, str]]:
    """
    結果の要約を v1 の項目だけに組み直す関数

    Parameters
    ----------
    brief: Any
        推論の段階の結果の brief

    Returns
    ----------
    picked: Optional[dict[str, str]]
        decided, verdict, level, reason, next. level は判定の色 (good,
        unclear, bad, unknown. 無いか知らない値は unknown). 他の 4 つが
        そろわないか verdict が知らない値なら None
    """
    if not isinstance(brief, dict):
        return None
    picked = {
        key: brief[key]
        for key in ("decided", "reason", "next")
        if isinstance(brief.get(key), str)
    }
    if len(picked) != 3:
        return None
    verdict = brief.get("verdict")
    if verdict not in VERDICTS:
        return None
    picked["verdict"] = verdict
    level = brief.get("level")
    picked["level"] = level if level in BRIEF_LEVELS else "unknown"

    return picked


def pick_experiment_verdict(verdict: Any) -> dict[str, Optional[str]]:
    """
    結果の元の実験の判定を v1 の項目だけに組み直す関数

    Parameters
    ----------
    verdict: Any
        推論の段階の結果の experiment_verdict

    Returns
    ----------
    picked: dict[str, Optional[str]]
        level (good, unclear, bad. 判定が無いか灰か知らない値は None) と
        reason (短い文. 判定できるときは判定の見出し, できないときは
        段階の理由. 無ければ None. 判定できるのに段階が見出しを返さない
        ときは, 見出しを持つ ML-Quest の表 (ml_quest.verdict.TITLES) の
        見出し)
    """
    picked: dict[str, Optional[str]] = {"level": None, "reason": None}
    if not isinstance(verdict, dict):
        return picked
    level = verdict.get("level")
    if isinstance(level, str) and level in EXPERIMENT_LEVELS:
        picked["level"] = level
    key = "title" if picked["level"] is not None else "reason"
    reason = verdict.get(key)
    if isinstance(reason, str) and reason:
        picked["reason"] = reason[:MAX_REASON_CHARS]
    elif picked["level"] is not None:
        # 見出しの名前は ML-Quest だけが持つ (画面に写しを置かないため).
        # 段階は見出しを必ず返すので, 応答の形が崩れたときの備え. 今のやり方と
        # 比べなかったかは分からないので, UNTESTED_TITLES でなく TITLES を使う
        picked["reason"] = VERDICT_TITLES[picked["level"]]

    return picked


def pick_result_job(job: Any) -> Optional[str]:
    """
    元の実験を作ったジョブの識別子を, 形だけ確認して返す関数

    Parameters
    ----------
    job: Any
        推論の段階が返す結果の job

    Returns
    ----------
    picked: Optional[str]
        12 桁の 16 進数の文字列ならその値. それ以外 (値が無い, 文字列で
        ない, 形が合わない) は None (段階が識別子の形でない値 (秘密の値を
        含む) を返しても写さないため)
    """
    if isinstance(job, str) and RESULT_JOB.fullmatch(job) is not None:
        return job

    return None


def belongs_to(bundle: dict[str, Any], problem: str) -> bool:
    """
    推論パッケージが問題のものかを調べる関数

    Parameters
    ----------
    bundle: dict[str, Any]
        推論の段階の推論パッケージ
    problem: str
        問題の識別子

    Returns
    ----------
    belongs: bool
        problem_id が合うか, problem_ids に含まれるかどうか
    """
    ids = bundle.get("problem_ids")
    belongs = bundle.get("problem_id") == problem or (
        isinstance(ids, list) and problem in ids
    )

    return belongs


def bundle_kind(bundle: dict[str, Any]) -> Optional[str]:
    """
    推論パッケージの種類の符号 (image, ready など) を返す関数

    Parameters
    ----------
    bundle: dict[str, Any]
        推論の段階の推論パッケージ

    Returns
    ----------
    kind: Optional[str]
        description の kind, 無ければ None
    """
    description = bundle.get("description")
    kind = (
        text(description.get("kind"))
        if isinstance(description, dict)
        else None
    )

    return kind


async def read_progress(
    stages: StageClient,
    stage: str,
    problem: str,
    part: Optional[str] = None,
    with_next: bool = False,
) -> Optional[dict[str, Any]]:
    """
    段階の進みを読み, 読めない段階は None にする関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    stage: str
        段階の鍵
    problem: str
        問題の識別子
    part: Optional[str] = None
        段に分けた問題で読む段の名前, None の場合は段を渡さない
    with_next: bool = False
        next (次にすること) も返すか

    Returns
    ----------
    progress: Optional[dict[str, Any]]
        段階の進み. 段階が落ちた, 遅い, 読めない場合は None
    """
    params = {"problem": problem}
    if part is not None:
        params["part"] = part
    try:
        body = await stages.get(stage, "/progress", params)
    except StageError:
        return None

    return pick_progress(body, with_next)


def progress_calls(problem: dict[str, Any]) -> list[tuple[str, Optional[str]]]:
    """
    1 つの問題で読む進みの並びを決める関数

    段が 1 つの問題は 5 つの段階を段を渡さずに読む. 段に分けた問題は,
    問題の設定と推論を段を渡さずに読み, 問題の設定, データの分析,
    モデルの作成・選定, 学習・評価を段ごとに読む

    Parameters
    ----------
    problem: dict[str, Any]
        問題の設定の段階の GET /problems の 1 行

    Returns
    ----------
    calls: list[tuple[str, Optional[str]]]
        段階の鍵と段の名前 (段を渡さない読み方は None) の組の並び
    """
    parts = part_names(problem.get("parts"))
    calls: list[tuple[str, Optional[str]]] = [
        (key, None)
        for key in STAGE_NAMES
        if not parts or key not in PART_STAGES or key == "problem"
    ]
    for part in parts:
        calls.extend((key, part) for key in PART_STAGES)

    return calls


async def read_problem_items(
    stages: StageClient,
    problems: list[dict[str, Any]],
    with_next: bool = False,
) -> list[dict[str, Any]]:
    """
    問題ごとに, 段階ごとの進みと段ごとの進みを読んでまとめる関数

    全ての問題の進みを, 同時に MAX_CONCURRENT 件までに絞って並べて読む

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problems: list[dict[str, Any]]
        問題の設定の段階の GET /problems の行 (識別子の形を確認し, 読めない
        問題を除いたもの)
    with_next: bool = False
        進みに next (次にすること) も入れるか

    Returns
    ----------
    items: list[dict[str, Any]]
        problems と同じ順の id, name, progress (段階の鍵ごとの進み. 読めない
        段階は None), parts (段の名前の並び), part_progress (段ごとの part
        と progress)
    """
    limit = asyncio.Semaphore(MAX_CONCURRENT)

    async def limited(
        key: str, problem: str, part: Optional[str]
    ) -> Optional[dict[str, Any]]:
        async with limit:
            return await read_progress(stages, key, problem, part, with_next)

    calls = [
        (item["id"], key, part)
        for item in problems
        for key, part in progress_calls(item)
    ]
    results = await asyncio.gather(
        *(limited(key, problem, part) for problem, key, part in calls)
    )
    found = {call: result for call, result in zip(calls, results, strict=True)}
    items = []
    for item in problems:
        parts = part_names(item.get("parts"))
        progress = {
            key: (
                overall_progress(
                    [(part, found[(item["id"], key, part)]) for part in parts]
                )
                if parts and key in PART_STAGES and key != "problem"
                else found[(item["id"], key, None)]
            )
            for key in STAGE_NAMES
        }
        items.append(
            {
                "id": item["id"],
                "name": text(item.get("name")) or "",
                "progress": progress,
                "parts": parts,
                "part_progress": [
                    {
                        "part": part,
                        "progress": {
                            key: found[(item["id"], key, part)]
                            for key in PART_STAGES
                        },
                    }
                    for part in parts
                ],
            }
        )

    return items


async def read_bundles(
    stages: StageClient, problem: str
) -> list[dict[str, Any]]:
    """
    推論の段階の推論パッケージのうち, 問題のものを返す関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    bundles: list[dict[str, Any]]
        問題の推論パッケージ (識別子が形に合うものだけ)
    """
    body = await stages.get("infer", "/bundles")
    bundles = [
        bundle
        for bundle in dicts(body)
        if is_identifier(bundle.get("id")) and belongs_to(bundle, problem)
    ]

    return bundles


async def read_bundle_parts(
    stages: StageClient, problem: str
) -> dict[str, str]:
    """
    問題の推論パッケージの識別子から, 作った段の名前への対応を読む関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    parts: dict[str, str]
        推論パッケージの識別子から段の名前への対応. 段が 1 つの問題と,
        段のつなぎを読めない問題 (推論の段階の 422 など) は空
    """
    try:
        body = await stages.get("infer", f"/chains/{problem}")
    except StageError:
        return {}

    return bundle_parts(body)


def result_item(
    bundle: dict[str, Any], result: dict[str, Any], parts: dict[str, str]
) -> dict[str, Any]:
    """
    推論の段階の結果を, 結果の一覧の 1 件の項目に組み直す関数

    Parameters
    ----------
    bundle: dict[str, Any]
        結果の推論パッケージ
    result: dict[str, Any]
        推論の段階の結果
    parts: dict[str, str]
        推論パッケージの識別子から段の名前への対応

    Returns
    ----------
    item: dict[str, Any]
        id, bundle, kind, kind_name (種類の名前), created_at, brief,
        experiment_verdict, job, part, chain
    """
    chain = pick_chain(result.get("chain"))
    item = {
        "id": result["id"],
        "bundle": text(bundle.get("name")) or "",
        "kind": bundle_kind(bundle),
        # 種類の名前 (ML-Studio の kind_name. スマホは写しを持たない)
        "kind_name": kind_name(bundle_kind(bundle)),
        "created_at": text(result.get("created_at")),
        "brief": pick_brief(result.get("brief")),
        "experiment_verdict": pick_experiment_verdict(
            result.get("experiment_verdict")
        ),
        "job": pick_result_job(result.get("job")),
        "part": (chain["parts"][-1] if chain else parts.get(bundle["id"])),
        "chain": chain,
    }

    return item


def chained_problem(result: dict[str, Any]) -> Optional[str]:
    """
    段をつないだ推論の結果から, どの問題の段をつないだかを返す関数

    Parameters
    ----------
    result: dict[str, Any]
        推論の段階の結果

    Returns
    ----------
    problem: Optional[str]
        問題の識別子. 段をつないだ結果でないか, 記録が無ければ None
    """
    chain = result.get("chain")
    problem = (
        text(chain.get("problem_id")) if isinstance(chain, dict) else None
    )

    return problem


async def read_results(
    stages: StageClient, problem: str, identified: bool = False
) -> list[dict[str, Any]]:
    """
    問題の推論の結果を全て読み, 新しい順に並べる関数

    段をつないだ結果は, 推論の段階と同じに, 結果に記録された問題で決める
    (同じ推論パッケージを段に使う, ほかの問題の結果を混ぜないため)

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    identified: bool = False
        推論パッケージの識別子の bundle_id も入れるか

    Returns
    ----------
    items: list[dict[str, Any]]
        result_item の項目の並び (新しい順. 件数は絞らない)

    Raises
    ----------
    StageError
        推論パッケージの一覧を読めない場合と, 全ての推論パッケージの結果を
        読めない場合 (一部だけ読めないときは, その推論パッケージの結果を除く)
    """
    bundles, parts = await asyncio.gather(
        read_bundles(stages, problem), read_bundle_parts(stages, problem)
    )
    limit = asyncio.Semaphore(MAX_CONCURRENT)

    async def read_bundle_results(bundle: dict[str, Any]) -> Any:
        async with limit:
            try:
                return await stages.get(
                    "infer", "/results", {"bundle": bundle["id"]}
                )
            except StageError as error:
                return error

    bodies = await asyncio.gather(
        *(read_bundle_results(bundle) for bundle in bundles)
    )
    failures = [b for b in bodies if isinstance(b, StageError)]
    if failures and len(failures) == len(bodies):
        raise failures[0]
    items = [
        {
            **result_item(bundle, result, parts),
            **({"bundle_id": bundle["id"]} if identified else {}),
        }
        for bundle, body in zip(bundles, bodies, strict=True)
        if not isinstance(body, StageError)
        for result in dicts(body)
        if is_identifier(result.get("id"))
        and chained_problem(result) in (None, problem)
    ]
    items.sort(key=lambda item: item["created_at"] or "", reverse=True)

    return items
