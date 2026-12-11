"""
スマホ用の API で, 選ばれた行の一覧の言葉と行を組み立てる関数
(DESIGN の 11 の節)

言葉の決まりは, ML-Provide の画面 (chosenRows.ts と ChosenRowsCard.tsx)
に合わせる. ML-Provide で言葉を変えるときは, こことテストも合わせる
"""

import math
import re
from typing import Any, Optional, TypeGuard

# 行動の言い方の頭に書く助詞 (ML-Provide の TERMS_PARTICLES と同じ組)
TERMS_PARTICLES = "にをへでとの"
PARTICLE = re.compile(f"^[{TERMS_PARTICLES}].")
PARTICLE_ONLY = re.compile(f"^[{TERMS_PARTICLES}]$")

# 行動する件数に上限を持つ意思決定の欄 (予算, 費用の上限, 人の確認に
# 回す件数の上限). 上限があると, 選ばなかった側の上の方を境目に近いとは
# 言えない
LIMIT_FIELDS = ("budget", "budget_cost", "capacity")

# 選ばなかった側に添える文
BOUNDARY_TEXT = "上の方ほど、選ぶかどうかの境目に近い。"

# 題の字数の上限. 超えたら切って「…」を付ける
MAX_TITLE_CHARS = 200


def clean(value: Any) -> Optional[str]:
    """
    前後の空白を除いた文字を返す関数

    Parameters
    ----------
    value: Any
        値

    Returns
    ----------
    result: Optional[str]
        空白を除いた文字. 文字でないか空なら None
    """
    if not isinstance(value, str):
        return None
    result = value.strip() or None

    return result


def written_action(terms: Any) -> Optional[str]:
    """
    問題の設定に書いた行動の言い方を返す関数 (助詞だけの答えは無いのと同じ)

    Parameters
    ----------
    terms: Any
        結果の problem_terms

    Returns
    ----------
    action: Optional[str]
        行動の言い方. 無いか助詞だけなら None
    """
    action = clean(terms.get("action")) if isinstance(terms, dict) else None
    if action is None or PARTICLE_ONLY.fullmatch(action):
        return None

    return action


def count_words(kind: Any, terms: Any) -> tuple[str, str]:
    """
    行動の言い方 (助詞を除く) と数え方を返す関数 (ML-Provide の countWords)

    Parameters
    ----------
    kind: Any
        意思決定の型
    terms: Any
        結果の problem_terms

    Returns
    ----------
    words: tuple[str, str]
        行動の言い方と数え方. 問題の言葉が無ければ「選ぶ」か「回す」と「件」
    """
    action = written_action(terms)
    unit = clean(terms.get("unit")) if isinstance(terms, dict) else None
    if action is not None and unit is not None:
        verb = clean(terms.get("verb")) or (
            action[1:] if PARTICLE.match(action) else action
        )
        return verb, unit
    words = ("回す" if kind == "triage" else "選ぶ", "件")

    return words


def chosen_words(result: dict[str, Any]) -> Optional[dict[str, str]]:
    """
    一覧のボタンと文の言葉を返す関数 (ML-Provide の chosenWords)

    Parameters
    ----------
    result: dict[str, Any]
        推論の段階の結果

    Returns
    ----------
    words: Optional[dict[str, str]]
        open (一覧を開くボタン), chosen と rest (切り替えのボタン),
        chosen_word と rest_word (側の言い方), unit (数え方), noun (空の文の
        名詞). 一覧を出せない結果は None
    """
    counts = chosen_counts(result)
    if counts is None:
        return None
    rows, acting = counts
    decided = result["decision"]
    kind = decided["decision"].get("type")
    found = result.get("problem_terms")
    terms: dict[str, Any] = found if isinstance(found, dict) else {}
    verb, unit = count_words(kind, terms)
    written = (
        written_action(terms) is not None
        and clean(terms.get("unit")) is not None
    )
    if kind == "triage":
        base = ("回した", "回さなかった")
    elif kind == "quantity":
        base = ("量を足す", "量を足さない")
    else:
        base = ("選んだ", "選ばなかった")
    chosen_word = verb if written else base[0]
    rest_word = (clean(terms.get("negative")) if written else None) or base[1]
    chosen = f"{chosen_word} {acting:,} {unit}"
    words = {
        "open": f"{chosen}を見る",
        "chosen": chosen,
        "rest": f"{rest_word} {max(0, rows - acting):,} {unit}",
        "chosen_word": chosen_word,
        "rest_word": rest_word,
        "unit": unit,
        "noun": unit if written else "行",
    }

    return words


def chosen_counts(result: dict[str, Any]) -> Optional[tuple[int, int]]:
    """
    一覧を出せる結果なら, 判断した行の数と選んだ行の数を返す関数

    出せないのは次の 5 つ. 何をするかを決めていない結果. 表の列を予測しない
    推論パッケージの結果. 最新の行の答えを結論にした結果. 判断した行か
    選んだ行の数が分からない結果. 選んだ行が 0 件の結果

    Parameters
    ----------
    result: dict[str, Any]
        推論の段階の結果

    Returns
    ----------
    counts: Optional[tuple[int, int]]
        判断した行の数と選んだ行の数. 出せなければ None
    """
    decided = result.get("decision")
    if not isinstance(decided, dict) or not isinstance(
        decided.get("decision"), dict
    ):
        return None
    if result.get("column_output") is False:
        return None
    brief = result.get("brief")
    if isinstance(brief, dict) and brief.get("latest") is not None:
        return None
    summary = decided.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    rows, acting = summary.get("rows"), summary.get("acting")
    if not is_number(rows) or not is_number(acting) or acting <= 0:
        return None
    counts = (int(rows), int(acting))

    return counts


def amount_text(value: float) -> str:
    """
    見込みの得と量の書き方を返す関数 (100 以上は整数, それより小さければ
    小数 2 桁まで. 3 桁ごとに「,」)

    Parameters
    ----------
    value: float
        値

    Returns
    ----------
    text: str
        文字
    """
    if abs(value) >= 100:
        return f"{value:,.0f}"
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    text = "0" if text in ("-0", "") else text

    return text


def probability_text(value: float) -> str:
    """
    確率の書き方を返す関数 (小数 1 桁の %. 100% 未満で 99.95% 以上の値は
    「99.9% 以上」. 「100.0%」が並ぶと, 並べた理由が読めなくなるため)

    Parameters
    ----------
    value: float
        確率

    Returns
    ----------
    text: str
        文字
    """
    if 0.9995 <= value < 1:
        return "99.9% 以上"
    text = f"{value * 100:.1f}%"

    return text


def value_label(column: Any) -> Optional[str]:
    """
    判断に使った値の列の名前を返す関数 (ML-Provide の scoreOf)

    Parameters
    ----------
    column: Any
        推論の段階が並べ替えた列 (sort)

    Returns
    ----------
    label: Optional[str]
        見込みの得, 「<クラス>」の確率, 量. 知らない列は None
    """
    if column == "gain_if_acted":
        return "見込みの得"
    if column == "action":
        return "量"
    if isinstance(column, str) and column.startswith("p:"):
        return f"「{column[2:]}」の確率"

    return None


def value_text(column: str, value: Any) -> Optional[str]:
    """
    判断に使った値を, 画面に出す文字にする関数

    Parameters
    ----------
    column: str
        値の列
    value: Any
        値

    Returns
    ----------
    text: Optional[str]
        文字. 数でなければ None
    """
    if not is_number(value):
        return None
    if column.startswith("p:"):
        return probability_text(float(value))

    return amount_text(float(value))


def is_number(value: Any) -> TypeGuard[float]:
    """
    有限の数か (真偽値を除く) を返す関数

    Parameters
    ----------
    value: Any
        値

    Returns
    ----------
    number: bool
        有限の数なら True
    """
    number = (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )

    return number


def title_text(title: Any, row: Any) -> str:
    """
    行の題を返す関数 (題が無ければ「行 #<行の位置>」. 200 字までに切る)

    Parameters
    ----------
    title: Any
        推論の段階が返した題
    row: Any
        行の位置

    Returns
    ----------
    text: str
        題
    """
    text = clean(title)
    if text is None:
        return f"行 #{row}"
    if len(text) > MAX_TITLE_CHARS:
        text = text[: MAX_TITLE_CHARS - 1] + "…"

    return text


def chosen_list(
    result: dict[str, Any],
    words: dict[str, str],
    side: bool,
    offset: int,
    body: dict[str, Any],
) -> dict[str, Any]:
    """
    推論の段階の行の応答を, 一覧の項目に組み直す関数

    Parameters
    ----------
    result: dict[str, Any]
        推論の段階の結果 (一覧を出せる結果)
    words: dict[str, str]
        chosen_words の言葉
    side: bool
        選んだ側 (True) か選ばなかった側 (False) か
    offset: int
        飛ばした行の数
    body: dict[str, Any]
        推論の段階の GET /results/{id}/rows の応答

    Returns
    ----------
    listing: dict[str, Any]
        side, total, offset, title_column, value_label, sentence, boundary,
        empty, items (rank, row, title, value, value_text)
    """
    decision = result["decision"]["decision"]
    # 量を決める意思決定で選ばなかった行は, 量が全て 0 で並びに意味が無い
    ranked = side or decision.get("type") != "quantity"
    column = body.get("sort") if ranked else None
    label = value_label(column)
    limited = any(decision.get(field) is not None for field in LIMIT_FIELDS)
    side_word = words["chosen_word"] if side else words["rest_word"]
    sentence = None
    if label is not None:
        head = "" if side else f"{words['rest_word']}方も、"
        sentence = f"{head}{label}が大きい順に並べた。"
    rows = body.get("rows")
    titles = body.get("titles")
    items = []
    for place, (row, title) in enumerate(
        zip(
            rows if isinstance(rows, list) else [],
            titles if isinstance(titles, list) else [],
            strict=False,
        )
    ):
        row = row if isinstance(row, dict) else {}
        index = row.get("index")
        value = row.get(column) if label is not None else None
        number = float(value) if is_number(value) else None
        items.append(
            {
                "rank": offset + place + 1,
                "row": index if is_number(index) else None,
                "title": title_text(title, index),
                "value": number,
                "value_text": (
                    value_text(str(column), number)
                    if label is not None
                    else None
                ),
            }
        )
    title_column = clean(body.get("title_column"))
    total = body.get("total")
    listing = {
        "side": "chosen" if side else "rest",
        "total": int(total) if is_number(total) else len(items),
        "offset": offset,
        "title_column": title_column,
        "value_label": label,
        "sentence": sentence,
        "boundary": (
            BOUNDARY_TEXT
            if not side and label is not None and not limited
            else None
        ),
        "empty": f"{side_word}{words['noun']}が無い。",
        "items": items,
    }

    return listing
