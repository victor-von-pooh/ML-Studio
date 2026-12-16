"""
動いている ML-Studio のバージョンを読むモジュール

バージョンは git のタグ (v<major>.<minor>.<patch>) で決まり, ML-Studio の
checkout で git describe を動かして読む. 画面, 端末, スマホ用の API の
GET /info は, ここで作る同じ文を出す (docs/DESIGN.md の 8 の節の
「ML-Studio のバージョン」)
"""

import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

# ML-Studio の checkout の一番上 (backend/src/ml_studio の 3 つ上)
ROOT = Path(__file__).resolve().parents[3]

# git describe の引数 (v で始まるタグだけを見て, いつも
# <タグ>-<タグの後のコミットの数>-g<コミット> の形で出させる)
DESCRIBE = [
    "git",
    "describe",
    "--tags",
    "--match",
    "v[0-9]*",
    "--long",
    "--dirty",
    "--always",
    "--abbrev=7",
]

# git を待つ時間の上限 (秒)
GIT_TIMEOUT = 10

# タグのある出力 (v0.1.0-3-g1a2b3c4-dirty) と, タグの無い出力 (1a2b3c4-dirty)
TAGGED = re.compile(
    r"^(?P<tag>v\d+\.\d+\.\d+)-(?P<ahead>\d+)-g(?P<commit>[0-9a-f]+)"
    r"(?P<dirty>-dirty)?$"
)
UNTAGGED = re.compile(r"^(?P<commit>[0-9a-f]+)(?P<dirty>-dirty)?$")

# git を動かす関数の形 (テストで差し替える)
Runner = Callable[[Sequence[str], Path], str]


@dataclass(frozen=True)
class StudioVersion:
    """
    動いている ML-Studio のバージョン

    Attributes
    ----------
    tag: Optional[str]
        今のコミットか, その前で一番近いタグ (タグが無ければ None)
    ahead: int
        タグの後のコミットの数 (タグのコミットそのものなら 0)
    commit: Optional[str]
        今のコミット (7 桁. git で読めなければ None)
    dirty: bool
        追跡しているファイルか submodule に, コミットしていない変更があるか
    """

    tag: Optional[str]
    ahead: int
    commit: Optional[str]
    dirty: bool

    @property
    def label(self) -> str:
        """
        画面と端末に出すバージョンの文

        Returns
        ----------
        label: str
            v0.1.0, v0.1.0 の後の 3 コミット (1a2b3c4) など. 変更があれば
            「手元の変更あり」を括弧の中に足す
        """
        notes = []
        if self.commit is None:
            head = "不明"
            notes.append("git でバージョンを読めません")
        elif self.tag is None:
            head = "タグの無いコミット"
            notes.append(self.commit)
        elif self.ahead == 0:
            head = self.tag
        else:
            head = f"{self.tag} の後の {self.ahead} コミット"
            notes.append(self.commit)
        if self.dirty:
            notes.append("手元の変更あり")
        label = f"{head} ({'、'.join(notes)})" if notes else head

        return label


def run_git(args: Sequence[str], root: Path) -> str:
    """
    ML-Studio の checkout で git を動かし, 標準出力を返す関数

    Parameters
    ----------
    args: Sequence[str]
        git から始まるコマンド
    root: Path
        git を動かす場所

    Returns
    ----------
    output: str
        標準出力 (前後の空白を除いたもの)

    Raises
    ----------
    OSError
        git が無い場合
    subprocess.SubprocessError
        git が失敗した場合か, 時間の上限を過ぎた場合
    """
    done = subprocess.run(
        list(args),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT,
        check=True,
    )
    output = done.stdout.strip()

    return output


def read_version(root: Path = ROOT, run: Runner = run_git) -> StudioVersion:
    """
    ML-Studio の checkout のバージョンを git describe で読む関数

    Parameters
    ----------
    root: Path
        ML-Studio の checkout の一番上
    run: Runner
        git を動かす関数

    Returns
    ----------
    version: StudioVersion
        読んだバージョン. git が無い, checkout でない, 出力の形が
        違う場合は commit が None
    """
    unknown = StudioVersion(tag=None, ahead=0, commit=None, dirty=False)
    try:
        output = run(DESCRIBE, root)
    except (OSError, subprocess.SubprocessError):
        return unknown
    tagged = TAGGED.match(output)
    if tagged is not None:
        version = StudioVersion(
            tag=tagged["tag"],
            ahead=int(tagged["ahead"]),
            commit=tagged["commit"],
            dirty=tagged["dirty"] is not None,
        )
        return version
    untagged = UNTAGGED.match(output)
    if untagged is not None:
        version = StudioVersion(
            tag=None,
            ahead=0,
            commit=untagged["commit"],
            dirty=untagged["dirty"] is not None,
        )
        return version

    return unknown


@lru_cache(maxsize=1)
def studio_version() -> StudioVersion:
    """
    動いている ML-Studio のバージョンを返す関数

    起動した後に checkout が替わっても, 動いているコードのバージョンを
    出すため, 1 度だけ読む

    Parameters
    ----------
    None

    Returns
    ----------
    version: StudioVersion
        起動したときの checkout のバージョン
    """
    version = read_version()

    return version
