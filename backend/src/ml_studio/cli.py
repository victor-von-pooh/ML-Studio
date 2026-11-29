import argparse
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable

import uvicorn

from ml_studio.app import ALLOWED_HOSTS, create_app, get_token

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
    parser.add_argument("--host", default="127.0.0.1", help="待ち受けるホスト")
    parser.add_argument("--port", type=int, default=8760, help="ポート番号")
    parser.add_argument(
        "--allowed-host", action="append", default=[],
        help="受け付けるホスト名を足す (何度も渡せる)"
    )
    parser.add_argument(
        "--open", action="store_true",
        help="起動したらトークン付きの URL を既定のブラウザで開く"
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


def opener(platform: str) -> str | None:
    """
    URL を既定のブラウザで開くコマンドを選ぶ関数

    Parameters
    ----------
    platform: str
        sys.platform の値

    Returns
    ----------
    command: str | None
        macOS は open, Linux は xdg-open. 使えなければ None
    """
    name = "open" if platform == "darwin" else (
        "xdg-open" if platform.startswith("linux") else None
    )
    command = name if name and shutil.which(name) else None

    return command


def open_when_ready(
    url: str, started: Callable[[], bool], platform: str = sys.platform,
    timeout: float = 60.0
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
            [command, url], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except OSError:
        return False

    return True


def main() -> None:
    """
    殻を起動する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    args = parse_args()

    # 127.0.0.1 の他のホストでは, 他の端末から使える可能性を警告
    if args.host != "127.0.0.1":
        print(
            f"警告: {args.host} で待ち受けます. トークンを知る人は, "
            "手元のファイルを読み, 書き込めます",
            flush=True
        )

    # 起動ごとのトークン付きの URL の表示
    # (全てのアドレスで待ち受ける場合も手元のブラウザで開ける URL)
    # 段階のアプリが起動を止める場合 (読めない自作の部品など) の理由の表示
    hosts = allowed_hosts(args.host, args.allowed_host)
    try:
        app = create_app(token=get_token(None), allowed_hosts=hosts)
    except ValueError as error:
        print(f"起動できません: {error}", flush=True)
        raise SystemExit(1) from error
    shown = "127.0.0.1" if args.host in ANY_HOSTS else args.host
    if ":" in shown:
        # URL の中の IPv6 のアドレスの角括弧での囲み
        shown = f"[{shown}]"
    url = f"http://{shown}:{args.port}/api/auth?token={app.state.token}"
    print(f"ML-Studio を開く: {url}", flush=True)
    server = uvicorn.Server(
        uvicorn.Config(app, host=args.host, port=args.port, workers=1)
    )
    if args.open:
        # 自分のサーバーの起動を待つので別のスレッドで開く (終われば消える)
        threading.Thread(
            target=open_when_ready, args=(url, lambda: server.started),
            daemon=True
        ).start()
    server.run()


if __name__ == "__main__":
    main()
