"""
docs/DESIGN.md が膨らんでいないかを確かめるスクリプト

DESIGN.md は設計書で, 画面や動きの細かい仕様書ではない (CLAUDE.md の
「文書」). 書き足しで膨らまないように, 次のどれかに当たれば場所を出して
1 で終わる

- 字数が上限を超える
- 1 行が上限を超える
- 画面の文の句点「。」がある (画面の文言を写すと必ず入るため)
- まだやっていないこと, まだ決めていないことを示す語がある

上限を上げるときは, 先に持ち主の了承を取る (CLAUDE.md の「文書」)
"""
import sys
from pathlib import Path

# 字数の上限. 全体を決める人が 1 回で通して読める量
MAX_CHARS = 40000

# 1 行の字数の上限. 表の 1 行に決まりと理由が収まる長さ
MAX_LINE = 600

# DESIGN.md に書かない語
BANNED = ("。", "判断待ち", "実装の順")


def design_errors(path: Path, label: str) -> list[str]:
    """
    DESIGN.md の大きさと語を確かめる関数

    Parameters
    ----------
    path: Path
        DESIGN.md の場所
    label: str
        崩れの場所に出す名前

    Returns
    ----------
    errors: list[str]
        崩れの場所と中身. 崩れが無ければ空
    """
    # 字数, 1 行の長さ, 語の順
    errors = []
    text = path.read_text(encoding="utf-8")
    if len(text) > MAX_CHARS:
        errors.append(
            f"{label}: {len(text)} 字で, 上限の {MAX_CHARS} 字を超えています. "
            "書き足す前に, 今ある文を書き換えるか消してください"
        )
    for number, line in enumerate(text.splitlines(), start=1):
        if len(line) > MAX_LINE:
            errors.append(
                f"{label}:{number}: 1 行が {len(line)} 字で, "
                f"上限の {MAX_LINE} 字を超えています"
            )
        for word in BANNED:
            if word in line:
                errors.append(f"{label}:{number}: 「{word}」は DESIGN.md に書きません")

    return errors


def main() -> int:
    """
    docs/DESIGN.md を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    code: int
        崩れが無ければ 0, あれば 1
    """
    # リポジトリのルートから DESIGN.md を探す
    root = Path(__file__).resolve().parent.parent
    errors = design_errors(root / "docs" / "DESIGN.md", "docs/DESIGN.md")
    for error in errors:
        print(error)
    code = 1 if errors else 0

    return code


if __name__ == "__main__":
    sys.exit(main())
