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

import httpx
import segno
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message

from ml_studio.samples import HOME_ENV

LOGGER = logging.getLogger(__name__)

# スマホ用の API の頭と, この API の版と, ML-Studio が持つ API の版の並び
MOBILE_PREFIX = "/api/mobile/v1"
API_VERSION = 1
API_VERSIONS = [1]

# スマホ用のトークンの環境変数と, 決めた値に求める長さ
MOBILE_TOKEN_ENV = "ML_STUDIO_MOBILE_TOKEN"
MOBILE_TOKEN_MIN = 24

# --mobile で待ち受けてよい Tailscale の網の範囲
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

# 接続コードの交換の経路 (トークン無しで呼べる唯一の経路),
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

# 経路の識別子 ({problem}, {job}, {bundle} と, 段階が返した値) の形
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")

# 結果の job の形. 学習・評価の段階がジョブに付ける識別子と同じ 12 桁の
# 16 進数 (9 の節の R24)
RESULT_JOB = re.compile(r"[0-9a-f]{12}")

# 段階の鍵ごとの名前 (502 の文に使う)
STAGE_NAMES = {
    "problem": "問題の設定",
    "data": "データの分析",
    "model": "モデルの作成・選定",
    "train": "学習・評価",
    "infer": "推論",
}

# 段階の API の 1 回の呼び出しに許す秒数
STAGE_TIMEOUT = 10.0

# 推論の呼び出し (POST) に許す秒数 (既製のモデルの初回は重みを読むため)
PREDICT_TIMEOUT = 120.0

# 同じ設定でのやり直し (POST) に許す秒数 (学習・評価の段階は起動の前に
# config を確認するため)
RERUN_TIMEOUT = 120.0

# 写真の体の量の上限 (バイト), 画素の上限, 一時の置き場の名前
MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 40_000_000

# 写真の経路が同時に処理する枚数の上限
MAX_PHOTOS = 3
PHOTO_DIR_NAME = "mobile-photos"

# 写真の頭の印と, 決めた拡張子
JPEG_SIGNATURE = b"\xff\xd8\xff"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# 1 つの要求で段階の API を同時に呼ぶ数の上限
MAX_CONCURRENT = 8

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

# 学習の警告の値 (none は警告なし. 判定しなかった場合も none)
WARNING_NONE = "none"
WARNING_NOT_FINITE = "loss_not_finite"
WARNING_STALLED = "loss_stalled"

# 最良のエポックより後に検証を何回重ねたら, 検証の損失が下がらないと
# みなすか (ML-Found の Early Stopping の patience の既定値に合わせた 10 回)
STALL_CHECKS = 10

# 1 回のリクエストで指標の推移を取得する, 動いている学習の数の上限
# (負荷を問題の数に比例させないため. 新しい順に数え, 超えた分は none)
MAX_WARNING_JOBS = 10

# 警告のための指標の推移の取得全体の制限時間 (秒). 超えた分は none
WARNING_TIMEOUT = 4.0

# 警告の判定結果をキャッシュする秒数と件数の上限 (件数が超えたら古い物から捨てる)
WARNING_CACHE_SEC = 30.0
MAX_WARNING_CACHE = 100

# 呼んでよい段階の API の経路 (段階の鍵, メソッド, 経路). 段階の経路の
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
        re.compile(rf"/projects/{_ID}/runs/{_ID}/{_ID}/{_ID}/history"),
    ),
    ("infer", "GET", re.compile(r"/bundles")),
    ("infer", "GET", re.compile(rf"/chains/{_ID}")),
    ("infer", "GET", re.compile(r"/results")),
    ("infer", "GET", re.compile(rf"/results/{_ID}")),
    ("infer", "POST", re.compile(rf"/bundles/{_ID}/predict")),
    ("train", "POST", re.compile(rf"/jobs/{_ID}/stop")),
    ("train", "POST", re.compile(rf"/jobs/{_ID}/rerun")),
]

# 動いていないジョブの状態 (中断を頼めない)
STOPPED_STATES = {"completed", "stopped", "failed"}

# ジョブの曲線に出す列と, 進みの状態と, 結果の要約の `verdict` (この結果の判定) の値
CURVE_COLUMNS = ["train/loss", "valid/loss"]
PROGRESS_STATES = {"skip", "blocked", "running", "stale", "done", "none"}
VERDICTS = {"reliable", "unreliable", "unknown"}

# 元の実験の判定の level の値 (good: 緑, unclear: 黄, bad: 赤. 灰の
# unknown と知らない値は null にする)
EXPERIMENT_LEVELS = {"good", "unclear", "bad"}

# 段に分けた問題で, 段ごとに読む段階 (推論の段階は段を選ばない) と,
# 済んだとみなす進みの状態
PART_STAGES = ("problem", "data", "model", "train")
SETTLED_STATES = frozenset({"done", "skip"})

# 段の名前の字数の上限
MAX_PART_CHARS = 100

# 結果の詳細の, 結論の 1 文と補足と理由の箇条の 1 つの字数の上限と,
# 理由の箇条の数の上限
MAX_HEADLINE_CHARS = 200
MAX_POINTS = 5

# 元の実験の判定の reason の字数の上限
MAX_REASON_CHARS = 200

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
        決めた値が 24 字より短い, ASCII の表示できる文字 (空白を除く)
        だけでない, ML-Studio の画面のトークンと同じ場合
    """
    given = value or os.environ.get(MOBILE_TOKEN_ENV)
    if not given:
        return None

    # 決めた値の長さと文字と, ML-Studio の画面のトークンとの重なり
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
            f"{MOBILE_TOKEN_ENV} が ML-Studio の画面のトークンと同じです. "
            "別の値にしてください"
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
        24 字より短い場合 (--mobile では /api/auth が tailnet に出るため)
    """
    if len(token) < MOBILE_TOKEN_MIN:
        raise ValueError(
            f"ML_STUDIO_TOKEN が {len(token)} 字で短すぎます. --mobile では "
            f"{MOBILE_TOKEN_MIN} 字以上にしてください"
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
            "ML-Mobile で次の QR コードを読んでください",
            *lines,
            f"ML-Mobile とつなぐ: {uri}",
            f"この接続コードは {int(CODE_SECONDS // 60)} 分の間, 1 回だけ使えます. "
            "期限が切れたら Enter を押すと新しい QR コードを出します",
        ]
    )

    return text


# 失敗の多い送り元に返す文 (トークンと接続コードの失敗で同じ)
TOO_MANY_FAILURES = (
    "失敗が続いたので, この端末からの要求を 60 秒止めています. "
    "60 秒待ってからやり直してください"
)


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
            スマホの名前 (clean_device_name を通した物)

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


# つないでいる台数が上限で交換できないことを表す誤り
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
        # スマホの記録, 失敗を数える物, 今の時刻 (秒) を返す処理,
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


# 段階の API が答えられなかったことを表す誤り (段階の鍵と, 段階が返した
# 状態の数。呼べなかったときは None)
class StageError(Exception):
    def __init__(self, stage: str, status: Optional[int] = None):
        super().__init__(stage)
        self.stage = stage
        self.status = status


# ML-Studio が mount した段階の API を, 中から ASGI で呼んで集めるクラス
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
        body = await self.call("GET", stage, path, params=params)

        return body

    async def post(
        self,
        stage: str,
        path: str,
        payload: dict[str, Any],
        timeout: float = PREDICT_TIMEOUT,
    ) -> Any:
        """
        段階の API の経路を POST で呼び, JSON を返す関数

        Parameters
        ----------
        stage: str
            段階の鍵
        path: str
            段階の API の経路 (mount の頭を除いた形)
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
        表にある段階の API の経路を呼び, JSON を返す関数

        Parameters
        ----------
        method: str
            GET か POST
        stage: str
            段階の鍵
        path: str
            段階の API の経路
        params: Optional[dict[str, str]] = None
            クエリ
        payload: Optional[dict[str, Any]] = None
            送る JSON
        timeout: Optional[float] = None
            秒数の上限, None の場合は既定

        Returns
        ----------
        body: Any
            段階が返した JSON

        Raises
        ----------
        StageError
            get と同じ場合
        """
        # 表に無い経路は呼ばない (ML-Studio の確認を通らない呼び出しのため)
        allowed = any(
            key in (None, stage)
            and verb == method
            and pattern.fullmatch(path) is not None
            for key, verb, pattern in ALLOWED_CALLS
        )
        if not allowed or stage not in self.apis:
            raise AssertionError(
                f"呼べない段階の経路です: {method} {stage} {path}"
            )
        transport = httpx.ASGITransport(app=self.apis[stage])
        try:
            async with httpx.AsyncClient(
                transport=transport, base_url="http://stage"
            ) as client:
                response = await asyncio.wait_for(
                    client.request(method, path, params=params, json=payload),
                    timeout or self.timeout,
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
    付ける (11 の節の「段に分けた問題」)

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
        "state": body["state"],
        "summary": text(body.get("summary")) or "",
        "back": back if back in STAGE_NAMES else None,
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
        remaining_sec, part (段に分けた問題の段の名前か None). 識別子が
        形に合わなければ None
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
    item = {
        "job": job["id"],
        "state": text(job.get("state")) or "unknown",
        "started_at": text(job.get("created_at")),
        "finished_at": text(job.get("finished_at")),
        "epoch": epoch,
        "elapsed_sec": elapsed,
        "remaining_sec": number(job.get("remaining_sec")),
        "part": part_name(job.get("part")),
    }

    return item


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


def judge_warning(history: Any) -> str:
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

    # 損失が NaN か無限大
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

    # 検証の損失が最良の値より下がらないまま, 検証を重ねた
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

    return picked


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
        decided, verdict, reason, next, headline, headline_note, points.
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
    }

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
        段階の理由. 無ければ None)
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
    推論パッケージが問題のものかを調べる関数 (11 の節の「問題の推論パッケージ」)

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
    home = os.environ.get(HOME_ENV)
    base = Path(home) if home else Path.home() / ".ml-studio"
    path = base / PHOTO_DIR_NAME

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
        "写真が大きすぎます (10 MB まで). 写真を縮めてから, もう一度送って"
        "ください",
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
            "写真の送信が途中で切れました. 電波を確かめて, もう一度送って"
            "ください",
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
    too_big = HTTPException(413, "体が大きすぎます")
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
        "写真が送られていません. 写真を 1 枚選んで, もう一度送ってください",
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
        "Mac の中の置き場に写真を書けませんでした. Mac の空きを確かめて, "
        "もう一度送ってください",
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


# 次の秒の待ちに足す余裕の秒 (スリープの誤差で秒の手前に戻らないため)
NEXT_SECOND_MARGIN_SEC = 0.01


async def wait_until_next_second(moment: datetime) -> None:
    """
    次の秒になるまで待つ関数

    Parameters
    ----------
    moment: datetime
        今の時刻
    """
    fraction = moment.microsecond / 1_000_000
    await asyncio.sleep(1 - fraction + NEXT_SECOND_MARGIN_SEC)


async def settle_now(
    stages: Any, clock: Callable[[], datetime], start: datetime
) -> datetime:
    """
    終わったジョブの終了時刻を確定させてから知らせの now を決める関数

    学習の段階は終わったジョブの終了時刻を一覧を読み直したときに付ける.
    Mac の画面を誰も開いていないと読み直すのは知らせの呼び出しだけなので,
    先に 1 度読んで時刻を確定させてから now を取る. 時刻は秒までで付くので,
    now は今の秒の 1 つ前にする (これから付く時刻が now 以下の秒に混ざり,
    次の回で取りこぼすのを避けるため). ただし, 今の秒に付いたジョブで
    since より後の物 (今の回で返す見込みのある物) があるときだけ, 次の秒
    まで待って今の秒を now にする

    Parameters
    ----------
    stages: Any
        段階の呼び出し
    clock: Callable[[], datetime]
        今の時刻を返す関数
    start: datetime
        前の回の now (since)

    Returns
    ----------
    now: datetime
        知らせの now (since より小さくならない)
    """
    body = await stages.get("train", "/jobs")
    read_at = clock()
    this_second = read_at.replace(microsecond=0)
    stamps = [
        stamp
        for job in dicts(body)
        if pick_job(job) is not None
        and (stamp := parse_time(job.get("finished_at"))) is not None
    ]
    next_second = this_second + timedelta(seconds=1)
    contested = any(
        start < stamp and this_second <= stamp < next_second
        for stamp in stamps
    )
    if contested:
        await wait_until_next_second(read_at)
        now = this_second
    else:
        now = this_second - timedelta(seconds=1)

    # 時計が戻っても since より小さくしない
    return max(now, start)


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

    トークンの確かめは ML-Studio の check_token が行うので, ここでは持たない

    Parameters
    ----------
    title: str
        ML-Studio の名前
    version: str
        ML-Studio の版
    apis: Optional[Mapping[str, ASGIApp]] = None
        段階の鍵 (problem, data, model, train, infer) ごとの段階の API,
        None の場合は段階を呼ぶ経路が全て 502 になる
    timeout: float = STAGE_TIMEOUT
        段階の API の 1 回の呼び出しの秒数の上限
    photo_dir: Optional[Path] = None
        写真の一時の置き場, None の場合は ML_STUDIO_HOME の下の
        mobile-photos (作るときに中の残りを消す)
    clock: Optional[Callable[[], datetime]] = None
        今の時刻 (時差付き) を返す関数, None の場合は Mac の今の時刻
    pairing: Optional[PairingCodes] = None
        接続コードの交換 (POST /pair) を持つ物, None の場合は /pair が無い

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
    # 取得に成功した結果だけをキャッシュする. 取得中の物は inflight で共有する
    verdicts: dict[tuple[str, str, str], tuple[datetime, str]] = {}
    inflight: dict[tuple[str, str, str], asyncio.Future[str]] = {}
    clean_photo_dir(photos)

    @api.exception_handler(404)
    def not_found(request: Request, error: Exception) -> JSONResponse:
        """
        スマホ用の API の 404 を利用者向けの文で返す関数

        経路が無いときは ML-Studio が決めた文にし, 経路の中で決めた固有の文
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
            ML-Studio が決めた文 (段階の名前だけを入れる) の 502
        """
        name = STAGE_NAMES.get(error.stage, error.stage)
        response = JSONResponse(
            {
                "detail": f"{name}のアプリが答えられません. Mac の ML-Studio を"
                "起動し直してから, もう一度試してください"
            },
            status_code=502,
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
            404 の文に入れる名前 (問題, ジョブ, 推論パッケージ)

        Returns
        ----------
        None
        """
        if not is_identifier(value):
            raise HTTPException(
                404, f"{label}が見つかりません. 一覧を読み直してください"
            )

    if pairing is not None:

        @api.post("/pair")
        async def pair(request: Request) -> JSONResponse:
            """
            接続コードを, そのスマホだけのトークンと交換する関数

            トークン無しで呼べる唯一の経路 (ML-Studio の check_token が通す).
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
                体が上限を超えれば 413, 失敗が多すぎれば 429 (体の形の誤りは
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
                        "detail": "つないでいるスマホが多すぎます. "
                        "使わないスマホを切り離してください"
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
                    {"detail": "体が大きすぎます"}, status_code=413
                )
                return response
            response = JSONResponse(
                {
                    "detail": "接続コードが合わないか, 期限が切れています. "
                    "ML-Studio を動かしている Mac の端末で Enter を押し, "
                    "新しい QR コードを読み直してください"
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
            "now": clock().isoformat(timespec="seconds"),
        }

        return body

    async def read_progress(
        stage: str, problem: str, part: Optional[str] = None
    ) -> Optional[dict[str, Any]]:
        """
        段階の進みを読み, 読めない段階は None にする関数

        Parameters
        ----------
        stage: str
            段階の鍵
        problem: str
            問題の識別子
        part: Optional[str] = None
            段に分けた問題で読む段の名前, None の場合は段を渡さない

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

        return pick_progress(body)

    @api.get("/problems")
    async def list_problems() -> dict[str, Any]:
        """
        問題ごとの識別子と名前と段階ごとの進みを返す関数

        段に分けた問題では, 段ごとの進みと, それから決めた段を選ばない進みを
        返す (11 の節の「段に分けた問題」)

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
        limit = asyncio.Semaphore(MAX_CONCURRENT)

        async def limited(
            key: str, problem: str, part: Optional[str]
        ) -> Optional[dict[str, Any]]:
            async with limit:
                return await read_progress(key, problem, part)

        # 読む進みの並び (問題, 段階の鍵, 段. 段を選ばない進みは段が None)
        calls: list[tuple[str, str, Optional[str]]] = []
        for item in problems:
            parts = part_names(item.get("parts"))
            for key in STAGE_NAMES:
                if not parts or key not in PART_STAGES or key == "problem":
                    calls.append((item["id"], key, None))
            for part in parts:
                calls.extend((item["id"], key, part) for key in PART_STAGES)
        results = await asyncio.gather(
            *(limited(key, problem, part) for problem, key, part in calls)
        )
        found = {
            call: result for call, result in zip(calls, results, strict=True)
        }
        items = []
        for item in problems:
            parts = part_names(item.get("parts"))
            progress = {
                key: (
                    overall_progress(
                        [
                            (part, found[(item["id"], key, part)])
                            for part in parts
                        ]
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
            parts = run_id.split("/") if isinstance(run_id, str) else []
            if (
                not is_identifier(project)
                or len(parts) != 3
                or not all(is_identifier(part) for part in parts)
            ):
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
                        history = await stages.get(
                            "train",
                            f"/projects/{project}/runs/{run_id}/history",
                        )
                    except StageError as error:
                        # 失敗は持たない (次の取得でやり直す)
                        mine.set_exception(error)
                        mine.exception()
                        return WARNING_NONE
                warning = judge_warning(history)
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
            remaining_sec, warning)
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
        # 読めなければ 400 (利用者向けの文に決まりは書かない)
        start = parse_time(since)
        if start is None:
            raise HTTPException(
                400,
                "終わりの知らせの時刻を読めませんでした. "
                "アプリを開き直しても直らなければ, アプリを更新してください",
            )

        now = await settle_now(stages, clock, start)
        body = await stages.get("train", "/jobs")
        found: list[tuple[datetime, dict[str, Any]]] = []
        # 動いているジョブの数. ML-Mobile がこれを見て, 0 より大きい間は
        # 確認の間隔を縮める (終わりを早く知らせるため)
        running = 0
        for job in dicts(body):
            finished = parse_time(job.get("finished_at"))
            picked = pick_job(job)
            if picked is not None and picked["state"] in RUNNING_STATES:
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
                        "finished_at": picked["finished_at"],
                    },
                )
            )
        found.sort(key=lambda pair: pair[0])
        items = [item for _, item in found]

        return {
            "now": now.isoformat(timespec="seconds"),
            "items": items,
            "running": running,
        }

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
            "x": "epoch",
            "monitor": monitor,
            "series": [],
        }

        # 実験が無いか, 経路に使えない値なら, 段階を呼ばずに空の系列
        project, run_id = info_body.get("project_id"), info_body.get("run_id")
        parts = run_id.split("/") if isinstance(run_id, str) else []
        if (
            not is_identifier(project)
            or len(parts) != 3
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

    async def read_bundles(problem: str) -> list[dict[str, Any]]:
        """
        推論の段階の推論パッケージのうち, 問題のものを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        bundles: list[dict[str, Any]]
            問題の推論パッケージ (識別子が形に合う物だけ)
        """
        body = await stages.get("infer", "/bundles")
        bundles = [
            bundle
            for bundle in dicts(body)
            if is_identifier(bundle.get("id")) and belongs_to(bundle, problem)
        ]

        return bundles

    async def read_bundle_parts(problem: str) -> dict[str, str]:
        """
        問題の推論パッケージの識別子から, 作った段の名前への対応を読む関数

        Parameters
        ----------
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
            id, bundle, kind, created_at, brief, experiment_verdict, job,
            part, chain
        """
        chain = pick_chain(result.get("chain"))
        item = {
            "id": result["id"],
            "bundle": text(bundle.get("name")) or "",
            "kind": bundle_kind(bundle),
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
        bundles, parts = await asyncio.gather(
            read_bundles(problem), read_bundle_parts(problem)
        )
        limit = asyncio.Semaphore(MAX_CONCURRENT)

        async def read_results(bundle: dict[str, Any]) -> Any:
            async with limit:
                try:
                    return await stages.get(
                        "infer", "/results", {"bundle": bundle["id"]}
                    )
                except StageError as error:
                    return error

        # 失敗した推論パッケージの結果だけを除く (全てのパッケージが失敗したときは 502)
        bodies = await asyncio.gather(
            *(read_results(bundle) for bundle in bundles)
        )
        failures = [b for b in bodies if isinstance(b, StageError)]
        if failures and len(failures) == len(bodies):
            raise failures[0]
        items = [
            result_item(bundle, result, parts)
            for bundle, body in zip(bundles, bodies, strict=True)
            if not isinstance(body, StageError)
            for result in dicts(body)
            if is_identifier(result.get("id"))
        ]
        items.sort(key=lambda item: item["created_at"] or "", reverse=True)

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
                "新しい結果を確認する時刻を読めませんでした. "
                "アプリを開き直しても直らなければ, アプリを更新してください",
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
                return await read_bundle_parts(problem)

        part_maps = dict(
            zip(
                chained,
                await asyncio.gather(*map(limited_parts, chained)),
                strict=True,
            )
        )

        async def read_results(bundle: dict[str, Any]) -> Any:
            async with limit:
                try:
                    return await stages.get(
                        "infer", "/results", {"bundle": bundle["id"]}
                    )
                except StageError as error:
                    return error

        tasks = [
            asyncio.create_task(read_results(bundle)) for bundle, _ in owners
        ]
        try:
            if tasks:
                await asyncio.wait(tasks, timeout=RECENT_TIMEOUT_SEC)
        finally:
            # 間に合わなかった取得と, リクエストの取り消しで残った取得を
            # 取り消し, 終わるのを待つ (取り消した物は取得できなかった物)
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
        問題の推論の結果 1 件の詳細を返す関数 (11 の節の「結果の詳細」)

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
        missing = "結果が見つかりません. 一覧を読み直してください"
        try:
            body = await stages.get("infer", f"/results/{result}")
        except StageError as error:
            if error.status == 404:
                raise HTTPException(404, missing) from error
            raise
        bundles, parts = await asyncio.gather(
            read_bundles(problem), read_bundle_parts(problem)
        )
        found = body if isinstance(body, dict) else {}
        owner = next(
            (b for b in bundles if b["id"] == found.get("bundle_id")), None
        )
        if owner is None or found.get("id") != result:
            raise HTTPException(404, missing)
        item = result_item(owner, found, parts)
        item["brief"] = pick_brief_detail(found.get("brief"))
        verdict = found.get("experiment_verdict")
        item["experiment_verdict"]["text"] = short_text(
            verdict.get("text") if isinstance(verdict, dict) else None,
            MAX_VERDICT_TEXT_CHARS,
        )

        return item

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
            read_bundles(problem), read_bundle_parts(problem)
        )
        items = [
            {
                "id": bundle["id"],
                "name": text(bundle.get("name")) or "",
                "kind": bundle_kind(bundle),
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
                "他の写真を処理中です. しばらく待ってから, もう一度送って"
                "ください",
            )
        async with busy:
            body = await infer_photo(bundle, request)

        return body

    async def infer_photo(bundle: str, request: Request) -> dict[str, Any]:
        """
        写真を読み, 確かめ, 推論して v1 の項目を返す関数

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
                "写真の種類に対応していません (JPEG と PNG だけ). JPEG か PNG "
                "の写真を選び直してください",
            )
        unreadable = HTTPException(
            400, "写真が読めません. 別の写真を選んでください"
        )
        size = photo_size(data, extension)
        if size is None or min(size) <= 0:
            raise unreadable
        if size[0] * size[1] > MAX_PHOTO_PIXELS:
            raise HTTPException(
                400,
                "写真の画素が多すぎます (4000 万画素まで). 写真を縮めてから, "
                "もう一度送ってください",
            )

        # 推論の前に推論パッケージを確かめる (写真を書かず, 段階も呼ばない)
        found = [
            item
            for item in dicts(await stages.get("infer", "/bundles"))
            if item.get("id") == bundle
        ]
        if not found:
            raise HTTPException(
                404, "推論パッケージが見つかりません. 一覧を読み直してください"
            )
        if found[0].get("accepts_photo") is not True:
            raise HTTPException(
                400,
                "この推論パッケージは写真を受け付けません. "
                "写真を受け付けるパッケージを選んでください",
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
                        "推論パッケージが見つかりません. 一覧を読み直してください",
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
            remaining_sec

        Raises
        ----------
        HTTPException
            ジョブが無い (404), 動いていない (409)
        """
        check_identifier(job, "ジョブ")
        missing = HTTPException(
            404, "ジョブが見つかりません. 一覧を読み直してください"
        )
        ended = HTTPException(
            409, "このジョブはもう終わっています. 一覧を読み直してください"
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
            raise HTTPException(
                409,
                "学習の後の処理中なので止められません. 終わるまで待って"
                "ください",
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
                raise HTTPException(
                    409,
                    "学習を止められませんでした. Mac の ML-Studio の画面で"
                    "止めてください",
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

        ジョブが動いているかは調べず, 学習・評価の段階の判定に任せる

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
            ジョブが無い (404), このジョブの設定で開始できない (400),
            ジョブが終わっていないか学習の環境を準備中か, 同じジョブの
            やり直しを処理中 (409), 段階が応答しない (502)
        """
        # 処理中の同じジョブは段階を呼ばずに断る
        check_identifier(job, "ジョブ")
        if job in rerunning:
            raise HTTPException(
                409,
                "このジョブのやり直しを処理中です. しばらく待ってから, "
                "一覧を読み直してください",
            )
        silent = HTTPException(
            502,
            "学習・評価の段階が応答しません. 一覧を読み直して, 学習が"
            "始まっていなければ, もう一度試してください",
        )
        # 段階の rerun を 1 回だけ呼び, 誤りを ML-Studio の文に替える
        rerunning.add(job)
        try:
            result = await stages.call(
                "POST", "train", f"/jobs/{job}/rerun", timeout=RERUN_TIMEOUT
            )
        except StageError as error:
            if error.status == 404:
                raise HTTPException(
                    404, "ジョブが見つかりません. 一覧を読み直してください"
                ) from error
            if error.status == 409:
                raise HTTPException(
                    409,
                    "このジョブはまだ終わっていないか, 学習の環境を準備して"
                    "います. 終わってから, もう一度試してください",
                ) from error
            if error.status == 400:
                raise HTTPException(
                    400,
                    "このジョブの設定では学習を開始できません. Mac の "
                    "ML-Studio の画面で確認してください",
                ) from error
            raise silent from error
        finally:
            rerunning.discard(job)
        # 開始した直後で判定の材料が無いので, 警告は null
        picked = pick_job(result) if isinstance(result, dict) else None
        if picked is None:
            raise silent
        item = {**picked, "warning": None}

        return item

    return api
