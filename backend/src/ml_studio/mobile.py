import asyncio
import io
import ipaddress
import json
import logging
import math
import os
import re
import secrets
import shutil
import socket
import stat
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional, cast
from urllib.parse import quote, urlencode

import segno
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message

from ml_studio.chosen import chosen_list, chosen_words
from ml_studio.names import (
    WARNING_NONE,
    WARNING_NOT_FINITE,
    WARNING_STALLED,
    job_state_name,
    kind_name,
    screen_names,
)
from ml_studio.settings import get_data_dir
from ml_studio.stages import (
    MAX_CONCURRENT,
    STAGE_NAMES,
    STAGE_TIMEOUT,
    StageClient,
    StageError,
    belongs_to,
    bundle_kind,
    dicts,
    is_identifier,
    number,
    part_name,
    part_names,
    pick_brief,
    pick_experiment_verdict,
    read_bundle_parts,
    read_bundles,
    read_problem_items,
    read_results,
    result_item,
    run_api_path,
    text,
)

LOGGER = logging.getLogger(__name__)

# スマホ用の API の頭と, この API の版と, ML-Studio が持つ API の版の並び
MOBILE_PREFIX = "/api/mobile/v1"
API_VERSION = 1
API_VERSIONS = [1]

# スマホ用のトークンの環境変数と, 決めた値に求める長さ
MOBILE_TOKEN_ENV = "ML_STUDIO_MOBILE_TOKEN"
MOBILE_TOKEN_MIN = 24

# --mobile で待ち受けてよい Tailscale のネットワークの範囲
TAILSCALE_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")

# 試験の起動だけで --mobile の待ち受けに許す, 手元の Mac の中だけのアドレスと,
# それを許す環境変数 (値は 1 だけ). 同じ Mac の中のエミュレータだけが届くので,
# 他の端末には見えない
E2E_LOOPBACK_ENV = "ML_STUDIO_E2E_LOOPBACK"
E2E_LOOPBACK_HOST = "127.0.0.1"

# --mobile-host の名前の形 (先頭と末尾が英数字で, 中に - を含めてよい区切り
# を . でつなぎ, .ts.net で終わる. ML-Mobile が平文の HTTP を *.ts.net に
# だけ許すため)
MOBILE_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
MOBILE_HOST_PATTERN = re.compile(
    rf"{MOBILE_LABEL}(\.{MOBILE_LABEL})*\.ts\.net"
)

# ML-Mobile とつなぐ中身の頭と, その形の版
CONNECT_PREFIX = "mlstudio://connect"
CONNECT_VERSION = "2"

# 接続コードの交換のエンドポイント (トークン無しで呼べる唯一のエンドポイント),
# 接続コードの有効な秒数と乱数のバイト数
PAIR_PATH = MOBILE_PREFIX + "/pair"
CODE_SECONDS = 300.0
CODE_BYTES = 12

# スマホの名前の長さの上限 (字), 名前が無いときの名前, 固定のトークンの名前
DEVICE_NAME_MAX = 40
DEVICE_NAME_DEFAULT = "名前の無いスマホ"
FIXED_DEVICE_NAME = "固定のトークン (手で決めた値)"

# つないでおけるスマホの台数の上限
MAX_DEVICES = 32

# 接続コードの交換の体の上限 (バイト)
MAX_PAIR_BYTES = 1024

# QR コードの色 (端末の明暗の設定に寄らず, 明るい点を白, 暗い点を黒で描く)
QR_COLOR = "\033[97;40m"
QR_RESET = "\033[0m"

# トークンの失敗を数える秒数と回数の上限, 止める秒数, 数える送り元の上限
FAILURE_WINDOW = 60.0
FAILURE_LIMIT = 10
BLOCK_SECONDS = 60.0
MAX_SOURCES = 1024


# 同じ設定でのやり直し (POST) に許す秒数 (学習・評価の段階は起動の前に
# config を確認するため)
RERUN_TIMEOUT = 120.0

# 学習・評価の段階が同時に動かせる学習の上限に達したときの 409 の文の頭
# (rerun だけ, この形で 200 字以内の 1 行なら文をそのままスマホに返す)
LIMIT_DETAIL = re.compile(r"同時に動かせる学習は \d+ 本までです。")
LIMIT_DETAIL_MAX = 200

# 写真の体の量の上限 (バイト), 画素の上限, 一時の置き場の名前
MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 40_000_000

# 写真のエンドポイントが同時に処理する枚数の上限
MAX_PHOTOS = 3
PHOTO_DIR_NAME = "mobile-photos"

# 写真の頭の印と, 決めた拡張子
JPEG_SIGNATURE = b"\xff\xd8\xff"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# 結果の一覧で返す件数の上限 (ML-Mobile は応答の本文を 64 KiB までしか
# 読まないため)
MAX_RESULTS = 50

# 新しい結果をまとめて返すときの now を, 今の時刻から引く秒数 (推論の段階は
# created_at を結果を作った時点で付け, 一覧に載るのはその後になるため)
RECENT_SETTLE_SEC = 5

# 新しい結果をまとめて返すときに, 全ての推論パッケージの結果を待つ秒数の上限
RECENT_TIMEOUT_SEC = 10.0

# 動いている学習の一覧で返す件数の上限 (ML-Mobile が本文を 64 KiB までしか
# 読まないため. 1 件は問題の名前 80 字 (日本語で 240 バイト) とジョブの識別子
# 128 字でも約 550 バイトで, 50 件は約 27 KB)
MAX_RUNNING = 50

# 動いている学習とみなすジョブの状態
RUNNING_STATES = frozenset({"running", "finishing"})

# 最良のエポックより後に検証を何回重ねたら, 検証の loss が下がらないと
# みなすか (ML-Found の Early Stopping の patience の既定値に合わせた 10 回)
STALL_CHECKS = 10

# 1 回のリクエストで指標の推移を取得する, 動いている学習の数の上限
# (負荷を問題の数に比例させないため. 新しい順に数え, 超えた分は none)
MAX_WARNING_JOBS = 10

# 警告のための指標の推移の取得全体の制限時間 (秒). 超えた分は none
WARNING_TIMEOUT = 4.0

# 警告の判定結果をキャッシュする秒数と件数の上限 (件数が超えたら古いものから捨てる)
WARNING_CACHE_SEC = 30.0
MAX_WARNING_CACHE = 100


# 動いていないジョブの状態 (中断を頼めない)
STOPPED_STATES = {"completed", "stopped", "failed"}

# 学習を止める操作の 409 の理由 (ML-Mobile が文を選び分けるため)
STOP_ENDED = "ended"
STOP_FINISHING = "finishing"
STOP_REFUSED = "refused"


class StopConflict(Exception):
    """
    学習を止める操作の 409 を, 理由を付けて返すための例外のクラス

    Attributes
    ----------
    detail: str
        画面に出す文
    reason: str
        理由 (ended, finishing, refused のどれか)
    """

    def __init__(self, detail: str, reason: str) -> None:
        """
        文と理由を持つ関数

        Parameters
        ----------
        detail: str
            画面に出す文
        reason: str
            理由 (ended, finishing, refused のどれか)

        Returns
        ----------
        None
        """
        super().__init__(detail)
        self.detail = detail
        self.reason = reason


# ジョブの曲線に出す列
CURVE_COLUMNS = ["train/loss", "valid/loss"]


# 早期終了で見ていた指標の名前は, この字数までにする. 超えたら切って「…」を
# 付ける
MAX_MONITOR_CHARS = 100


# 結果の詳細で, 結論の 1 文, 補足, 理由の箇条 1 つに許す字数
MAX_HEADLINE_CHARS = 200

# 理由の箇条の数の上限. 数は推論の段階が断りの箇条を残して決めるので,
# ふだんは切らない. 12 は, 推論の段階が想定より多く返したときに本文が
# 大きくならないための備え
MAX_POINTS = 12

# 結果の詳細にある測った数の項目の上限 (推論の段階は判定に使った数と
# 学習のときの評価の 2 つまでを返す. 余裕を見て 3 つ)
MAX_MEASURES = 3

# 測った数の役割 (判定に使った数と, それ以外)
MEASURE_ROLES = ("basis", "other")


# 選ばれた行の一覧の 1 回に返す行の数 (省いたとき) と上限 (50 行で題が
# 200 字ずつでも, ML-Mobile の本文の上限の 64 KiB に収まる)
CHOSEN_PAGE = 30
MAX_CHOSEN_ROWS = 50


# 写真の応答の赤の判定の text (数を入れた 1 文. 文にクラス名が入るため
# 長くなりうる) の字数の上限. 超えたら切って「…」を付ける
MAX_VERDICT_TEXT_CHARS = 400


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


def get_mobile_token(token: str, value: Optional[str] = None) -> Optional[str]:
    """
    決めたスマホ用のトークン (固定のトークン) を読む関数

    決めなければ None (スマホごとのトークンは接続コードの交換のたびに作る)

    Parameters
    ----------
    token: str
        ML-Studio の画面のトークン (同じ値を断るため)
    value: Optional[str] = None
        指定されたトークン, None の場合は環境変数かランダムに作成

    Returns
    ----------
    mobile_token: Optional[str]
        決めたトークン, 決めていない場合は None

    Raises
    ----------
    ValueError
        決めた値が 24 文字より短い, 表示できる ASCII 文字 (空白を除く)
        だけでない, ML-Studio の画面のトークンと同じ場合
    """
    given = value or os.environ.get(MOBILE_TOKEN_ENV)
    if not given:
        return None

    # 決めた値の長さと文字と, ML-Studio の画面のトークンとの重なり
    if len(given) < MOBILE_TOKEN_MIN:
        raise ValueError(
            f"{MOBILE_TOKEN_ENV} が {len(given)} 文字で短すぎます。"
            f"{MOBILE_TOKEN_MIN} 文字以上にしてください。"
        )
    if not all("!" <= char <= "~" for char in given):
        raise ValueError(
            f"{MOBILE_TOKEN_ENV} に使えない文字があります。表示できる"
            "ASCII 文字 (空白を除く) だけを使ってください。"
        )
    if secrets.compare_digest(given.encode(), token.encode()):
        raise ValueError(
            f"{MOBILE_TOKEN_ENV} が ML-Studio の画面のトークンと同じです。"
            "別の値にしてください。"
        )
    mobile_token = given

    return mobile_token


def check_shell_token(token: str) -> None:
    """
    --mobile の起動で ML-Studio の画面のトークンの長さを確かめる関数

    Parameters
    ----------
    token: str
        ML-Studio の画面のトークン

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        24 文字より短い場合 (--mobile では /api/auth が tailnet に出るため)
    """
    if len(token) < MOBILE_TOKEN_MIN:
        raise ValueError(
            f"ML_STUDIO_TOKEN が {len(token)} 文字で短すぎます。--mobile では "
            f"{MOBILE_TOKEN_MIN} 文字以上にしてください。"
        )


def is_e2e_loopback(host: str) -> bool:
    """
    試験の起動で許した, 手元の Mac の中だけの待ち受けかを調べる関数

    環境変数 ML_STUDIO_E2E_LOOPBACK が 1 で, かつ --host が 127.0.0.1 の
    2 つが揃ったときだけ True (どちらか 1 つでは許さない. 127.0.0.1 は同じ
    Mac の中からしか届かないので, 他の端末には見えない)

    Parameters
    ----------
    host: str
        --host の値

    Returns
    ----------
    allowed: bool
        試験の起動として許す場合は True
    """
    allowed = (
        os.environ.get(E2E_LOOPBACK_ENV) == "1" and host == E2E_LOOPBACK_HOST
    )

    return allowed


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
        他の端末から見えないようにするため). ただし試験の起動
        (is_e2e_loopback) では 127.0.0.1 も通す
    """
    if is_e2e_loopback(host):
        return
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        address = None
    if address is None or address not in TAILSCALE_NETWORK:
        raise ValueError(
            f"--host の {host} は Tailscale の IP ({TAILSCALE_NETWORK} の中) "
            "ではありません。--mobile では --host にこの Mac の Tailscale の "
            "IP (メニューバーの Tailscale で見られます) を渡してください。"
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
            f"--mobile-host の {name} は MagicDNS の名前の形ではありません。"
            "この Mac の MagicDNS の名前 (英数字と - と . だけで、.ts.net で"
            "終わる名前) を渡してください。"
        )


def connect_uri(mobile_host: str, port: int, code: str) -> str:
    """
    ML-Mobile とつなぐ QR コードの中身を作る関数

    Parameters
    ----------
    mobile_host: str
        --mobile-host の名前 (MagicDNS の名前)
    port: int
        待ち受けるポート
    code: str
        一度きりの接続コード

    Returns
    ----------
    uri: str
        mlstudio://connect?v=2&url=<ML-Studio の URL>&code=<接続コード>
        (値は URL の形に符号化)
    """
    query = urlencode(
        {
            "v": CONNECT_VERSION,
            "url": f"http://{mobile_host}:{port}",
            "code": code,
        },
        quote_via=quote,
        safe="",
    )
    uri = f"{CONNECT_PREFIX}?{query}"

    return uri


def connect_text(mobile_host: Optional[str], port: int, code: str) -> str:
    """
    --mobile の起動で端末に出す, ML-Mobile とつなぐ文を作る関数

    Parameters
    ----------
    mobile_host: Optional[str]
        --mobile-host の名前, None の場合は QR コードを出さない
    port: int
        待ち受けるポート
    code: str
        一度きりの接続コード

    Returns
    ----------
    text: str
        QR コードと同じ中身の文, --mobile-host が無い場合は通知の文
    """
    if mobile_host is None:
        text = (
            "警告: --mobile-host が無いので、ML-Mobile とつなぐ QR コードを"
            "出しません。この Mac の MagicDNS の名前 (メニューバーの "
            "Tailscale で見られます) を --mobile-host で渡してください。"
        )
        return text

    # 端末の文字の QR コード (上下の半分の点の文字) と同じ中身の文
    uri = connect_uri(mobile_host, port, code)
    drawn = io.StringIO()
    segno.make_qr(uri, error="m").terminal(out=drawn, compact=True)
    rows = [line for line in drawn.getvalue().splitlines() if line]

    # 点の行の数が奇数で暗い点で埋まる最後の行の下の半分の, 明るい点への
    # 置き換え (最後の行の上の半分は余白なので, 下の余白を 4 点以上にする)
    rows[-1] = rows[-1].replace("\u2580", "\u2588")
    lines = [f"{QR_COLOR}{row}{QR_RESET}" for row in rows]
    text = "\n".join(
        [
            "ML-Mobile で次の QR コードを読んでください。",
            *lines,
            f"ML-Mobile とつなぐ: {uri}",
            f"この接続コードは {int(CODE_SECONDS // 60)} 分間、1 回だけ使えます。"
            "期限が切れたら Enter を押すと新しい QR コードを出します。",
        ]
    )

    return text


# 失敗の多い送り元に返す文 (トークンと接続コードの失敗で同じ)
TOO_MANY_FAILURES = (
    "失敗が続いたので、このスマホからのリクエストを 60 秒止めています。"
    "60 秒待ってからやり直してください。"
)


# 送り元ごとにトークンの失敗を数え, 多すぎる送り元を止めるクラス
# (FAILURE_WINDOW 秒の間に FAILURE_LIMIT 回を超えて失敗した送り元を, その後の
# BLOCK_SECONDS 秒の間止める. 数える送り元は MAX_SOURCES までで, 超える
# ときは古いものを消す. 手元のプロセスの記憶を食い潰さないため)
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
            moment
            for moment in self.failures.get(source, [])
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
            source: times
            for source, times in self.failures.items()
            if now - times[-1] < FAILURE_WINDOW
        }
        self.blocked = {
            source: until
            for source, until in self.blocked.items()
            if until > now
        }

        # 新しい送り元の空きの分の, 最後の失敗の古い送り元の削除と, 止め
        # だけで埋まっている場合の終わりの近い止めの削除
        excess = len(self.failures) + len(self.blocked) - MAX_SOURCES + 1
        oldest = sorted(self.failures, key=lambda key: self.failures[key][-1])
        for source in oldest[: max(excess, 0)]:
            del self.failures[source]
        excess -= len(oldest)
        ending = sorted(self.blocked, key=lambda key: self.blocked[key])
        for source in ending[: max(excess, 0)]:
            del self.blocked[source]


# つないでいるスマホ 1 台の記録 (トークンの値を持つ. 一覧に出す値は
# id, 名前, 交換と最後に使った時刻, 固定かどうかで, トークンは含めない)
class Device:
    def __init__(
        self,
        device_id: str,
        name: str,
        token: str,
        paired_at: str,
        fixed: bool = False,
    ):
        self.id = device_id
        self.name = name
        self.token = token
        self.paired_at = paired_at
        self.last_used_at: Optional[str] = None
        self.fixed = fixed


def clean_device_name(value: object) -> str:
    """
    スマホの名前を, 長さと文字を決めた形にする関数

    文字以外の値と空の名前は既定の名前にし, 制御文字は除いて
    DEVICE_NAME_MAX 字までに切る (名前が理由で交換を失敗させないため)

    Parameters
    ----------
    value: object
        交換の体の name の値

    Returns
    ----------
    name: str
        一覧に出す名前
    """
    text = value if isinstance(value, str) else ""
    text = "".join(char for char in text if char.isprintable())
    name = text.strip()[:DEVICE_NAME_MAX].strip() or DEVICE_NAME_DEFAULT

    return name


def local_now() -> str:
    """
    今の時刻を時差付きの ISO 8601 (秒まで) で返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    now: str
        今の時刻
    """
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    return now


# つないでいるスマホとそのトークンを起動中だけ持つクラス
# (ファイルに残さず, トークンの比べは全ての台に対する定数時間の比べ)
class DeviceRegistry:
    def __init__(
        self,
        fixed_token: Optional[str] = None,
        now: Callable[[], str] = local_now,
    ):
        # 時刻の取り方, スマホの記録 (id から 1 台), その鍵, 固定のトークンの 1 台
        self.now = now
        self.devices: dict[str, Device] = {}
        self.lock = threading.Lock()
        if fixed_token is not None:
            self.devices["fixed"] = Device(
                "fixed", FIXED_DEVICE_NAME, fixed_token, self.now(), True
            )

    def add(self, name: str) -> str:
        """
        新しいスマホのトークンを作って足す関数

        Parameters
        ----------
        name: str
            スマホの名前 (clean_device_name を通したもの)

        Returns
        ----------
        token: str
            そのスマホだけのトークン
        """
        token = secrets.token_urlsafe(24)
        with self.lock:
            device_id = secrets.token_hex(4)
            while device_id in self.devices:
                device_id = secrets.token_hex(4)
            self.devices[device_id] = Device(
                device_id, name, token, self.now()
            )

        return token

    def authenticate(self, given: str) -> Optional[str]:
        """
        送られたトークンが, つないでいるスマホのどれかと合うかを調べる関数

        合えば最後に使った時刻を更新する. 全ての台と比べ, 合った台で
        止めない (どの台と合うかを時間で推測されないため)

        Parameters
        ----------
        given: str
            ヘッダーのトークン

        Returns
        ----------
        device_id: Optional[str]
            合ったスマホの id, 合わなければ None
        """
        wanted = given.encode("utf-8", "surrogatepass")
        found: Optional[Device] = None
        with self.lock:
            for device in self.devices.values():
                if secrets.compare_digest(wanted, device.token.encode()):
                    found = device
            if found is not None:
                found.last_used_at = self.now()

        device_id = None if found is None else found.id

        return device_id

    def is_full(self) -> bool:
        """
        つないでいる台数が上限 MAX_DEVICES に着いているかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        full: bool
            上限に着いている場合は True
        """
        with self.lock:
            full = len(self.devices) >= MAX_DEVICES

        return full

    def listing(self) -> list[dict[str, Any]]:
        """
        つないでいるスマホの一覧を返す関数 (トークンは含めない)

        Parameters
        ----------
        None

        Returns
        ----------
        items: list[dict[str, Any]]
            交換が新しい順の, id, name, paired_at, last_used_at (まだ
            使っていなければ None), fixed
        """
        with self.lock:
            devices = list(self.devices.values())
        items = [
            {
                "id": device.id,
                "name": device.name,
                "paired_at": device.paired_at,
                "last_used_at": device.last_used_at,
                "fixed": device.fixed,
            }
            for device in reversed(devices)
        ]

        return items

    def detach(self, device_id: str) -> bool:
        """
        スマホを切り離す (そのトークンを以後使えなくする) 関数

        Parameters
        ----------
        device_id: str
            スマホの id

        Returns
        ----------
        found: bool
            切り離した場合は True, そのスマホが無い場合は False
        """
        with self.lock:
            found = self.devices.pop(device_id, None) is not None

        return found


# つないでいる台数が上限で交換できないことを表すエラー
class DevicesFull(Exception):
    pass


# 一度きりの接続コードを持ち, スマホごとのトークンと交換するクラス
# (コードは 1 つだけで, 作り直すと前のコードは無効. 交換の失敗は
# トークンの失敗と同じ FailureLimiter に数え, 手元のプロセスの記憶だけに持つ)
class PairingCodes:
    def __init__(
        self,
        devices: DeviceRegistry,
        limiter: FailureLimiter,
        clock: Callable[[], float] = time.monotonic,
        lifetime: float = CODE_SECONDS,
    ):
        # スマホの記録, 失敗を数えるもの, 今の時刻 (秒) を返す処理,
        # コードの有効な秒数, 今のコードとその期限の時刻
        self.devices = devices
        self.limiter = limiter
        self.clock = clock
        self.lifetime = lifetime
        self.code: Optional[str] = None
        self.expires = 0.0
        self.lock = threading.Lock()

    def issue(self) -> str:
        """
        新しい接続コードを作る関数 (前のコードは使えなくなる)

        Parameters
        ----------
        None

        Returns
        ----------
        code: str
            URL に使える文字の接続コード
        """
        code = secrets.token_urlsafe(CODE_BYTES)
        with self.lock:
            self.code = code
            self.expires = self.clock() + self.lifetime

        return code

    def exchange(
        self, source: str, given: str, name: object = None
    ) -> Optional[str]:
        """
        接続コードを, そのスマホだけのトークンと交換する関数

        合ったコードは 1 回で消える. 期限が切れたコードは消し, 合わない
        コードと期限切れと使い済みは送り元の失敗に数える

        Parameters
        ----------
        source: str
            送り元のアドレス
        given: str
            送られた接続コード
        name: object = None
            送られたスマホの名前 (clean_device_name で整える)

        Returns
        ----------
        token: Optional[str]
            新しいスマホ用のトークン, 交換できなかった場合は None

        Raises
        ----------
        DevicesFull
            合うコードだが台数が上限の場合 (コードは消さず, 失敗に数えない)
        """
        matched = False
        # 符号化できない文字 (単独のサロゲート) も例外にせず, 合わない値にする
        wanted = given.encode("utf-8", "surrogatepass")
        with self.lock:
            code = self.code
            if code is not None and self.clock() >= self.expires:
                self.code = code = None
            # 定数時間の比べ (コードが無い場合も同じ比べで時間を揃える)
            same = secrets.compare_digest(wanted, (code or "").encode())
            if code is not None and same:
                if self.devices.is_full():
                    raise DevicesFull
                self.code = None
                matched = True
        if not matched:
            self.limiter.fail(source)
            return None
        token = self.devices.add(clean_device_name(name))

        return token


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
        job, state, state_name (状態の名前), started_at, finished_at, epoch,
        elapsed_sec, remaining_sec, may_stop_early (早期終了で予定より早く終わりうるか),
        remaining_after (残りの秒がいつ出るか), part (段に分けた問題の段の
        名前か None), early_stop (早期終了の値か None). 識別子が形に合わな
        ければ None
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
            "total": number(progress.get("total_epochs")),
        }
        elapsed = number(progress.get("elapsed_sec"))
    elif isinstance(run, dict):
        epoch = {
            "current": number(run.get("epochs")),
            "total": number(run.get("planned_epochs")),
        }
    if elapsed is None and isinstance(run, dict):
        elapsed = number(run.get("duration_sec"))
    state = text(job.get("state")) or "unknown"
    item = {
        "job": job["id"],
        "state": state,
        # 状態の名前 (ML-Dashboard の job_state_names. スマホは名前を持たない)
        "state_name": job_state_name(state),
        "started_at": text(job.get("created_at")),
        "finished_at": text(job.get("finished_at")),
        "epoch": epoch,
        "elapsed_sec": elapsed,
        "remaining_sec": number(job.get("remaining_sec")),
        # 真のとき, スマホは残りの秒を上限 (長くて) として出す. 前の
        # ML-Dashboard は返さないので偽
        "may_stop_early": job.get("may_stop_early") is True,
        # 残りの秒がまだ無いときに, いつ出るか (epoch か valid. 他は None)
        "remaining_after": remaining_after(job.get("remaining_after")),
        "part": part_name(job.get("part")),
        "early_stop": pick_early_stop(run),
    }

    return item


def remaining_after(value: Any) -> Optional[str]:
    """
    残りの秒がいつ出るかを, 知っている値だけに絞る関数

    Parameters
    ----------
    value: Any
        JobInfo の remaining_after

    Returns
    ----------
    after: Optional[str]
        epoch (最初のエポックの後) か valid (最初の検証の後). 他は None
    """
    after = value if value in ("epoch", "valid") else None

    return after


def pick_early_stop(run: Any) -> Optional[dict[str, Any]]:
    """
    実験が早期終了で止まっていれば, 止めたエポックと見ていた指標を返す関数

    Parameters
    ----------
    run: Any
        学習・評価の段階のジョブの実験 (run)

    Returns
    ----------
    stop: Optional[dict[str, Any]]
        epoch, best_epoch, monitor, mode. 早期終了で止まっていなければ None
    """
    if not isinstance(run, dict):
        return None
    epoch = run.get("early_stopped_epoch")
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 1:
        return None
    best = run.get("best")
    best = best if isinstance(best, dict) else {}
    best_epoch = best.get("epoch")
    mode = best.get("mode")
    stop = {
        "epoch": epoch,
        "best_epoch": (
            best_epoch
            if isinstance(best_epoch, int)
            and not isinstance(best_epoch, bool)
            and best_epoch >= 1
            else None
        ),
        "monitor": short_text(best.get("monitor"), MAX_MONITOR_CHARS),
        "mode": mode if mode in ("min", "max") else None,
    }

    return stop


def finite(value: Any) -> bool:
    """
    有限の数かどうかを返す関数 (None, 文字列, NaN, 無限大は偽)

    Parameters
    ----------
    value: Any
        調べる値

    Returns
    ----------
    result: bool
        有限の数なら真
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        result = math.isfinite(value)
    except (OverflowError, ValueError):
        # float に直せない巨大な整数
        result = False

    return result


def keeps_last_epoch(run: Any) -> bool:
    """
    最良のエポックを選ばず, 最後のエポックのモデルを残す実験かを返す関数

    学習・評価の段階は, 最良のエポックを選ばない設定 (select_best: false) の
    実験の best を null で返す. 選ぶ設定なら, 検証を 1 度でもすれば値が入る

    Parameters
    ----------
    run: Any
        学習・評価の段階のジョブの実験 (run)

    Returns
    ----------
    kept: bool
        最後のエポックを残すなら真 (実験がまだ無ければ偽)
    """
    kept = isinstance(run, dict) and "best" in run and run["best"] is None

    return kept


def judge_warning(history: Any, last_kept: bool = False) -> str:
    """
    指標の推移から, 学習の警告を決める関数

    学習・評価の段階は NaN と無限大を null で返すので, null を NaN か
    無限大とみなす. ただしキーのない行は判定しない (学習中の推移はログから
    作るので, 最新の行にキーがないことがある). valid/loss の null は,
    毎エポック検証している実験 (エポックが連続する 2 行で両方とも有限の値)
    でだけ NaN か無限大とみなす. 検証の間隔が空く実験では, 検証しない
    エポックが null になるため

    Parameters
    ----------
    history: Any
        学習・評価の段階が返す history (columns と rows)
    last_kept: bool = False
        最後のエポックのモデルを残す実験か

    Returns
    ----------
    warning: str
        loss_not_finite, loss_stalled, none のどれか
    """
    if not isinstance(history, dict):
        return WARNING_NONE
    body = history.get("rows")
    # エポックごとの最後の行 (再開で重なる場合) をエポックの順に並べる
    by_epoch: dict[float, dict[str, Any]] = {}
    for row in body if isinstance(body, list) else []:
        if isinstance(row, dict) and finite(row.get("epoch")):
            by_epoch[row["epoch"]] = row
    rows = [by_epoch[epoch] for epoch in sorted(by_epoch)]
    if not rows:
        return WARNING_NONE
    latest = rows[-1]

    # loss が NaN か無限大
    if "train/loss" in latest and not finite(latest["train/loss"]):
        return WARNING_NOT_FINITE
    if "valid/loss" in latest and not finite(latest["valid/loss"]):
        earlier = rows[:-1]
        every_epoch = any(
            finite(before.get("valid/loss"))
            and finite(after.get("valid/loss"))
            and after["epoch"] - before["epoch"] == 1
            for before, after in zip(earlier, earlier[1:], strict=False)
        )
        if every_epoch:
            return WARNING_NOT_FINITE

    # 検証の loss が最良の値より下がらないまま, 検証を重ねた. 最後のエポックを残す
    # 実験 (最適化や, 引き直す乱数で値の揺れる loss など) では, 1 度だけ低かった
    # 値を下回らないことが普通にあり, 途中で止める理由にならないので出さない
    if last_kept:
        return WARNING_NONE
    points = [
        (row["epoch"], row["valid/loss"])
        for row in rows
        if finite(row.get("valid/loss"))
    ]
    if points:
        best_epoch = min(points, key=lambda point: (point[1], point[0]))[0]
        after_best = [point for point in points if point[0] > best_epoch]
        if len(after_best) >= STALL_CHECKS:
            return WARNING_STALLED

    return WARNING_NONE


def parse_time(value: Any) -> Optional[datetime]:
    """
    時差付きの ISO 8601 の時刻を読む関数

    Parameters
    ----------
    value: Any
        時刻の文字

    Returns
    ----------
    moment: Optional[datetime]
        時刻. 文字でない, 形が違う, 時差が無い場合は None
    """
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None or moment.utcoffset() is None:
        return None

    return moment


def short_text(value: Any, limit: int) -> Optional[str]:
    """
    空でない文字だけを, 字数の上限で切って返す関数

    Parameters
    ----------
    value: Any
        段階が返した値
    limit: int
        字数の上限. 超えたら切って「…」を付ける

    Returns
    ----------
    result: Optional[str]
        文字. 文字でないか空なら None
    """
    if not isinstance(value, str) or not value:
        return None
    result = value if len(value) <= limit else value[: limit - 1] + "…"

    return result


def small_int(value: str) -> Optional[int]:
    """
    0 以上の整数の文字を数にする関数

    Parameters
    ----------
    value: str
        文字

    Returns
    ----------
    number: Optional[int]
        数. 0 から 9 の数字だけの 9 桁までの文字でなければ None
    """
    if re.fullmatch(r"[0-9]{1,9}", value) is None:
        return None
    number = int(value)

    return number


def pick_measures(measures: Any) -> list[dict[str, str]]:
    """
    結果の要約の測った数 (何件のどのデータで測ったか) を, 形のそろった
    項目だけを返す関数

    Parameters
    ----------
    measures: Any
        推論の段階の brief の measures ({text, role} の並び)

    Returns
    ----------
    picked: list[dict[str, str]]
        text (200 字まで) と role (basis か other) の並び (3 つまで).
        文字でない text, 知らない role の項目は除く. 並びでなければ空
    """
    picked: list[dict[str, str]] = []
    for item in measures if isinstance(measures, list) else []:
        if not isinstance(item, dict):
            continue
        text = short_text(item.get("text"), MAX_HEADLINE_CHARS)
        role = item.get("role")
        if text is None or role not in MEASURE_ROLES:
            continue
        picked.append({"text": text, "role": str(role)})

    return picked[:MAX_MEASURES]


def pick_brief_detail(brief: Any) -> Optional[dict[str, Any]]:
    """
    結果の要約を, 結果の詳細の項目 (一覧の項目と結論と理由の箇条) に
    組み直す関数

    Parameters
    ----------
    brief: Any
        推論の段階の結果の brief

    Returns
    ----------
    picked: Optional[dict[str, Any]]
        decided, verdict, reason, next, headline, headline_note, points,
        answer_check, measures.
        一覧の 4 つがそろわなければ None (pick_brief と同じ)
    """
    base = pick_brief(brief)
    if base is None or not isinstance(brief, dict):
        return None
    points = brief.get("points")
    picked: dict[str, Any] = {
        **base,
        "headline": short_text(brief.get("headline"), MAX_HEADLINE_CHARS),
        "headline_note": short_text(
            brief.get("headline_note"), MAX_HEADLINE_CHARS
        ),
        "points": [
            point
            for item in (points if isinstance(points, list) else [])
            if (point := short_text(item, MAX_HEADLINE_CHARS)) is not None
        ][:MAX_POINTS],
        "answer_check": short_text(
            brief.get("answer_check"), MAX_VERDICT_TEXT_CHARS
        ),
        "measures": pick_measures(brief.get("measures")),
    }

    return picked


def default_photo_dir() -> Path:
    """
    スマホの写真の一時の置き場を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    path: Path
        ML_STUDIO_HOME の下の mobile-photos. 無ければ
        ~/.ml-studio/mobile-photos
    """
    path = get_data_dir() / PHOTO_DIR_NAME

    return path


def clean_photo_dir(directory: Path) -> None:
    """
    一時の置き場の中の残りを消す関数 (リンクをたどらない)

    Parameters
    ----------
    directory: Path
        一時の置き場

    Returns
    ----------
    None
    """
    # 置き場自体がリンクか無ければ何もしない (リンクの先を消さないため)
    try:
        if not stat.S_ISDIR(os.lstat(directory).st_mode):
            return
        entries = list(os.scandir(directory))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path, ignore_errors=True)
            else:
                os.unlink(entry.path)
        except OSError:
            LOGGER.warning("一時の写真を消せません: %s", entry.name)


def photo_kind(data: bytes) -> Optional[str]:
    """
    写真の種類を中身の頭の印だけで決める関数

    Parameters
    ----------
    data: bytes
        写真の中身

    Returns
    ----------
    extension: Optional[str]
        .jpg か .png, 他は None
    """
    extension = None
    if data.startswith(JPEG_SIGNATURE):
        extension = ".jpg"
    elif data.startswith(PNG_SIGNATURE):
        extension = ".png"

    return extension


def photo_size(data: bytes, extension: str) -> Optional[tuple[int, int]]:
    """
    写真の幅と高さを頭から読む関数 (画像を開かない)

    Parameters
    ----------
    data: bytes
        写真の中身
    extension: str
        .jpg か .png

    Returns
    ----------
    size: Optional[tuple[int, int]]
        幅と高さ, 読めなければ None
    """
    if extension == ".png":
        # 頭の印の後が IHDR (幅と高さは 4 バイトずつ)
        if len(data) < 24 or data[12:16] != b"IHDR":
            return None
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return (width, height)

    # JPEG は区切りをたどって SOF (C4, C8, CC を除く C0 から CF) を探す
    index = 2
    while index + 4 <= len(data):
        if data[index] != 0xFF:
            return None
        marker = data[index + 1]
        if marker == 0xFF:
            index += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            index += 2
            continue
        if marker in (0xD9, 0xDA):
            return None
        length = int.from_bytes(data[index + 2 : index + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if index + 9 > len(data):
                return None
            height = int.from_bytes(data[index + 5 : index + 7], "big")
            width = int.from_bytes(data[index + 7 : index + 9], "big")
            return (width, height)
        if length < 2:
            return None
        index += 2 + length

    return None


async def read_limited_body(request: Request) -> bytes:
    """
    体を上限まで読む関数 (multipart を解く前に量で止める)

    Parameters
    ----------
    request: Request
        リクエスト

    Returns
    ----------
    body: bytes
        体の全て

    Raises
    ----------
    HTTPException
        Content-Length か読んだ量が上限を超える場合は 413
    """
    too_big = HTTPException(
        413,
        "写真が大きすぎます (10 MB まで)。写真を縮めてから、もう一度送って"
        "ください。",
    )
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_PHOTO_BYTES:
        raise too_big
    chunks: list[bytes] = []
    total = 0
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_PHOTO_BYTES:
                raise too_big
            chunks.append(chunk)
    except ClientDisconnect as error:
        raise HTTPException(
            400,
            "写真の送信が途中で切れました。電波の状態を確認して、もう一度送って"
            "ください。",
        ) from error

    return b"".join(chunks)


async def read_pair_body(request: Request) -> tuple[str, object]:
    """
    接続コードの交換の体から code と name を取り出す関数

    Parameters
    ----------
    request: Request
        リクエスト (体は {"code": "<接続コード>", "name": "<スマホの名前>"}
        の JSON. name は省いてよい)

    Returns
    ----------
    body: tuple[str, object]
        接続コードと名前の値, 体の形が違う場合は空の文字列 (合わない値に
        なる) と None

    Raises
    ----------
    HTTPException
        Content-Length か読んだ量が MAX_PAIR_BYTES を超える場合は 413
    """
    too_big = HTTPException(413, "送られた内容が大きすぎます。")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_PAIR_BYTES:
        raise too_big
    chunks: list[bytes] = []
    total = 0
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_PAIR_BYTES:
                raise too_big
            chunks.append(chunk)
    except ClientDisconnect:
        return "", None
    try:
        body = json.loads(b"".join(chunks))
    except (ValueError, RecursionError):
        return "", None
    code = ""
    name = None
    if isinstance(body, dict) and isinstance(body.get("code"), str):
        code = body["code"]
        name = body.get("name")

    return code, name


async def read_photo(request: Request) -> bytes:
    """
    要求の multipart から部分 photo の中身だけを取り出す関数

    Parameters
    ----------
    request: Request
        リクエスト

    Returns
    ----------
    data: bytes
        写真の中身

    Raises
    ----------
    HTTPException
        413 (大きすぎる), 400 (photo の部分が無い, 形が違う)
    """
    body = await read_limited_body(request)
    missing = HTTPException(
        400,
        "写真が送られていません。写真を 1 枚選んで、もう一度送ってください。",
    )
    if (
        not request.headers.get("content-type", "")
        .lower()
        .startswith("multipart/form-data")
    ):
        raise missing

    # 読み終えた体を渡し直して multipart を解く
    sent = False

    async def replay() -> Message:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    again = Request(request.scope, replay)
    try:
        form = await again.form(max_files=1, max_fields=1)
    except Exception as error:
        raise missing from error
    try:
        part = form.get("photo")
        if not isinstance(part, UploadFile):
            raise missing
        data = await part.read()
    finally:
        await form.close()

    return data


def write_photo(directory: Path, data: bytes, extension: str) -> Path:
    """
    写真を一時の置き場にランダムな名前で書く関数

    Parameters
    ----------
    directory: Path
        一時の置き場 (無ければ 0700 で作る)
    data: bytes
        写真の中身
    extension: str
        .jpg か .png

    Returns
    ----------
    path: Path
        書いたファイル (0600)

    Raises
    ----------
    HTTPException
        書けない場合は 500
    """
    failed = HTTPException(
        500,
        "Mac に写真を保存できませんでした。Mac の空き容量を確認して、"
        "もう一度送ってください。",
    )
    path = directory / f"{secrets.token_hex(16)}{extension}"
    created = False
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not stat.S_ISDIR(os.lstat(directory).st_mode):
            raise failed
        os.chmod(directory, 0o700)
        flags = (
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        )
        descriptor = os.open(path, flags, 0o600)
        created = True
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
    except OSError as error:
        # 書きかけのファイルの削除
        if created:
            path.unlink(missing_ok=True)
        raise failed from error

    return path


def pick_classes(value: Any) -> Optional[list[dict[str, Any]]]:
    """
    結果の top_classes を v1 の項目 (name, probability) に組み直す関数

    Parameters
    ----------
    value: Any
        推論の段階の結果の top_classes

    Returns
    ----------
    classes: Optional[list[dict[str, Any]]]
        種類の並び, null か空か形が違えば None
    """
    if not isinstance(value, list) or not value:
        return None
    classes = []
    for item in value:
        probability = (
            number(item.get("probability")) if isinstance(item, dict) else None
        )
        name = text(item.get("name")) if isinstance(item, dict) else None
        if name is None or probability is None:
            return None
        classes.append({"name": name, "probability": probability})

    return classes


def create_mobile_api(
    title: str,
    version: str,
    apis: Optional[Mapping[str, ASGIApp]] = None,
    timeout: float = STAGE_TIMEOUT,
    photo_dir: Optional[Path] = None,
    clock: Optional[Callable[[], datetime]] = None,
    pairing: Optional[PairingCodes] = None,
) -> FastAPI:
    """
    スマホ用の版付きの API を作る関数

    トークンの確認は ML-Studio の check_token が行うので, ここでは持たない

    Parameters
    ----------
    title: str
        ML-Studio の名前
    version: str
        ML-Studio の版
    apis: Optional[Mapping[str, ASGIApp]] = None
        段階の鍵 (problem, data, model, train, infer) ごとの段階の API,
        None の場合は段階を呼ぶエンドポイントが全て 502 になる
    timeout: float = STAGE_TIMEOUT
        段階の API の 1 回の呼び出しの秒数の上限
    photo_dir: Optional[Path] = None
        写真の一時の置き場, None の場合は ML_STUDIO_HOME の下の
        mobile-photos (作るときに中の残りを消す)
    clock: Optional[Callable[[], datetime]] = None
        今の時刻 (時差付き) を返す関数, None の場合は Mac の今の時刻
    pairing: Optional[PairingCodes] = None
        接続コードの交換 (POST /pair) を持つもの, None の場合は /pair が無い

    Returns
    ----------
    api: FastAPI
        /api/mobile/v1 に載せる API
    """
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    stages = StageClient(apis or {}, timeout)
    photos = photo_dir or default_photo_dir()
    clock = clock or (lambda: datetime.now().astimezone())
    busy = asyncio.Semaphore(MAX_PHOTOS)
    # やり直しを処理中のジョブ (プロセスの中だけ. 二重の開始を防ぐため)
    rerunning: set[str] = set()
    # 警告の判定結果 (キーは (ジョブ, 実験の project_id, run_id), 値は取得した時刻と警告).
    # 取得に成功した結果だけをキャッシュする. 取得中のものは inflight で共有する
    verdicts: dict[tuple[str, str, str], tuple[datetime, str]] = {}
    inflight: dict[tuple[str, str, str], asyncio.Future[str]] = {}
    clean_photo_dir(photos)

    @api.exception_handler(404)
    def not_found(request: Request, error: Exception) -> JSONResponse:
        """
        スマホ用の API の 404 をユーザー向けの文で返す関数

        エンドポイントが無いときは ML-Studio が決めた文にし, エンドポイントの中で決めた固有の文
        (ジョブが無いなど) はそのまま返す

        Parameters
        ----------
        request: Request
            リクエスト
        error: Exception
            エンドポイントが無いエラーか, エンドポイントの中の 404

        Returns
        ----------
        response: JSONResponse
            404
        """
        detail = "スマホ用の API が見つかりません。"
        if (
            isinstance(error, StarletteHTTPException)
            and error.detail != "Not Found"
        ):
            detail = str(error.detail)
        response = JSONResponse({"detail": detail}, status_code=404)

        return response

    @api.exception_handler(StopConflict)
    def stop_conflict(request: Request, error: StopConflict) -> JSONResponse:
        """
        学習を止める操作の 409 を, 文と理由で返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: StopConflict
            止められなかった文と理由

        Returns
        ----------
        response: JSONResponse
            detail と reason の 409
        """
        response = JSONResponse(
            {"detail": error.detail, "reason": error.reason}, status_code=409
        )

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
            段階のエラー

        Returns
        ----------
        response: JSONResponse
            ML-Studio が決めた文 (段階の名前だけを入れる) の 502
        """
        name = STAGE_NAMES.get(error.stage, error.stage)
        response = JSONResponse(
            {
                "detail": f"{name}の段階が応答しません。Mac の ML-Studio を"
                "起動し直してから、もう一度試してください。"
            },
            status_code=502,
        )

        return response

    def check_identifier(value: str, label: str) -> None:
        """
        パスの識別子の形を確認し, 合わなければ段階を呼ばず 404 にする関数

        Parameters
        ----------
        value: str
            パスの識別子
        label: str
            404 の文に入れる名前 (問題, ジョブ, 推論パッケージ)

        Returns
        ----------
        None
        """
        if not is_identifier(value):
            raise HTTPException(
                404, f"{label}が見つかりません。一覧を読み直してください。"
            )

    async def read_owned_result(
        problem: str, result: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """
        推論の段階の結果 1 件を, 問題の推論パッケージの結果か確かめて読む
        関数

        Parameters
        ----------
        problem: str
            問題の識別子
        result: str
            結果の識別子

        Returns
        ----------
        owned: tuple[dict[str, Any], dict[str, Any]]
            結果の推論パッケージと, 推論の段階の結果

        Raises
        ----------
        HTTPException
            結果が無いか, 問題の推論パッケージの結果でなければ 404
        """
        missing = "結果が見つかりません。一覧を読み直してください。"
        try:
            body = await stages.get("infer", f"/results/{result}")
        except StageError as error:
            if error.status == 404:
                raise HTTPException(404, missing) from error
            raise
        bundles = await read_bundles(stages, problem)
        found = body if isinstance(body, dict) else {}
        owner = next(
            (b for b in bundles if b["id"] == found.get("bundle_id")), None
        )
        if owner is None or found.get("id") != result:
            raise HTTPException(404, missing)

        return owner, found

    if pairing is not None:

        @api.post("/pair")
        async def pair(request: Request) -> JSONResponse:
            """
            接続コードを, そのスマホだけのトークンと交換する関数

            トークン無しで呼べる唯一のエンドポイント (ML-Studio の check_token が通す).
            失敗は送り元ごとの失敗の回数に数え, 上限を超えたら 429

            Parameters
            ----------
            request: Request
                体は {"code": "<接続コード>", "name": "<スマホの名前>"} の
                JSON (name は省いてよい)

            Returns
            ----------
            response: JSONResponse
                {"token": "<そのスマホだけのトークン>"}, 合わなければ 401,
                体が上限を超えれば 413, 失敗が多すぎれば 429 (体の形のエラーは
                合わないコードと同じ 401)
            """
            source = request.client.host if request.client else ""
            too_big = False
            try:
                given, name = await read_pair_body(request)
            except HTTPException:
                given, name, too_big = "", None, True
            try:
                token = (
                    None if too_big else pairing.exchange(source, given, name)
                )
            except DevicesFull:
                response = JSONResponse(
                    {
                        "detail": "つないでいるスマホが多すぎます。"
                        "使わないスマホを切り離してください。"
                    },
                    status_code=409,
                )
                return response
            if too_big:
                pairing.limiter.fail(source)
            if token is not None:
                response = JSONResponse({"token": token})
                return response
            if pairing.limiter.is_blocked(source):
                response = JSONResponse(
                    {"detail": TOO_MANY_FAILURES}, status_code=429
                )
                return response
            if too_big:
                response = JSONResponse(
                    {"detail": "送られた内容が大きすぎます。"}, status_code=413
                )
                return response
            response = JSONResponse(
                {
                    "detail": "接続コードが合わないか、期限が切れています。"
                    "ML-Studio を動かしている Mac のターミナルで Enter を押し、"
                    "新しい QR コードを読み直してください。"
                },
                status_code=401,
            )

            return response

    @api.get("/info")
    def info() -> dict[str, Any]:
        """
        ML-Studio の名前と版, API の版, Mac の名前, 今の時刻を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            name, version, api_version, versions, machine, now
        """
        body = {
            "name": title,
            "version": version,
            "api_version": API_VERSION,
            "versions": API_VERSIONS,
            "machine": socket.gethostname(),
            # GET /events の最初の since. 秒に切り捨てると, 同じ秒の中で
            # 最初の since より前に終わったジョブを, 次の回で新しく終わった
            # ものとして返してしまう. そのためマイクロ秒まで返す
            "now": clock().isoformat(timespec="microseconds"),
        }

        return body

    @api.get("/names")
    def names() -> dict[str, dict[str, str]]:
        """
        スマホのアプリが画面に出す名前の表を返す関数

        スマホのアプリは名前を自分で持たず, ここから受け取る

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, dict[str, str]]
            表の名前ごとの, キーから名前への表 (names.screen_names)
        """
        body = screen_names()

        return body

    @api.get("/problems")
    async def list_problems() -> dict[str, Any]:
        """
        問題ごとの識別子と名前と段階ごとの進みを返す関数

        段に分けた問題では, 段ごとの進みと, それから決めた段を選ばない進みを
        返す

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            items (id, name, progress (段階の鍵ごとの state, summary, back.
            読めない段階は null), parts (段の名前の並び), part_progress
            (段ごとの part と progress))
        """
        body = await stages.get("problem", "/problems")
        # 読めない問題 (broken) と形の違う識別子は載せない
        problems = [
            item
            for item in dicts(body)
            if is_identifier(item.get("id")) and not item.get("broken")
        ]
        items = await read_problem_items(stages, problems)

        return {"items": items}

    async def read_warnings(jobs: list[dict[str, Any]]) -> dict[str, str]:
        """
        動いているジョブの指標の推移を取得し, ジョブごとの警告を決める関数

        状態が running のジョブだけを, 先頭から MAX_WARNING_JOBS 件まで
        取得する. 取得全体の制限は WARNING_TIMEOUT 秒で, 超えた分は取り消して
        none にする. 取得できないジョブも none にする (全体はエラーにしない).
        取得に成功した判定は WARNING_CACHE_SEC 秒キャッシュし, 同じジョブの取得が
        重なる場合は 1 回の取得を共有する

        Parameters
        ----------
        jobs: list[dict[str, Any]]
            学習・評価の段階のジョブ (新しい順)

        Returns
        ----------
        warnings: dict[str, str]
            ジョブの ID ごとの警告 (対象にしたジョブだけ)
        """
        targets = [
            job
            for job in jobs
            if job.get("state") == "running" and is_identifier(job.get("id"))
        ][:MAX_WARNING_JOBS]
        if not targets:
            return {}
        limit = asyncio.Semaphore(MAX_CONCURRENT)
        now = clock()
        # 期限が切れた判定は捨てる (メモリが増え続けないようにするため)
        for old in [
            key
            for key, (stamp, _) in verdicts.items()
            if not 0 <= (now - stamp).total_seconds() < WARNING_CACHE_SEC
        ]:
            del verdicts[old]

        async def judge(job: dict[str, Any]) -> str:
            """
            1 件のジョブの指標の推移を取得し, 警告を決める関数

            Parameters
            ----------
            job: dict[str, Any]
                学習・評価の段階のジョブ

            Returns
            ----------
            warning: str
                警告 (取得できなければ none)
            """
            project, run_id = job.get("project_id"), job.get("run_id")
            path = run_api_path(project, run_id)
            if path is None:
                return WARNING_NONE
            key = (str(job["id"]), str(project), str(run_id))
            while True:
                hit = verdicts.get(key)
                if hit is not None and 0 <= (
                    clock() - hit[0]
                ).total_seconds() < (WARNING_CACHE_SEC):
                    return hit[1]
                shared = inflight.get(key)
                if shared is None:
                    break
                # 同じジョブの取得が動いているので, その結果を待つ
                try:
                    return await asyncio.shield(shared)
                except asyncio.CancelledError:
                    # 自分が取り消された場合はそのまま抜ける.
                    # 取得していた側だけが取り消された場合は, 自分で取得し直す
                    task = asyncio.current_task()
                    if task is not None and task.cancelling() > 0:
                        raise
                    if not shared.cancelled():
                        raise
                except StageError:
                    return WARNING_NONE
            mine: asyncio.Future[str] = (
                asyncio.get_running_loop().create_future()
            )
            inflight[key] = mine
            try:
                async with limit:
                    try:
                        history = await stages.get("train", f"{path}/history")
                    except StageError as error:
                        # 失敗は持たない (次の取得でやり直す)
                        mine.set_exception(error)
                        mine.exception()
                        return WARNING_NONE
                warning = judge_warning(
                    history, keeps_last_epoch(job.get("run"))
                )
                stamp = clock()
                verdicts.pop(key, None)
                verdicts[key] = (stamp, warning)
                while len(verdicts) > MAX_WARNING_CACHE:
                    del verdicts[next(iter(verdicts))]
                mine.set_result(warning)
                return warning
            finally:
                if not mine.done():
                    mine.cancel()
                inflight.pop(key, None)

        tasks = [asyncio.ensure_future(judge(job)) for job in targets]
        try:
            _, pending = await asyncio.wait(tasks, timeout=WARNING_TIMEOUT)
        finally:
            # 間に合わなかった取得と, リクエストの取り消しで残った取得を
            # 取り消し, 終わるのを待つ
            unfinished = [task for task in tasks if not task.done()]
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)
        warnings = {
            job["id"]: (WARNING_NONE if task in pending else task.result())
            for job, task in zip(targets, tasks, strict=True)
        }

        return warnings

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
            remaining_sec, may_stop_early, remaining_after, warning)
        """
        check_identifier(problem, "問題")
        body = await stages.get("train", "/jobs")
        mine = [
            (job, picked)
            for job in dicts(body)
            if job.get("problem_id") == problem
            and (picked := pick_job(job)) is not None
        ]
        warnings = await read_warnings([job for job, _ in mine])
        items = [
            {**picked, "warning": warnings.get(picked["job"], WARNING_NONE)}
            for _, picked in mine
        ]

        return {"items": items}

    @api.get("/training/running")
    async def get_running_training() -> dict[str, Any]:
        """
        全ての問題の動いている学習の並びを返す関数

        状態が running か finishing のジョブだけを, 開始時刻の新しい順に
        MAX_RUNNING 件まで返す. 問題の一覧に無い問題のジョブは除く

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            items と truncated を持つ. items の項目は problem,
            problem_name, job, state, started_at, epoch, warning.
            切ったときは
            truncated が真. 問題の一覧か学習の一覧が並びでなければ 502
        """
        problem_body, job_body = await asyncio.gather(
            stages.get("problem", "/problems"), stages.get("train", "/jobs")
        )
        if not isinstance(problem_body, list):
            raise StageError("problem", 200)
        if not isinstance(job_body, list):
            raise StageError("train", 200)
        names = {
            item["id"]: text(item.get("name")) or ""
            for item in dicts(problem_body)
            if is_identifier(item.get("id")) and not item.get("broken")
        }
        found: list[tuple[Optional[datetime], dict[str, Any]]] = []
        raws: dict[str, dict[str, Any]] = {}
        for job in dicts(job_body):
            problem = job.get("problem_id")
            picked = pick_job(job)
            if (
                picked is None
                or not isinstance(problem, str)
                or problem not in names
                or picked["state"] not in RUNNING_STATES
            ):
                continue
            raws[picked["job"]] = job
            found.append(
                (
                    parse_time(picked["started_at"]),
                    {
                        "problem": problem,
                        "problem_name": names[problem],
                        "job": picked["job"],
                        "state": picked["state"],
                        "state_name": picked["state_name"],
                        "started_at": picked["started_at"],
                        "epoch": picked["epoch"],
                        "part": picked["part"],
                    },
                )
            )
        # 新しい順 (読めない時刻は最後. 同じ時刻は段階の並びのまま)
        known = sorted(
            (pair for pair in found if pair[0] is not None),
            key=lambda pair: cast(datetime, pair[0]),
            reverse=True,
        )
        unknown = [pair for pair in found if pair[0] is None]
        every = [item for _, item in known + unknown]
        items = every[:MAX_RUNNING]
        warnings = await read_warnings([raws[item["job"]] for item in items])
        for item in items:
            item["warning"] = warnings.get(item["job"], WARNING_NONE)

        return {"items": items, "truncated": len(every) > MAX_RUNNING}

    @api.get("/events")
    async def get_events(since: Optional[str] = None) -> dict[str, Any]:
        """
        since より後に終わったジョブの並びを返す関数

        Parameters
        ----------
        since: Optional[str] = None
            時差付きの ISO 8601 の時刻

        Returns
        ----------
        body: dict[str, Any]
            now, items (job, problem, state, finished_at), running
            (動いているジョブの数)
        """
        # since は時差付きの ISO 8601 だけ (時差の + は URL では %2B).
        # 読めなければ 400 (ユーザー向けの文に決まりは書かない)
        start = parse_time(since)
        if start is None:
            raise HTTPException(
                400,
                "終了通知の時刻を読めませんでした。"
                "アプリを開き直しても直らなければ、アプリを更新してください。",
            )

        # 段階は終わったジョブの finished_at を一覧を読んだときに付ける
        # (マイクロ秒まで). now は一覧を読む前に取る. 読んでいる間に付いた
        # 時刻は now より後になり, 次の回で 1 度だけ返る (読んだ後に取ると,
        # その間に別の画面が付けた時刻を今回も次回も落とすため). 時計が
        # 戻っても since より小さくしない
        now = max(clock(), start)
        body = await stages.get("train", "/jobs")
        found: list[tuple[datetime, dict[str, Any]]] = []
        # 動いているジョブと, 終わったがまだ知らせていないジョブ (終了時刻が
        # now より後で, 次の回に返す) の数. ML-Mobile がこれを見て, 0 より
        # 大きい間は確認の間隔を縮める (終わりを早く知らせるため)
        running = 0
        for job in dicts(body):
            finished = parse_time(job.get("finished_at"))
            picked = pick_job(job)
            if picked is not None and (
                picked["state"] in RUNNING_STATES
                or (finished is not None and finished > now)
            ):
                running += 1
            if (
                finished is None
                or picked is None
                or not start < finished <= now
            ):
                continue
            problem = job.get("problem_id")
            found.append(
                (
                    finished,
                    {
                        "job": picked["job"],
                        "problem": problem if is_identifier(problem) else None,
                        "state": picked["state"],
                        "state_name": picked["state_name"],
                        "finished_at": picked["finished_at"],
                    },
                )
            )
        found.sort(key=lambda pair: pair[0])
        items = [item for _, item in found]

        return {
            "now": now.isoformat(timespec="microseconds"),
            "items": items,
            "running": running,
        }

    @api.get("/jobs/{job}/curve")
    async def get_curve(job: str) -> dict[str, Any]:
        """
        ジョブの実験の loss の曲線を返す関数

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
                    404, "ジョブが見つかりません。一覧を読み直してください。"
                ) from error
            raise
        info_body = info_body if isinstance(info_body, dict) else {}
        run = info_body.get("run")
        best = run.get("best") if isinstance(run, dict) else None
        monitor = text(best.get("monitor")) if isinstance(best, dict) else None
        curve: dict[str, Any] = {
            "x": "epoch",
            "monitor": monitor,
            "series": [],
        }

        # 実験が無いか, パスに使えない値なら, 段階を呼ばずに空の系列
        path = run_api_path(
            info_body.get("project_id"), info_body.get("run_id")
        )
        if path is None:
            return curve
        try:
            history = await stages.get("train", f"{path}/history")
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
                [row["epoch"], row[name]]
                for row in rows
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
            items (id, bundle, kind, created_at, brief, experiment_verdict,
            job, part, chain) と, 上限で切ったかを表す truncated
        """
        check_identifier(problem, "問題")
        items = await read_results(stages, problem)

        return {
            "items": items[:MAX_RESULTS],
            "truncated": len(items) > MAX_RESULTS,
        }

    @api.get("/results/recent")
    async def get_recent_results(
        since: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        since より後に増えた結果を全ての問題からまとめて返す関数

        Parameters
        ----------
        since: Optional[str] = None
            時差付きの ISO 8601 の時刻

        Returns
        ----------
        body: dict[str, Any]
            now, items (problem と, GET /problems/{problem}/results の項目),
            truncated, incomplete
        """
        start = parse_time(since)
        if start is None:
            raise HTTPException(
                400,
                "新しい結果の確認に使う時刻を読めませんでした。"
                "アプリを開き直しても直らなければ、アプリを更新してください。",
            )
        # 絞る now と返す now を同じにするため, 秒に切り捨ててから使う
        settled = (clock() - timedelta(seconds=RECENT_SETTLE_SEC)).replace(
            microsecond=0
        )
        # 時計が戻っても since より前にしない (since の文字をそのまま返す)
        now = max(settled, start)
        now_text = (
            settled.isoformat(timespec="seconds")
            if settled > start
            else str(since)
        )
        problem_body, bundle_body = await asyncio.gather(
            stages.get("problem", "/problems"), stages.get("infer", "/bundles")
        )
        listed = [
            item
            for item in dicts(problem_body)
            if is_identifier(item.get("id")) and not item.get("broken")
        ]
        problems = [item["id"] for item in listed]
        owners = [
            (bundle, [p for p in problems if belongs_to(bundle, p)])
            for bundle in dicts(bundle_body)
            if is_identifier(bundle.get("id"))
        ]
        owners = [(bundle, ids) for bundle, ids in owners if ids]
        limit = asyncio.Semaphore(MAX_CONCURRENT)

        # 段に分けた問題の推論パッケージの段 (結果を持つ問題だけ呼ぶ)
        owned = {problem for _, ids in owners for problem in ids}
        chained = [
            item["id"]
            for item in listed
            if item["id"] in owned and part_names(item.get("parts"))
        ]

        async def limited_parts(problem: str) -> dict[str, str]:
            async with limit:
                return await read_bundle_parts(stages, problem)

        part_maps = dict(
            zip(
                chained,
                await asyncio.gather(*map(limited_parts, chained)),
                strict=True,
            )
        )

        async def read_bundle_results(bundle: dict[str, Any]) -> Any:
            async with limit:
                try:
                    return await stages.get(
                        "infer", "/results", {"bundle": bundle["id"]}
                    )
                except StageError as error:
                    return error

        tasks = [
            asyncio.create_task(read_bundle_results(bundle))
            for bundle, _ in owners
        ]
        try:
            if tasks:
                await asyncio.wait(tasks, timeout=RECENT_TIMEOUT_SEC)
        finally:
            # 間に合わなかった取得と, リクエストの取り消しで残った取得を
            # 取り消し, 終わるのを待つ (取り消したものは取得できなかったもの)
            unfinished = [task for task in tasks if not task.done()]
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)
        bodies: list[Any] = [
            StageError("infer") if task.cancelled() else task.result()
            for task in tasks
        ]
        failures = [b for b in bodies if isinstance(b, StageError)]
        if failures and len(failures) == len(bodies):
            raise failures[0]
        found: list[tuple[datetime, dict[str, Any]]] = []
        for (bundle, ids), body in zip(owners, bodies, strict=True):
            if isinstance(body, StageError):
                continue
            for result in dicts(body):
                created = parse_time(result.get("created_at"))
                if (
                    not is_identifier(result.get("id"))
                    or created is None
                    or not start < created <= now
                ):
                    continue
                for problem in ids:
                    found.append(
                        (
                            created,
                            {
                                "problem": problem,
                                **result_item(
                                    bundle, result, part_maps.get(problem, {})
                                ),
                            },
                        )
                    )
        found.sort(key=lambda pair: pair[0])

        # 50 件まで. 最後の項目と同じ created_at は, 次の回で落とさないよう
        # まとめて返す
        count = min(len(found), MAX_RESULTS)
        while (
            0 < count < len(found) and found[count][0] == found[count - 1][0]
        ):
            count += 1
        truncated = count < len(found)
        items = [item for _, item in found[:count]]
        if truncated:
            now_text = items[-1]["created_at"]

        return {
            "now": now_text,
            "items": items,
            "truncated": truncated,
            "incomplete": bool(failures),
        }

    @api.get("/problems/{problem}/results/{result}")
    async def get_result(problem: str, result: str) -> dict[str, Any]:
        """
        問題の推論の結果 1 件の詳細を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        result: str
            結果の識別子

        Returns
        ----------
        item: dict[str, Any]
            一覧の 1 件の項目に, brief の headline, headline_note, points と
            experiment_verdict の text を足したもの

        Raises
        ----------
        HTTPException
            結果が無いか, 問題の推論パッケージの結果でなければ 404
        """
        check_identifier(problem, "問題")
        check_identifier(result, "結果")
        # 結果と問題の推論パッケージかを先に確かめる (無い結果を, 段のつなぎの
        # 読み込みの不調で 502 にしないため)
        owner, found = await read_owned_result(problem, result)
        parts = await read_bundle_parts(stages, problem)
        item = result_item(owner, found, parts)
        item["brief"] = pick_brief_detail(found.get("brief"))
        verdict = found.get("experiment_verdict")
        item["experiment_verdict"]["text"] = short_text(
            verdict.get("text") if isinstance(verdict, dict) else None,
            MAX_VERDICT_TEXT_CHARS,
        )
        info = found.get("problem_info")
        info = info if isinstance(info, dict) else {}
        item["criteria"] = {
            key: short_text(info.get(key), MAX_VERDICT_TEXT_CHARS)
            for key in ("success", "baseline")
        }
        words = chosen_words(found)
        item["chosen"] = (
            {key: words[key] for key in ("open", "chosen", "rest")}
            if words is not None
            else None
        )

        return item

    @api.get("/problems/{problem}/results/{result}/chosen")
    async def get_chosen(
        problem: str,
        result: str,
        side: str = "chosen",
        offset: str = "0",
        limit: str = str(CHOSEN_PAGE),
    ) -> dict[str, Any]:
        """
        結論が選んだ行の一覧を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        result: str
            結果の識別子
        side: str = "chosen"
            選んだ行 (chosen) か選ばなかった行 (rest) か
        offset: str = "0"
            飛ばす行の数 (0 以上)
        limit: str = str(CHOSEN_PAGE)
            返す行の数 (1 から MAX_CHOSEN_ROWS まで)

        Returns
        ----------
        listing: dict[str, Any]
            side, total, offset, title_column, value_label, sentence,
            boundary, empty, items

        Raises
        ----------
        HTTPException
            読み方が合わなければ 400, 結果が無いか一覧を出せない結果なら 404
        """
        check_identifier(problem, "問題")
        check_identifier(result, "結果")
        start = small_int(offset)
        count = small_int(limit)
        if (
            side not in ("chosen", "rest")
            or start is None
            or count is None
            or not 1 <= count <= MAX_CHOSEN_ROWS
        ):
            raise HTTPException(400, "一覧の指定が正しくありません。")
        _, found = await read_owned_result(problem, result)
        words = chosen_words(found)
        if words is None:
            raise HTTPException(
                404, "この結果には選ばれた行の一覧がありません。"
            )
        chosen = side == "chosen"
        body = await stages.get(
            "infer",
            f"/results/{result}/rows",
            {
                "action": "true" if chosen else "false",
                "offset": str(start),
                "limit": str(count),
            },
        )
        # 題を返さない古いバージョンは action を読み飛ばし, 選んでいない
        # 行まで返すので, 答えないのと同じに扱う
        if not isinstance(body, dict) or not isinstance(
            body.get("titles"), list
        ):
            raise StageError("infer")
        listing = chosen_list(found, words, chosen, start, body)

        return listing

    @api.get("/problems/{problem}/photo-bundles")
    async def get_photo_bundles(problem: str) -> dict[str, Any]:
        """
        問題の推論パッケージのうち, 写真 1 枚を受け付けるものを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            items (id, name, kind, part)
        """
        check_identifier(problem, "問題")
        bundles, parts = await asyncio.gather(
            read_bundles(stages, problem),
            read_bundle_parts(stages, problem),
        )
        items = [
            {
                "id": bundle["id"],
                "name": text(bundle.get("name")) or "",
                "kind": bundle_kind(bundle),
                "kind_name": kind_name(bundle_kind(bundle)),
                "part": parts.get(bundle["id"]),
            }
            for bundle in bundles
            if bundle.get("accepts_photo") is True
        ]

        return {"items": items}

    @api.post("/bundles/{bundle}/photo", status_code=201)
    async def post_photo(bundle: str, request: Request) -> dict[str, Any]:
        """
        写真 1 枚を推論し, 結果を v1 の項目だけで返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        request: Request
            multipart/form-data (部分 photo)

        Returns
        ----------
        body: dict[str, Any]
            id, bundle, created_at, classes (name, probability),
            conclusion

        Raises
        ----------
        HTTPException
            推論パッケージが無い (404), 写真を受け付けないパッケージか写真が読めない (400),
            大きすぎる (413), JPEG と PNG 以外 (415)
        """
        check_identifier(bundle, "推論パッケージ")
        if busy.locked():
            raise HTTPException(
                429,
                "他の写真を処理中です。しばらく待ってから、もう一度送って"
                "ください。",
            )
        async with busy:
            body = await infer_photo(bundle, request)

        return body

    async def infer_photo(bundle: str, request: Request) -> dict[str, Any]:
        """
        写真を読み, 確認し, 推論して v1 の項目を返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        request: Request
            multipart/form-data (部分 photo)

        Returns
        ----------
        body: dict[str, Any]
            id, bundle, created_at, classes, conclusion (赤の実験から作った
            パッケージでは classes と conclusion の代わりに experiment_verdict)
        """
        data = await read_photo(request)
        extension = photo_kind(data)
        if extension is None:
            raise HTTPException(
                415,
                "写真の種類に対応していません (JPEG と PNG だけ)。JPEG か PNG "
                "の写真を選び直してください。",
            )
        unreadable = HTTPException(
            400, "写真が読めません。別の写真を選んでください。"
        )
        size = photo_size(data, extension)
        if size is None or min(size) <= 0:
            raise unreadable
        if size[0] * size[1] > MAX_PHOTO_PIXELS:
            raise HTTPException(
                400,
                "写真の画素が多すぎます (4000 万画素まで)。写真を縮めてから、"
                "もう一度送ってください。",
            )

        # 推論の前に推論パッケージを確かめる (写真を書かず, 段階も呼ばない)
        found = [
            item
            for item in dicts(await stages.get("infer", "/bundles"))
            if item.get("id") == bundle
        ]
        if not found:
            raise HTTPException(
                404,
                "推論パッケージが見つかりません。一覧を読み直してください。",
            )
        if found[0].get("accepts_photo") is not True:
            raise HTTPException(
                400,
                "この推論パッケージは写真を受け付けません。"
                "写真を受け付けるパッケージを選んでください。",
            )

        # ML-Studio が決めた名前で書き, その場所だけを渡し, 終わったら消す
        path = write_photo(photos, data, extension)
        try:
            try:
                result = await stages.post(
                    "infer",
                    f"/bundles/{bundle}/predict",
                    {"source": str(path)},
                )
            except StageError as error:
                if error.status == 400:
                    raise unreadable from error
                if error.status == 404:
                    raise HTTPException(
                        404,
                        "推論パッケージが見つかりません。一覧を読み直してください。",
                    ) from error
                raise
        finally:
            path.unlink(missing_ok=True)
        result = result if isinstance(result, dict) else {}
        classes = pick_classes(result.get("top_classes"))
        if classes is None or not is_identifier(result.get("id")):
            raise unreadable
        verdict = pick_experiment_verdict(result.get("experiment_verdict"))
        if verdict["level"] == "bad":
            # 赤の実験から作った推論パッケージは, 結論と種類の確からしさを出さずに
            # 判定を返す (ML-Studio の推論の段階の画面と同じ)
            raw = result.get("experiment_verdict")
            detail = raw.get("text") if isinstance(raw, dict) else None
            return {
                "id": result["id"],
                "bundle": text(found[0].get("name")) or "",
                "created_at": text(result.get("created_at")),
                "experiment_verdict": {
                    "level": "bad",
                    "reason": verdict["reason"],
                    "text": (
                        detail
                        if len(detail) <= MAX_VERDICT_TEXT_CHARS
                        else detail[: MAX_VERDICT_TEXT_CHARS - 1] + "…"
                    )
                    if isinstance(detail, str) and detail
                    else None,
                },
            }
        sentences = result.get("sentences")
        conclusion = (
            sentences[0]
            if isinstance(sentences, list)
            and (sentences and isinstance(sentences[0], str))
            else ""
        )

        return {
            "id": result["id"],
            "bundle": text(found[0].get("name")) or "",
            "created_at": text(result.get("created_at")),
            "classes": classes,
            "conclusion": conclusion,
        }

    @api.post("/jobs/{job}/stop")
    async def stop_job(job: str) -> dict[str, Any]:
        """
        動いているジョブに普通の中断を頼み, ジョブの項目を返す関数

        強制はスマホからは頼まない

        Parameters
        ----------
        job: str
            ジョブの識別子

        Returns
        ----------
        body: dict[str, Any]
            job, state, started_at, finished_at, epoch, elapsed_sec,
            remaining_sec, may_stop_early, remaining_after

        Raises
        ----------
        HTTPException
            ジョブが無い (404)
        StopConflict
            止められない (409. 理由はもう終わっている ended, 後の処理中
            finishing, 段階が止められなかった refused)
        """
        check_identifier(job, "ジョブ")
        missing = HTTPException(
            404, "ジョブが見つかりません。一覧を読み直してください。"
        )
        ended = StopConflict(
            "このジョブはもう終わっています。一覧を読み直してください。",
            STOP_ENDED,
        )

        # 動いていないジョブには中断を頼まない
        try:
            current = await stages.get("train", f"/jobs/{job}")
        except StageError as error:
            if error.status == 404:
                raise missing from error
            raise
        current = current if isinstance(current, dict) else {}
        if current.get("state") in STOPPED_STATES:
            raise ended
        if current.get("state") == "finishing":
            raise StopConflict(
                "学習の後の処理中なので止められません。終わるまで待って"
                "ください。",
                STOP_FINISHING,
            )
        try:
            result = await stages.post(
                "train",
                f"/jobs/{job}/stop",
                {"force": False, "now": False},
                timeout=stages.timeout,
            )
        except StageError as error:
            if error.status == 404:
                raise missing from error
            if error.status == 409:
                raise StopConflict(
                    "学習を止められませんでした。Mac の ML-Studio の画面で"
                    "止めてください。",
                    STOP_REFUSED,
                ) from error
            raise
        picked = pick_job(result) if isinstance(result, dict) else None
        if picked is None:
            raise StageError("train")
        # 頼んだ後に止まっていれば成功, 完了か失敗なら間に合わなかった
        if picked["state"] in {"completed", "failed"}:
            raise ended

        return picked

    @api.post("/jobs/{job}/rerun", status_code=201)
    async def rerun_job(job: str) -> dict[str, Any]:
        """
        終わったジョブと同じ設定で, 新しい学習を 1 つ開始する関数

        ジョブが動いているかは調べず, 学習・評価の段階の判定に任せる.
        Google Colab で学習したジョブは断る. やり直すとファイルを Google に
        送り, Colab の残高も使うが, スマホの画面ではそれを確認できないため

        Parameters
        ----------
        job: str
            元のジョブの識別子

        Returns
        ----------
        body: dict[str, Any]
            開始したジョブの項目 (warning は null)

        Raises
        ----------
        HTTPException
            ジョブが無い (404), このジョブの設定で開始できないか, Google
            Colab で学習したジョブ (400), ジョブが終わっていないか学習の環境を準備中か, 同じジョブの
            やり直しを処理中 (409), 段階が応答しない (502)
        """
        # 処理中の同じジョブは段階を呼ばずに断る
        check_identifier(job, "ジョブ")
        if job in rerunning:
            raise HTTPException(
                409,
                "このジョブのやり直しを処理中です。しばらく待ってから、"
                "一覧を読み直してください。",
            )
        silent = HTTPException(
            502,
            "学習・評価の段階が応答しません。一覧を読み直し、学習が"
            "始まっていなければもう一度試してください。",
        )
        # 学習した場所を見てから, 段階の rerun を 1 回だけ呼び, エラーを
        # ML-Studio の文に替える. 場所が読めなければ, 送る前に止める
        rerunning.add(job)
        try:
            source = await stages.call("GET", "train", f"/jobs/{job}")
            if not isinstance(source, dict):
                raise silent
            if source.get("place") == "colab":
                raise HTTPException(
                    400,
                    "Google Colab で学習したジョブは、スマホからやり直せま"
                    "せん。ファイルを Google に送るので、Mac の ML-Studio の"
                    "画面でやり直してください。",
                )
            result = await stages.call(
                "POST", "train", f"/jobs/{job}/rerun", timeout=RERUN_TIMEOUT
            )
        except StageError as error:
            if error.status == 404:
                raise HTTPException(
                    404, "ジョブが見つかりません。一覧を読み直してください。"
                ) from error
            if (
                error.status == 409
                and error.detail is not None
                and LIMIT_DETAIL.match(error.detail)
                and len(error.detail) <= LIMIT_DETAIL_MAX
                and "\n" not in error.detail
            ):
                raise HTTPException(409, error.detail) from error
            if error.status == 409:
                raise HTTPException(
                    409,
                    "このジョブはまだ終わっていないか、学習の環境を準備して"
                    "います。終わってから、もう一度試してください。",
                ) from error
            if error.status == 400:
                raise HTTPException(
                    400,
                    "このジョブの設定では学習を開始できません。Mac の "
                    "ML-Studio の画面で確認してください。",
                ) from error
            raise silent from error
        finally:
            rerunning.discard(job)
        # 開始した直後で判定の入力データが無いので, 警告は null
        picked = pick_job(result) if isinstance(result, dict) else None
        if picked is None:
            raise silent
        item = {**picked, "warning": None}

        return item

    return api
