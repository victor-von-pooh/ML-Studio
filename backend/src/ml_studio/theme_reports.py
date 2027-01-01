"""
測った結果を, 読んで分かる文と表にするモジュール

数と幅の計算, 「使ってよいか」の答えは推論の段階が返したものをそのまま使い, ここ
では言い方だけを決める. ただし, 学習に使った行が混ざっていないかを確かめられない
ときだけは, 「使ってよい」を「条件付き」にし, 新しいモデルを選ばない
(careful_reply). 答えを確定する画面, 答えの下書き, 根拠に残す文は, どれもここの文
を使う

並べて見せる数は, 同じ件にそろえた値だけにする. 前のモデルは, 差 (gap) に入って
いる値を使う. 前のモデルを測れた全ての件の値 (other) は, 件が違うと差の向きと
逆に読めることがある

1 つ目の問い (返事の first が真) には前のモデルが無いので, 前のモデルに触れる文
は出さず, 測った値そのものを初めの文にする

評価用の行ではなく, 学習に使っていない新しい期間で測ったときの文は theme_period に
ある
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple, Optional

from ml_quest import METRIC_NAMES, USABLE_NAMES, Interval
from ml_quest.conclusion import (
    BEATS_CURRENT,
    BEATS_SIMPLE,
    BETTER,
    LOSES_SIMPLE,
    NOT_CHECKED,
    REACHED,
    SET_LINE,
    SIMPLE_ABSENT,
    SIMPLE_BEATS_CURRENT,
    SIMPLE_NEAR,
    SIMPLE_NEAR_CURRENT,
    SIMPLE_REACHED,
    SIMPLE_UNCHECKED,
    SIMPLE_UNSURE,
    WIDE_DIFFERENCE,
    counted_guards,
    difference_side,
    few_limits,
    guard_state,
    measured_limits,
    side_of,
)
from ml_quest.verdict import KIND_SHORT_NAMES

from ml_studio.names import screen_names
from ml_studio.stages import text
from ml_studio.theme_drafts import UNTESTED_ENDING, mapping
from ml_studio.theme_gains import GAIN_KEY, loses_gain
from ml_studio.theme_looks import (
    LENT_KEY,
    LOOKS_KEY,
    PICKED_KEY,
    Spread,
    width_text,
)
from ml_studio.theme_period import (
    EVEN_PERIOD,
    RED_PERIOD,
    UNCOMPARED_PERIOD,
    UNKNOWN_PERIOD,
    lead_text,
    period_notes,
    period_of,
    rival_note,
    shared_period,
    short_text,
)
from ml_studio.theme_records import MAX_TEXT_CHARS, Positive
from ml_studio.theme_results import (
    Source,
    gap_reasons,
    level_of,
    rows_name,
)
from ml_studio.theme_rivals import CHANCE_METRIC, CURRENT_KEY, EDGE_KEY
from ml_studio.theme_settings import SETTINGS_KEY
from ml_studio.theme_units import ROWS, reply_unit, worded
from ml_studio.theme_widths import PLAIN_KEY

# クラスを決めて測った項目の, 画面の名前
CLASS_TITLE = "「{}」の {}"

# 当たった件の割合の指標. 差を「100 件あたり何件」と言い換える
HIT_METRICS = ("accuracy", "acc")

# 割合の指標の形 (0 から 1 の値で, 高い・低いと言う)
RATE_FORM = "rate"

# 割合の小数の桁の数と, ほかの指標の有効数字の桁の数. 差は, 0 に見えないように
# EXTRA_DECIMALS 桁まで足す
RATE_DECIMALS = 3
SIGNIFICANT_DIGITS = 3
EXTRA_DECIMALS = 6

# 比べるものの呼び方. FIRST_NAME は, 前のモデルが無いときの, 測ったモデル. LENT_NAME は,
# 前の問いで選んだモデルを作り直さずに測ったときの, そのモデル
NEW_NAME = "新しいモデル"
FIRST_NAME = "このモデル"
LENT_NAME = "前の問いで選んだモデル"
PREVIOUS_NAME = "前のモデル"
CURRENT_NAME = KIND_SHORT_NAMES["current"]
SIMPLE_NAME = "簡単なやり方"

# 測った行の数の文
UNUSED_ROWS = (
    "どのモデルも学習に使っていない、評価用の同じ {} 行で測りました。"
)
SAME_ROWS = "評価用に取り分けた、同じ {} 行で測りました。"
NEW_ROWS = "新しいモデルは、評価用に取り分けた {} 行で測りました。"
LEARNED_ROWS = (
    "評価用に取り分けた {} 行のうち、新しいモデルが学習に使った {} 行を除いた "
    "{} 行で測りました。"
)
FIRST_ROWS = "モデルが学習に使っていない {} 行で測りました。"
FIRST_UNCHECKED = "評価用に取り分けた {} 行で測りました。"
FIRST_LEARNED = (
    "評価用に取り分けた {} 行のうち、このモデルが学習に使った {} 行を除いた {} 行で"
    "測りました。"
)
PARTLY_ROWS = "評価用に取り分けた {} 行のうち、{} 行で測りました。{}"
COUNTLESS_ROWS = "評価用に取り分けた、同じ行で測りました。"

# 前の問いで選んだモデルをそのまま測ったときに, 測った行の数の文の前に付ける文. 問題の名
# 前は, 後で変えられると根拠が測った結果と食い違うので書かない
LENT_ROWS = "前の問いで選んだモデルを、作り直さずに測りました。"

# 2 つ目からの問いの根拠に付ける, 測った結果の呼び方
EVIDENCE_NAME = "同じ行で測った結果"

# 測る前に外した行の, 理由ごとの言い方と, 並べた後の文. 足した列の値を入れると
# きに, 学習に使った行のほかに, 同じ行を決められない行も外す
LEFT_WORDS = {
    "learned": "新しいモデルが学習に使った {} 行",
    "undecided": "この問題のデータの中で、同じ行を 1 つに決められない {} 行",
    "corrected": "この問題のデータでは正解が違う {} 行",
    "missing": "この問題のデータに無い {} 行",
}
LEFT_ROWS = "{}は外しました。"

# 足した列の値をどこから入れたかの文. 列の名前は初めのいくつかだけを出す
ADDED_COLUMNS = (
    "前のデータに無かった列（{}）の値は、この問題のデータの同じ行から入れて"
    "います。"
)
SHOWN_COLUMNS = 3

# 前の問いで選んだモデルをそのまま測ったときの, 足した列の値の文と, モデルを作った問題の
# データの呼び方
THIS_DATA = "この問題のデータ"
LENT_DATA = "そのモデルを作った問題のデータ"
LENT_COLUMNS = ADDED_COLUMNS.replace(THIS_DATA, LENT_DATA)

# 前の問いで選んだモデルをそのまま使えないときに, 次にすること. そのモデルは, この問題の
# 画面では直せない
REMAKE_LENT = "この問題でモデルを学習し直し、推論まで進めると、そのモデルで答えられます。"
LENT_UNMEASURED = "前の問いで選んだモデルを、評価用の行で測れませんでした。"
# 推論の段階が返す, 今のやり方を測れない訳の, 問題の呼び方と, 言い替えた呼び方
LENT_CURRENT = (
    ("比べるには、問題の", "比べるには、そのモデルを作った問題の"),
    ("この問題では、", "そのモデルを作った問題では、"),
)
LENT_UNSURE = "前の問いで選んだモデルが、評価用の行を学習に使っていないかを、確かめられません。"

# 2 つのモデルの片方だけが入力に使う列の文. 列の違いのほかに何が同じで何が違うかは
# 分からないので, 違う列の名前だけを書く
ONLY_NEW = "新しいモデルだけが入力に使う列があります（{}）。"
ONLY_PREVIOUS = "前のモデルだけが入力に使う列があります（{}）。"
MORE_COLUMNS = "{} など {:,} 列"

# 2 つのモデルで学習の設定が違うときの文. 根拠に残すときは終わりに付け, 前の答えと比
# べるときは SETTINGS_HEAD から後を除く
SETTINGS_HEAD = "学習の設定が、前のモデルと違います（"
OTHER_SETTINGS = (
    SETTINGS_HEAD + "{}）。差には、この違いの影響も入っているかもしれません。"
)
SHOWN_SETTINGS = 5
MORE_SETTINGS = "{}、ほか {:,} 項目"

# 足した列の値を入れられる行が少なすぎて, 比べないときの文 (初めの文は, 測れる
# 行が 1 つも無いときと, 少しはあるとき). 残った行が元の行と偏りなく似ていると
# は言えないので, 外した行が半分を超えたら測らない
NONE_LEFT = (
    "評価用に取り分けた {} 行をどれも測れないので、前のモデルとは比べません。"
)
TOO_FEW = (
    "評価用に取り分けた {} 行のうち {} 行しか測れないので、前のモデルとは比べ"
    "ません。"
)
REWRITTEN_ROWS = (
    "前からある列の値か書き方が変わった行も、無い行に数えています。"
)
CHANGED_COLUMN = "列「{}」の値か書き方が、前の問題のデータと違います。"

# 比べない理由の後に続ける, 次にすることの文. 評価に使う行を除いて学習し直せばよい
# ときと, 除いて学習し直しても足りないときと, 前の問題と同じ行の表に替えても足りな
# いとき
SEPARATE_FIRST = "評価用の行を除いたデータに替えて学習し直すと、比べられます。"
SAME_ORDER = (
    "この問題のデータを、前の問題と同じ行が同じ順に並び、列だけを足した表に"
    "替えて学習し直すと、比べられます。"
)
IDENTIFY_ROWS = (
    "行を見分けられる番号などの列を、前の問題のデータにもこの問題のデータにも"
    "入れて学習し直すと、比べられます。"
)

# 新しいモデルが学習に使った行が混ざっていないかを確かめられないまま, 「使って
# よい」とは答えないことの文 (答えの理由の後ろに続ける) と, 新しいモデルを選ばな
# いことの文と, 確かめられるようにする道
UNCHECKED_ANSWER = (
    "ただし、新しいモデルが学習に使った行が混ざっていないかを確かめられないの"
    "で、使ってよいとは言い切れません。"
)
UNCHECKED_CHOICE = (
    "新しいモデルが学習に使った行が混ざっていないかを確かめられないので、新しい"
    "モデルが良く見えているだけかもしれません。"
)
UNCHECKED_PREVIOUS = (
    "前のモデルが評価用の行を学習に使っていないかを確かめられないので、前のモデル"
    "が良く見えているだけかもしれません。"
)
SHARED_GROUPS = (
    "評価用の画像と同じまとまり（同じ人の画像など）の画像が、学習にも入っています。"
    "学習に無いまとまりの画像では、値が悪くなったり、2 つのモデルの差が変わったりす"
    "ることがあります。"
)
# 1 件の大きさに上限の無い指標で「使ってよい」か「条件付き」と答えるときの注意. 測っ
# た値からは, 大きな外れが起きうるかを見分けられないので, いつも添える
RARE_ERRORS = (
    "誤差の大きさは、たまにしか起きない大きな外れが測ったデータにまだ入っていない"
    "と、実際より良く見えます。"
)
PREVIOUS_AGAIN = (
    "前の問いの問題で、測った結果の注意に書いてある方法で学習し直し、答えを確定し"
    "直すと、比べられます。"
)
ADD_NUMBERS = (
    "前の問題の全ての行を値を変えずに残し、会員番号のように表を作り直しても変わら"
    "ない番号の列を入れた表に替え"
)
KEEP_NUMBERS = f"{ADD_NUMBERS}て学習し直すと、確かめられます。"
TAKE_HELD = "評価用の行を除いたデータに替えて学習し直すと、確かめられます。"
LEARN_AGAIN = "この問題の今のデータで学習し直すと、確かめられます。"

# 新しいモデルを学習した後に問題のデータが替わっていて, 学習に使った行を見分けられ
# ないときの文と, 列の値を入れて比べられない理由
DATA_REPLACED = (
    "新しいモデルを学習した後に、この問題のデータが替わっています。"
)
REPLACED_ROWS = f"{DATA_REPLACED}評価用の行を学習に使っていても見分けられません。{LEARN_AGAIN}"

# 後から評価に足した行に, 学習に使った行と同じ人や物の行が入っていないかを, 足すときに
# 確かめていないモデルを測ったときの文. 前からある候補を選んだときにも出るので, 「新し
# いモデル」とは呼ばない
UNSEEN_PEOPLE = (
    "選んでいるモデルが学習に使った行と同じ人や物の行が、後から評価に足した行に入って"
    f"いないかを、足すときに確かめていません。{LEARN_AGAIN}"
)
LEARNED_BEFORE = (
    f"{DATA_REPLACED}今のデータで学習し直すと、前のモデルと比べられます。"
)

# 前の問題に無い行が問題のデータにあり, 評価に使う行の値が変わったものではないと言
# い切れないときの文. 1 つ目は番号の列で見分けられないとき (2 つ目の {} は, 値の違
# う列が分かれば CHANGED_COLUMN), 2 つ目は評価に使う行と同じ番号の行があるとき, 3 つ
# 目は 1 つ目を学習の前に知らせるとき
UNTRACED_ROWS = (
    "この問題のデータの {} 行は、前の問題のデータに同じ行がありません。{}新しい行"
    "か、評価用の行の値が変わったものかを見分けられません。" + KEEP_NUMBERS
)
HELD_ROWS = (
    "この問題のデータに、評価用の行と「{}」が同じで、ほかの値が変わった行が {} 行"
    "あります。学習に使っていると、実際より良い数に見えます。" + TAKE_HELD
)
UNSURE_ROWS = (
    "この問題のデータの {} 行は、前の問題のデータに同じ行がありません。新しい行"
    "か、評価用の行の値が変わったものかを見分けられないので、このまま学習すると、"
    f"良くなったとは言い切れません。{ADD_NUMBERS}ると、言い切れるようになります。"
)

# フォルダのデータで, 前の問題に無いファイルがあるときの文と, 次にすることの文. 番号
# の列が無いので, 新しい画像か, 評価に使う画像の明るさや大きさを変えたものかは見分
# けられない. データを足して良くなるかを確かめる問いでは足すのが正しいので, 足してよい
# ことと答えに残ることを先に書き, 戻す道は足したつもりの無い人に向けて書く.
# UNTRACED_ITEMS は学習した後, UNSURE_ITEMS は学習の前に知らせるとき
KEEP_ITEMS = "前の問題と同じフォルダに戻し、評価用のデータを除いて学習し直すと、確かめられます。"
KEEP_UNADDED = f"データを足したつもりが無ければ、{KEEP_ITEMS}"
ADDED_ITEMS = (
    "ただし、評価用のデータに手を加えたものと見分けられないので、良い結果が出ても、"
    f"「使ってよいか」の答えは「{USABLE_NAMES['unclear']}」までになります。"
)
UNTRACED_ITEMS = (
    "この問題のデータの {} 件は、前の問題のデータにありません。新しく足したデータなら、"
    f"そのままでかまいません。{ADDED_ITEMS}{KEEP_UNADDED}"
)
UNSURE_ITEMS = (
    "この問題のデータの {} 件は、前の問題のデータにありません。新しく足したデータなら、"
    f"学習に使ってかまいません。{ADDED_ITEMS}データを足したつもりが無ければ、前の"
    "問題と同じフォルダに戻し、評価用のデータを除いて学習してください。"
)

# 前の問題のデータの呼び方と, 評価に使うものを取り分けた問題のモデルに向けた言い方. その
# 問題には, 前の問題が無い
CUT_DATA = "評価用に取り分ける前のデータ"
OWN_NAMES = (
    (
        KEEP_NUMBERS,
        "評価用に取り分ける前と同じ表に戻して学習し直すと、確かめられます。",
    ),
    ("前の問題のデータ", CUT_DATA),
    (
        "前の問題と同じフォルダに戻し、評価用のデータを除いて",
        "評価用に取り分ける前と同じフォルダに戻して",
    ),
)

# 新しい行と評価に使う行を, 番号の列で見分けたことの文
NUMBERED_ROWS = "評価用の行と新しい行は、列「{}」の値で見分けました。"

# 簡単なやり方よりはっきり良いと言えないので, 「使ってよい」とは答えないことの文と,
# 次にすること. 答えの理由の後ろに続ける. 初めの 2 つは差がはっきりしないときと,
# 簡単なやり方のほうが良いとき. recall は, いつも当たりを返すだけで満点になる
EVEN_SIMPLE = (
    "ただし、簡単なやり方（{}）よりはっきり良いとは言えません。モデルを良くするか"
    "データの行を増やすと、はっきりすることがあります。"
)
BEHIND_SIMPLE = "ただし、簡単なやり方（{}）のほうが良い値です。モデルを作り直してください。"
FULL_RECALL = (
    "{} は常に「当たり」を返すだけで満点になるので、この項目だけでは"
    "使ってよいとは言い切れません。テーマの「答えの測り方」で{}と、確かめられ"
    "ます。"
)
UNLINED = "使ってよい線が決まっていません。"
ADD_GUARD = "しきい値に {} を足す"
RAISE_GUARD = "しきい値に {} を足すか、今のしきい値を厳しくする"
CHANCE_SIMPLE = (
    "ただし、{} では簡単なやり方と比べられないので、何も学べていないモデルとの"
    "違いを確かめられません。測る項目を {} に替えると、確かめられます。"
)
UNKNOWN_SIMPLE = "ただし、簡単なやり方と同じ行で比べられていません。{}"
SIMPLE_LATER = "しばらくしてから、もう一度測ってください。"
UNKNOWN_CURRENT = "ただし、簡単なやり方（{}）が今のやり方より良いかを、確かめられていません。{}"

# 測れない行を外して測ったので, 「使ってよい」とは答えないことの文と, 次にすること.
# 初めは偏りを確かめられないときで, 次は残った行がやさしい行に偏っているとき
LEFT_UNKNOWN = (
    "ただし、{} {}を外して測っていて、残った行がやさしい行に偏っていないかを確か"
    "められないので、使ってよいとは言い切れません。{}"
)
LEFT_EASIER = (
    "ただし、{} {}を外して測っていて、残った行はやさしい行に偏っています。その分"
    "を控えめに見ると、使ってよいとは言い切れません。{}"
)
LEARN_WITHOUT = (
    "評価用の行を除いたデータに替えて学習し直すと、外さずに測れます。"
)
SHARED_DOUBT = (
    "ただし、評価用の画像と同じまとまり（同じ人の画像など）の画像が学習にも入ってい"
    "て、学習に無いまとまりの画像でも同じように当たるかが分からないので、使ってよい"
    "とは言い切れません。評価用の画像と同じまとまりの画像をデータから除いて学習し直"
    "すと、確かめられます。"
)

# 「使ってよい」とは答えない理由の始まりと, 理由が 2 つ続くときの 2 つ目の始まり
HOWEVER, ALSO = "ただし、", "また、"

# 推論の段階 (ML-Quest の judge_usable) が, 簡単なやり方のために「条件付き」にすると
# きの理由と, 値が足りているときの理由に続ける, 次にすることの文
STRICTER_LINE = (
    "使ってよい線を、簡単なやり方では届かない所に書き直してください。"
)
STRICT_LINE = "使ってよい線を、簡単なやり方では届かない所に決めてください。"
SIMPLE_NEXT = {
    SIMPLE_REACHED: STRICTER_LINE,
    SIMPLE_NEAR: STRICTER_LINE,
    SIMPLE_BEATS_CURRENT: STRICT_LINE,
    SIMPLE_NEAR_CURRENT: STRICT_LINE,
}
SIMPLE_WORDS = (SIMPLE_UNCHECKED, *SIMPLE_NEXT)

# 行を外したことで, 前のモデルの値と, 今のやり方との差がどう変わったかの文. どちら
# も外す前の行でも測れるので, その変わり方で, 残った行の偏りが分かる
LEFT_HEAD = "外した {} {}を除くと、"
MOVED_VALUE = "前のモデル{} {} から {} に{}ます。"
MOVED_GUARD = "前のモデルの {} も {} から {} に{}ます。"
MOVED_GAP = "前のモデルと今のやり方の差も、{}「{}」から「{}」に良くなります。"
EASIER = "残った行はやさしい行に偏っているので、"
EASIER_GAP = "残った行は今のやり方との差が良く出る行に偏っているので、"
LOOKS_GOOD = "実際より良い数に見えているかもしれません。"
FAIR_ROWS = "残った行はやさしい行に偏っていないので、値はそのまま見ています。"
FAIR_GAP = (
    "残った行はやさしい行に偏っていますが、今のやり方との差は良くなっていない"
    "ので、今のやり方より良いかはそのまま見ています。"
)
UNKNOWN_ROWS = (
    "{} {}を外して測りましたが、前のモデルを外す前の行で測れないので、残った行が"
    "やさしい行に偏っていないかを確かめられません。"
)
UNKNOWN_GAP = (
    "前のモデルと今のやり方の差を外す前の行で求められないので、残った行が差の"
    "良く出る行に偏っていないかを確かめられません。"
)

# 答えを決めるもの (left_out_effect の used) と, それを控えめに見ることの文
CAREFUL = "{}は控えめに見ています。"
DECIDERS = {"line": "線に届いたか", "current": "今のやり方より良いか"}
WHOLE_NOTE = "行を外す前は {} です。"

# 前のモデルと比べられないときの, 答えに残す文と限界に残す文 (どちらも理由が
# 続く). 比べた件が違うときの文
NO_GAP = "前のモデルとは比べられませんでした。{}"
UNCOMPARED = "前のモデルと同じ行では比べていません。{}"
PREVIOUS_LEARNED = (
    "前のモデルが学習に使った {} 行は、前のモデルとの比較に入れていません。"
)
PAIRED_ROWS = (
    "両方のモデルで測れた行での値です。同じ行での新しいモデルの値は {} です。"
)

# 前のモデルが無いときの, 測った値の文と, 値を求められないときの文
FIRST_VALUE = "{} は {}です。"
FIRST_VALUELESS = "{} を求められませんでした。{}"

# 差の文. 「100 件あたり」で言う指標と, 項目の名前で言う指標
HIT_GOOD = "前のモデルより、100 件あたり {} 件多く当たります"
HIT_BAD = "前のモデルより、当たる件が 100 件あたり {} 件少なくなりました"
HIT_MOVED = "前のモデルより、当たった件が 100 件あたり {} 件{}なりました"
HIT_SAME = "前のモデルと、当たった件の数が同じでした"
METRIC_GOOD = "前のモデルより、{} が {} {}なり、良くなりました"
METRIC_BAD = "前のモデルより、{} が {} {}なり、悪くなりました"
METRIC_MOVED = "前のモデルより、{} が {} {}なりました"
METRIC_SAME = "前のモデルと、{} が同じでした"
CLEAR_WIDTH = "（差の幅は {}）。"
UNSURE_WIDTH = (
    "。ただし差の幅は「{}」から「{}」までなので、{}とはまだ言えません。"
)
SAME_WIDTH = "。差の幅は「{}」から「{}」までです。"

# 損得で行動を決める問題の, 前のモデルからの得の差の文. {} は順に, 数えた単位, 大き
# さ, 増えたか減ったか. 項目は良くなったのに得が減ったときは, 「良くなりました」とは
# 書かず, GAIN_LOST を挟んで得の文を続ける
GAIN_MOVED = "得は、測った 1 {}あたり {}{}ました"
GAIN_SAME = "得は変わりませんでした"
GAIN_LOST = "一方で、"

# 項目は良くなったのに得が減ったときの, 「どれにするか」の答えとその理由.
# どちらを選ぶかは人が決めるので, 確定はできるようにする
SPLIT_ANSWER = "split"
SPLIT_CHOICE = "どちらのモデルを選ぶかは、数だけでは決められません。"

# 「どれにするか」の答えの, 初めの文 (first は新しいモデル, second は前のモデル)
CHOICE_HEADS = {
    "first": "新しいモデルを選びます。",
    "second": "前のモデルのままにします。",
    "same": "どちらを選んでも変わりません。",
    "neither": "どちらも選べません。",
}

# しきい値の文 (side_of の値ごと). 中身は順に, 線, 測ったモデルの呼び方, 値
GUARD_TEXTS = {
    "reached": "しきい値（{}）を守れています。{}の値は {}です。",
    "missed": "しきい値（{}）を守れていません。{}の値は {}です。",
    "unsure": (
        "しきい値（{}）を守れているかは、まだはっきりしません。{}の値は {}です。"
    ),
}
UNKNOWN_GUARD = "しきい値（{}）を確かめられません。{}"

# 幅の決め方の文
WIDTH_NOTE = "幅は 90% 信頼区間です。"

# この問題で作ったモデルを並べて比べた様子を, 返事に残すときの名前 (中身は
# theme_candidates が作る. モデルが 1 つなら無い)
LINEUP_KEY = "lineup"


# 差を言うときの語. more は値が大きいとき, less は小さいとき (「高く」と「高い」の
# ように, 文の途中と終わりで形が違う)
class Words(NamedTuple):
    more: str
    more_end: str
    less: str
    less_end: str


HIT_WORDS = Words("多く", "多い", "少なく", "少ない")
RATE_WORDS = Words("高く", "高い", "低く", "低い")
SIZE_WORDS = Words("大きく", "大きい", "小さく", "小さい")
GAIN_WORDS = Words("増え", "増える", "減り", "減る")

# 推論の結果の判定が「失敗」なのに, 測った答えが「使ってよい」になるときの文. 答え
# は問いで選んだ測り方で決めるので変えない. 2 つ目には推論の結果の数が入る
RED_RESULT = (
    "推論の結果の判定は「{}」です。{}この答えは、評価用に取り分けた行で測った "
    "{} で決めているので、判定と食い違っています。測った行や項目が違うと、こうなる"
    "ことがあります。推論に使ったデータのほうが、これから使うデータに近ければ、推論"
    "の結果も見て決めてください。"
)


def new_name(reply: Mapping[str, Any]) -> str:
    """
    測ったモデルの呼び方を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    name: str
        前の問いで選んだモデルを借りていれば LENT_NAME, 前のモデルが無い 1 つ目の問いでは
        FIRST_NAME, ほかは NEW_NAME
    """
    name: str = FIRST_NAME if reply.get("first") else NEW_NAME
    name = LENT_NAME if reply.get(LENT_KEY) else name

    return name


def shown_metric(name: str) -> str:
    """
    指標の画面の名前を返す関数

    Parameters
    ----------
    name: str
        指標の名前

    Returns
    ----------
    shown: str
        ML-Quest の名前の表の語. 表に無ければそのまま
    """
    shown: str = METRIC_NAMES.get(name, name)

    return shown


def class_name(positive: Positive) -> str:
    """
    測るクラスの, 画面の名前を返す関数

    Parameters
    ----------
    positive: Positive
        評価に書いてあるクラス

    Returns
    ----------
    name: str
        付けた名前. 付けていなければ「領域の値 1」の形
    """
    named = positive.name != positive.value or not positive.value.isdecimal()
    name = positive.name if named else f"領域の値 {positive.value}"

    return name


def with_title(
    reply: dict[str, Any], evaluation: Mapping[str, Any]
) -> dict[str, Any]:
    """
    クラスを決めて測ったときに, 測った項目の画面の名前にクラスの名前を入れる関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事
    evaluation: Mapping[str, Any]
        測るときに送った評価

    Returns
    ----------
    titled: dict[str, Any]
        主な項目に title (「きず」の IoU の形) を足した返事. クラスを決めていなけれ
        ばそのまま
    """
    metric = evaluation["metric"]
    if not metric.get("positive"):
        return reply
    name = class_name(Positive.model_validate(metric["positive"]))
    title = CLASS_TITLE.format(name, shown_metric(metric["name"]))
    measurement = reply["measurement"]
    main, *others = measurement["metrics"]
    metrics = [{**main, "title": title}, *others]
    titled = {**reply, "measurement": {**measurement, "metrics": metrics}}

    return titled


def metric_title(metric: Mapping[str, Any]) -> str:
    """
    測った項目の画面の名前を返す関数

    Parameters
    ----------
    metric: Mapping[str, Any]
        測った結果の項目

    Returns
    ----------
    title: str
        with_title が入れた名前. 無ければ shown_metric の値
    """
    title = text(metric.get("title")) or shown_metric(metric["name"])

    return title


def decimals_of(values: Sequence[float], form: str) -> int:
    """
    並べて見せる値の, 小数の桁の数を決める関数

    Parameters
    ----------
    values: Sequence[float]
        並べて見せる値
    form: str
        指標の形 (rate, ratio, root)

    Returns
    ----------
    decimals: int
        割合は RATE_DECIMALS. ほかは, 最も大きい値の有効数字が
        SIGNIFICANT_DIGITS 桁になる数 (整数の桁は丸めない)
    """
    largest = max((abs(value) for value in values), default=0.0)
    if form == RATE_FORM or largest == 0:
        return RATE_DECIMALS
    decimals = max(SIGNIFICANT_DIGITS - 1 - math.floor(math.log10(largest)), 0)

    return decimals


def amount_texts(values: Sequence[float], decimals: int) -> list[str]:
    """
    差の大きさを, 0 や同じ数に見えない桁で文字にする関数

    Parameters
    ----------
    values: Sequence[float]
        差と, 差の幅の両端 (符号は見ない)
    decimals: int
        初めに試す小数の桁の数

    Returns
    ----------
    shown: list[str]
        values と同じ順の文字. 0 でない値が 0 に見えるか, 違う値が全て同じに
        見える間は桁を足す
    """
    sizes = [abs(value) for value in values]
    shown: list[str] = []
    for digits in range(decimals, decimals + EXTRA_DECIMALS + 1):
        shown = [f"{size:,.{digits}f}" for size in sizes]
        blank = f"{0:.{digits}f}"
        hidden = any(
            size > 0 and words == blank
            for size, words in zip(sizes, shown, strict=True)
        )
        if not hidden and (len(set(shown)) > 1 or len(set(sizes)) == 1):
            break
    shown = [
        "0" if size == 0 else words
        for size, words in zip(sizes, shown, strict=True)
    ]

    return shown


def value_text(entry: Mapping[str, Any]) -> tuple[str, Optional[str]]:
    """
    測った値と幅を文字にする関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (name, form, value, low, high). value は None でない

    Returns
    ----------
    shown: tuple[str, Optional[str]]
        値と, 「下の端〜上の端」. 幅が無ければ None
    """
    value, low, high = entry["value"], entry.get("low"), entry.get("high")
    ends = [] if low is None or high is None else [low, high]
    decimals = decimals_of([value, *ends], entry["form"])
    first, *widths = [f"{number:,.{decimals}f}" for number in (value, *ends)]
    shown = first, "〜".join(widths) or None

    return shown


def value_with_width(entry: Mapping[str, Any]) -> str:
    """
    測った値と幅を, 文の中に書く形にする関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (value は None でない)

    Returns
    ----------
    words: str
        「0.842（0.807〜0.873）」の形. 幅が無ければ値だけで, 後ろの語との
        間を 1 字空ける
    """
    value, width = value_text(entry)
    words = f"{value}（{width}）" if width else f"{value} "

    return words


def difference_words(metric: Mapping[str, Any]) -> Words:
    """
    指標の差を言うときの語を返す関数

    Parameters
    ----------
    metric: Mapping[str, Any]
        測った結果の主な項目 (name と form)

    Returns
    ----------
    words: Words
        当たった件は多い・少ない, 割合は高い・低い, ほかは大きい・小さい
    """
    words = SIZE_WORDS
    if metric["name"] in HIT_METRICS:
        words = HIT_WORDS
    elif metric["form"] == RATE_FORM:
        words = RATE_WORDS

    return words


def edge_texts(
    ends: Sequence[float], amounts: Sequence[str], words: Words, unit: str
) -> list[str]:
    """
    差の幅の両端を, 向きの分かる言い方にする関数

    Parameters
    ----------
    ends: Sequence[float]
        差の幅の両端
    amounts: Sequence[str]
        ends と同じ順の, 大きさの文字
    words: Words
        差を言うときの語
    unit: str
        大きさの後に付ける語 (「 件」か空白)

    Returns
    ----------
    shown: list[str]
        「3 件少ない」の形. 0 の端は「差が無い」
    """
    shown = [
        "差が無い"
        if end == 0
        else f"{amount}{unit}{words.more_end if end > 0 else words.less_end}"
        for end, amount in zip(ends, amounts, strict=True)
    ]

    return shown


def gap_side(gap: Mapping[str, Any], metric: Mapping[str, Any]) -> str:
    """
    前のモデルとの差が, はっきり良いか悪いかを返す関数

    Parameters
    ----------
    gap: Mapping[str, Any]
        測る API の gap (値は 新しいモデル - 前のモデル)
    metric: Mapping[str, Any]
        測った結果の主な項目

    Returns
    ----------
    side: str
        ML-Quest の difference_side の値 (reached は良い, missed は悪い, unsure
        ははっきりしない)
    """
    interval = Interval(
        gap["value"],
        gap["low"],
        gap["high"],
        gap["count"],
        gap["groups"],
        gap["reason"],
    )
    side = str(difference_side(interval, metric["better"]))

    return side


def gap_text(
    gap: Mapping[str, Any], metric: Mapping[str, Any], loses: bool = False
) -> str:
    """
    前のモデルとの差を, 1 つか 2 つの文にする関数

    はっきり良い・悪いと言うのは, 差の幅が全て片側にあるときだけにする (境は
    ML-Quest の difference_side が決める)

    Parameters
    ----------
    gap: Mapping[str, Any]
        測る API の gap (値は 新しいモデル - 前のモデル)
    metric: Mapping[str, Any]
        測った結果の主な項目
    loses: bool = False
        得が減ったか (loses_gain の値). 減っていれば, 項目が良い側に動いて
        も「良くなりました」とは書かない

    Returns
    ----------
    sentence: str
        差の文. 値が無ければ, 比べられなかったことと理由
    """
    if gap["value"] is None:
        return NO_GAP.format(gap["reason"] or "")
    hits, words = metric["name"] in HIT_METRICS, difference_words(metric)
    scale, unit = (100, " 件") if hits else (1, " ")
    widths = [gap["low"], gap["high"]]
    ends = [] if None in widths else [end * scale for end in widths]
    value = gap["value"] * scale
    decimals = (
        0
        if hits
        else decimals_of([gap["measurement"], gap["other"]], metric["form"])
    )
    amount, *amounts = amount_texts([value, *ends], decimals)
    name, way = (
        metric_title(metric),
        (words.more if value > 0 else words.less),
    )
    side = gap_side(gap, metric)
    moved = (
        HIT_MOVED.format(amount, way)
        if hits
        else METRIC_MOVED.format(name, amount, way)
    )

    # はっきり良いか悪いとき. 幅は大きさの小さい端から書く
    if side != "unsure":
        good, bad = (HIT_GOOD, HIT_BAD) if hits else (METRIC_GOOD, METRIC_BAD)
        head = good if side == "reached" else bad
        parts = (amount,) if hits else (name, amount, way)
        claimed = moved if side == "reached" and loses else head.format(*parts)
        near, far = amounts if abs(ends[0]) <= abs(ends[1]) else amounts[::-1]
        width = f"{near}〜{far}"
        return claimed + CLEAR_WIDTH.format(width + (" 件" if hits else ""))

    head = moved
    if value == 0:
        head = HIT_SAME if hits else METRIC_SAME.format(name)
    if not ends:
        return f"{head}。{gap['reason'] or ''}"
    if ends == [0, 0]:
        return f"{head}。"
    # 幅は, 悪い方の端から良い方の端へ書く
    edges = edge_texts(ends, amounts, words, unit)
    raised = metric["better"] == "higher"
    first, last = edges if raised else edges[::-1]
    if value == 0:
        return head + SAME_WIDTH.format(first, last)
    improved = (value > 0) is raised
    claim = "良くなった" if improved else "悪くなった"
    sentence = head + UNSURE_WIDTH.format(first, last, claim)

    return sentence


def gain_text(reply: Mapping[str, Any]) -> str:
    """
    前のモデルから得がどれだけ変わったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_gain で得の差を足したもの

    Returns
    ----------
    sentence: str
        得の差の文. 得を求めていなければ空
    """
    gain = mapping(reply.get(GAIN_KEY))
    if not gain:
        return ""
    value, ends = gain["value"], [gain["low"], gain["high"]]
    if None in ends:
        ends = []
    money = f" {gain['money']}" if gain["money"] else " "
    decimals = decimals_of([value, *gain["values"]], "ratio")
    amount, *amounts = amount_texts([value, *ends], decimals)
    more = value > 0
    way = GAIN_WORDS.more if more else GAIN_WORDS.less
    unit = reply["measurement"]["unit"]
    head = (
        GAIN_SAME
        if value == 0
        else GAIN_MOVED.format(unit, f"{amount}{money}", way)
    )
    if not ends or ends == [0, 0]:
        return f"{head}。"
    if gain["side"] != "unsure":
        near, far = amounts if more else amounts[::-1]
        return head + CLEAR_WIDTH.format(f"{near}〜{far}{money.rstrip()}")
    shown = edge_texts(ends, amounts, GAIN_WORDS, money)
    if value == 0:
        return head + SAME_WIDTH.format(*shown)
    claim = "増えた" if more else "減った"
    sentence = head + UNSURE_WIDTH.format(*shown, claim)

    return sentence


def row_view(
    name: str, entry: Mapping[str, Any], note: Optional[str] = None
) -> dict[str, Any]:
    """
    測った値を, 表の 1 行にする関数

    Parameters
    ----------
    name: str
        モデルかやり方の名前
    entry: Mapping[str, Any]
        測った結果の主な項目
    note: Optional[str] = None
        値の下に出す注意

    Returns
    ----------
    row: dict[str, Any]
        name, value, width, note. 値を求められなければ value は None で, note
        に理由
    """
    if entry["value"] is None:
        reason = entry["reason"]
        return {"name": name, "value": None, "width": None, "note": reason}
    value, width = value_text(entry)
    row = {"name": name, "value": value, "width": width, "note": note}

    return row


def is_paired(reply: Mapping[str, Any]) -> bool:
    """
    差を求めた件が, 2 つのモデルをそれぞれ測れた件と同じかを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事 (gap の値があるもの)

    Returns
    ----------
    paired: bool
        差の中の双方の値が, それぞれの全ての件の値と同じなら True
    """
    gap, other = reply["gap"], mapping(reply.get("other")).get("measurement")
    alone = other["metrics"][0]["value"] if other else None
    pairs = (
        (gap["measurement"], reply["measurement"]["metrics"][0]["value"]),
        (gap["other"], alone),
    )
    paired = all(
        both is not None
        and single is not None
        and math.isclose(both, single, rel_tol=1e-9, abs_tol=1e-12)
        for both, single in pairs
    )

    return paired


def whole_note(before: float, after: float, form: str, unit: str) -> str:
    """
    行を外す前の値の注意を作る関数

    Parameters
    ----------
    before: float
        行を外す前の値
    after: float
        残った行での値
    form: str
        指標の形
    unit: str
        数えるときの呼び方

    Returns
    ----------
    note: str
        外す前の値の文. 値が変わらなければ空
    """
    note = ""
    if before != after:
        words = worded(WHOLE_NOTE, unit)
        note = words.format(moved_texts(before, after, form)[0])

    return note


def previous_row(reply: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """
    前のモデルの値を, 表の 1 行にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    row: Optional[dict[str, Any]]
        row_view の値. 比べた件が新しいモデルを測れた件と違うときは, 幅を
        出さずに注意を付ける (期間で測ったときは, 新しいモデルの行もその期間の値に
        するので付けない). 外した行があれば, 外す前の値も注意に並べる. 比べられな
        ければ None
    """
    gap = reply.get("gap")
    if gap is None or gap["other"] is None:
        return None
    metric = reply["measurement"]["metrics"][0]
    moved = mapping(reply.get("left_out_effect")).get("metrics")
    whole = ""
    if moved:
        whole = whole_note(
            moved[0]["whole"],
            moved[0]["rest"],
            metric["form"],
            reply_unit(reply),
        )
    if is_paired(reply):
        entry = reply["other"]["measurement"]["metrics"][0]
        return row_view(PREVIOUS_NAME, entry, whole or None)
    alone = {"form": metric["form"], "low": None, "high": None}
    note = worded(PAIRED_ROWS, reply_unit(reply)).format(
        value_text({**alone, "value": gap["measurement"]})[0]
    )
    if shared_period(reply) is not None:
        note = ""
    row = row_view(
        PREVIOUS_NAME, {**alone, "value": gap["other"]}, note + whole or None
    )

    return row


def new_row(reply: Mapping[str, Any]) -> dict[str, Any]:
    """
    測ったモデルの値を, 表の 1 行にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    row: dict[str, Any]
        row_view の値. 前のモデルと比べた期間が, このモデルだけで測れる期間より短
        ければ, 比べた期間の値にして, 幅は出さない
    """
    name, gap = new_name(reply), mapping(reply.get("gap"))
    entry = reply["measurement"]["metrics"][0]
    value = gap.get("measurement")
    if shared_period(reply) is None or value in (None, entry["value"]):
        return row_view(name, entry)
    row = row_view(name, {**entry, "value": value, "low": None, "high": None})

    return row


def rival_row(
    name: str, rival: Any, whole: Any = None, extra: str = ""
) -> Optional[dict[str, Any]]:
    """
    今のやり方か簡単なやり方の値を, 表の 1 行にする関数

    Parameters
    ----------
    name: str
        やり方の名前
    rival: Any
        測る API の返事の current か simple
    whole: Any = None
        同じやり方を, 行を外す前の評価の行で測った結果 (whole_current). 測れ
        ていれば, その値も注意に並べる
    extra: str = ""
        注意の後ろに続ける文

    Returns
    ----------
    row: Optional[dict[str, Any]]
        row_view の値. 測れなければ, 値が無く note に理由のある行. 返事に
        無ければ None
    """
    found = mapping(rival)
    measurement = found.get("measurement")
    if measurement is None:
        reason = found.get("reason")
        entry = {"value": None, "reason": reason}
        return row_view(name, entry) if reason else None
    if measurement["subject"]["kind"] == "simple":
        name = f"{name}（{measurement['subject']['name']}）"
    note, entry = "".join(measurement["notes"]), measurement["metrics"][0]
    before = mapping(mapping(whole).get("measurement")).get("metrics")
    every = before[0]["value"] if before else None
    if every is not None and entry["value"] is not None:
        note += whole_note(
            every, entry["value"], entry["form"], measurement["unit"]
        )
    row = row_view(name, entry, note + extra or None)

    return row


def table_rows(reply: Mapping[str, Any]) -> list[dict[str, Any]]:
    """
    同じ件にそろえた値の表を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    rows: list[dict[str, Any]]
        測ったモデル, 前のモデル, 今のやり方, 簡単なやり方の順の row_view の値
    """
    extras = [
        rival_note(reply, mapping(reply.get(key)).get("measurement"))
        for key in ("current", "simple")
    ]
    found = [
        new_row(reply),
        previous_row(reply),
        rival_row(
            CURRENT_NAME,
            (
                lent_current(reply)
                if reply.get(LENT_KEY)
                else reply.get("current")
            ),
            reply.get("whole_current"),
            extras[0],
        ),
        rival_row(SIMPLE_NAME, reply.get("simple"), extra=extras[1]),
    ]
    rows = [row for row in found if row is not None]

    return rows


def guard_texts(reply: Mapping[str, Any]) -> list[str]:
    """
    新しいモデルがしきい値を守れているかを文にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    texts: list[str]
        しきい値ごとの文
    """
    texts = []
    for entry in reply["measurement"]["metrics"][1:]:
        end = "以上" if entry["better"] == "higher" else "以下"
        line = f"{shown_metric(entry['name'])} {entry['line']:g} {end}"
        if entry["value"] is None:
            texts.append(UNKNOWN_GUARD.format(line, entry["reason"] or ""))
            continue
        side = side_of(
            entry["low"], entry["high"], entry["line"], entry["better"]
        )
        texts.append(
            GUARD_TEXTS[side].format(
                line, new_name(reply), value_with_width(entry)
            )
        )

    return texts


def learned_count(measurement: Any) -> int:
    """
    評価に使う行のうち, 測ったモデルが学習に使ったので外した行を数える関数

    Parameters
    ----------
    measurement: Any
        測った結果

    Returns
    ----------
    count: int
        行の数. 測っていないか, 書いていなければ 0
    """
    left = mapping(mapping(measurement).get("left_out"))
    count = int(left.get("learned") or 0)

    return count


def learned_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    評価に使う行のうち, 前のモデルが学習に使った行があることの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    notes: list[str]
        その行を比較に入れていないことの文. そういう行が無いか, 前のモデルを
        測れていないか, 評価に使うデータの数え方で数えていなければ空
    """
    past = mapping(mapping(reply.get("other")).get("measurement"))
    count = learned_count(past)
    unit = reply_unit(reply)
    notes = (
        [worded(PREVIOUS_LEARNED, unit).format(f"{count:,}")]
        if count and past.get("unit") == unit
        else []
    )

    return notes


def left_text(left: Mapping[str, int]) -> str:
    """
    測る前に外した行の文を作る関数

    Parameters
    ----------
    left: Mapping[str, int]
        外した行の理由ごとの数

    Returns
    ----------
    sentence: str
        LEFT_WORDS にある理由と数. 外した行が無ければ空
    """
    words = "、".join(
        text.format(f"{left[key]:,}")
        for key, text in LEFT_WORDS.items()
        if left.get(key)
    )
    sentence = LEFT_ROWS.format(words) if words else ""

    return sentence


def few_text(
    total: int, left: Mapping[str, int], column: Optional[str] = None
) -> Optional[str]:
    """
    外した行が多すぎて比べないことの文を作る関数

    Parameters
    ----------
    total: int
        取り分けた評価に使う行の数
    left: Mapping[str, int]
        測れない行の理由ごとの数
    column: Optional[str] = None
        値か書き方が前のデータと違う列の名前. 分からなければ None

    Returns
    ----------
    sentence: Optional[str]
        比べない理由 (次にすることは後に続ける). 半分以上を測れれば None
    """
    count = total - sum(left.values())
    if count * 2 >= total:
        return None
    head = TOO_FEW if count else NONE_LEFT
    sentence = "".join(
        [
            head.format(f"{total:,}", f"{count:,}"),
            left_text(left),
            REWRITTEN_ROWS if left.get("missing") else "",
            CHANGED_COLUMN.format(column) if column else "",
        ]
    )

    return sentence


def is_separable(total: int, left: Mapping[str, int]) -> bool:
    """
    問題のデータから評価に使う行を除いて学習し直せば, 半分以上の行で比べられる
    かを返す関数

    Parameters
    ----------
    total: int
        取り分けた評価に使う行の数
    left: Mapping[str, int]
        外した理由ごとの行の数

    Returns
    ----------
    separable: bool
        新しいモデルが学習に使った行のほかに, 外した行が半分を超えていなければ
        True
    """
    others = sum(left.values()) - left.get("learned", 0)
    separable = others * 2 <= total

    return separable


def is_checked(reply: Mapping[str, Any]) -> bool:
    """
    新しいモデルが学習に使った行が混ざっていないかを, 確かめて測ったかを返す
    関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    checked: bool
        学習に使った行を見分けられていれば True
    """
    checked = reply["measurement"]["learned_checked"] is True

    return checked


def full_recall(reply: Mapping[str, Any]) -> str:
    """
    recall だけでは「使ってよい」と言えない理由と, 次にすることの文を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        recall で測った API の返事

    Returns
    ----------
    words: str
        precision のしきい値を足す (あれば厳しくもする) ことを勧める文
    """
    main, *guards = reply["measurement"]["metrics"]
    step = RAISE_GUARD if guards else ADD_GUARD
    words = FULL_RECALL.format(
        shown_metric(main["name"]), step.format(shown_metric("precision"))
    )

    return words


def is_full_recall(reply: Mapping[str, Any]) -> bool:
    """
    いつも当たりを返すだけで満点になる recall で, そのやり方と比べているかを返す
    関数

    そのやり方には負けて当たり前なので, 差からは何も言えない

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの

    Returns
    ----------
    full: bool
        測る項目が recall で, 比べた簡単なやり方の値が 1 なら True
    """
    rival = mapping(mapping(reply.get("simple")).get("measurement"))
    full = (
        reply["measurement"]["metrics"][0]["name"] == "recall"
        and bool(rival)
        and rival["metrics"][0]["value"] == 1.0
    )

    return full


def rival_side(reply: Mapping[str, Any], line: float) -> Optional[str]:
    """
    比べた簡単なやり方が, 使ってよい線に届くと言い切れるかを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの
    line: float
        使ってよい線

    Returns
    ----------
    side: Optional[str]
        side_of の値. 比べたやり方が無ければ None. どの行でも同じ数で幅を出せ
        なければ, 値で見る
    """
    rival = reply["simple"]["measurement"]
    if rival is None:
        return None
    entry = rival["metrics"][0]
    # モデルの数や行を足した回数に合わせて広げる前の幅で見る. やり方が線に届くことは「使
    # ってよい」を止める理由で, 言い切るほうの主張ではないため. 止めるかは値で決まる
    # (rival_words) ので, 幅で変わるのは文だけ
    ends = tuple(entry.get(PLAIN_KEY) or (entry["low"], entry["high"]))
    if entry["low"] is None:
        ends = (entry["value"], entry["value"])
    side = str(side_of(*ends, line, entry["better"]))

    return side


def rival_words(reply: Mapping[str, Any], line: float) -> Optional[str]:
    """
    比べた簡単なやり方の値が, 使ってよい線に届いているときの文を返す関数

    推論の段階 (ML-Quest の judge_line) と同じく, 届くかは値で決め, 幅では文だけを変
    える. 幅で決めると, 件が少なくて幅が広いほど, 良い答えになってしまう

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの
    line: float
        使ってよい線

    Returns
    ----------
    words: Optional[str]
        文. 比べたやり方が無いか, 値が線に届いていなければ None
    """
    rival = reply["simple"]["measurement"]
    value = None if rival is None else rival["metrics"][0]["value"]
    if value is None:
        return None
    better = rival["metrics"][0]["better"]
    if side_of(value, value, line, better) != "reached":
        return None
    sure = rival_side(reply, line) == "reached"

    return str(SIMPLE_REACHED if sure else SIMPLE_NEAR)


def simple_doubt(
    reply: Mapping[str, Any], line: Optional[float]
) -> Optional[str]:
    """
    簡単なやり方よりはっきり良いと言えないときの, 理由と次にすることの文を返す
    関数

    線は使う人が自由に書けるので, 緩い線なら, 何も学べていないモデルでも届く

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    doubt: Optional[str]
        理由と次にすることの文. はっきり良ければ None
    """
    main = reply["measurement"]["metrics"][0]
    edge = mapping(reply.get(EDGE_KEY))
    name, side = main["name"], edge.get("side")
    moving, unit = period_of(reply) is not None, reply_unit(reply)
    if name == CHANCE_METRIC:
        return CHANCE_SIMPLE.format(
            shown_metric(name), shown_metric("accuracy")
        )
    if side is None:
        words = UNKNOWN_PERIOD if moving else worded(UNKNOWN_SIMPLE, unit)
        return words.format(edge.get("reason") or SIMPLE_LATER)
    if side != "reached" and is_full_recall(reply):
        return f"{HOWEVER}{full_recall(reply)}"
    if side != "reached":
        even = EVEN_PERIOD if moving else worded(EVEN_SIMPLE, unit)
        words = BEHIND_SIMPLE if side == "missed" else even
        return words.format(reply["simple"]["measurement"]["subject"]["name"])

    return current_words(reply) if line is None else rival_words(reply, line)


def current_words(reply: Mapping[str, Any]) -> Optional[str]:
    """
    替えた簡単なやり方の値が, 今のやり方より良いときの文を返す関数

    推論の段階 (ML-Quest の judge_current) と同じく, 良いかは値で決め, 幅では文だけ
    を変える

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの

    Returns
    ----------
    words: Optional[str]
        文. 相手を替えていないか, 今のやり方が無いか, 値が良くなければ None
    """
    gap = mapping(mapping(reply.get(EDGE_KEY)).get(CURRENT_KEY))
    if not gap:
        return None
    if gap["better"] is None:
        name = reply["simple"]["measurement"]["subject"]["name"]
        return UNKNOWN_CURRENT.format(name, gap["reason"] or SIMPLE_LATER)
    if not gap["better"]:
        return None
    sure = gap["side"] == "reached"

    return str(SIMPLE_BEATS_CURRENT if sure else SIMPLE_NEAR_CURRENT)


def left_doubt(
    reply: Mapping[str, Any], line: Optional[float]
) -> Optional[str]:
    """
    外した行があるために「使ってよい」と言い切れないときの, 理由と次にすることの
    文を返す関数

    推論の段階が「使ってよい」のときに見る確かめと同じ. 残った行で良くなった分だ
    け, 線としきい値を厳しくして見直す. 線が無ければ今のやり方との差で決めるので, 残
    った行で差が良くなっていれば言い切らない

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    doubt: Optional[str]
        理由と次にすることの文. 外した行が無いか, 厳しくしても届けば None
    """
    effect = mapping(reply.get("left_out_effect"))
    if not effect:
        return None
    measurement, moved = reply["measurement"], effect["metrics"]
    counts = (f"{effect['count']:,}", measurement["unit"], LEARN_WITHOUT)
    unknown, easier = [
        worded(words.format(*counts), measurement["unit"])
        for words in (LEFT_UNKNOWN, LEFT_EASIER)
    ]
    gap = mapping(effect.get("gap"))
    if moved is None or (line is None and not gap):
        return unknown
    if line is None and gap["eased"] > 0:
        return easier
    main, *guards = measurement["metrics"]
    for entry, metric in zip(
        [{**main, "line": line}, *guards], moved, strict=True
    ):
        if entry["line"] is None:
            continue
        eased = metric["eased"] * (1 if entry["better"] == "higher" else -1)
        ends = (entry["low"], entry["high"], entry["line"] + eased)
        if side_of(*ends, entry["better"]) != "reached":
            return easier

    return None


def few_counted(reply: Mapping[str, Any], line: Optional[float]) -> list[str]:
    """
    件が少なく, 「使ってよい」と言い切れないことの, 答えの限界の文を返す関数

    推論の段階が「使ってよい」のときに見る確かめと同じ. 線が無ければ今のやり方と比
    べて決めるので, 今のやり方を測れた件を数える

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    limits: list[str]
        文. 足りていれば空
    """
    result = reply["measurement"]
    current = mapping(mapping(reply.get("current")).get("measurement"))
    main = (current if line is None and current else result)["metrics"][0]
    counted = [
        (None, main["form"], main["count"], main["groups"]),
        *counted_guards(result),
    ]
    limits: list[str] = few_limits(counted, result["unit"])
    period = period_of(reply)
    if limits and period is not None:
        blocks = min(entry[3] for entry in counted if entry[1] != "rate")
        limits = [short_text(blocks, period["days"])]

    return limits


def unlined_answer(reply: Mapping[str, Any]) -> dict[str, Any]:
    """
    線も今のやり方も無いときの答えを, with_edge で比べた結果から決める関数

    推論の段階が線も今のやり方も無いときに使う決まりと同じ

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの. しきい値をはっきり
        守れていないものは渡さない

    Returns
    ----------
    answer: dict[str, Any]
        答え. 良くても, 使ってよい線が無いので「条件付き」まで
    """
    _, unsure = guard_state(reply["measurement"])
    side = reply[EDGE_KEY]["side"]
    level, reasons, missing = "unclear", [BEATS_SIMPLE], [SET_LINE]
    if is_full_recall(reply):
        reasons = [f"{UNLINED}{ALSO}{full_recall(reply)}"]
    elif side == "missed":
        level, reasons, missing = "bad", [LOSES_SIMPLE], []
    elif side == "unsure":
        level, reasons, missing = "unknown", [], [WIDE_DIFFERENCE]
    elif side is None and period_of(reply) is not None:
        doubt = simple_doubt(reply, None) or ""
        reasons = [f"{UNLINED}{doubt.replace(HOWEVER, ALSO, 1)}"]
    elif reply["simple"]["measurement"] is None:
        reasons = [UNLINED]
    if level != "bad" and unsure:
        level, missing = "unknown", [*missing, *unsure]
    answer = {
        **reply["answer"],
        "level": level,
        "label": USABLE_NAMES[level],
        "reasons": reasons,
        "missing": missing,
    }

    return answer


def compared_answer(
    reply: Mapping[str, Any], line: Optional[float]
) -> dict[str, Any]:
    """
    推論の段階が決めた答えを, with_edge で比べた相手に合わせる関数

    推論の段階は, 一番多い種類を答えるやり方だけと比べて文を作る. しきい値を守れる
    かは見ない. そのやり方を測れなければ, 線に届いても「条件付き」にする. 相手を
    替えたときは, 表の数と食い違う文を外し, 元の相手のための「条件付き」は「使っ
    てよい」に戻す. 替えた相手よりはっきり良いかは simple_doubt で決める

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    answer: dict[str, Any]
        答え
    """
    answer = dict(reply["answer"])
    edge = mapping(reply.get(EDGE_KEY))
    # 新しい期間で測ると相手が 3 つあるので, 全てとは比べられていなければ, 「簡単な
    # やり方より良い」とは書かない
    unread = (
        period_of(reply) is not None
        and edge.get("side") is None
        and BEATS_SIMPLE in answer["reasons"]
    )
    if not (unread or edge.get("replaced") or is_full_recall(reply)):
        return answer
    result = reply["measurement"]
    if guard_state(result)[0] is not None:
        return answer
    if line is None and not mapping(reply.get("current")).get("measurement"):
        return unlined_answer(reply)

    # 元の相手のための理由を外す
    reasons = [item for item in answer["reasons"] if item not in SIMPLE_WORDS]
    limits = [
        limit
        for limit in answer["limits"]
        if limit not in (SIMPLE_ABSENT, SIMPLE_UNSURE)
    ]
    if answer["level"] == "unclear" and reasons != answer["reasons"]:
        answer.update(level="good", label=USABLE_NAMES["good"])
    # 値では届いていないが, はっきりとは言えない
    if line is None:
        gap = mapping(edge.get(CURRENT_KEY))
        unsure = BEATS_CURRENT in reasons and gap.get("side") == "unsure"
        near = current_words(reply)
    else:
        unsure = REACHED in reasons and rival_side(reply, line) == "unsure"
        near = rival_words(reply, line)
    if unsure and near is None and edge.get("side") == "reached":
        limits.append(SIMPLE_UNSURE)
    answer.update(reasons=reasons, limits=limits)

    return answer


def usable_answer(
    reply: Mapping[str, Any], line: Optional[float]
) -> dict[str, Any]:
    """
    言い切れないのに「使ってよい」となっている答えを, 「条件付き」にする関数

    言い切れないのは, 学習に使った行が混ざっていないかを確かめられないとき, 評価用
    の画像と同じまとまりの画像が学習にもあるとき, 簡単なやり方よりはっきり良いと言
    えないとき. 2 つ以上に当てはまれば, 理由を全て並べる

    Parameters
    ----------
    reply: Mapping[str, Any]
        「使ってよいか」の問いの, 測る API の返事に, with_edge で比べた結果を足
        したもの
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    answer: dict[str, Any]
        答え
    """
    answer = compared_answer(reply, line)
    reasons = answer["reasons"]
    if answer["level"] != "good" and not set(SIMPLE_WORDS) & set(reasons):
        return answer
    # 推論の段階が「使ってよい」のときだけ見る確かめは, 簡単なやり方のために「条件付
    # き」になった答えと, 「使ってよい」に戻した答えでは, ここで見る
    unseen = reply["answer"]["level"] == "unclear"
    few = few_counted(reply, line) if unseen else []
    answer["limits"] = [*answer["limits"], *few]
    unchecked = worded(UNCHECKED_ANSWER, reply_unit(reply)).replace(
        NEW_NAME, new_name(reply)
    )
    # はっきり足りているという理由は, 差がはっきりしないという理由より先に採る. 簡単
    # なやり方のほうが良ければ, 線を直しても使えないので, そのことを先に伝える
    told = next((item for item in SIMPLE_NEXT if item in reasons), None)
    behind = mapping(reply.get(EDGE_KEY)).get("side") == "missed"
    if behind or told not in (SIMPLE_REACHED, SIMPLE_BEATS_CURRENT):
        told = simple_doubt(reply, line) or told
    doubts = [
        left_doubt(reply, line) if unseen else None,
        None if is_checked(reply) else unchecked,
        SHARED_DOUBT if reply.get("shared_groups") else None,
        None if told is None else told + SIMPLE_NEXT.get(told, ""),
    ]
    added = [doubt for doubt in doubts if doubt is not None]
    if added:
        kept = [reason for reason in reasons if reason not in SIMPLE_WORDS]
        # 「ただし」が 2 つ続かないように, 2 つ目は「また」で始める
        more = [doubt.replace(HOWEVER, ALSO, 1) for doubt in added[1:]]
        answer["reasons"] = [*kept, added[0], *more]
    if (added or few) and answer["level"] == "good":
        answer["level"], answer["label"] = "unclear", USABLE_NAMES["unclear"]

    return answer


def careful_reply(
    reply: dict[str, Any], line: Optional[float] = None
) -> dict[str, Any]:
    """
    推論の段階が決めた答えを, 言い切れることだけの答えにする関数

    「使ってよい」は usable_answer で決める. 学習に使った行が混ざっていないかを確
    かめられないときは, 新しいモデルも選ばない. 学習に使った行では実際より良く測
    れるので, 前のモデルより良いとも, 差が無いとも言い切れない. 前のモデルのほう
    が良いときは変えない. 前のモデルで確かめられないとき (previous_untraced) は逆
    に, 新しいモデルのほうが良いときだけを残す. 項目は新しいモデルのほうが良くて
    も得が減っていれば, どちらも選ばず, 人が決める

    推論の段階の答えに 1 度だけ通す. 見分けられないと後で分かったとき
    (untraced_reply) も, 印を付け終えてから通す

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事に, with_edge で比べた結果を足したもの
    line: Optional[float] = None
        使ってよい線. 決めていなければ None

    Returns
    ----------
    careful: dict[str, Any]
        答えと理由と限界を替えた返事. 答えが無ければそのまま
    """
    answer = mapping(reply.get("answer"))
    if not answer:
        return reply
    checked, careful = is_checked(reply), dict(answer)
    unit = reply_unit(reply)
    if answer["kind"] == "usable":
        careful = usable_answer(reply, line)
    elif not checked and answer["answer"] in ("first", "same"):
        careful["answer"] = "unknown"
        careful["reasons"] = [worded(UNCHECKED_CHOICE, unit)]
        careful["missing"] = [reply.get("untraced_next") or keep_text(unit)]
    elif reply.get("previous_untraced") and answer["answer"] in (
        "second",
        "same",
    ):
        careful["answer"] = "unknown"
        careful["reasons"] = [worded(UNCHECKED_PREVIOUS, unit)]
        careful["missing"] = [PREVIOUS_AGAIN]
    elif (
        answer["answer"] == "first"
        and BETTER in answer["reasons"]
        and loses_gain(reply)
    ):
        careful["answer"] = SPLIT_ANSWER
        careful["reasons"] = [SPLIT_CHOICE]
    if not checked:
        limits = dict.fromkeys([*careful["limits"], NOT_CHECKED])
        careful["limits"] = list(limits)

    return {**reply, "answer": careful}


def keep_text(unit: str) -> str:
    """
    学習に使ったものを見分けられるようにするために, 次にすることの文を返す関数

    Parameters
    ----------
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    advice: str
        表では番号の列を入れること. フォルダでは渡したデータのまま学習すること
    """
    advice = KEEP_NUMBERS if unit == ROWS else KEEP_ITEMS

    return advice


def untraced_text(
    strange: int, column: Optional[str], unit: str = ROWS
) -> str:
    """
    前の問題に無い行を, 新しい行だと言い切れないことの, 注意の文を作る関数

    Parameters
    ----------
    strange: int
        全ての列の値が同じ行が, 前の問題のデータに無い行の数
    column: Optional[str]
        値か書き方が前のデータと違う列の名前. 分からなければ None
    unit: str = ROWS
        評価に使うデータの数え方

    Returns
    ----------
    note: str
        起きていることと, 次にすること
    """
    if unit != ROWS:
        return UNTRACED_ITEMS.format(f"{strange:,}")
    changed = CHANGED_COLUMN.format(column) if column else ""
    note = UNTRACED_ROWS.format(f"{strange:,}", changed)

    return note


def unsure_text(strange: int, unit: str = ROWS) -> str:
    """
    untraced_text と同じことを, 学習の前に知らせる文を作る関数

    Parameters
    ----------
    strange: int
        全ての列の値が同じ行が, 前の問題のデータに無い行の数
    unit: str = ROWS
        評価に使うデータの数え方

    Returns
    ----------
    note: str
        このまま学習すると起きることと, 次にすること
    """
    words = UNSURE_ROWS if unit == ROWS else UNSURE_ITEMS
    note = words.format(f"{strange:,}")

    return note


def untraced_reply(
    reply: dict[str, Any], note: Optional[str], advice: str
) -> dict[str, Any]:
    """
    学習に使った行が混ざっていないと言い切れないときに, 学習に使った行を見分けら
    れなかった返事にする関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事
    note: Optional[str]
        言い切れない訳の文. 分からなければ None
    advice: str
        確かめられるようにするために, 次にすること

    Returns
    ----------
    untraced: dict[str, Any]
        学習に使った行を見分けられなかったことにした返事. untraced に訳の文,
        untraced_next に次にすること
    """
    marks = {"untraced": note, "untraced_next": advice}
    measurement = {**reply["measurement"], "learned_checked": False}
    untraced = {**reply, "measurement": measurement, **marks}

    return untraced


def lent_words(words: str) -> str:
    """
    答える問いの問題で作ったモデルに向けた文を, 前の問いで選んだモデルに向けた文にする関
    数

    Parameters
    ----------
    words: str
        起きたことの文と, 次にすることの文

    Returns
    ----------
    changed: str
        モデルとデータの呼び方を替え, 次にすることを, この問題で作り直すことにした文
    """
    changed = words
    for advice in (KEEP_NUMBERS, TAKE_HELD, LEARN_AGAIN, KEEP_UNADDED):
        changed = changed.replace(advice, REMAKE_LENT)
    changed = changed.replace("選んでいるモデル", LENT_NAME)
    for before, after in (
        (NEW_NAME, LENT_NAME),
        (THIS_DATA, LENT_DATA),
        ("前の問題のデータ", CUT_DATA),
    ):
        changed = changed.replace(before, after)

    return changed


def lent_current(reply: Mapping[str, Any]) -> dict[str, Any]:
    """
    前の問いで選んだモデルと比べる今のやり方の, 測れない訳の文を替える関数

    今のやり方は, 答える問いの問題でなく, モデルを作った問題の答えから読む. そのままだと,
    答えても変わらない問題を直すように読める

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    told: dict[str, Any]
        reason の問題の呼び方を替えた, 返事の current. 測れていれば, そのまま
    """
    told = dict(mapping(reply.get("current")))
    reason = text(told.get("reason"))
    if reason:
        for before, after in LENT_CURRENT:
            reason = reason.replace(before, after)
        told["reason"] = reason

    return told


def lent_untraced(reply: dict[str, Any]) -> dict[str, Any]:
    """
    前の問いで選んだモデルで, 学習に使った行が混ざっていないと言い切れないときの文を替え
    る関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事

    Returns
    ----------
    told: dict[str, Any]
        untraced と untraced_next を替えた返事. 言い切れていれば, そのまま
    """
    if is_checked(reply):
        return reply
    note = reply.get("untraced")
    words = lent_words(note) if note else f"{LENT_UNSURE}{REMAKE_LENT}"
    told = untraced_reply(reply, words, REMAKE_LENT)

    return told


def own_untraced(reply: dict[str, Any]) -> dict[str, Any]:
    """
    評価に使う行を取り分けた問題のモデルで, 学習に使った行が混ざっていないと言い切れない
    ときの文を替える関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事

    Returns
    ----------
    told: dict[str, Any]
        untraced と untraced_next の, 前の問題の呼び方を替えた返事. 言い切れていれば, その
        まま
    """
    if is_checked(reply):
        return reply
    told = dict(reply)
    for name in ("untraced", "untraced_next"):
        for before, after in OWN_NAMES:
            if told.get(name):
                told[name] = told[name].replace(before, after)

    return told


def left_counts(reply: Mapping[str, Any]) -> dict[str, int]:
    """
    評価に使う行のうち, 新しいモデルを測れなかった行を理由ごとに数える関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事 (widened があれば, 足した列の値を入れるときに外した行
        も数える)

    Returns
    ----------
    left: dict[str, int]
        理由から行の数への表
    """
    left = dict(reply["measurement"]["left_out"])
    for key, count in mapping(
        mapping(reply.get("widened")).get("left_out")
    ).items():
        left[key] = left.get(key, 0) + count

    return left


def first_rows_text(
    measurement: Mapping[str, Any], total: int, unit: str = ROWS
) -> str:
    """
    1 つ目の問いで, 何行で測ったかの文を作る関数

    Parameters
    ----------
    measurement: Mapping[str, Any]
        測ったモデルの結果
    total: int
        取り分けた評価に使う行の数
    unit: str = ROWS
        評価に使うデータの数え方

    Returns
    ----------
    sentence: str
        測った行の数の文. 学習に使っていない行だと言い切るのは, 確かめられた
        ときだけ
    """
    left = measurement["left_out"]
    learned, count = left.get("learned", 0), f"{total - sum(left.values()):,}"
    if learned:
        return worded(FIRST_LEARNED, unit).format(
            f"{total:,}", f"{learned:,}", count
        )
    words = FIRST_ROWS if measurement["learned_checked"] else FIRST_UNCHECKED
    sentence = worded(words, unit).format(count)

    return sentence


def first_headline(metric: Mapping[str, Any]) -> str:
    """
    前のモデルが無い 1 つ目の問いの, 測った値の文を作る関数

    Parameters
    ----------
    metric: Mapping[str, Any]
        測った結果の主な項目

    Returns
    ----------
    sentence: str
        「正しい割合 は 0.842（0.807〜0.873）です。」の形. 値を求められなければ
        その理由
    """
    name = metric_title(metric)
    if metric["value"] is None:
        return FIRST_VALUELESS.format(name, metric["reason"] or "")
    sentence = FIRST_VALUE.format(name, value_with_width(metric))

    return sentence


def rows_text(reply: Mapping[str, Any], total: Optional[int]) -> str:
    """
    何行で測ったか, どの期間で測ったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数. 期間で測ったときは None

    Returns
    ----------
    sentence: str
        測った期間か, 測った行の数の文. どのモデルも学習に使っていない行だと言い切るのは,
        全てのモデルで確かめられたときだけ. 足した列の値を入れて測ったとき
        は, 値をどこから入れたかの文を続ける. 前の問いで選んだモデルをそのまま測ったとき
        は, そのことの文から始める
    """
    if reply.get(LENT_KEY):
        return LENT_ROWS + lent_rows_text(reply, total)
    measurement = reply["measurement"]
    if period_of(reply) is not None:
        return lead_text(reply)
    unit = reply_unit(reply)
    if total is None or measurement["unit"] != unit:
        return worded(COUNTLESS_ROWS, unit)
    if reply.get("first"):
        return first_rows_text(measurement, total, unit)
    left, other = left_counts(reply), mapping(reply.get("other"))
    count, learned = total - sum(left.values()), left["learned"]
    columns = mapping(reply.get("widened")).get("columns", [])
    shown = "、".join(columns[:SHOWN_COLUMNS])
    if len(columns) > SHOWN_COLUMNS:
        shown += " など"
    added = ADDED_COLUMNS.format(shown) if columns else ""
    if any(left.get(key) for key in LEFT_WORDS if key != "learned"):
        words = left_text(left)
        return PARTLY_ROWS.format(f"{total:,}", f"{count:,}", words) + added
    if learned:
        words = worded(LEARNED_ROWS, unit)
        return words.format(f"{total:,}", f"{learned:,}", f"{count:,}") + added
    checked = [measurement["learned_checked"]]
    if other.get("measurement"):
        checked.append(other["measurement"]["learned_checked"])
    whole = all(item is True for item in checked)
    words = UNUSED_ROWS if whole else SAME_ROWS
    # 前のモデルが学習に使った行があれば, 前のモデルは同じ行の一部で測っている
    if learned_notes(reply):
        words = NEW_ROWS
    sentence = worded(words, unit).format(f"{count:,}") + added

    return sentence


def lent_rows_text(reply: Mapping[str, Any], total: Optional[int]) -> str:
    """
    前の問いで選んだモデルをそのまま測ったときの, 測った行の数の文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数

    Returns
    ----------
    sentence: str
        1 つ目の問いと同じ文. 足した列の値を入れるときに外した行があれば, その訳と数. 列
        の値は, 答える問いの問題でなく, モデルを作った問題のデータから入れている
    """
    unit, left = reply_unit(reply), left_counts(reply)
    if total is None or reply["measurement"]["unit"] != unit:
        return worded(COUNTLESS_ROWS, unit)
    columns = mapping(reply.get("widened")).get("columns", [])
    shown = "、".join(columns[:SHOWN_COLUMNS])
    if len(columns) > SHOWN_COLUMNS:
        shown += " など"
    added = LENT_COLUMNS.format(shown) if columns else ""
    if any(left.get(key) for key in LEFT_WORDS if key != "learned"):
        count, words = total - sum(left.values()), left_text(left)
        words = words.replace(NEW_NAME, LENT_NAME).replace(
            THIS_DATA, LENT_DATA
        )
        return PARTLY_ROWS.format(f"{total:,}", f"{count:,}", words) + added
    measurement = {**reply["measurement"], "left_out": left}

    return first_rows_text(measurement, total, unit) + added


def headline(reply: Mapping[str, Any]) -> str:
    """
    前のモデルより良くなったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    sentence: str
        差の文と, 損得で行動を決める問題では得の差の文. 比べられなければ理由の
        初めの文 (答えと根拠にも残すので, 読み返すときに要らない, 次にすることの
        文は入れない). 前のモデルが無い 1 つ目の問いでは, 測った値の文
    """
    if reply.get("first"):
        return first_headline(reply["measurement"]["metrics"][0])
    reasons = gap_reasons(reply)
    if reasons is not None:
        return NO_GAP.format("".join(reasons[:1]))
    gap, metric = reply["gap"], reply["measurement"]["metrics"][0]
    loses = loses_gain(reply)
    better = gap_side(gap, metric) == "reached"
    turn = GAIN_LOST if loses and better else ""
    sentence = f"{gap_text(gap, metric, loses)}{turn}{gain_text(reply)}"

    return sentence


def is_improved(reply: Mapping[str, Any], kind: str) -> bool:
    """
    測った結果が, 前のモデルから新しいモデルへ替えるものかを返す関数

    次の問いに引き継ぐモデルを, 先に選んでおくために使う

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    kind: str
        問い方

    Returns
    ----------
    improved: bool
        「どれにするか」では, 新しいモデルを選ぶ答えなら True. ほかは, 前のモデル
        よりはっきり良いと測れていれば True. 比べられないとき, 新しいモデルがしきい値を割っているときと, 得が減ったときは False.
        学習に使った行が混ざってい
        ないかを確かめられないときも False. ただし「どうなっているか」では, 混ざっ
        ていると分かっているときだけ False
    """
    if kind == "choose":
        return bool(mapping(reply.get("answer")).get("answer") == "first")
    mixed = reply.get("untraced_next") == TAKE_HELD
    trusted = is_checked(reply) or (kind == "describe" and not mixed)
    if gap_reasons(reply) is not None or not trusted:
        return False
    broken, _ = guard_state(reply["measurement"])
    side = gap_side(reply["gap"], reply["measurement"]["metrics"][0])
    kept = broken is None and not loses_gain(reply)
    improved = kept and side == "reached"

    return improved


def is_worsened(reply: Mapping[str, Any]) -> bool:
    """
    測った結果が, 前のモデルより悪くなったかを返す関数

    「使ってよいか」で線に届いていても, 悪くなったモデルから次の問いを始めないため
    に使う

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    worsened: bool
        得が減ったか, 前のモデルよりはっきり悪いと測れていれば True. 比べられないと
        きと, 前のモデルが学習に使った行を見分けられないとき (前のモデルのほうが実際
        より良く測れているかもしれない) は, 得が減っていなければ False
    """
    if gap_reasons(reply) is not None or reply.get("previous_untraced"):
        return loses_gain(reply)
    side = gap_side(reply["gap"], reply["measurement"]["metrics"][0])
    worsened = loses_gain(reply) or side == "missed"

    return worsened


def rest_of_reason(reply: Mapping[str, Any]) -> Optional[str]:
    """
    前のモデルと比べられない理由の, 2 文目からを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    rest: Optional[str]
        詳しい理由か, 次にすることの文. 無いか, 前のモデルと比べられたら None
    """
    rest = "".join((gap_reasons(reply) or [])[1:])

    return rest or None


def moved_texts(before: float, after: float, form: str) -> tuple[str, ...]:
    """
    行を外す前と後の値と, 動いた向きの語を返す関数

    Parameters
    ----------
    before: float
        行を外す前の値
    after: float
        残った行での値
    form: str
        指標の形

    Returns
    ----------
    words: tuple[str, ...]
        前の値, 後の値, 「上がり」か「下がり」. 違う値が同じに見える間は桁を
        足す
    """
    values = (before, after)
    first = decimals_of(values, form)
    shown = ["", ""]
    for digits in range(first, first + EXTRA_DECIMALS + 1):
        shown = [f"{value:,.{digits}f}" for value in values]
        if shown[0] != shown[1]:
            break
    words = (*shown, "上がり" if after > before else "下がり")

    return words


def moved_gap(gap: Mapping[str, Any], metric: Mapping[str, Any]) -> str:
    """
    前のモデルと今のやり方の差が, 行を外すとどう変わるかの文を作る関数

    Parameters
    ----------
    gap: Mapping[str, Any]
        測る API の返事の left_out_effect の gap (値は 前のモデル - 今のやり方)
    metric: Mapping[str, Any]
        測った結果の主な項目

    Returns
    ----------
    sentence: str
        外す前の差と, 残った行での差の文
    """
    hits = metric["name"] in HIT_METRICS
    scale, unit = (100, " 件") if hits else (1, " ")
    values = [gap["whole"] * scale, gap["rest"] * scale]
    decimals = 0 if hits else decimals_of(values, metric["form"])
    shown = edge_texts(
        values, amount_texts(values, decimals), difference_words(metric), unit
    )
    sentence = MOVED_GAP.format("100 件あたり" if hits else "", *shown)

    return sentence


def careful_text(effect: Mapping[str, Any], moved: bool) -> str:
    """
    行を外したことによる偏りを, 答えでどう見ているかの文を作る関数

    Parameters
    ----------
    effect: Mapping[str, Any]
        測る API の返事の left_out_effect (metrics があるもの)
    moved: bool
        前のモデルの主な項目の値が, 行を外すと変わるか

    Returns
    ----------
    sentence: str
        偏りと, 控えめに見ているもの. 偏りも値の変わりも無ければ空
    """
    main, *guards = [entry["eased"] > 0 for entry in effect["metrics"]]
    used, gap = effect.get("used"), mapping(effect.get("gap"))
    # 今のやり方との差で決めるときも, しきい値は線に届いたかを見る
    lined = any(guards) or (used == "line" and main)
    if used == "current" and not gap:
        words = CAREFUL.format(DECIDERS["current"])
        return UNKNOWN_GAP + words
    wide = used == "current" and gap["eased"] > 0
    if used and (lined or wide):
        parts = [DECIDERS["line"]] * lined + [DECIDERS["current"]] * wide
        head = EASIER if lined else EASIER_GAP
        return head + CAREFUL.format("と、".join(parts))
    if used and main:
        return FAIR_GAP
    if main or any(guards):
        return EASIER + LOOKS_GOOD
    sentence = FAIR_ROWS if moved else ""

    return sentence


def effect_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    行を外したことで, 残った行がやさしい行に偏ったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    notes: list[str]
        前のモデルの値と, 今のやり方との差の変わり方と, 答えでの見方. 外した
        行が無いか, 値が変わらなければ空
    """
    effect = mapping(reply.get("left_out_effect"))
    if not effect:
        return []
    measurement = reply["measurement"]
    count, unit = f"{effect['count']:,}", measurement["unit"]
    used, metrics = effect.get("used"), effect.get("metrics")
    if metrics is None:
        words = CAREFUL.format(DECIDERS[used]) if used else ""
        return [worded(UNKNOWN_ROWS.format(count, unit) + words, unit)]

    # 変わった値を, 主な項目, 守る項目, 今のやり方との差の順に並べる
    entries = measurement["metrics"]
    parts = []
    for place, (metric, entry) in enumerate(
        zip(metrics, entries, strict=True)
    ):
        before, after = metric["whole"], metric["rest"]
        moved = moved_texts(before, after, entry["form"])
        if place == 0 and before != after:
            joint = "も" if metric["eased"] > 0 else "は"
            parts.append(MOVED_VALUE.format(joint, *moved))
        elif place > 0 and metric["eased"] > 0:
            name = shown_metric(metric["name"])
            parts.append(MOVED_GUARD.format(name, *moved))
    gap = effect.get("gap")
    if used == "current" and gap is not None and gap["eased"] > 0:
        parts.append(moved_gap(gap, entries[0]))
    head = LEFT_HEAD.format(count, unit) if parts else ""
    note = (
        head
        + "".join(parts)
        + careful_text(effect, metrics[0]["whole"] != metrics[0]["rest"])
    )

    return [worded(note, unit)] if note else []


def rare_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    たまにしか起きない大きな外れを見落としているおそれの注意を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    notes: list[str]
        「使ってよいか」に使えると答えていて, 答えを決めた項目かしきい値の項目に, 1 件の
        大きさに上限の無い誤差があれば注意が 1 つ. 無ければ空
    """
    usable = mapping(reply.get("answer")).get("level") in ("good", "unclear")
    metrics = reply["measurement"]["metrics"]
    errors = [
        entry
        for index, entry in enumerate(metrics)
        if (index == 0 or entry["guard"])
        and entry["better"] == "lower"
        and entry["form"] != RATE_FORM
    ]
    notes = [RARE_ERRORS] if usable and errors else []

    return notes


def measured_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    測った結果を読むときの注意を集める関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    notes: list[str]
        答えの限界 (答えを求めなかったときは, 新しいモデルを測った結果の限界)
        と, 新しいモデルと差に付いた知らせと, 期間で測ったために気を付けることと,
        外した行の偏りと, 同じまとまりの画像が学習にもあることと, 大きな外れを見落
        としているおそれと, モデルを並べて選んだために値が良く見えているおそれ (同じ
        文は 1 つにまとめる)
    """
    measurement = reply["measurement"]
    answer = mapping(reply.get("answer"))
    untraced = reply.get("untraced")
    previous = worded(UNCHECKED_PREVIOUS, reply_unit(reply))
    notes = [
        *answer.get("limits", measured_limits(measurement)),
        *measurement["notes"],
        *mapping(reply.get("gap")).get("notes", []),
        *period_notes(reply),
        *([untraced] if untraced else []),
        *([previous] if reply.get("previous_untraced") else []),
        *learned_notes(reply),
        *effect_notes(reply),
        *([SHARED_GROUPS] if reply.get("shared_groups") else []),
        *rare_notes(reply),
        *mapping(reply.get(LINEUP_KEY)).get("limits", [])[:1],
    ]
    found = list(dict.fromkeys(notes))

    return found


def inputs_text(reply: Mapping[str, Any]) -> Optional[str]:
    """
    2 つのモデルの片方だけが入力に使う列の文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, only_new と only_previous を足したもの

    Returns
    ----------
    sentence: Optional[str]
        新しいモデルだけの列と, 前のモデルだけの列の文. 違いが無いか, 列が分からなけ
        れば None
    """
    sentences = []
    for key, words in (
        ("only_new", ONLY_NEW),
        ("only_previous", ONLY_PREVIOUS),
    ):
        names = list(reply.get(key) or [])
        if not names:
            continue
        listed = "、".join(names[:SHOWN_COLUMNS])
        if len(names) > SHOWN_COLUMNS:
            listed = MORE_COLUMNS.format(listed, len(names))
        sentences.append(words.format(listed))
    sentence = "".join(sentences) or None

    return sentence


def settings_text(reply: Mapping[str, Any]) -> Optional[str]:
    """
    2 つのモデルの学習の設定の違いの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事に, with_settings で違いを足したもの

    Returns
    ----------
    sentence: Optional[str]
        違う設定の, 前と後の値の文. 違いが無いか, 設定が分からなければ None
    """
    changes = list(reply.get(SETTINGS_KEY) or [])
    if not changes:
        return None
    listed = "、".join(changes[:SHOWN_SETTINGS])
    if len(changes) > SHOWN_SETTINGS:
        listed = MORE_SETTINGS.format(listed, len(changes) - SHOWN_SETTINGS)
    sentence = OTHER_SETTINGS.format(listed)

    return sentence


def without_settings(words: str) -> str:
    """
    根拠の文から, 学習の設定の違いの文を除く関数

    Parameters
    ----------
    words: str
        measured_evidence の文

    Returns
    ----------
    plain: str
        測った数の文だけ
    """
    plain = words.partition(SETTINGS_HEAD)[0]

    return plain


def report_view(
    reply: Mapping[str, Any], total: Optional[int]
) -> dict[str, Any]:
    """
    測った結果を, 画面に出す形にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数

    Returns
    ----------
    report: dict[str, Any]
        headline (差の文), detail (前のモデルと比べられない理由の続き),
        compared (前のモデルと比べられたか. 1 つ目の問いには比べられないモデル
        が無いので True), lead (測った行の数の文), inputs (片方のモデルだけが
        入力に使う列の文. 無ければ None), settings (学習の設定の違いの文. 無けれ
        ば None), metric (測った項目の名前), better (その向き), rows (表の
        行), guards (しきい値の文), notes (注意), width (幅の決め方の文)
    """
    metric = reply["measurement"]["metrics"][0]
    report = {
        "headline": headline(reply),
        "detail": rest_of_reason(reply),
        "compared": gap_reasons(reply) is None or bool(reply.get("first")),
        "lead": rows_text(reply, total),
        "inputs": inputs_text(reply),
        "settings": settings_text(reply),
        "metric": metric_title(metric),
        "better": metric["better"],
        "rows": table_rows(reply),
        "guards": guard_texts(reply),
        "notes": measured_notes(reply),
        "width": width_note(reply),
    }

    return report


def width_note(reply: Mapping[str, Any]) -> str:
    """
    幅の決め方の文を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    note: str
        モデルを並べて比べたか, 評価に行を足して測り直したか, 前の問いで 2 つ以上から選
        んだモデルをそのまま測ったときは, 合わせて幅を広げたこと
    """
    looks, picked = reply.get(LOOKS_KEY), reply.get(PICKED_KEY)
    note = WIDTH_NOTE
    if looks or picked:
        spread = Spread(picked or 1, looks or 0, bool(picked))
        note = width_text(spread, reply_unit(reply))
    note = str(mapping(reply.get(LINEUP_KEY)).get("width", note))

    return note


def measured_draft(reply: Mapping[str, Any]) -> str:
    """
    測った結果から, 答えの下書きを作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    draft: str
        答えの理由と差の文. 「どれにするか」では, 選んだものを初めに書く
    """
    answer = mapping(reply.get("answer"))
    head = CHOICE_HEADS.get(str(answer.get("answer")), "")
    # モデルを並べて選んだときは, 選んだモデルの名前を書く
    head = answer.get("head") or head
    reasons = "".join(
        reason for reason in answer.get("reasons", []) if reason != BETTER
    )
    draft = f"{head}{reasons}{headline(reply)}"[:MAX_TEXT_CHARS]

    return draft


def measured_cautions(reply: Mapping[str, Any]) -> list[str]:
    """
    測った結果から, 答えの限界に残す注意を集める関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    cautions: list[str]
        前のモデルと比べていないことと, 測った結果を読むときの注意と, 並べたほかの
        モデルとの差で言えること. 前のモデルが無い 1 つ目の問いでは, 比べていないこ
        とは入れない
    """
    reasons = None if reply.get("first") else gap_reasons(reply)
    words = worded(UNCOMPARED, reply_unit(reply))
    if period_of(reply) is not None:
        words = UNCOMPARED_PERIOD
    lost = [] if reasons is None else [words.format("".join(reasons[:1]))]
    lined = mapping(reply.get(LINEUP_KEY)).get("limits", [])[1:]
    cautions = [
        item[:MAX_TEXT_CHARS]
        for item in (*lost, *measured_notes(reply), *lined)
    ]

    return cautions


def red_result(
    reply: Mapping[str, Any], source: Source, detail: Mapping[str, Any]
) -> list[str]:
    """
    測った答えが「使ってよい」なのに, 推論の結果の判定が「失敗」のときの注意を
    返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    source: Source
        答えの元にするもの
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答

    Returns
    ----------
    cautions: list[str]
        注意の文. 食い違っていなければ空
    """
    level = mapping(reply.get("answer")).get("level")
    if level != "good" or level_of(source) != "bad":
        return []
    points = mapping(detail.get("brief")).get("points")
    first = text(points[0]) if isinstance(points, list) and points else None
    metric = metric_title(reply["measurement"]["metrics"][0])
    badge = screen_names()["level_badges"]["bad"]
    words = worded(RED_RESULT, reply_unit(reply))
    if period_of(reply) is not None:
        words = RED_PERIOD
    caution = words.format(badge, first or "", metric)

    return [caution[:MAX_TEXT_CHARS]]


def untested_dropped(
    reply: Mapping[str, Any], drafts: Sequence[str]
) -> list[str]:
    """
    推論の結果から作った限界の下書きから, 測って確かめたことを除く関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    drafts: Sequence[str]
        推論の結果から作った限界の下書き

    Returns
    ----------
    limits: list[str]
        限界の文. 今のやり方を同じ行で測れたら, 比べていないという文は除く
    """
    compared = mapping(reply.get("current")).get("measurement") is not None
    limits = [
        item
        for item in drafts
        if not (compared and item.endswith(UNTESTED_ENDING))
    ]

    return limits


def measured_evidence(
    reply: Mapping[str, Any], total: Optional[int], problem: str
) -> dict[str, Any]:
    """
    測った結果を, 根拠の下書きにする関数

    測った結果のファイルが消えても読めるように, 数と幅と差を全て文に残す

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数
    problem: str
        新しいモデルを作った問題の識別子

    Returns
    ----------
    evidence: dict[str, Any]
        evidence_draft と同じ項目. 開く画面が無いので path は None
    """
    measurement = reply["measurement"]
    values = "、".join(
        f"{row['name']}が {row['value']}"
        + (f"（{row['width']}）" if row["width"] else "")
        for row in table_rows(reply)
        if row["value"] is not None
    )
    space = "" if values.endswith("）") else " "
    metric = metric_title(measurement["metrics"][0])
    found = f"{metric} は、{values}{space}です。" if values else ""
    # 前のモデルが無ければ, 初めの文は上に並べた値と同じなので繰り返さない
    first = bool(reply.get("first")) and bool(found)
    numbered = reply.get("numbered")
    name = worded(EVIDENCE_NAME, reply_unit(reply))
    if reply.get("first") or period_of(reply) is not None:
        name = rows_name(reply)
    words = "".join(
        [
            rows_text(reply, total),
            *([NUMBERED_ROWS.format(numbered)] if numbered else []),
            *learned_notes(reply),
            found,
            *([] if first else [headline(reply)]),
            *guard_texts(reply),
            str(mapping(reply.get(LINEUP_KEY)).get("values", "")),
            width_note(reply),
            settings_text(reply) or "",
        ]
    )
    evidence = {
        "kind": "measurement",
        "id": measurement["id"],
        "problem": problem,
        "text": words[:MAX_TEXT_CHARS],
        "name": name,
        "created_at": measurement["measured_at"],
        "path": None,
    }

    return evidence
