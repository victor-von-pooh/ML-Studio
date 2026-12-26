from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def studio_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    全てのテストで ML-Studio の保存場所を一時ディレクトリに替える関数

    テーマの記録とスマホの写真の置き場が, 実際のホームの下に書かれない
    ようにするため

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
