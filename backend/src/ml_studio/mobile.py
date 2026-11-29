import asyncio
import io
import ipaddress
import logging
import os
import re
import secrets
import socket
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, Optional
from urllib.parse import quote, urlencode

import httpx
import segno
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp

LOGGER = logging.getLogger(__name__)

# スマホ用の API の頭と, この API の版と, 殻が持つ API の版の並び
MOBILE_PREFIX = "/api/mobile/v1"
API_VERSION = 1
API_VERSIONS = [1]

# スマホ用のトークンの環境変数と, 決めた値に求める長さ
MOBILE_TOKEN_ENV = "ML_STUDIO_MOBILE_TOKEN"
MOBILE_TOKEN_MIN = 24

# --mobile で待ち受けてよい Tailscale の網の範囲
TAILSCALE_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")

# --mobile-host の名前の形 (先頭と末尾が英数字で, 中に - を含めてよい区切り
# を . でつなぎ, .ts.net で終わる. ML-Mobile が平文の HTTP を *.ts.net に
# だけ許すため)
MOBILE_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
MOBILE_HOST_PATTERN = re.compile(
    rf"{MOBILE_LABEL}(\.{MOBILE_LABEL})*\.ts\.net"
)

# ML-Mobile とつなぐ中身の頭と, その形の版
CONNECT_PREFIX = "mlstudio://connect"
CONNECT_VERSION = "1"

# QR コードの色 (端末の明暗の設定に寄らず, 明るい点を白, 暗い点を黒で描く)
QR_COLOR = "\033[97;40m"
QR_RESET = "\033[0m"

# トークンの失敗を数える秒数と回数の上限, 止める秒数, 数える送り元の上限
FAILURE_WINDOW = 60.0
FAILURE_LIMIT = 10
BLOCK_SECONDS = 60.0
MAX_SOURCES = 1024

# 経路の識別子 ({problem}, {job}, {bundle} と, 段階が返した値) の形
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")

# 段階の鍵ごとの名前 (502 の文に使う)
STAGE_NAMES = {
    "problem": "問題の設定", "data": "データの分析",
    "model": "モデルの作成・選定", "train": "学習・評価", "infer": "推論"
}

# 段階の API の 1 回の呼び出しに許す秒数
STAGE_TIMEOUT = 10.0

# 1 つの要求で段階の API を同時に呼ぶ数の上限
MAX_CONCURRENT = 8

# 呼んでよい段階の API の経路 (段階の鍵, メソッド, 経路). 段階の経路の
# 識別子の所は IDENTIFIER の形だけ
_ID = IDENTIFIER.pattern
ALLOWED_CALLS: list[tuple[Optional[str], str, re.Pattern[str]]] = [
    ("problem", "GET", re.compile(r"/problems")),
    (None, "GET", re.compile(r"/progress")),
    ("train", "GET", re.compile(r"/jobs")),
    ("train", "GET", re.compile(rf"/jobs/{_ID}")),
    (
        "train", "GET",
        re.compile(rf"/projects/{_ID}/runs/{_ID}/{_ID}/{_ID}/history")
    ),
    ("infer", "GET", re.compile(r"/bundles")),
    ("infer", "GET", re.compile(r"/results")),
]

# ジョブの曲線に出す列と, 進みの状態と, 結果の要約の確かさの値
CURVE_COLUMNS = ["train/loss", "valid/loss"]
PROGRESS_STATES = {"skip", "blocked", "running", "stale", "done", "none"}
VERDICTS = {"reliable", "unreliable", "unknown"}


def is_mobile_path(path: str) -> bool:
    """
    パスがスマホ用の API の下かを調べる関数

    Parameters
    ----------
    path: str
        要求のパス (先頭の / を含む)

    Returns
    ----------
    inside: bool
        /api/mobile/v1 か /api/mobile/v1/... かどうか (区切りまで含めて
        比べるので /api/mobile/v10 は含まない)
    """
    inside = path == MOBILE_PREFIX or path.startswith(MOBILE_PREFIX + "/")

    return inside


def get_mobile_token(token: str, value: Optional[str] = None) -> str:
    """
    スマホ用のトークンを決める関数

    Parameters
    ----------
    token: str
        殻の画面のトークン (同じ値を断るため)
    value: Optional[str] = None
        指定されたトークン, None の場合は環境変数かランダムに作成

    Returns
    ----------
    mobile_token: str
        スマホ用のトークン

    Raises
    ----------
    ValueError
        決めた値が 24 字より短い, ASCII の表示できる文字 (空白を除く)
        だけでない, 殻の画面のトークンと同じ場合
    """
    given = value or os.environ.get(MOBILE_TOKEN_ENV)
    if not given:
        mobile_token = secrets.token_urlsafe(24)
        return mobile_token

    # 決めた値の長さと文字と, 殻の画面のトークンとの重なり
    if len(given) < MOBILE_TOKEN_MIN:
        raise ValueError(
            f"{MOBILE_TOKEN_ENV} が {len(given)} 字で短すぎます. "
            f"{MOBILE_TOKEN_MIN} 字以上にしてください"
        )
    if not all("!" <= char <= "~" for char in given):
        raise ValueError(
            f"{MOBILE_TOKEN_ENV} に使えない文字があります. ASCII の表示できる"
            "文字 (空白を除く) だけを使ってください"
        )
    if secrets.compare_digest(given.encode(), token.encode()):
        raise ValueError(
            f"{MOBILE_TOKEN_ENV} が殻の画面のトークンと同じです. "
            "別の値にしてください"
        )
    mobile_token = given

    return mobile_token


def check_shell_token(token: str) -> None:
    """
    --mobile の起動で殻の画面のトークンの長さを確かめる関数

    Parameters
    ----------
    token: str
        殻の画面のトークン

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        24 字より短い場合 (--mobile では /api/auth が tailnet に出るため)
    """
    if len(token) < MOBILE_TOKEN_MIN:
        raise ValueError(
            f"ML_STUDIO_TOKEN が {len(token)} 字で短すぎます. --mobile では "
            f"{MOBILE_TOKEN_MIN} 字以上にしてください"
        )


def check_listen_host(host: str) -> None:
    """
    --mobile で待ち受けるホストが Tailscale の IP かを確かめる関数

    Parameters
    ----------
    host: str
        --host の値

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        IPv4 のアドレスでないか, 100.64.0.0/10 の外の場合 (同じ Wi-Fi の
        他の端末から見えないようにするため)
    """
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        address = None
    if address is None or address not in TAILSCALE_NETWORK:
        raise ValueError(
            f"--host の {host} は Tailscale の IP ({TAILSCALE_NETWORK} の中) "
            "ではありません. --mobile では --host にこの Mac の Tailscale の "
            "IP (メニューバーの Tailscale で見られます) を渡してください"
        )


def check_mobile_host(name: str) -> None:
    """
    --mobile-host の名前が MagicDNS の名前の形かを確かめる関数

    Parameters
    ----------
    name: str
        --mobile-host の値

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        英数字と - と . の他の文字を含むか, .ts.net で終わらない場合
        (受け付けるホスト名と QR コードの URL に使うため)
    """
    if MOBILE_HOST_PATTERN.fullmatch(name) is None:
        raise ValueError(
            f"--mobile-host の {name} は MagicDNS の名前の形ではありません. "
            "この Mac の MagicDNS の名前 (英数字と - と . だけで, .ts.net で"
            "終わる名前) を渡してください"
        )


def connect_uri(mobile_host: str, port: int, mobile_token: str) -> str:
    """
    ML-Mobile とつなぐ QR コードの中身を作る関数

    Parameters
    ----------
    mobile_host: str
        --mobile-host の名前 (MagicDNS の名前)
    port: int
        待ち受けるポート
    mobile_token: str
        スマホ用のトークン

    Returns
    ----------
    uri: str
        mlstudio://connect?v=1&url=<殻の URL>&token=<トークン>
        (値は URL の形に符号化)
    """
    query = urlencode(
        {
            "v": CONNECT_VERSION, "url": f"http://{mobile_host}:{port}",
            "token": mobile_token
        },
        quote_via=quote, safe=""
    )
    uri = f"{CONNECT_PREFIX}?{query}"

    return uri


def connect_text(
    mobile_host: Optional[str], port: int, mobile_token: str
) -> str:
    """
    --mobile の起動で端末に出す, ML-Mobile とつなぐ文を作る関数

    Parameters
    ----------
    mobile_host: Optional[str]
        --mobile-host の名前, None の場合は QR コードを出さない
    port: int
        待ち受けるポート
    mobile_token: str
        スマホ用のトークン

    Returns
    ----------
    text: str
        QR コードと同じ中身の文, --mobile-host が無い場合は知らせの文
    """
    if mobile_host is None:
        text = (
            "警告: --mobile-host が無いので, ML-Mobile とつなぐ QR コードを"
            "出しません. この Mac の MagicDNS の名前 (メニューバーの "
            "Tailscale で見られます) を --mobile-host で渡してください"
        )
        return text

    # 端末の文字の QR コード (上下の半分の点の文字) と同じ中身の文
    uri = connect_uri(mobile_host, port, mobile_token)
    drawn = io.StringIO()
    segno.make_qr(uri, error="m").terminal(out=drawn, compact=True)
    rows = [line for line in drawn.getvalue().splitlines() if line]

    # 点の行の数が奇数で暗い点で埋まる最後の行の下の半分の, 明るい点への
    # 置き換え (最後の行の上の半分は余白なので, 下の余白を 4 点以上にする)
    rows[-1] = rows[-1].replace("\u2580", "\u2588")
    lines = [f"{QR_COLOR}{row}{QR_RESET}" for row in rows]
    text = "\n".join([
        "ML-Mobile で次の QR コードを読んでください", *lines,
        f"ML-Mobile とつなぐ: {uri}"
    ])

    return text


# 送り元ごとにトークンの失敗を数え, 多すぎる送り元を止めるクラス
# (FAILURE_WINDOW 秒の間に FAILURE_LIMIT 回を超えて失敗した送り元を, その後の
# BLOCK_SECONDS 秒の間止める. 数える送り元は MAX_SOURCES までで, 超える
# ときは古い物を消す. 手元のプロセスの記憶を食い潰さないため)
class FailureLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        # 今の時刻 (秒) を返す処理, 送り元ごとの窓の中の失敗の時刻と止める
        # 終わりの時刻
        self.clock = clock
        self.failures: dict[str, list[float]] = {}
        self.blocked: dict[str, float] = {}

    def is_blocked(self, source: str) -> bool:
        """
        送り元を止めている間かを調べる関数

        Parameters
        ----------
        source: str
            送り元のアドレス

        Returns
        ----------
        blocked: bool
            止めている間かどうか (終わった止めは消す)
        """
        until = self.blocked.get(source)
        blocked = until is not None and self.clock() < until
        if until is not None and not blocked:
            del self.blocked[source]

        return blocked

    def fail(self, source: str) -> bool:
        """
        送り元の失敗を 1 回数える関数

        Parameters
        ----------
        source: str
            送り元のアドレス

        Returns
        ----------
        blocked: bool
            この失敗で上限を超えて止めたかどうか
        """
        now = self.clock()
        if source not in self.failures and (
            len(self.failures) + len(self.blocked) >= MAX_SOURCES
        ):
            self.sweep(now)

        # 窓の中の失敗だけを残した数え直し
        times = [
            moment for moment in self.failures.get(source, [])
            if now - moment < FAILURE_WINDOW
        ]
        times.append(now)
        blocked = len(times) > FAILURE_LIMIT
        if blocked:
            self.failures.pop(source, None)
            self.blocked[source] = now + BLOCK_SECONDS
        else:
            self.failures[source] = times

        return blocked

    def sweep(self, now: float) -> None:
        """
        古い失敗と終わった止めを消し, なお上限なら古い送り元を消す関数

        Parameters
        ----------
        now: float
            今の時刻 (秒)

        Returns
        ----------
        None
        """
        self.failures = {
            source: times for source, times in self.failures.items()
            if now - times[-1] < FAILURE_WINDOW
        }
        self.blocked = {
            source: until for source, until in self.blocked.items()
            if until > now
        }

        # 新しい送り元の空きの分の, 最後の失敗の古い送り元の削除と, 止め
        # だけで埋まっている場合の終わりの近い止めの削除
        excess = len(self.failures) + len(self.blocked) - MAX_SOURCES + 1
        oldest = sorted(self.failures, key=lambda key: self.failures[key][-1])
        for source in oldest[:max(excess, 0)]:
            del self.failures[source]
        excess -= len(oldest)
        ending = sorted(self.blocked, key=lambda key: self.blocked[key])
        for source in ending[:max(excess, 0)]:
            del self.blocked[source]


# 段階の API が答えられなかったことを表す誤り (段階の鍵と, 段階が返した
# 状態の数。呼べなかったときは None)
class StageError(Exception):
    def __init__(self, stage: str, status: Optional[int] = None):
        super().__init__(stage)
        self.stage = stage
        self.status = status


# 殻が mount した段階の API を, 中から ASGI で呼んで集めるクラス
# (呼べるのは ALLOWED_CALLS の経路だけ. 網とポートは通らない)
class StageClient:
    def __init__(
        self, apis: Mapping[str, ASGIApp], timeout: float = STAGE_TIMEOUT
    ):
        # 段階の鍵ごとの API と, 1 回の呼び出しの秒数の上限
        self.apis = apis
        self.timeout = timeout

    async def get(
        self, stage: str, path: str, params: Optional[dict[str, str]] = None
    ) -> Any:
        """
        段階の API の経路を GET で呼び, JSON を返す関数

        Parameters
        ----------
        stage: str
            段階の鍵 (problem, data, model, train, infer)
        path: str
            段階の API の経路 (mount の頭を除いた形)
        params: Optional[dict[str, str]] = None
            クエリ

        Returns
        ----------
        body: Any
            段階が返した JSON

        Raises
        ----------
        StageError
            段階が落ちた, 時間の上限を超えた, 2xx 以外か JSON でない物を返した
            場合 (status は段階が返した状態)
        """
        # 表に無い経路は呼ばない (殻の確かめを通らない呼び出しのため)
        allowed = any(
            key in (None, stage) and method == "GET"
            and pattern.fullmatch(path) is not None
            for key, method, pattern in ALLOWED_CALLS
        )
        if not allowed or stage not in self.apis:
            raise AssertionError(f"呼べない段階の経路です: {stage} {path}")
        transport = httpx.ASGITransport(app=self.apis[stage])
        try:
            async with httpx.AsyncClient(
                transport=transport, base_url="http://stage"
            ) as client:
                response = await asyncio.wait_for(
                    client.get(path, params=params), self.timeout
                )
        except Exception as error:
            # 段階の自由な文は載せないので, 型の名前だけを記録
            LOGGER.warning(
                "段階 %s の API を呼べません: %s", stage, type(error).__name__
            )
            raise StageError(stage) from error
        if response.status_code >= 300:
            raise StageError(stage, response.status_code)
        try:
            body = response.json()
        except ValueError as error:
            raise StageError(stage) from error

        return body


def is_identifier(value: Any) -> bool:
    """
    経路の識別子の形 (英数字と - と _ の 1 字から 128 字) かを調べる関数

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
    result = value if (
        isinstance(value, (int, float)) and not isinstance(value, bool)
    ) else None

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
        item for item in (body if isinstance(body, list) else [])
        if isinstance(item, dict)
    ]

    return items


def pick_progress(body: Any) -> Optional[dict[str, Any]]:
    """
    段階の進みを v1 の形に組み直す関数

    Parameters
    ----------
    body: Any
        段階の GET /progress の応答

    Returns
    ----------
    progress: Optional[dict[str, Any]]
        state, summary, back. 読めなければ None
    """
    if not isinstance(body, dict) or body.get("state") not in PROGRESS_STATES:
        return None
    back = body.get("back")
    progress = {
        "state": body["state"], "summary": text(body.get("summary")) or "",
        "back": back if back in STAGE_NAMES else None
    }

    return progress


def pick_job(job: dict[str, Any]) -> Optional[dict[str, Any]]:
    """
    ジョブ (JobInfo) を v1 の項目だけに組み直す関数

    Parameters
    ----------
    job: dict[str, Any]
        学習・評価の段階のジョブ

    Returns
    ----------
    item: Optional[dict[str, Any]]
        job, state, started_at, finished_at, epoch, elapsed_sec,
        remaining_sec. 識別子が形に合わなければ None
    """
    if not is_identifier(job.get("id")):
        return None

    # エポックの進みと経過の秒 (動いている間は進み, 終わった後は実験)
    progress, run = job.get("progress"), job.get("run")
    epoch: Optional[dict[str, Optional[float]]] = None
    elapsed = None
    if isinstance(progress, dict):
        epoch = {
            "current": number(progress.get("epoch")),
            "total": number(progress.get("total_epochs"))
        }
        elapsed = number(progress.get("elapsed_sec"))
    elif isinstance(run, dict):
        epoch = {
            "current": number(run.get("epochs")),
            "total": number(run.get("planned_epochs"))
        }
    if elapsed is None and isinstance(run, dict):
        elapsed = number(run.get("duration_sec"))
    item = {
        "job": job["id"], "state": text(job.get("state")) or "unknown",
        "started_at": text(job.get("created_at")),
        "finished_at": text(job.get("finished_at")), "epoch": epoch,
        "elapsed_sec": elapsed,
        "remaining_sec": number(job.get("remaining_sec"))
    }

    return item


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
        decided, verdict, reason, next. 4 つがそろわないか verdict が
        知らない値なら None
    """
    if not isinstance(brief, dict):
        return None
    picked = {
        key: brief[key] for key in ("decided", "reason", "next")
        if isinstance(brief.get(key), str)
    }
    if len(picked) != 3:
        return None
    verdict = brief.get("verdict")
    if verdict not in VERDICTS:
        return None
    picked["verdict"] = verdict

    return picked


def belongs_to(bundle: dict[str, Any], problem: str) -> bool:
    """
    一式が問題の一式かを調べる関数 (11 の節の「問題の一式」)

    Parameters
    ----------
    bundle: dict[str, Any]
        推論の段階の一式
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
    一式の種類の符号 (image, ready など) を返す関数

    Parameters
    ----------
    bundle: dict[str, Any]
        推論の段階の一式

    Returns
    ----------
    kind: Optional[str]
        description の kind, 無ければ None
    """
    description = bundle.get("description")
    kind = text(description.get("kind")) if isinstance(
        description, dict
    ) else None

    return kind


def create_mobile_api(
    title: str, version: str, apis: Optional[Mapping[str, ASGIApp]] = None,
    timeout: float = STAGE_TIMEOUT
) -> FastAPI:
    """
    スマホ用の版付きの API を作る関数

    トークンの確かめは殻の check_token が行うので, ここでは持たない

    Parameters
    ----------
    title: str
        殻の名前
    version: str
        殻の版
    apis: Optional[Mapping[str, ASGIApp]] = None
        段階の鍵 (problem, data, model, train, infer) ごとの段階の API,
        None の場合は段階を呼ぶ経路が全て 502 になる
    timeout: float = STAGE_TIMEOUT
        段階の API の 1 回の呼び出しの秒数の上限

    Returns
    ----------
    api: FastAPI
        /api/mobile/v1 に載せる API
    """
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    stages = StageClient(apis or {}, timeout)

    @api.exception_handler(404)
    def not_found(request: Request, error: Exception) -> JSONResponse:
        """
        スマホ用の API の 404 を利用者向けの文で返す関数

        経路が無いときは殻が決めた文にし, 経路の中で決めた固有の文
        (ジョブが無いなど) はそのまま返す

        Parameters
        ----------
        request: Request
            リクエスト
        error: Exception
            経路が無い誤りか, 経路の中の 404

        Returns
        ----------
        response: JSONResponse
            404
        """
        detail = "スマホ用の API が見つかりません"
        if (
            isinstance(error, StarletteHTTPException)
            and error.detail != "Not Found"
        ):
            detail = str(error.detail)
        response = JSONResponse({"detail": detail}, status_code=404)

        return response

    @api.exception_handler(StageError)
    def stage_failed(request: Request, error: StageError) -> JSONResponse:
        """
        段階のアプリが答えられないときに 502 を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: StageError
            段階の誤り

        Returns
        ----------
        response: JSONResponse
            殻が決めた文 (段階の名前だけを入れる) の 502
        """
        name = STAGE_NAMES.get(error.stage, error.stage)
        response = JSONResponse(
            {
                "detail": f"{name}のアプリが答えられません. Mac の ML-Studio を"
                "起動し直してから, もう一度試してください"
            },
            status_code=502
        )

        return response

    def check_identifier(value: str, label: str) -> None:
        """
        経路の識別子の形を確かめ, 合わなければ段階を呼ばず 404 にする関数

        Parameters
        ----------
        value: str
            経路の識別子
        label: str
            404 の文に入れる名前 (問題, ジョブ, 一式)

        Returns
        ----------
        None
        """
        if not is_identifier(value):
            raise HTTPException(
                404, f"{label}が見つかりません. 一覧を読み直してください"
            )

    @api.get("/info")
    def info() -> dict[str, Any]:
        """
        殻の名前と版, API の版, Mac の名前, 今の時刻を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            name, version, api_version, versions, machine, now
        """
        body = {
            "name": title, "version": version, "api_version": API_VERSION,
            "versions": API_VERSIONS, "machine": socket.gethostname(),
            "now": datetime.now().astimezone().isoformat(timespec="seconds")
        }

        return body

    async def read_progress(
        stage: str, problem: str
    ) -> Optional[dict[str, Any]]:
        """
        段階の進みを読み, 読めない段階は None にする関数

        Parameters
        ----------
        stage: str
            段階の鍵
        problem: str
            問題の識別子

        Returns
        ----------
        progress: Optional[dict[str, Any]]
            段階の進み. 段階が落ちた, 遅い, 読めない場合は None
        """
        try:
            body = await stages.get(
                stage, "/progress", {"problem": problem}
            )
        except StageError:
            return None

        return pick_progress(body)

    @api.get("/problems")
    async def list_problems() -> dict[str, Any]:
        """
        問題ごとの識別子と名前と段階ごとの進みを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            items (id, name, progress (段階の鍵ごとの state, summary, back.
            読めない段階は null))
        """
        body = await stages.get("problem", "/problems")
        # 読めない問題 (broken) と形の違う識別子は載せない
        problems = [
            item for item in dicts(body)
            if is_identifier(item.get("id")) and not item.get("broken")
        ]
        keys = list(STAGE_NAMES)
        limit = asyncio.Semaphore(MAX_CONCURRENT)

        async def limited(key: str, problem: str) -> Optional[dict[str, Any]]:
            async with limit:
                return await read_progress(key, problem)

        results = await asyncio.gather(*(
            limited(key, item["id"])
            for item in problems for key in keys
        ))
        items = [
            {
                "id": item["id"], "name": text(item.get("name")) or "",
                "progress": dict(zip(
                    keys, results[index * len(keys):(index + 1) * len(keys)],
                    strict=True
                ))
            }
            for index, item in enumerate(problems)
        ]

        return {"items": items}

    @api.get("/problems/{problem}/training")
    async def get_training(problem: str) -> dict[str, Any]:
        """
        問題のジョブの並び (新しい順) を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            items (job, state, started_at, finished_at, epoch, elapsed_sec,
            remaining_sec)
        """
        check_identifier(problem, "問題")
        body = await stages.get("train", "/jobs")
        items = [
            picked for job in dicts(body)
            if job.get("problem_id") == problem
            and (picked := pick_job(job)) is not None
        ]

        return {"items": items}

    @api.get("/jobs/{job}/curve")
    async def get_curve(job: str) -> dict[str, Any]:
        """
        ジョブの実験の損失の曲線を返す関数

        Parameters
        ----------
        job: str
            ジョブの識別子

        Returns
        ----------
        body: dict[str, Any]
            x, monitor, series (name, points)
        """
        check_identifier(job, "ジョブ")
        try:
            info_body = await stages.get("train", f"/jobs/{job}")
        except StageError as error:
            if error.status == 404:
                raise HTTPException(
                    404, "ジョブが見つかりません. 一覧を読み直してください"
                ) from error
            raise
        info_body = info_body if isinstance(info_body, dict) else {}
        run = info_body.get("run")
        best = run.get("best") if isinstance(run, dict) else None
        monitor = text(best.get("monitor")) if isinstance(best, dict) else None
        curve: dict[str, Any] = {
            "x": "epoch", "monitor": monitor, "series": []
        }

        # 実験が無いか, 経路に使えない値なら, 段階を呼ばずに空の系列
        project, run_id = info_body.get("project_id"), info_body.get("run_id")
        parts = run_id.split("/") if isinstance(run_id, str) else []
        if (
            not is_identifier(project) or len(parts) != 3
            or not all(is_identifier(part) for part in parts)
        ):
            return curve
        try:
            history = await stages.get(
                "train", f"/projects/{project}/runs/{run_id}/history"
            )
        except StageError as error:
            if error.status == 404:
                return curve
            raise
        history = history if isinstance(history, dict) else {}
        rows = history.get("rows")
        rows = rows if isinstance(rows, list) else []
        columns = [*CURVE_COLUMNS, *([monitor] if monitor else [])]
        for name in dict.fromkeys(columns):
            points = [
                [row["epoch"], row[name]] for row in rows
                if isinstance(row, dict)
                and number(row.get("epoch")) is not None
                and number(row.get(name)) is not None
            ]
            known = isinstance(history.get("columns"), list) and (
                name in history["columns"]
            )
            if known:
                curve["series"].append({"name": name, "points": points})

        return curve

    async def read_bundles(problem: str) -> list[dict[str, Any]]:
        """
        推論の段階の一式のうち, 問題の一式を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        bundles: list[dict[str, Any]]
            問題の一式 (識別子が形に合う物だけ)
        """
        body = await stages.get("infer", "/bundles")
        bundles = [
            bundle for bundle in dicts(body)
            if is_identifier(bundle.get("id")) and belongs_to(bundle, problem)
        ]

        return bundles

    @api.get("/problems/{problem}/results")
    async def get_results(problem: str) -> dict[str, Any]:
        """
        問題の推論の結果の並び (新しい順) を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            items (id, bundle, created_at, brief)
        """
        check_identifier(problem, "問題")
        bundles = await read_bundles(problem)
        limit = asyncio.Semaphore(MAX_CONCURRENT)

        async def read_results(bundle: dict[str, Any]) -> Any:
            async with limit:
                try:
                    return await stages.get(
                        "infer", "/results", {"bundle": bundle["id"]}
                    )
                except StageError as error:
                    return error

        # 落ちた一式の結果だけを除く (全ての一式が落ちたときは 502)
        bodies = await asyncio.gather(
            *(read_results(bundle) for bundle in bundles)
        )
        failures = [b for b in bodies if isinstance(b, StageError)]
        if failures and len(failures) == len(bodies):
            raise failures[0]
        items = [
            {
                "id": result["id"],
                "bundle": text(bundle.get("name")) or "",
                "kind": bundle_kind(bundle),
                "created_at": text(result.get("created_at")),
                "brief": pick_brief(result.get("brief"))
            }
            for bundle, body in zip(bundles, bodies, strict=True)
            if not isinstance(body, StageError)
            for result in dicts(body) if is_identifier(result.get("id"))
        ]
        items.sort(key=lambda item: item["created_at"] or "", reverse=True)

        return {"items": items}

    @api.get("/problems/{problem}/photo-bundles")
    async def get_photo_bundles(problem: str) -> dict[str, Any]:
        """
        問題の一式のうち, 写真 1 枚を受け付ける一式を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            items (id, name, kind)
        """
        check_identifier(problem, "問題")
        bundles = await read_bundles(problem)
        items = [
            {
                "id": bundle["id"], "name": text(bundle.get("name")) or "",
                "kind": bundle_kind(bundle)
            }
            for bundle in bundles if bundle.get("accepts_photo") is True
        ]

        return {"items": items}

    return api
