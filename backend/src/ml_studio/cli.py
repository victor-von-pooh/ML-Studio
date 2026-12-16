import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Optional, TextIO

import uvicorn

from ml_studio.app import ALLOWED_HOSTS, create_app, get_token
from ml_studio.mobile import (
    PairingCodes,
    check_listen_host,
    check_mobile_host,
    check_shell_token,
    connect_text,
    get_mobile_token,
    is_e2e_loopback,
)
from ml_studio.version import studio_version

# 全てのアドレスで待ち受けるホスト
ANY_HOSTS = ("0.0.0.0", "::")


def parse_args() -> argparse.Namespace:
    """
    コマンドライン引数を読み込む関数

    Parameters
    ----------
    None

    Returns
    ----------
    args: argparse.Namespace
        コマンドライン引数
    """
    parser = argparse.ArgumentParser(prog="ml-studio")
    parser.add_argument(
        "--version",
        action="version",
        version=f"ML-Studio {studio_version().label}",
        help="動いている ML-Studio のバージョンを出して終わる",
    )
    parser.add_argument("--host", default="127.0.0.1", help="待ち受けるホスト")
    parser.add_argument("--port", type=int, default=8760, help="ポート番号")
    parser.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="受け付けるホスト名を足す (何度も渡せる)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="起動したらトークン付きの URL を既定のブラウザで開く",
    )
    parser.add_argument(
        "--mobile",
        action="store_true",
        help="スマホ用の API を載せる (--host は Tailscale の IP だけ)",
    )
    parser.add_argument(
        "--mobile-host",
        help="ML-Mobile がつなぐこの Mac の MagicDNS の名前 (.ts.net)",
    )
    args = parser.parse_args()

    return args


def allowed_hosts(host: str, extra: list[str]) -> list[str]:
    """
    受け付けるホスト名を決める関数

    Parameters
    ----------
    host: str
        待ち受けるホスト
    extra: list[str]
        --allowed-host で足したホスト名

    Returns
    ----------
    hosts: list[str]
        127.0.0.1 と localhost, 足したホスト名, 名前で待ち受ける場合は
        そのホスト (表示する URL で開けるように)
    """
    # 重なりを除いた並び
    hosts = [*ALLOWED_HOSTS]
    named = [] if host in ANY_HOSTS else [host]
    for name in [*named, *extra]:
        if name not in hosts:
            hosts.append(name)

    return hosts


def opener(platform: str) -> Optional[str]:
    """
    URL を既定のブラウザで開くコマンドを選ぶ関数

    Parameters
    ----------
    platform: str
        sys.platform の値

    Returns
    ----------
    command: Optional[str]
        macOS は open, Linux は xdg-open. 使えなければ None
    """
    name = (
        "open"
        if platform == "darwin"
        else ("xdg-open" if platform.startswith("linux") else None)
    )
    command = name if name and shutil.which(name) else None

    return command


def open_when_ready(
    url: str,
    started: Callable[[], bool],
    platform: str = sys.platform,
    timeout: float = 60.0,
) -> bool:
    """
    自分のサーバーが起動したら URL を既定のブラウザで開く関数

    Parameters
    ----------
    url: str
        開く URL
    started: Callable[[], bool]
        自分のサーバーが起動したかを返す処理 (他のプロセスが同じポートを
        持っているだけでは True にならない)
    platform: str
        sys.platform の値
    timeout: float
        起動を待つ秒数

    Returns
    ----------
    opened: bool
        開くコマンドを動かせたら True. 使えない, 起動しない, 動かせない
        場合は False (URL は端末に出ているので何もしない)
    """
    command = opener(platform)
    if command is None:
        return False
    deadline = time.monotonic() + timeout
    while not started():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)
    try:
        subprocess.Popen(
            [command, url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False

    return True


def check_mobile_args(args: argparse.Namespace) -> None:
    """
    スマホ用の API の起動の引数を確かめる関数

    Parameters
    ----------
    args: argparse.Namespace
        コマンドライン引数

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        --mobile で --host が Tailscale の IP でない, --mobile-host が
        MagicDNS の名前の形でない, --mobile 無しで --mobile-host を渡した
        場合
    """
    if not args.mobile:
        if args.mobile_host is not None:
            raise ValueError(
                "--mobile-host が --mobile 無しで渡されました。--mobile と"
                "共に渡してください。"
            )
        return
    check_listen_host(args.host)
    if args.mobile_host is not None:
        check_mobile_host(args.mobile_host)


def can_read_enter(stream: TextIO) -> bool:
    """
    端末の Enter を読んでよいかを調べる関数

    Parameters
    ----------
    stream: TextIO
        端末の入力

    Returns
    ----------
    readable: bool
        端末で, かつプロセスが前面の場合だけ True (背景で読むと SIGTTIN で
        止まるため)
    """
    readable = False
    try:
        if stream.isatty():
            readable = os.tcgetpgrp(stream.fileno()) == os.getpgrp()
    except (OSError, ValueError, AttributeError):
        readable = False

    return readable


def watch_enter(stream: TextIO, reissue: Callable[[], None]) -> None:
    """
    端末の Enter ごとに接続コードを出し直す関数

    Parameters
    ----------
    stream: TextIO
        端末の入力 (1 行ごとに読み, 終わりで止まる)
    reissue: Callable[[], None]
        新しい接続コードと QR コードを出す関数

    Returns
    ----------
    None
    """
    for _ in stream:
        reissue()


def main() -> None:
    """
    ML-Studio を起動する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    args = parse_args()

    # スマホ用の API の待ち受けと名前と, 2 つのトークンの確認
    # (段階のアプリを作る前)
    try:
        check_mobile_args(args)
        token = get_token(None)
        mobile_token: Optional[str] = None
        if args.mobile:
            check_shell_token(token)
            mobile_token = get_mobile_token(token)
    except ValueError as error:
        print(f"起動できません: {error}", flush=True)
        raise SystemExit(1) from error

    # 試験の起動 (ML-Mobile の E2E テスト) で 127.0.0.1 を許したことの表示
    if args.mobile and is_e2e_loopback(args.host):
        print(
            "警告: 環境変数 ML_STUDIO_E2E_LOOPBACK により、試験用に "
            "--mobile を 127.0.0.1 で待ち受けます。普段の使い方では"
            "設定しないでください (残っていれば消してください)。",
            flush=True,
        )

    # 127.0.0.1 の他のホストでは, 他の端末から使える可能性を警告
    if args.host != "127.0.0.1":
        print(
            f"警告: {args.host} で待ち受けます。"
            "トークンを知る人は手元のファイルを読み書きできます。",
            flush=True,
        )

    # 起動ごとのトークン付きの URL の表示
    # (全てのアドレスで待ち受ける場合も手元のブラウザで開ける URL)
    # 段階のアプリが起動を止める場合 (読めない自作の部品など) の理由の表示
    # (--mobile-host の名前の受け付けるホスト名への追加)
    extra = [*args.allowed_host]
    if args.mobile_host is not None:
        extra.append(args.mobile_host)
    hosts = allowed_hosts(args.host, extra)
    try:
        app = create_app(
            token=token,
            allowed_hosts=hosts,
            mobile_token=mobile_token,
            mobile=args.mobile,
        )
    except ValueError as error:
        print(f"起動できません: {error}", flush=True)
        raise SystemExit(1) from error
    shown = "127.0.0.1" if args.host in ANY_HOSTS else args.host
    if ":" in shown:
        # URL の中の IPv6 のアドレスの角括弧での囲み
        shown = f"[{shown}]"
    url = f"http://{shown}:{args.port}/api/auth?token={app.state.token}"
    print(f"ML-Studio のバージョン: {studio_version().label}", flush=True)
    print(f"ML-Studio を開く: {url}", flush=True)
    if args.mobile:
        # ML-Mobile とつなぐ QR コードと同じ中身の文か, 名前が無い知らせ
        # (起動ごとの接続コード. 期限切れは端末の Enter で出し直す)
        pairing: PairingCodes = app.state.pairing

        def show_code() -> None:
            print(
                connect_text(args.mobile_host, args.port, pairing.issue()),
                flush=True,
            )

        show_code()
        if args.mobile_host is not None and can_read_enter(sys.stdin):
            threading.Thread(
                target=watch_enter, args=(sys.stdin, show_code), daemon=True
            ).start()
    # X-Forwarded-For などのヘッダーでの接続の相手 (request.client) の
    # 差し替えの停止
    server = uvicorn.Server(
        uvicorn.Config(
            app, host=args.host, port=args.port, workers=1, proxy_headers=False
        )
    )
    if args.open:
        # 自分のサーバーの起動を待つので別のスレッドで開く (終われば消える)
        threading.Thread(
            target=open_when_ready,
            args=(url, lambda: server.started),
            daemon=True,
        ).start()
    server.run()


if __name__ == "__main__":
    main()
