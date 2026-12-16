import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from ml_studio.version import (
    DESCRIBE,
    ROOT,
    Runner,
    StudioVersion,
    read_version,
)


def answer(output: str) -> Runner:
    """
    git describe の出力を決まった文にする偽の git を作る関数

    Parameters
    ----------
    output: str
        git describe の出力

    Returns
    ----------
    run: Runner
        引数が DESCRIBE であることを確かめて output を返す関数
    """

    def run(args: Sequence[str], root: Path) -> str:
        assert list(args) == DESCRIBE
        assert root == ROOT
        return output

    return run


@pytest.mark.parametrize(
    ("output", "expected", "label"),
    [
        # タグのコミットそのもの
        (
            "v0.1.0-0-g1a2b3c4",
            StudioVersion("v0.1.0", 0, "1a2b3c4", False),
            "v0.1.0",
        ),
        # タグの後のコミット
        (
            "v0.1.0-3-g1a2b3c4",
            StudioVersion("v0.1.0", 3, "1a2b3c4", False),
            "v0.1.0 の後の 3 コミット (1a2b3c4)",
        ),
        # タグのコミットに手元の変更
        (
            "v1.2.3-0-g1a2b3c4-dirty",
            StudioVersion("v1.2.3", 0, "1a2b3c4", True),
            "v1.2.3 (手元の変更あり)",
        ),
        # タグの後のコミットに手元の変更
        (
            "v0.1.0-12-gabcdef0-dirty",
            StudioVersion("v0.1.0", 12, "abcdef0", True),
            "v0.1.0 の後の 12 コミット (abcdef0、手元の変更あり)",
        ),
        # タグが 1 つも無い
        (
            "1a2b3c4",
            StudioVersion(None, 0, "1a2b3c4", False),
            "タグの無いコミット (1a2b3c4)",
        ),
        (
            "1a2b3c4-dirty",
            StudioVersion(None, 0, "1a2b3c4", True),
            "タグの無いコミット (1a2b3c4、手元の変更あり)",
        ),
        # 形の違う出力
        (
            "release-1-0-g1a2b3c4",
            StudioVersion(None, 0, None, False),
            "不明 (git でバージョンを読めません)",
        ),
    ],
)
def test_read_version(
    output: str, expected: StudioVersion, label: str
) -> None:
    found = read_version(run=answer(output))
    assert found == expected
    assert found.label == label


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("git"),
        subprocess.CalledProcessError(128, DESCRIBE),
        subprocess.TimeoutExpired(DESCRIBE, 10),
    ],
)
def test_read_version_without_git(error: Exception) -> None:
    # git が無い, checkout でない, 応答しない場合は「不明」
    def run(args: Sequence[str], root: Path) -> str:
        raise error

    found = read_version(run=run)
    assert found.commit is None
    assert found.label == "不明 (git でバージョンを読めません)"


def test_read_version_of_checkout() -> None:
    # ML-Studio の checkout では, 本物の git でコミットまで読める
    found = read_version()
    assert found.commit is not None
    assert found.label
