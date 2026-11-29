import io
import ipaddress
import os
import re
import secrets
import socket
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, Optional
from urllib.parse import quote, urlencode

import segno
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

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


def create_mobile_api(title: str, version: str) -> FastAPI:
    """
    スマホ用の版付きの API を作る関数

    トークンの確かめは殻の check_token が行うので, ここでは持たない

    Parameters
    ----------
    title: str
        殻の名前
    version: str
        殻の版

    Returns
    ----------
    api: FastAPI
        /api/mobile/v1 に載せる API
    """
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.exception_handler(404)
    def not_found(request: Request, error: Exception) -> JSONResponse:
        """
        スマホ用の API の合わない経路に利用者向けの文で 404 を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: Exception
            経路が無い誤り

        Returns
        ----------
        response: JSONResponse
            殻が決めた文の 404
        """
        response = JSONResponse(
            {"detail": "スマホ用の API が見つかりません"}, status_code=404
        )

        return response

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

    return api
