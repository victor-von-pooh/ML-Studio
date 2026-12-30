"""
結果を見てから評価に行を足して測り直したときの, 言い切る線を決めるモジュール

「言い切れるまで行を足す」を繰り返すと, 差が無くても, いつかたまたま言い切れてしまう.
そこで, k 回足した後の幅は, 片側の外れる確率を 5% / 2^k にして求める. k = 0, 1, 2, ...
を全て足しても 10% より小さいので, 1 回ごとの幅が見込みどおりに当たるなら, 何回足して
も, 差が無いのに言い切る確率は片側で 10% を超えない. 足していなければ 5% のまま変わらな
い. 値がたまに大きく外れるときに, 平均や RMSE を線と比べると, 初めの 1 回の幅が見込みよ
り外れやすいので, 全体でも 10% を超えることがある

モデルをいくつも並べて選ぶときは, 確率をモデルの数でも割る. 両方なら, 両方で割る

数えるのは, 行を足した回数. 学習し直して行を取り直しても, 結果を見た回数は減らないので,
評価の記録に残した回数 (looks_of) から決める
"""

import re
from collections.abc import Sequence
from typing import NamedTuple, Optional

from ml_studio.theme_records import Evaluation, looks_of
from ml_studio.theme_units import ITEMS, ROWS, evaluation_unit, worded

# 足した回数を, 測る API の返事に残すときの名前. 足していなければ付けない
LOOKS_KEY = "looks"

# 評価の行で測る測り方. 新しい期間と環境で測る評価には, 行を足せない
ROW_METHODS = ("fixed", "human")

# 幅の決め方の文
LOOKED_WIDTH = (
    "幅は、結果を見てから評価用の行を {} 回足したことに合わせて、90% 信頼区間より広"
    "げています。"
)
BOTH_WIDTH = (
    "幅は、{} 個のモデルから選ぶことと、結果を見てから評価用の行を {} 回足したことに"
    "合わせて、90% 信頼区間より広げています。"
)

# 答えの限界に必ず残す文. 2 つ目は, 評価の行で測って答えたときだけ続ける. 回数は評価に
# 残るので, 同じ評価を使うほかの問いや, 引き継いだ前の問いで足した分も入る. 付いている問
# 題のために, 別の評価の結果を見て足した分も入るので, どの評価の結果かは言い切らない
LOOKED = (
    "結果を見てから、評価用の行を足して測り直すことが、{} 回ありました（ほかの問いのた"
    "めのものも数えます）。何回も測り直すと、本当はそうでなくても、たまたまはっきりした"
    "結果に見えることが増えます。"
)
LOOKED_STRICTER = (
    "そのため、足した回数に合わせて値と差の幅を広げ、広げてもはっきりしていることだけ"
    "を言い切っています。"
)

# LOOKED_STRICTER に続ける文. 簡単なやり方と比べた「使ってよいか」の答えでだけ, 1 つを
# 選ぶ (theme_rejudge の plain_words). 簡単なやり方でも足りることは, 使ってよいと言い切
# らない理由なので, 広げない幅で見る
PLAIN_LINE = "ただし、簡単なやり方が線に届くかは、広げる前の幅で見ています。"
PLAIN_CURRENT = (
    "ただし、簡単なやり方が今のやり方より良いかは、広げる前の幅で見ています。"
)
PLAIN_WORDS = ("", PLAIN_LINE, PLAIN_CURRENT)


# 幅を広げる元になる数. models は並べて比べるモデルの数, looks は結果を見てから行を足し
# た回数
class Spread(NamedTuple):
    models: int = 1
    looks: int = 0

    def parts(self) -> int:
        """
        外れる確率を, いくつに割るかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        parts: int
            モデルの数 × 2^回数. 比べるモデルが 1 つで, 足してもいなければ 1
        """
        return self.models << self.looks


# モデルを並べず, 行を足してもいないときのもの (幅は広がらない)
ALONE = Spread()


def counted_looks(evaluation: Optional[Evaluation]) -> int:
    """
    幅を決めるのに数える, 行を足した回数を返す関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        問いが使う評価. 無ければ None

    Returns
    ----------
    looks: int
        looks_of の値. 評価の行で測らない測り方に替えていれば 0
    """
    if evaluation is None or evaluation.method not in ROW_METHODS:
        return 0

    return looks_of(evaluation)


def width_text(spread: Spread, unit: str) -> str:
    """
    行を足した後の, 幅の決め方の文を作る関数

    Parameters
    ----------
    spread: Spread
        幅を広げる元になる数 (looks が 1 以上のもの)
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    text: str
        何に合わせて広げたか
    """
    if spread.models > 1:
        return worded(BOTH_WIDTH, unit).format(*spread)

    return worded(LOOKED_WIDTH, unit).format(spread.looks)


def looked_limits(
    evaluation: Optional[Evaluation], measured: bool, plain: str = ""
) -> list[str]:
    """
    行を足して測り直したことについて, 答えの限界に必ず残す文を返す関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        問いが使う評価. 無ければ None
    measured: bool
        評価の行で測った結果で答えるか
    plain: str = ""
        広げない幅で見たことの文 (PLAIN_WORDS の 1 つ). 測っていなければ使わない

    Returns
    ----------
    limits: list[str]
        足した回数と, 幅を広げてあることの文が 1 つ. 足していなければ空
    """
    looks = counted_looks(evaluation)
    if not looks:
        return []
    text = LOOKED + (LOOKED_STRICTER + plain if measured else "")
    limits = [worded(text, evaluation_unit(evaluation)).format(looks)]

    return limits


def is_looked(limit: str) -> bool:
    """
    限界の文が, looked_limits の文かを返す関数

    Parameters
    ----------
    limit: str
        答えの限界の 1 つ

    Returns
    ----------
    looked: bool
        回数や, データの数え方が違っても, 同じ形の文なら True
    """
    tails = ["", *(LOOKED_STRICTER + plain for plain in PLAIN_WORDS)]
    texts = [
        worded(LOOKED + tail, unit) for tail in tails for unit in (ROWS, ITEMS)
    ]
    looked = any(
        re.fullmatch(r"\d+".join(map(re.escape, text.split("{}"))), limit)
        for text in texts
    )

    return looked


def carried_plain(limits: Sequence[str]) -> str:
    """
    送られた限界から, 簡単なやり方を広げない幅で見たことの文を探す関数

    Parameters
    ----------
    limits: Sequence[str]
        送られた限界

    Returns
    ----------
    plain: str
        looked_limits の文に続いていた, PLAIN_WORDS の 1 つ. 回数や, データの数え方が違
        う文からも探す. いくつもあれば初めのもの. 無ければ空
    """
    found = (
        plain
        for limit in limits
        for plain in (PLAIN_LINE, PLAIN_CURRENT)
        if limit.endswith(plain) and is_looked(limit)
    )
    plain = next(found, "")

    return plain


def with_looked(
    limits: Sequence[str], evaluation: Optional[Evaluation], measured: bool
) -> list[str]:
    """
    確定する答えの限界に, 行を足して測り直したことを必ず入れる関数

    前の答えを直して送ると, 回数の違う文が残っているので, 今の回数の文に替える. 簡単な
    やり方と比べたかは, 評価からは決められないので, 送られた文に従う

    Parameters
    ----------
    limits: Sequence[str]
        送られた限界
    evaluation: Optional[Evaluation]
        問いが使う評価. 無ければ None
    measured: bool
        looked_limits と同じ

    Returns
    ----------
    settled: list[str]
        足りない文を頭に足し, 当てはまらない文を外した限界
    """
    needed = looked_limits(evaluation, measured, carried_plain(limits))
    kept = [
        limit for limit in limits if limit in needed or not is_looked(limit)
    ]
    settled = [*(limit for limit in needed if limit not in kept), *kept]

    return settled
