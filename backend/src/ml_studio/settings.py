import os
from pathlib import Path

# ML-Studio の保存場所を変える環境変数
HOME_ENV = "ML_STUDIO_HOME"


def get_data_dir() -> Path:
    """
    ML-Studio 自身の記録を置くディレクトリを取得する関数

    テーマの記録と, スマホから届いた写真を一時的に保存する場所がこの下を使う

    Parameters
    ----------
    None

    Returns
    ----------
    data_dir: Path
        保存場所 (書き込むときに作成)
    """
    # 環境変数があればそれを使い, 無ければホームディレクトリの下に設定
    value = os.environ.get(HOME_ENV)
    if value:
        data_dir = Path(value).expanduser().resolve()
    else:
        data_dir = Path.home() / ".ml-studio"

    return data_dir
