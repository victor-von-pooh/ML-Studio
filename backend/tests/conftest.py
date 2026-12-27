import gc
from collections.abc import Generator
from pathlib import Path

import pytest


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call() -> Generator[None, object, object]:
    """
    テストの最中に, 使い終えた物をメモリから片付ける処理が走らないようにする
    関数

    テストごとに作るアプリがたまると, 全体の片付けに 0.5 秒を超えることがあ
    る. その間は何も動かないので, 時間の上限を確かめるテストに当たると落ち
    る. どのテストに当たるかは, テストの本数で変わる. 片付けは, 次のテストの
    用意をする間に自動で済む

    Yields
    ----------
    Generator[None, object, object]
        テストの本体を動かす所
    """
    gc.disable()
    try:
        return (yield)
    finally:
        gc.enable()


@pytest.fixture(autouse=True)
def studio_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    全てのテストで ML-Studio の保存場所を一時ディレクトリに替える関数

    テーマの記録とスマホの写真を, 実際のホームの下に書かないようにするため

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    home: Path
        ML-Studio の保存場所 (まだ作らない)
    """
    home = tmp_path / "ml-studio-home"
    monkeypatch.setenv("ML_STUDIO_HOME", str(home))

    return home
