"""
ML-Studio を新しいバージョン (git のタグ) に更新するスクリプト (make update)

1 回で次の順に進める. 手元にコミットしていない変更があれば, 何も変えずに
止まる (使う人の変更を消さないため). 標準の Python だけで動く.

1. 手元の変更の確認 (追跡しているファイル, submodule, 追跡していない
   ファイル)
2. origin からタグを取る
3. 上げる先のタグを決める (VERSION を渡さなければ, 一番新しい
   v<major>.<minor>.<patch>)
4. 今の環境に足した extra を調べる (make extras で足したもの)
5. タグのコミットに切り替え, submodule もそのコミットの記録に合わせる
6. 切り替えた先の make setup で, 依存と足した extra を入れ直す
   (切り替えた先のバージョンの入れ方で入れるため)

流れと決まりは docs/DESIGN.md の 8 の節の「更新」
"""
import argparse
import io
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

# ML-Studio の checkout の一番上
ROOT = Path(__file__).resolve().parent.parent

# バージョンのタグの形
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")

# 手元の変更の一覧に出す行の数の上限
MAX_SHOWN = 20

# コマンドを動かす処理 (引数の列と場所を渡し, 終わりのコードと出力を返す)
Runner = Callable[[Sequence[str], Path], Tuple[int, str]]

# 依存を入れ直す処理 (足した extra の並びと場所を渡し, 終わりのコードを
# 返す)
Installer = Callable[[List[str], Path], int]


def run_command(args: Sequence[str], cwd: Path) -> Tuple[int, str]:
    """
    コマンドを動かし, 終わりのコードと出力を返す関数

    Parameters
    ----------
    args: Sequence[str]
        コマンドと引数
    cwd: Path
        動かす場所

    Returns
    ----------
    result: Tuple[int, str]
        終わりのコードと, 標準出力と標準エラーをまとめた出力. コマンドが
        無ければ 127
    """
    try:
        done = subprocess.run(
            list(args), cwd=cwd, capture_output=True, text=True
        )
    except OSError as error:
        return 127, str(error)
    result = (done.returncode, (done.stdout + done.stderr).strip())

    return result


def run_setup(extras: List[str], root: Path) -> int:
    """
    切り替えた先の make setup で依存を入れ直す関数

    Parameters
    ----------
    extras: List[str]
        入れ直す extra の名前
    root: Path
        ML-Studio の checkout の一番上

    Returns
    ----------
    code: int
        make setup の終わりのコード
    """
    # 出力は端末にそのまま流す (ダウンロードに時間がかかるため)
    args = ["make", "setup"]
    if extras:
        args.append(f"EXTRAS={' '.join(extras)}")
    code = subprocess.run(args, cwd=root).returncode

    return code


def tag_key(tag: str) -> Tuple[int, int, int]:
    """
    タグを新しさの順に並べるためのキーを返す関数

    Parameters
    ----------
    tag: str
        v<major>.<minor>.<patch> の形のタグ

    Returns
    ----------
    key: Tuple[int, int, int]
        major, minor, patch の数
    """
    found = TAG.match(tag)
    assert found is not None
    key = (int(found[1]), int(found[2]), int(found[3]))

    return key


def local_changes(root: Path, run: Runner) -> Optional[List[str]]:
    """
    手元の変更 (コミットしていないもの) の一覧を返す関数

    Parameters
    ----------
    root: Path
        ML-Studio の checkout の一番上
    run: Runner
        コマンドを動かす処理

    Returns
    ----------
    changes: Optional[List[str]]
        git status の行の並び (変更が無ければ空). 調べられなければ None
    """
    # submodule の中の変更と, 記録と違うコミットも変更として数える.
    # 追跡していないファイルも数える (.gitignore にあるものは数えない)
    code, output = run(
        [
            "git", "status", "--porcelain", "--ignore-submodules=none",
            "--untracked-files=normal",
        ],
        root,
    )
    if code != 0:
        return None
    changes = [line for line in output.splitlines() if line.strip()]

    return changes


def version_tags(root: Path, run: Runner) -> List[str]:
    """
    バージョンのタグを古い順に返す関数

    Parameters
    ----------
    root: Path
        ML-Studio の checkout の一番上
    run: Runner
        コマンドを動かす処理

    Returns
    ----------
    tags: List[str]
        v<major>.<minor>.<patch> の形のタグの並び
    """
    code, output = run(["git", "tag", "--list", "v*"], root)
    names = output.split() if code == 0 else []
    tags = sorted((name for name in names if TAG.match(name)), key=tag_key)

    return tags


def commit_of(ref: str, root: Path, run: Runner) -> Optional[str]:
    """
    参照のコミットを返す関数

    Parameters
    ----------
    ref: str
        HEAD かタグの名前
    root: Path
        ML-Studio の checkout の一番上
    run: Runner
        コマンドを動かす処理

    Returns
    ----------
    commit: Optional[str]
        コミットの値. 無ければ None
    """
    code, output = run(
        ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        root,
    )
    commit = output if code == 0 and output else None

    return commit


def describe(root: Path, run: Runner) -> str:
    """
    今のコミットのバージョンを短く返す関数

    Parameters
    ----------
    root: Path
        ML-Studio の checkout の一番上
    run: Runner
        コマンドを動かす処理

    Returns
    ----------
    name: str
        タグ (v0.1.0), タグの後のコミット (v0.1.0-3-g1a2b3c4), タグの無い
        コミット (1a2b3c4) のどれか
    """
    code, output = run(
        [
            "git", "describe", "--tags", "--match", "v[0-9]*",
            "--always", "--abbrev=7",
        ],
        root,
    )
    name = output if code == 0 and output else "不明"

    return name


def added_extras(root: Path, run: Runner) -> Optional[List[str]]:
    """
    今の環境に足した extra を調べる関数

    Parameters
    ----------
    root: Path
        ML-Studio の checkout の一番上
    run: Runner
        コマンドを動かす処理

    Returns
    ----------
    extras: Optional[List[str]]
        足した extra の名前の並び (環境が無ければ空). 調べられなければ
        None
    """
    python = root / "backend" / ".venv" / "bin" / "python"
    if not python.exists():
        return []
    code, output = run(
        [str(python), str(root / "scripts" / "check_extras.py"),
         "--installed"],
        root / "backend",
    )
    extras = output.split() if code == 0 else None

    return extras


def choose_tag(
    tags: List[str], wanted: Optional[str]
) -> Tuple[Optional[str], Optional[str]]:
    """
    上げる先のタグを決める関数

    Parameters
    ----------
    tags: List[str]
        バージョンのタグ (古い順)
    wanted: Optional[str]
        VERSION で渡したタグ (無ければ None)

    Returns
    ----------
    result: Tuple[Optional[str], Optional[str]]
        上げる先のタグと, 決められないときの理由 (どちらか一方が None)
    """
    if wanted is not None:
        if wanted in tags:
            return wanted, None
        known = " ".join(reversed(tags)) or "無し"
        return None, f"{wanted} というタグはありません. 選べるタグ: {known}"
    if not tags:
        return None, (
            "バージョンのタグ (v0.1.0 の形) がまだありません. "
            "タグが出るまで更新できません"
        )

    return tags[-1], None


def update(
    root: Path,
    wanted: Optional[str],
    run: Runner = run_command,
    install: Installer = run_setup,
) -> int:
    """
    ML-Studio をタグのバージョンに更新する関数

    Parameters
    ----------
    root: Path
        ML-Studio の checkout の一番上
    wanted: Optional[str]
        VERSION で渡したタグ (無ければ一番新しいタグ)
    run: Runner
        コマンドを動かす処理
    install: Installer
        依存を入れ直す処理

    Returns
    ----------
    code: int
        更新できたか, 既に上げる先のバージョンで依存を入れ直せたら 0,
        止まったら 1
    """
    # 1. 手元の変更の確認 (あれば何も変えずに止める)
    changes = local_changes(root, run)
    if changes is None:
        print("git で ML-Studio の状態を読めないので, 更新を止めました.")
        print("ML-Studio を git clone した場所で make update を実行してください")
        return 1
    if changes:
        print("手元にコミットしていない変更があるので, 更新を止めました. "
              "何も変えていません.")
        for line in changes[:MAX_SHOWN]:
            print(f"  {line}")
        if len(changes) > MAX_SHOWN:
            print(f"  ほか {len(changes) - MAX_SHOWN} 件")
        print("変更を残すなら, git stash などで退けてから make update を"
              "実行してください. 要らない変更なら, 消してから実行してください")
        return 1

    # 2. origin からタグを取る
    code, output = run(["git", "fetch", "--tags", "origin"], root)
    if code != 0:
        print("origin からタグを取れないので, 更新を止めました. "
              "何も変えていません.")
        print(output)
        return 1

    # 3. 上げる先のタグ
    tag, reason = choose_tag(version_tags(root, run), wanted)
    if tag is None:
        print(f"更新を止めました. {reason}")
        return 1
    head = commit_of("HEAD", root, run)
    target = commit_of(tag, root, run)
    if head is None or target is None:
        print(f"今のコミットと {tag} のコミットのどちらかを読めないので, "
              "更新を止めました. 何も変えていません.")
        return 1
    before = describe(root, run)
    if head != target and wanted is None:
        newer, _ = run(
            ["git", "merge-base", "--is-ancestor", target, head], root
        )
        if newer == 0:
            print(f"今のコミット ({before}) は一番新しいタグ {tag} より"
                  "新しいので, 更新を止めました. 何も変えていません.")
            print(f"{tag} に戻すなら make update VERSION={tag} を"
                  "実行してください")
            return 1

    # 4. 今の環境に足した extra (切り替えた後の make setup で入れ直す)
    extras = added_extras(root, run)
    if extras is None:
        print("今の環境に足した extra を調べられないので, 更新を止めました. "
              "何も変えていません.")
        return 1

    # 5. タグのコミットに切り替え, submodule を合わせる
    if head == target:
        print(f"既に {tag} です. 依存だけを入れ直します")
    else:
        print(f"{before} から {tag} に切り替えます")
        steps = [
            ["git", "checkout", "--quiet", "--detach", tag],
            ["git", "submodule", "sync", "--quiet", "--recursive"],
            ["git", "submodule", "update", "--init", "--recursive"],
        ]
        for index, step in enumerate(steps):
            code, output = run(step, root)
            if code == 0:
                continue
            print(f"{' '.join(step)} が失敗したので, 更新を止めました.")
            print(output)
            if index > 0:
                # 切り替えた後の失敗は, 戻し方も出す
                print(f"ML-Studio は {tag} に切り替わっていますが, "
                      "submodule が合っていません. 直してから make update "
                      "をもう一度実行するか, git checkout "
                      f"{head[:7]} と git submodule update --init "
                      "--recursive で元に戻してください")
            return 1

    # 6. 切り替えた先の make setup (依存と足した extra)
    shown = " ".join(extras) if extras else "無し"
    print(f"依存を入れ直します (足した extra: {shown})")
    if install(extras, root) != 0:
        print(f"ML-Studio は {tag} に切り替わりましたが, 依存の入れ直しで"
              "止まりました. 上のエラーを直してから make update をもう一度"
              "実行してください (同じバージョンなら依存だけを入れ直します)")
        return 1
    if head == target:
        print(f"{tag} の依存を入れ直しました.")
    else:
        print(f"ML-Studio を {tag} に更新しました (前は {before}).")
    print("起動中の ML-Studio があれば, 止めてから make serve で起動し直して"
          "ください")

    return 0


def main(argv: Optional[List[str]] = None) -> int:
    """
    引数を読んで更新する関数

    Parameters
    ----------
    argv: Optional[List[str]]
        コマンドライン引数 (None なら sys.argv)

    Returns
    ----------
    code: int
        update の終わりのコード
    """
    # make setup の出力と順が入れ替わらないよう, 1 行ごとに出す
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description="ML-Studio の更新")
    parser.add_argument(
        "--version", help="上げる先のタグ (省くと一番新しいタグ)"
    )
    args = parser.parse_args(argv)
    code = update(ROOT, args.version or None)

    return code


if __name__ == "__main__":
    sys.exit(main())
