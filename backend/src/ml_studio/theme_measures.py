"""
評価用の行か, 学習に使っていない新しい期間で測った結果を, 推論の段階から受け取るモ
ジュール

測るのは推論の段階で, ここは何を測るかを決めて渡し, 返事を覚えておくだけに
する. 数の計算と「使ってよいか」の答えは ML-Quest のものをそのまま使い, ここ
では決め直さない. 学習に使った行が混ざっていないかを確かめられないときと, 簡単な
やり方よりはっきり良いと言えないときだけは, 「使ってよい」を「条件付き」にする.
学習に使った行を確かめられないときは, 新しいモデルも選ばない (theme_reports の
careful_reply)

画面を開いたとき, 答えを確定するとき, 「このままでよい」を選んだときは, いつも
推論の段階に測ってもらう. 推論の段階は推論パッケージとデータの中身で同じものかを
見分け, 前に測った結果を残しているので, 替わっていなければすぐに返る

返事は問題ごとに 1 つだけ覚える. 使うのは, 線を書き換えるたびに測り直さず, 番号で
答えを求め直すためと, 時間内に終わらなかった評価を, 確定するときにもう一度待たせ
ないためだけ

確定した答えに残るものは, いつも今測ったものにする. 答えを確定する所と「この
ままでよい」は, どれも Measures.look と check_answer を通す
"""

import asyncio
import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from contextlib import suppress
from typing import Any, NamedTuple, Optional

from ml_inference.widen import EDITED
from ml_quest import with_theme
from ml_quest.parts import THEME_KEY
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, is_identifier, text
from ml_studio.theme_added import (
    LEFT_ADDED,
    LEFT_LIMIT,
    added_notes,
    is_checked_model,
    left_words,
    since_lost,
)
from ml_studio.theme_borrows import NO_LENT, Lent
from ml_studio.theme_candidates import Candidates, lines_up, settled_reply
from ml_studio.theme_columns import (
    UNFINISHED,
    WRITING_PREFIX,
    Lost,
    ProblemRows,
    Unwidened,
    Widened,
    changed_column,
    has_added,
    is_rest,
    is_separated,
    lost_rows,
    problem_rows,
    saved_rows,
    widen_rows,
)
from ml_studio.theme_current import read_current, settle
from ml_studio.theme_drafts import mapping, split_sentences
from ml_studio.theme_gains import with_gain
from ml_studio.theme_looks import (
    ALONE,
    LENT_KEY,
    Spread,
    chosen_limits,
    counted_looks,
    looked_limits,
)
from ml_studio.theme_pairs import (
    Grouped,
    mask_classes,
    pair_of,
    problem_place,
    with_groups,
)
from ml_studio.theme_period import PERIOD_METHOD, is_moving
from ml_studio.theme_policies import read_used
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    ConclusionBase,
    Evaluation,
    EvaluationData,
    Evidence,
    Model,
    Positive,
    Question,
    SetAside,
    Theme,
    previous_question,
    shared_evaluation,
)
from ml_studio.theme_rejudge import plain_words
from ml_studio.theme_reports import (
    IDENTIFY_ROWS,
    LEARN_AGAIN,
    LEARNED_BEFORE,
    LENT_UNMEASURED,
    REMAKE_LENT,
    REPLACED_ROWS,
    SAME_ORDER,
    SEPARATE_FIRST,
    UNSEEN_PEOPLE,
    class_name,
    few_text,
    is_checked,
    is_separable,
    left_counts,
    lent_untraced,
    lent_words,
    measured_draft,
    measured_evidence,
    untraced_reply,
    with_title,
    without_settings,
)
from ml_studio.theme_results import (
    Asked,
    Choices,
    Measured,
    Source,
    check_decided,
    decide,
    evaluation_rows,
    gap_reasons,
    is_answered,
    is_first,
    is_measured,
    takes_own_rows,
    undecided_of,
    used_evaluation,
)
from ml_studio.theme_rivals import with_edge
from ml_studio.theme_rows import (
    MAKE_BUNDLE,
    NO_BUNDLE,
    POINT_AGAIN,
    Unmatched,
    Why,
    answer_model,
    data_digest,
    input_columns,
    is_broken,
    is_changed,
    model_bundle,
    used_bundle,
)
from ml_studio.theme_separate import Separating
from ml_studio.theme_settings import with_settings
from ml_studio.theme_sides import (
    CHANGED_SIDES,
    Sides,
    sided_choices,
    sided_evidence,
)
from ml_studio.theme_store import (
    Attached,
    StoredTheme,
    ThemeError,
    ThemeStore,
    open_theme,
)
from ml_studio.theme_traces import (
    Tracing,
    is_sure,
    numbered_reply,
    untraced_rows,
)
from ml_studio.theme_trials import (
    CHANGED_TRIALS,
    LATER_TRIALS,
    LOST_TRIALS,
    OTHER_TRIALS,
    Trials,
    is_single,
    is_unchecked,
    trial_choices,
    trial_evidence,
)
from ml_studio.theme_units import ROWS, data_unit, reply_unit, worded
from ml_studio.theme_ways import retakes_rows

LOGGER = logging.getLogger(__name__)

# 測り終えるのを待つ秒数の上限. 超えても推論の段階は測り続けるので, 後でもう
# 一度測ると, その結果を受け取れる
MEASURE_SECONDS = 300.0

# 測らずに断るときの文
UNKEPT = (
    "見ていた結果が、変わっているかもしれません。画面を開き直して、新しい結果を見てくだ"
    "さい。"
)

# 測れない理由の文
LOST_BUNDLE = (
    "推論の結果の元の推論パッケージが残っていません。推論の段階で登録し直して"
    "推論してください。"
)
BROKEN_NEW = (
    f"推論パッケージのファイルが、消えたか壊れています。{MAKE_BUNDLE}その後で"
    "推論し直すと測れます。"
)
# 画像を塗り分けるモデルを測れない理由のうち, 使う人が直せば測れるもの
UNGROUPED = (
    "このモデルはまとまり（同じ人の画像など）ごとに分けて学習していますが、評価用の"
    "画像がどのまとまりかが分からないので測れません。データの分析の「グループ」に、"
    "評価用の画像の分も書き足して書き出し直すと、学習し直さなくても測れます。"
)
CLASHED = (
    "このモデルはまとまり（同じ人の画像など）ごとに分けて学習していますが、学習に使う"
    "画像の中に、評価用の画像と名前が同じで中身の違うものがあり、評価用の画像がどの"
    "まとまりかを決められないので測れません。名前が重ならないように付け直したフォルダ"
    "に替えて、データの分析の「グループ」に評価用の画像の分も書き足して書き出すと測れ"
    "ます。"
)
UNPAINTED = (
    "このモデルは、評価で測る「{0}」を塗り分けないので測れません。「{0}」の領域も"
    "入れてデータの分析で書き出し直し、学習し直すと測れます。"
)
REMAKE_OTHER = (
    f"前の問題の{MAKE_BUNDLE}その後で推論し、前の問いの答えを確定し直すと比べ"
    "られます。"
)
LOST_OTHER = f"前のモデルの推論パッケージが残っていません。{REMAKE_OTHER}"
BROKEN_OTHER = (
    "前のモデルの推論パッケージのファイルが、消えたか壊れています。"
    f"{REMAKE_OTHER}"
)
UNREAD_OTHER = "前のモデルの推論パッケージを読めませんでした。"
NO_ANSWERED = "前の問いの答えの根拠に、推論の結果がありません。"
UNREACHED = "時間内に測り終わりませんでした。しばらくしてから、もう一度測ってください。"
NO_REPLY = (
    "推論の段階から返事がありませんでした。しばらくしてから、もう一度測って"
    "ください。"
)
UNMEASURED = (
    "推論の段階が、測った結果を返しませんでした。もう一度測っても同じときは、"
    "ML-Studio を起動し直してください。"
)

# 評価用に取り分けたフォルダが, 取り分けたときと違うときの文と, 次にすること. 1 つ目の
# 問いでは, 推論し直すと取り分け直す (Firsts.look_again)
LOST_FOLDER = "評価用に取り分けたフォルダが、消えたか、変わっています。"
INFER_FIRST = "推論し直すと、評価用のデータを取り分け直して測れます。"

# 評価用に取り分けた件を学習に使ったので, フォルダのデータでは 1 件も測れないときの文
HELD_ITEMS = (
    "この問題のデータに、評価用に取り分けた {} 件が入っています。学習に使ったデータ"
    "では、正しく測れません。"
)

# 確定するときに測ったものが, 人が見ていたものと違うときの文 (結果が替わった, 見て
# いた人は測れていなかった, 確定するときに測れなかった)
CHANGED_ROWS = (
    "画面を開いた後に、測った結果が変わりました。画面を開き直して、新しい結果を見て"
    "から答えを確定してください。"
)
UNSEEN_ROWS = (
    "モデルを測った結果があります。画面を開き直して、その結果を見てから答えを確定"
    "してください。"
)
UNCONFIRMED_ROWS = (
    "測った結果が今も同じかを、確かめられませんでした。{}しばらくしてから、もう一度"
    "確定してください。"
)

# 「このままでよい」を断る理由
NEW_RESULT = "前に答えを確定した後に、新しい推論の結果が出ました。"
OTHER_PICK = "前に答えを確定した後に、前の問いで別のモデルを選び直しました。"
OTHER_ROWS = "前に答えを確定したときから、測った結果が変わりました。"
ALONE_ROWS_NOW = "今は、前のモデルと比べられません。{}"
FIRST_ROWS = (
    "前に答えを確定したときは測れていなかったモデルを、今は測れています。"
)
OTHER_ANSWER = (
    "前に答えを確定したときから、測った結果で言えることが変わりました。"
)
OTHER_SIDES = (
    "前に答えを確定したときから、2 つのモデルを見比べた結果が変わりました。"
)
LOST_SIDES = "前に見比べた結果を、今は確かめられません。"
UNCHECKED_ROWS = "前に測った結果が今も正しいかを、確かめられません。{}"
LOST_RESULT = "推論の結果が残っていません。"
UNSET_ROWS = (
    "今の評価では、前に答えを確定したときの測り方を使わなくなっています。"
)

# 断る理由に続ける, 次にすることの文 (見直す画面で確定し直せるとき, 見直す画面でも
# まだ確定できないとき). 時間を置けば確かめられるかもしれないときの文
KEEP_NOTHING = (
    "前の答えのままにはできません。「見直す」から答えを確定し直してください。"
)
KEEP_UNDECIDED = (
    "今はまだ答えを確定し直せませんが、「見直す」を開いて次の問いを書けば、前の"
    "答えを残したまま先へ進めます。"
)
KEEP_LATER = (
    "前に測った結果が今も正しいかを、確かめられませんでした。{}しばらくしてから、"
    "もう一度「このままでよい」を押してください。"
)

# 問題が消えていて測り直せないまま「このままでよい」としたことを, 記録に残す文
KEPT_UNMEASURED = "この問いの問題が消されているので、測り直していません。"


# 測るもの. bundle は新しいモデル, other は前のモデルの推論パッケージ (無ければ
# None で, lost に理由. 1 つ目の問いでは, 初めから無いので lost も None),
# evaluation は ML-Quest がそろえた評価 (バージョン入り), digest は新しい期間で測ると
# きの, 問題の今のデータの中身の値 (同じ場所のまま行が足されるため. ほかの測り方では
# None), results は新しいモデルと前のモデルの推論の結果 (学習の設定を比べるために,
# 学習した実験をたどる元. 前のモデルが無ければ None), clashed は with_groups の値と同じ.
# spread は, 並べて比べるモデルの数と, 評価に行を足した回数 (簡単なやり方との差の幅を広
# げるため), lent は, bundle が前の問いで選んだモデルなら, それを作った問題
class Subject(NamedTuple):
    bundle: str
    other: Optional[str]
    lost: Optional[str]
    evaluation: dict[str, Any]
    digest: Optional[str] = None
    results: Optional[tuple[str, str]] = None
    clashed: bool = False
    spread: Spread = ALONE
    lent: Optional[str] = None

    def key(self) -> tuple[Any, ...]:
        """
        同じものを測るかを見分ける値を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        key: tuple[Any, ...]
            2 つの推論パッケージと, 評価のバージョンと, データの中身と, 画像の名前
            が重なっているか (名前を直した後に, 前の理由を出さないため) と, 幅を広
            げる元になる数
        """
        version = self.evaluation["version"]
        clashed = CLASHED if self.clashed else None
        key = (
            self.bundle,
            self.other,
            version,
            self.digest,
            clashed,
            self.spread,
        )

        return key


# 今の結果から言えること. measured は測った結果 (測らない問いでは None), choices は
# 選べる答え, evidence は測った結果から作った根拠 (測れていなければ None), keeps は
# 最後に確定した答えの文と根拠が, 今の結果と線でもそのまま使えるか (確定した答えが
# 無ければ偽), unchecked は, 方策の問題で「使ってよいか」の線に届いているかを確かめて
# いないか (方策の問題でなければ None), looked は評価に行を足したことについて, 確定する
# 答えの限界に必ず残す文, left は前に足した行が今測る行に入っていないことの文 (入ってい
# れば空), gone は, 前の答えの限界にあっても, 今測る行には当てはまらない知らせの文
class Standing(NamedTuple):
    measured: Optional[Measured]
    choices: Choices
    evidence: Optional[dict[str, Any]]
    keeps: bool
    unchecked: Optional[bool] = None
    looked: Sequence[str] = ()
    left: str = ""
    gone: Sequence[str] = ()


def compared_bundles(source: Source) -> list[str]:
    """
    答えを確定するまでに, この問いで値を見て比べたモデルを返す関数

    次の問いで, 選んだモデルを作り直さずに同じ行で測るときに, 幅を広げる元にする
    (picked_models). 評価用の行で測れないまま確定した答えでも, 推論まで済んだモデルは
    全て残す. 後で測れるようになっても, 見て選んだことは変わらないため

    Parameters
    ----------
    source: Source
        答えの元にするもの

    Returns
    ----------
    bundles: list[str]
        この問いの問題で作ったモデルの, 推論パッケージの識別子. 前の問いで選んだモデルを
        借りているか, 方策の問題なら空
    """
    if source.result is None or source.lent is not None or source.policy:
        return []
    items = source.models or (source.result,)
    names = [str(item.get("bundle_id") or item["id"]) for item in items]

    return [*dict.fromkeys(names)]


def shared_question(question: Question, asked: Asked) -> dict[str, Any]:
    """
    問いを, 測る API に渡す形にする関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    content: dict[str, Any]
        ML-Quest の問いの形 (値の無い項目は除く)
    """
    content = {
        "id": question.id,
        "text": question.text,
        "kind": asked.kind,
        "line": asked.line if asked.kind == "usable" else None,
        "margin": asked.margin if asked.kind == "choose" else None,
    }
    found = {key: value for key, value in content.items() if value is not None}

    return found


def question_body(
    question: Question, asked: Asked, compared: bool
) -> dict[str, Any]:
    """
    測る API に送る内容のうち, 答えを求める問いの項目を作る関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    asked: Asked
        書きかけの問い方と線
    compared: bool
        前のモデルと比べられるか

    Returns
    ----------
    body: dict[str, Any]
        question だけの項目. 答えの出ない問い (「どうなっているか」と, 前の
        モデルと比べられない「どれにするか」) では空
    """
    answered = asked.kind == "usable" or (asked.kind == "choose" and compared)
    body = {"question": shared_question(question, asked)} if answered else {}

    return body


def aside_body(evaluation: Mapping[str, Any]) -> dict[str, Any]:
    """
    測る API に送る内容のうち, 取り分けた行で測ることを伝える項目を作る関数

    Parameters
    ----------
    evaluation: Mapping[str, Any]
        測るときに送る評価

    Returns
    ----------
    body: dict[str, Any]
        set_aside だけの項目. 新しい期間で測る評価では, 行を取り分けないので空
    """
    moving = evaluation["method"] == PERIOD_METHOD

    return {} if moving else {"set_aside": True}


def measured_evaluation(
    theme: Theme, question: Question, evaluation: Evaluation
) -> dict[str, Any]:
    """
    評価を, 測る API に渡す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    evaluation: Evaluation
        問いが使う評価

    Returns
    ----------
    content: dict[str, Any]
        ML-Quest の with_theme がそろえた, バージョンの入った評価 (問題に書く
        ものと同じ形)
    """
    asked = Asked(question.kind, question.line, question.margin)
    written = with_theme(
        {},
        theme.id,
        shared_question(question, asked),
        shared_evaluation(evaluation),
    )
    content: dict[str, Any] = written[THEME_KEY]["evaluation"]

    return content


def lost_body(
    theme: Theme, question: Question, evaluation: Evaluation, lost: Lost
) -> dict[str, Any]:
    """
    測る API に送る内容のうち, 測る前に外した行のことを伝える項目を作る関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    evaluation: Evaluation
        問いが使う評価
    lost: Lost
        外した行

    Returns
    ----------
    body: dict[str, Any]
        left_out (外した行の数) と whole_data (外す前の行. 用意できなければ, 項目ごと
        無い)
    """
    body: dict[str, Any] = {"left_out": sum(lost.left_out.values())}
    if lost.data is not None:
        whole = evaluation.model_copy(update={"data": lost.data})
        content = measured_evaluation(theme, question, whole)
        body["whole_data"] = content["data"]

    return body


def failure_text(error: StageError) -> str:
    """
    測れなかったエラーを, 画面に出す理由の文にする関数

    Parameters
    ----------
    error: StageError
        段階の API のエラー

    Returns
    ----------
    reason: str
        理由. 段階が 400 で断ったときは, 段階の文 (使う人に向けて, 何を直せば
        測れるかを書いたもの)
    """
    reason = UNMEASURED
    if error.status is None:
        reason = UNREACHED if error.late else NO_REPLY
    elif error.status == 404:
        reason = LOST_BUNDLE
    elif error.status == 400 and text(error.detail):
        reason = str(error.detail)

    return reason


def ungrouped_reason(reason: Optional[str], clashed: bool) -> Optional[str]:
    """
    まとまりごとに分けて学習したモデルを, まとまりの分からない評価用の画像では測れな
    かったときに, 理由と次にすることを返す関数

    Parameters
    ----------
    reason: Optional[str]
        推論の段階が返した理由
    clashed: bool
        名前が同じで中身の違う画像があり, まとまりを付けられなかったか

    Returns
    ----------
    ungrouped: Optional[str]
        使う人が次にできることを書いた文. ほかの理由なら None
    """
    # PyTorch を読むので, 使うときに読む
    from ml_provide.mask_results import NO_GROUPS

    words = CLASHED if clashed else UNGROUPED
    ungrouped = words if reason and NO_GROUPS in reason else None

    return ungrouped


def unmeasured(error: StageError, reason: Optional[str] = None) -> Measured:
    """
    測れなかったエラーを, 測った結果の代わりに覚えておく形にする関数

    Parameters
    ----------
    error: StageError
        段階の API のエラー
    reason: Optional[str] = None
        理由の文. 渡さなければ failure_text の値

    Returns
    ----------
    measured: Measured
        測れない理由と, 時間を置けば測れるかもしれないか
    """
    passing = error.status is None or error.status >= 500
    measured = Measured(
        None, reason or failure_text(error), error.late, passing
    )

    return measured


def has_measured(
    evidence: Sequence[Evidence],
    now: Optional[Mapping[str, Any]],
    names: Sequence[str] = ("id", "problem", "text"),
) -> bool:
    """
    根拠に入っている測った結果が, 今測ったものと同じかを返す関数

    番号は新しいモデルのものなので, 前のモデルだけが替わっても変わらない. 数を
    書いた文まで比べる

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠
    now: Optional[Mapping[str, Any]]
        今測った結果の根拠 (Standing の evidence)
    names: Sequence[str] = ("id", "problem", "text")
        比べる項目. 前に確定した答えが今も合うかを見るときは, 文だけを比べる
        (測る条件の書き方だけを直すと, 数が同じでも番号は変わる)

    Returns
    ----------
    same: bool
        今測ったものが 1 つだけ入っていれば True. 測っていないときは, 1 つも
        入っていなければ True. 学習の設定の違いの文は比べない. 測った数ではなく, 実
        験が消えただけでも無くなる
    """

    def values(item: Mapping[str, Any]) -> list[Any]:
        """
        根拠のうち, 比べる値を並べる関数

        Parameters
        ----------
        item: Mapping[str, Any]
            根拠

        Returns
        ----------
        found: list[Any]
            names の順の値
        """
        plain = {**item, "text": without_settings(item["text"])}
        found = [plain[name] for name in names]

        return found

    items = [
        values(item.model_dump())
        for item in evidence
        if item.kind == "measurement"
    ]
    wanted = [] if now is None else [values(now)]
    same = items == wanted

    return same


def with_lost(measured: Measured, lost: Optional[Lost]) -> Measured:
    """
    測った結果に, 行を足す前に外した行のことを入れる関数

    Parameters
    ----------
    measured: Measured
        測った結果
    lost: Optional[Lost]
        行を足す前に外した行. 無ければ None

    Returns
    ----------
    told: Measured
        返事の widened に, 外した行の数と足した列の名前を足した結果. 測れていないか, 外
        した行が無ければ, そのまま
    """
    if measured.reply is None or lost is None:
        return measured
    widened = mapping(measured.reply.get("widened"))
    left = Counter(lost.left_out)
    left.update(mapping(widened.get("left_out")))
    columns = [*lost.columns, *widened.get("columns", [])]
    counts = {"left_out": dict(left), "columns": [*dict.fromkeys(columns)]}
    told = measured._replace(reply={**measured.reply, "widened": counts})

    return told


def lent_measured(measured: Measured) -> Measured:
    """
    前の問いで選んだモデルを測った結果の, 理由と次にすることを, そのモデルに合わせる関数

    そのモデルを作った問題のデータは, 答える問いの画面からは直せない. 直せることとして, こ
    の問題で作り直すことを案内する

    Parameters
    ----------
    measured: Measured
        測った結果

    Returns
    ----------
    told: Measured
        測れていれば, 言い切れない訳の文を替えた結果. 測れなければ, 訳の初めの文と作り直
        すことの案内. 待てば測れるかもしれないときは, そのまま
    """
    if measured.reply is not None:
        reply = lent_untraced(measured.reply)
        return measured._replace(reply=reply, few=False)
    if measured.passing:
        return measured
    first = split_sentences(measured.reason or "")[:1]
    words = lent_words("".join(first))
    reason = f"{LENT_UNMEASURED}{words}{REMAKE_LENT}"
    told = measured._replace(reason=reason, few=False)

    return told


def is_refused(measured: Measured) -> bool:
    """
    評価に使う行ではどちらかのモデルを測れないと, 推論の段階が断ったかを返す
    関数

    Parameters
    ----------
    measured: Measured
        測った結果

    Returns
    ----------
    refused: bool
        推論パッケージが無いか, 壊れているための失敗では False
    """
    reply = mapping(measured.reply)
    other = mapping(reply.get("other"))
    refused = measured.refused or (
        bool(other)
        and not other.get("measurement")
        and reply.get("gap_reason") != BROKEN_OTHER
    )

    return refused


def is_doubtful(measured: Measured) -> bool:
    """
    新しいモデルを測れたのに, 学習に使った行が混ざっていないかを確かめられない
    かを返す関数

    足した列をモデルが使わなければ, 評価に使う行のままでも測れる. ただし学習に
    使った行とは列が違うので, 同じ行があっても見分けられない

    Parameters
    ----------
    measured: Measured
        測った結果

    Returns
    ----------
    doubtful: bool
        測れていないか, 見分けられていれば False
    """
    doubtful = measured.reply is not None and not is_checked(measured.reply)

    return doubtful


def checked_rows(measured: Measured, total: Optional[int]) -> Measured:
    """
    足した列の値を入れて測れた行が少なすぎるときは, 測らなかったことにする関数

    列を足していなければ, 新しいモデルが学習に使った行を除いた残りの行で, いつ
    もどおりに測る. 行が少ない分は幅に表れ, 残った行の偏りは答えを控えめにして
    いる

    Parameters
    ----------
    measured: Measured
        測った結果
    total: Optional[int]
        取り分けた評価に使う行の数

    Returns
    ----------
    checked: Measured
        足した列の値を入れていないか, 半分以上の行で測れていれば measured.
        そうでなければ理由だけ
    """
    reply = measured.reply
    if reply is None or total is None or "widened" not in reply:
        return measured
    if reply["measurement"]["unit"] != "行":
        return measured
    checked = too_few(total, left_counts(reply)) or measured

    return checked


def too_few(
    total: int, left: Mapping[str, int], column: Optional[str] = None
) -> Optional[Measured]:
    """
    測れる行が少なすぎるときに, 測らなかった理由を作る関数

    Parameters
    ----------
    total: int
        取り分けた評価に使う行の数
    left: Mapping[str, int]
        外した理由ごとの行の数
    column: Optional[str] = None
        値か書き方が前のデータと違う列の名前. 分からなければ None

    Returns
    ----------
    refused: Optional[Measured]
        測らない理由と, 次にすること. 評価に使う行を除いて学習し直せば比べられ
        るときは few を True にする. 測ってよければ None
    """
    reason = few_text(total, left, column)
    if reason is None:
        return None
    separable = is_separable(total, left)
    unsure = left.get("undecided", 0) * 2 > total
    advice = IDENTIFY_ROWS if unsure else SAME_ORDER
    advice = SEPARATE_FIRST if separable else advice
    refused = Measured(None, f"{reason}{advice}", few=separable)

    return refused


def lost_folder(stored: StoredTheme, question: Question) -> Optional[str]:
    """
    評価用に取り分けたフォルダが残っていないときの, 理由と次にすることを返す関数

    Parameters
    ----------
    stored: StoredTheme
        問いのあるテーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    reason: Optional[str]
        画面の文. 取り分けたときのまま残っているか, 表のデータなら None
    """
    evaluation = used_evaluation(stored, question)
    made = evaluation.set_aside if evaluation else None
    used = evaluation.data if evaluation else None
    if made is None or used is None or stored.theme is None:
        return None
    if not is_changed(used, made.evaluation_digest):
        return None
    alone = retakes_rows(stored.theme, question)
    reason = LOST_FOLDER + (INFER_FIRST if alone else POINT_AGAIN)

    return reason


# 測った結果を受け取り, 問題ごとに覚えておくもの
class Measures:
    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store
        # 評価に使う行が, 問題のデータに入っているかを調べるもの
        self.separating = Separating(problems, store)
        # 2 つのモデルが作ったものを, 人が見比べた結果を受け取るもの
        self.sides = Sides(problems)
        # 2 つの方策を同じ環境で動かした結果を受け取るもの
        self.trials = Trials(problems, store)
        # 学習に使った行が, 評価に使う行に混ざっていないかを確かめるもの
        self.tracing = Tracing(problems, store)
        # 同じ問題で作ったモデルを, 並べて比べるもの
        self.candidates = Candidates(problems)
        # 問題と推論の結果の識別子から, 測ったもの (Subject.key) と結果と, 測ったと
        # きの問い方と線
        self.taken: defaultdict[
            str, dict[str, tuple[tuple[Any, ...], Measured, Asked]]
        ] = defaultdict(dict)
        # 測るのは, 問題ごとに 1 つずつ (測っている間に線を直した画面や, もう
        # 1 つの窓が, 同じものを重ねて測らないように)
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def subject(
        self,
        stored: StoredTheme,
        question: Question,
        evaluation: Evaluation,
        result: str,
        lent: Optional[Lent] = None,
    ) -> Subject:
        """
        何を何で測るかを決める関数

        Parameters
        ----------
        stored: StoredTheme
            問いのあるテーマ
        question: Question
            テーマの中の問い
        evaluation: Evaluation
            問いが使う評価
        result: str
            答えの元にする推論の結果の識別子
        lent: Optional[Lent] = None
            前の問いで選んだモデルを測るときの, そのモデル

        Returns
        ----------
        subject: Subject
            測るもの. 前のモデルが分からないときも, 新しいモデルは測れる. 前の問いで選ん
            だモデルには, 比べる前のモデルが無い

        Raises
        ----------
        Unmatched
            推論の結果の元の推論パッケージが分からない場合
        StageError
            推論の結果が無いか, 推論の段階が答えない場合
        """
        stages = self.problems.client.for_request(self.problems.seconds)
        detail = mapping(await stages.get("infer", f"/results/{result}"))
        bundle = text(detail.get("bundle_id"))
        if stored.theme is None or not is_identifier(bundle):
            raise Unmatched(Why(LOST_BUNDLE))

        previous = previous_question(stored.theme, question)
        alone = previous is not None or is_first(stored.theme, question)
        previous = None if lent else previous
        other, lost = None, None if alone else NO_ANSWERED
        model = None
        if previous is not None:
            try:
                model = await answer_model(
                    self.problems, stored.theme, question
                )
                other = await model_bundle(self.problems, model)
            except Unmatched as error:
                gone = error.why == NO_BUNDLE
                lost = LOST_OTHER if gone else UNREAD_OTHER
        subject = Subject(
            str(bundle),
            other,
            lost,
            measured_evaluation(stored.theme, question, evaluation),
            results=(result, model.result) if model else None,
            lent=lent.problem if lent else None,
        )

        return subject

    async def measure(
        self,
        subject: Subject,
        question: Question,
        asked: Asked,
        left: Optional[Mapping[str, Any]] = None,
    ) -> Measured:
        """
        推論の段階に測ってもらう関数

        Parameters
        ----------
        subject: Subject
            測るもの
        question: Question
            テーマの中の問い
        asked: Asked
            書きかけの問い方と線
        left: Optional[Mapping[str, Any]] = None
            評価の表を書き直すときに外した行の数 (left_out) と, 外す前の評価
            のデータ (whole_data). 書き直していなければ None

        Returns
        ----------
        measured: Measured
            測った結果か, 測れない理由
        """
        positive = mapping(subject.evaluation["metric"].get("positive"))
        body = {
            "evaluation": subject.evaluation,
            **({"positive": positive["value"]} if positive else {}),
            **aside_body(subject.evaluation),
            **question_body(question, asked, subject.other is not None),
            **(left or {}),
        }
        if subject.other is not None:
            body["other_bundle"] = subject.other
        try:
            reply = await self.problems.owner.post(
                "infer",
                f"/bundles/{subject.bundle}/measure",
                body,
                timeout=MEASURE_SECONDS,
            )
        except StageError as error:
            LOGGER.warning("測れません (状態 %s)", error.status)
            # どちらの推論パッケージが無いのかは分からないので, 前のモデルを
            # 外して新しいモデルだけを測ってみる
            if error.status == 404 and subject.other is not None:
                alone = subject._replace(other=None, lost=LOST_OTHER)
                return await self.measure(alone, question, asked, left)
            broken = error.status == 400 and await is_broken(
                self.problems, subject.bundle
            )
            reason = (
                BROKEN_NEW
                if broken
                else await self.pair_reason(subject, error, positive)
            )
            failed = unmeasured(error, reason)
            return failed._replace(refused=error.status == 400 and not broken)
        # 答えが空でも (前のモデルを測れない「どれにするか」など), 測った数は
        # そのまま使う. 問い方で測れたかどうかが変わると, 問い方を替えただけで
        # 違う結果に見える
        reply = mapping(reply)
        if not mapping(reply.get("measurement")).get("id"):
            return Measured(None, UNMEASURED, passing=True)
        # 前のモデルを測れなかったときの, 差の側の理由は「測れなかった」とだけ
        # 書いてあるので, 測れなかった訳のほうに替える
        lost, other = subject.lost, mapping(reply.get("other"))
        if subject.other is not None and not other.get("measurement"):
            broken = await is_broken(self.problems, subject.other)
            why = text(other.get("reason"))
            ungrouped = ungrouped_reason(why, subject.clashed)
            lost = BROKEN_OTHER if broken else ungrouped or why
        if lost is not None:
            reply = {**reply, "gap_reason": lost}
        # 前のモデルも, それが無い訳も無いのは, 1 つ目の問いと, 前の問いで選んだモデルを
        # そのまま測るときだけ
        if subject.other is None and subject.lost is None:
            reply = {**reply, "first": True}
        if subject.lent:
            reply = {**reply, LENT_KEY: subject.lent}
        reply = with_title(reply, subject.evaluation)
        compared = await with_edge(
            self.problems.owner.for_request(self.problems.seconds),
            reply,
            subject.bundle,
            subject.evaluation,
            MEASURE_SECONDS,
            subject.spread,
        )

        gained = await with_gain(
            self.problems.owner.for_request(self.problems.seconds),
            compared,
            (subject.bundle, subject.other),
            subject.evaluation,
            MEASURE_SECONDS,
        )

        return Measured(gained)

    async def pair_reason(
        self,
        subject: Subject,
        error: StageError,
        positive: Mapping[str, Any],
    ) -> Optional[str]:
        """
        画像を塗り分けるモデルを測れなかった訳のうち, 使う人が直せば測れるものの, 理
        由と次にすることを返す関数

        Parameters
        ----------
        subject: Subject
            測ろうとしたもの
        error: StageError
            測る API のエラー
        positive: Mapping[str, Any]
            評価に書いてあるクラス. 無ければ空

        Returns
        ----------
        reason: Optional[str]
            理由の文. ほかの訳で測れなければ None
        """
        if error.status != 400:
            return None
        ungrouped = ungrouped_reason(text(error.detail), subject.clashed)
        if ungrouped is not None or not positive:
            return ungrouped
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            body = await stages.get("infer", f"/bundles/{subject.bundle}")
        except StageError:
            return None
        classes = mask_classes(mapping(body))
        known = {word for item in classes for word in item.values()}
        if not classes or positive["value"] in known:
            return None
        name = class_name(Positive.model_validate(positive))

        return UNPAINTED.format(name)

    async def read_lost(
        self,
        stored: StoredTheme,
        question: Question,
        evaluation: Evaluation,
        lent: Optional[Lent] = None,
    ) -> Optional[Lost]:
        """
        評価に行を足す前に, 足した列の値を入れられずに外した行を読む関数

        Parameters
        ----------
        stored: StoredTheme
            問いのあるテーマ
        question: Question
            テーマの中の問い
        evaluation: Evaluation
            問いが使う評価
        lent: Optional[Lent] = None
            前の問いで選んだモデルを測るときの, そのモデル

        Returns
        ----------
        lost: Optional[Lost]
            外した行. 無ければ None
        """
        maker = lent.problem if lent else None
        since = since_lost(evaluation.added, question.problem, maker)
        if not since:
            return None
        place = self.store.rows_place(stored.path.parent.name, WRITING_PREFIX)
        lost = await run_in_threadpool(lost_rows, since, place)

        return lost

    async def measure_widened(
        self,
        problem: str,
        attached: Attached,
        subject: Subject,
        asked: Asked,
        before: Measured,
        lost: Optional[Lost] = None,
        lent: Optional[Lent] = None,
    ) -> Measured:
        """
        取り分けたままの行では測れないか, 学習に使った行を見分けられないとき
        に, 問題のデータから足した列の値を入れて測り直す関数

        Parameters
        ----------
        problem: str
            測るモデルを作った問題の識別子 (Source.origin の値)
        attached: Attached
            問題の付いたテーマと問い
        subject: Subject
            測るもの
        asked: Asked
            書きかけの問い方と線
        before: Measured
            取り分けたままの行で測った結果
        lost: Optional[Lost] = None
            評価に行を足す前に外した行. 無ければ None
        lent: Optional[Lent] = None
            前の問いで選んだモデルを測るときの, そのモデル

        Returns
        ----------
        measured: Measured
            足した列の値を入れた行で測った結果. 問題のデータが, 渡した残り
            の行のままか, 測り直しても測れるものが増えなければ before. 新しい
            モデルを測れないままか, before が学習に使った行を見分けられていな
            ければ, 列の値を入れられない理由
        """
        stored, question = attached
        evaluation = used_evaluation(stored, question)
        made = evaluation.set_aside if evaluation else None
        if (
            stored.theme is None
            or evaluation is None
            or evaluation.data is None
            or made is None
        ):
            return before
        rows = await problem_rows(self.problems, problem)
        maker = lent.viewed(question, made) if lent else question
        if rows is None or rows.digest == made.rest_digest:
            return before
        if maker is not None and is_rest(maker, made, rows.digest):
            return before
        if data_unit(evaluation.data) != ROWS:
            # フォルダには, 後から値を入れる列が無い
            return await self.measure_held(problem, before)
        if subject.other is None and subject.lost is None and lent is None:
            # 前のモデルと比べない問いでは, 列の値を入れる元のモデルが無い
            return before
        found = Measured(None, subject.lost)
        if subject.other is not None or lent is not None:
            try:
                widened = await self.widened_rows(
                    problem,
                    (stored, maker),
                    made,
                    evaluation.data,
                    rows,
                    subject,
                )
            except Unwidened as error:
                # 学習し直せば測れるときの文は, この画面でできることで書く
                column = changed_column(error.reason)
                few = too_few(error.total, error.left_out, column)
                edited = error.reason == EDITED
                reason = LEARNED_BEFORE if edited else error.reason
                found = few or Measured(None, reason)
            except StageError as error:
                # 新しいモデルは測ろうとした後なので, 無いのは前のモデル
                words = LOST_OTHER if error.status == 404 else UNFINISHED
                found = unmeasured(error, None if error.late else words)
            else:
                wide = evaluation.model_copy(update={"data": widened.data})
                content = measured_evaluation(stored.theme, question, wide)
                left = sum(widened.left_out.values())
                if lost is None:
                    sent = {
                        "left_out": left,
                        "whole_data": subject.evaluation["data"],
                    }
                else:
                    sent = lost_body(stored.theme, question, evaluation, lost)
                    sent["left_out"] += left
                found = await self.measure(
                    subject._replace(evaluation=content), question, asked, sent
                )
                if found.reply is not None:
                    counts = {
                        "left_out": widened.left_out,
                        "columns": widened.columns,
                    }
                    found = Measured({**found.reply, "widened": counts})
        worse = found.reply is None or is_refused(found)
        if before.reply is None or not worse:
            return found
        # 学習に使った行が混ざっているかもしれない数には戻さない. 列を足して
        # いなければ, 値を入れられないのは当たり前なので, 今までどおりに測る
        measured = before
        if is_doubtful(before) and await run_in_threadpool(
            has_added, evaluation.data, rows.data
        ):
            measured = found

        return measured

    async def measure_held(self, problem: str, before: Measured) -> Measured:
        """
        評価用の件を学習に使ったために測れないときに, 次にすることを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        before: Measured
            取り分けたフォルダで測った結果

        Returns
        ----------
        measured: Measured
            問題のフォルダに評価用の件が入っていれば, 除いて学習し直せば比べられるこ
            と. 測れているか, 入っていなければ before
        """
        if before.reply is not None:
            return before
        found = None
        with suppress(Unmatched, StageError):
            found = await self.separating.look(problem)
        if found is None or not (found.held or found.reason):
            return before
        if found.separated is None:
            return Measured(None, found.reason)
        words = HELD_ITEMS.format(f"{found.held:,}")
        advice = worded(SEPARATE_FIRST, found.unit)
        held = Measured(None, f"{words}{advice}", few=True)

        return held

    async def bundles(
        self, stored: StoredTheme, made: SetAside, subject: Subject
    ) -> tuple[str, str]:
        """
        評価の行を取り分けたモデルと, 新しいモデルの, 推論パッケージを返す関数

        前の問いでも列を足していると, 前のモデルは評価の行に無い列を使う. 同じ行
        は, 行を取り分けたモデルの列で探す

        Parameters
        ----------
        stored: StoredTheme
            問いのあるテーマ
        made: SetAside
            評価に使う行を取り分けた記録
        subject: Subject
            測るもの

        Returns
        ----------
        bundles: tuple[str, str]
            2 つの識別子. 行を取り分けたモデルが残っていなければ, 1 つ目は前の問
            いのモデル (それも無ければ, 新しいモデル)
        """
        previous = subject.other or subject.bundle
        with suppress(Unmatched):
            previous = await used_bundle(
                self.problems, open_theme(stored, None), made.problem
            )

        return previous, subject.bundle

    async def widened_rows(
        self,
        problem: str,
        place: tuple[StoredTheme, Optional[Question]],
        made: SetAside,
        used: EvaluationData,
        rows: ProblemRows,
        subject: Subject,
    ) -> Widened:
        """
        足した列の値を入れた評価の行を用意する関数

        Parameters
        ----------
        problem: str
            測るモデルを作った問題の識別子
        place: tuple[StoredTheme, Optional[Question]]
            テーマと, その問題の付いた問い. 問いから外してあれば None
        made: SetAside
            評価に使う行を取り分けた記録
        used: EvaluationData
            取り分けた評価に使う行の表
        rows: ProblemRows
            その問題のデータ
        subject: Subject
            測るもの (前のモデルがあるものか, 前の問いで選んだモデル)

        Returns
        ----------
        widened: Widened
            学習の前に除いた評価の行. 除いていなければ, 今のデータから書いてもら
            ったもの

        Raises
        ----------
        Unwidened
            足した列の値を入れられないか, 学習した後にデータが替わっている場合
        StageError
            推論の段階が答えないか, 時間内に終わらない場合
        """
        stored, question = place
        bundles = await self.bundles(stored, made, subject)
        record = question.separated if question else None
        if (
            question is not None
            and record is not None
            and is_separated(question, made, rows.digest)
        ):
            saved = await run_in_threadpool(
                saved_rows, record, made.evaluation_rows
            )
            if saved is not None:
                # 除いた後のデータで学習していなければ, 学習に使った行が混ざる
                learned = await self.tracing.is_learned(
                    problem, stored, used, rows, bundles
                )
                if learned is False:
                    raise Unwidened(EDITED)
                return saved
        widened = await widen_rows(
            self.problems, self.store, stored, used, rows.data, bundles
        )
        # 列の値を入れられたのは, 学習に使った行が全て今のデータにあったとき
        self.tracing.remember(problem, subject.bundle, rows, True)

        return widened

    async def judge(
        self, reply: Mapping[str, Any], question: Question, asked: Asked
    ) -> Optional[dict[str, Any]]:
        """
        前に測った結果から, 測り直さずに答えだけを求め直す関数

        Parameters
        ----------
        reply: Mapping[str, Any]
            前の返事
        question: Question
            テーマの中の問い
        asked: Asked
            書きかけの問い方と線

        Returns
        ----------
        renewed: Optional[dict[str, Any]]
            答えを替えた返事. 測った数は変わらないので, 前のまま. 測った結果が
            消えているか, 推論の段階が答えないか, 番号からでは残った行の偏りを
            前と同じに見てもらえなければ None
        """
        numbers = {
            key: mapping(mapping(reply.get(key)).get("measurement")).get("id")
            for key in ("current", "other", "whole", "whole_current")
        }
        left = mapping(mapping(reply.get("widened")).get("left_out"))
        body = question_body(question, asked, numbers["other"] is not None)
        if not body:
            effect = mapping(reply.get("left_out_effect"))
            told = {"left_out_effect": {**effect, "used": None}}
            blank = {**reply, "answer": None, **(told if effect else {})}
            return settled_reply(blank, asked)
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            found = await stages.post(
                "infer",
                "/measurements/answer",
                {
                    **body,
                    **numbers,
                    "measurement": reply["measurement"]["id"],
                    "simple": mapping(reply.get("simple")).get("candidates"),
                    **aside_body(reply["measurement"]["evaluation"]),
                    "left_out": sum(left.values()),
                },
            )
        except StageError as error:
            LOGGER.warning("答えを求め直せません (状態 %s)", error.status)
            return None
        answer = mapping(mapping(found).get("answer"))
        effect = mapping(mapping(found).get("left_out_effect"))
        # 前のモデルを測れなかったことは番号では伝わらない. 偏りが分からないこと
        # が答えから抜けて「使ってよい」に変わらないように, 測り直してもらう
        if reply.get("left_out_effect") and not effect:
            return None
        changed = {"answer": answer, "left_out_effect": effect or None}
        renewed = (
            settled_reply({**reply, **changed}, asked) if answer else None
        )

        return renewed

    async def read(
        self,
        problem: str,
        attached: Attached,
        result: str,
        asked: Asked,
        reuse: bool,
        wait: bool,
        spread: Spread = ALONE,
        kept: bool = False,
        lent: Optional[Lent] = None,
    ) -> Measured:
        """
        測った結果を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        attached: Attached
            問題の付いたテーマと問い
        result: str
            答えの元にする推論の結果の識別子
        asked: Asked
            書きかけの問い方と線
        reuse: bool
            覚えている結果があれば, 測る API を呼ばずに答えだけを求め直すか
        wait: bool
            前に時間内に測り終わらなかったものを, もう一度待つか
        spread: Spread = ALONE
            並べて比べるモデルの数と, 評価に行を足した回数
        kept: bool = False
            覚えている結果だけを使うか
        lent: Optional[Lent] = None
            前の問いで選んだモデルを測るときの, そのモデル. 学習に使った行の確かめは, 答
            える問いの問題でなく, これを作った問題のデータで行う

        Returns
        ----------
        measured: Measured
            測った結果か, 測れない理由. 簡単なやり方との差のほかの幅は, まだ広げていな
            い. 覚えている結果だけを使うときに答えを求め直せなければ, 答えの無い結果

        Raises
        ----------
        ThemeError
            覚えている結果だけを使うのに, 今の評価で測った結果を覚えていなければ 409
        """
        stored, question = attached
        evaluation = used_evaluation(stored, question)
        if evaluation is None:
            return Measured(None, UNMEASURED)
        current = None
        if is_moving(evaluation):
            found = await read_current(self.problems, problem, evaluation)
            if isinstance(found, Measured):
                return found
            current, evaluation = found, found.evaluation
        origin = lent.problem if lent else problem
        made = evaluation.set_aside
        # 評価に使う行を, 測るモデルを作った問題のデータから取り分けたか
        own = (
            takes_own_rows(stored.theme, question)
            if lent is None
            else made is not None and made.problem == origin
        )
        grouped = None if own else await self.grouped(origin, evaluation)
        if grouped is not None:
            evaluation = evaluation.model_copy(update={"data": grouped.data})
        try:
            subject = await self.subject(
                stored, question, evaluation, result, lent
            )
        except Unmatched as error:
            gone = Measured(None, error.why.reason)
            return lent_measured(gone) if lent else gone
        except StageError as error:
            return unmeasured(error)
        subject = subject._replace(spread=spread)
        if grouped is not None:
            subject = subject._replace(clashed=grouped.clashed)
        if current is not None:
            subject = subject._replace(digest=current.digest)
        elif lost := await run_in_threadpool(lost_folder, stored, question):
            return Measured(None, lost)

        key, before, last = self.taken[problem].get(result, (None,) * 3)
        if before is not None and key == subject.key():
            if before.reply is None and (reuse or (before.late and not wait)):
                return before
            # 測ったときと同じ問い方と線なら, 答えも覚えているものと同じ
            if kept and last == asked:
                return before
            if before.reply is not None and reuse:
                judged = await self.judge(before.reply, question, asked)
                if judged is None and kept:
                    judged = {**before.reply, "answer": None}
                if judged is not None:
                    return before._replace(reply=judged)
        if kept:
            raise ThemeError(409, UNKEPT)
        dropped = await self.read_lost(stored, question, evaluation, lent)
        left = (
            lost_body(stored.theme, question, evaluation, dropped)
            if dropped is not None and stored.theme is not None
            else None
        )
        measured = await self.measure(subject, question, asked, left)
        # この問題のデータから取り分けた行には, 足りない列は無く, 問題のデータに同じ行
        # があるのも当たり前. 下の確かめは通さない. 新しい期間も, 問題のデータから推論
        # の段階が選ぶので同じ
        if current is not None:
            measured = await settle(
                self.problems, stored.theme, question, current, measured
            )
        elif not own:
            if is_refused(measured) or is_doubtful(measured):
                measured = await self.measure_widened(
                    origin, attached, subject, asked, measured, dropped, lent
                )
            measured = with_lost(measured, dropped)
            measured = await self.traced(
                origin, attached, subject, result, measured, lent
            )
            measured = await self.doubted(attached, subject, measured)
            total = evaluation_rows(attached, origin)
            measured = checked_rows(measured, total)
        elif not (
            is_checked_model(evaluation.added, origin, result)
            and (
                lent is None
                or await self.learned_split(
                    origin, stored, evaluation, subject, measured
                )
            )
        ):
            # 後から足した行は, この問題のデータから取り分けたものではない. 足すときに
            # 照らしていないモデルでは, 学習に使っていないかを確かめる. 取り分けた後に入
            # れ直した表で学習した, 前の問いで選んだモデルも同じ
            measured = await self.traced(
                origin, attached, subject, result, measured, lent
            )
        if lent is not None:
            measured = lent_measured(measured)
        if grouped is not None and grouped.shared and measured.reply:
            told = {**measured.reply, "shared_groups": True}
            measured = measured._replace(reply=told)
        # 確かめが全て済んでから答えを決める. 途中で 1 つずつ「条件付き」に下げ
        # ると, 後から分かった理由が抜ける
        if measured.reply is not None:
            told = await self.with_inputs(subject, measured.reply)
            told = await with_settings(self.problems, subject.results, told)
            careful = settled_reply(told, asked)
            measured = measured._replace(reply=careful)
        self.taken[problem][result] = (subject.key(), measured, asked)

        return measured

    async def read_all(
        self,
        problem: str,
        attached: Attached,
        source: Source,
        asked: Asked,
        reuse: bool,
        wait: bool,
    ) -> Measured:
        """
        選んだモデルを測り, 同じ問題で作ったモデルがほかにもあれば, 並べて比べる関数

        評価に行を足して測り直しているときも, 並べるときと同じく, 足した回数に合わせて幅を
        広げ, その幅で答えを決め直す

        Parameters
        ----------
        problem: str
            問題の識別子
        attached: Attached
            問題の付いたテーマと問い
        source: Source
            答えの元にするもの (推論の結果があるもの)
        asked: Asked
            書きかけの問い方と線
        reuse: bool
            read と同じ
        wait: bool
            read と同じ

        Returns
        ----------
        measured: Measured
            測った結果か, 測れない理由
        """
        chosen = str(mapping(source.result)["id"])
        used = used_evaluation(*attached)
        lines = lines_up(source, is_moving(used))
        models = len(source.models) if lines else 1
        spread = Spread(models, counted_looks(used))
        lent = source.lent
        if lent is not None:
            # 選ぶのに見た行でもう一度測るので, 並べて選ぶときと同じだけ広げる
            spread = Spread(lent.picked, spread.looks, True)
        # 消えた推論の結果と, 並べなくなったモデルの分は忘れる
        known = {chosen, *(item["id"] for item in source.models)}
        for number in set(self.taken[problem]) - known:
            del self.taken[problem][number]
        kept = source.kept
        measured = await self.read(
            problem, attached, chosen, asked, reuse, wait, spread, kept, lent
        )
        if not lines:
            return await self.candidates.look_over(measured, asked, spread)

        async def read_other(result: str) -> Measured:
            plain = Asked("describe", None, None)
            return await self.read(
                problem, attached, result, plain, reuse, wait, spread, kept
            )

        lined = await self.candidates.line_up(
            problem,
            source,
            measured,
            asked,
            is_first(attached[0].theme, attached[1]),
            read_other,
            spread.looks,
        )

        return lined

    async def grouped(
        self, problem: str, evaluation: Evaluation
    ) -> Optional[Grouped]:
        """
        まとまりなしで取り分けた評価用の画像に, 今の問題からまとまりを付ける関数

        Parameters
        ----------
        problem: str
            問題の識別子
        evaluation: Evaluation
            問いが使う評価

        Returns
        ----------
        grouped: Optional[Grouped]
            with_groups の値. 問題の設定の段階が答えないときも None (まとまりが無く
            ても測れるモデルは, そのまま測る)
        """
        data = evaluation.data
        if data is None or pair_of(data) is None:
            return None
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            place = await problem_place(stages, problem)
        except StageError as error:
            LOGGER.warning("まとまりを読めません (状態 %s)", error.status)
            return None
        grouped = await run_in_threadpool(with_groups, place, data)

        return grouped

    async def with_inputs(
        self, subject: Subject, reply: dict[str, Any]
    ) -> dict[str, Any]:
        """
        2 つのモデルの片方だけが入力に使う列を, 測った結果に足す関数

        前の問題の手順を引き継いでも, 使う人が後から変えると列は変わる. 差を読む人が,
        変えたつもりの所のほかにも違いがあることに気付けるようにする

        Parameters
        ----------
        subject: Subject
            測ったもの
        reply: dict[str, Any]
            測る API の返事

        Returns
        ----------
        found: dict[str, Any]
            only_new と only_previous に列の名前の並びを足した返事. 前のモデルと比
            べていないか, どちらかの列が分からなければそのまま
        """
        if subject.other is None or not reply.get("gap"):
            return reply
        new, previous = [
            await input_columns(self.problems, bundle)
            for bundle in (subject.bundle, subject.other)
        ]
        if new is None or previous is None:
            return reply
        found = {
            **reply,
            "only_new": [name for name in new if name not in set(previous)],
            "only_previous": [
                name for name in previous if name not in set(new)
            ],
        }

        return found

    async def learned_split(
        self,
        problem: str,
        stored: StoredTheme,
        evaluation: Evaluation,
        subject: Subject,
        measured: Measured,
    ) -> bool:
        """
        評価に使う行を取り分けた問題のモデルが, 取り分けた時のデータだけで学習したかを返
        す関数

        取り分けた後にデータを入れ直して学習すると, 評価に使う行と同じ人の, 値の違う行を
        学習していることがある. 推論の段階は, 値が違うと学習に使った行だと見分けられない

        Parameters
        ----------
        problem: str
            評価に使う行を取り分けた問題の識別子
        stored: StoredTheme
            問いのあるテーマ
        evaluation: Evaluation
            問いが使う評価
        subject: Subject
            測ったもの
        measured: Measured
            測った結果

        Returns
        ----------
        learned: bool
            取り分ける前の表か, 取り分けた後の残りの行だけで学習していれば True. 測れてい
            ないか, もう控えめにしてあれば, 確かめることが無いので True. 学習に使ったデー
            タの記録と比べられないときと, 更新時刻で見分けることのあるフォルダでは, 問題
            のデータが取り分けた時の中身で, 学習に使ったものが全てそこにあれば True
        """
        made, used = evaluation.set_aside, evaluation.data
        if measured.reply is None or not is_checked(measured.reply):
            return True
        if made is None or used is None:
            return False
        bundles = await self.bundles(stored, made, subject)
        learned: Optional[bool] = None
        # 取り分ける前の表は, 問題のデータを入れ直すと消える. 残りの行の表はそのとき書いた
        # もので, 消えない
        for data, digest in (
            (made.original, made.original_digest),
            (made.rest, made.rest_digest),
        ):
            now = await run_in_threadpool(
                data_digest, data.source, data.options
            )
            if now != digest:
                continue
            rows = ProblemRows(data, digest, ())
            learned = await self.tracing.is_learned(
                problem, stored, used, rows, bundles
            )
            if learned:
                return True
        if learned is False and data_unit(used) == ROWS:
            return False
        current = await problem_rows(self.problems, problem)
        if current is None or current.digest != made.original_digest:
            return False
        keeps = await self.tracing.keeps_learned(
            problem, stored, current, bundles[1]
        )

        return bool(keeps)

    async def traced(
        self,
        problem: str,
        attached: Attached,
        subject: Subject,
        result: str,
        measured: Measured,
        lent: Optional[Lent] = None,
    ) -> Measured:
        """
        学習に使った行が混ざっていないと言い切れなければ, 学習に使った行を見分け
        られなかったものとして扱う関数

        取り分けた評価の行で測ったものは, どの測り方でもここを通す. 言い切る条件
        は theme_traces に書いてある

        Parameters
        ----------
        problem: str
            測ったモデルを作った問題の識別子 (Source.origin の値)
        attached: Attached
            答える問題の付いたテーマと問い
        subject: Subject
            測ったもの
        result: str
            測ったモデルの, 推論の結果の識別子
        measured: Measured
            測った結果
        lent: Optional[Lent] = None
            前の問いで選んだモデルを測ったときの, そのモデル

        Returns
        ----------
        traced: Measured
            言い切れるか, 測れていないか, もう控えめにしてあれば measured. ほか
            は, 見分けられなかったことにした結果
        """
        stored, question = attached
        evaluation = used_evaluation(stored, question)
        made = evaluation.set_aside if evaluation else None
        used = evaluation.data if evaluation else None
        reply = measured.reply
        if (
            made is None
            or used is None
            or reply is None
            or not is_checked(reply)
        ):
            return measured
        rows = await problem_rows(self.problems, problem)
        maker = lent.viewed(question, made) if lent else question
        learned = compared = None
        if rows is not None:
            learned = await self.tracing.is_learned(
                problem,
                stored,
                used,
                rows,
                await self.bundles(stored, made, subject),
            )
        if learned is False:
            words = worded(REPLACED_ROWS, reply_unit(reply))
            return Measured(untraced_reply(reply, words, LEARN_AGAIN))
        if learned and rows is not None and maker is not None:
            compared = await self.tracing.compare(maker, made, used, rows)
        if compared is None or not is_sure(compared):
            return untraced_rows(reply, compared)
        if evaluation is not None and await self.tracing.shares_people(
            evaluation.added,
            Model(problem, result),
            subject.bundle,
            reply["measurement"],
        ):
            words = worded(UNSEEN_PEOPLE, reply_unit(reply))
            return Measured(untraced_reply(reply, words, LEARN_AGAIN))
        traced = Measured(numbered_reply(reply, compared))

        return traced

    async def doubted(
        self, attached: Attached, subject: Subject, measured: Measured
    ) -> Measured:
        """
        前のモデルが評価に使う行を学習に使っていないと言い切れなければ, 測った結果に
        印を付ける関数

        Parameters
        ----------
        attached: Attached
            テーマと, 問題の付いた問い
        subject: Subject
            測るもの
        measured: Measured
            測った結果

        Returns
        ----------
        doubted: Measured
            Tracing.doubt_previous の値
        """
        stored, question = attached
        evaluation = used_evaluation(stored, question)
        made = evaluation.set_aside if evaluation else None
        if made is None or subject.other is None or measured.reply is None:
            return measured
        first, _ = await self.bundles(stored, made, subject)
        doubted = await self.tracing.doubt_previous(
            attached, (first, subject.other), measured
        )

        return doubted

    async def holds(
        self,
        attached: Optional[Attached],
        source: Source,
        asked: Asked,
        measured: Optional[Measured],
        evidence: Optional[Mapping[str, Any]],
    ) -> bool:
        """
        最後に確定した答えの文と根拠が, 今の結果と線でもそのまま使えるかを
        返す関数

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い. まだ付いていなければ None
        source: Source
            答えの元にするもの
        asked: Asked
            書きかけの問い方と線
        measured: Optional[Measured]
            測った結果. 測らない問いでは None
        evidence: Optional[Mapping[str, Any]]
            測った結果から作った根拠. 測れていなければ None

        Returns
        ----------
        holds: bool
            新しい推論の結果も無く, 測った数も, 確定したときの線と今の線で
            言えることも同じなら True. 確定した答えが無ければ False
        """
        question = attached[1] if attached else None
        latest = question.latest() if question else None
        if question is None or latest is None or source.renewed:
            return False
        # 問い方を替えると答えの形が変わるので, 前の答えは使えない
        if question.kind != asked.kind:
            return False
        if not has_measured(latest.evidence, evidence, ("text",)):
            return False
        reply = measured.reply if measured else None
        # 見比べた数から言えることは, 線にも気にしない差の範囲にも依らない
        if measured is not None and measured.sides is not None:
            return True
        basis = latest.basis.question
        before = asked._replace(line=basis.line, margin=basis.margin)
        # 方策を動かした結果の文には, 線と範囲と比べた結果が入っている. 1 つ目の問い
        # で動かしていなければ, 比べた結果の無い, 人が書いた文
        if measured is not None and measured.trials is not None:
            unmoved = reply is None and is_single(measured)
            return unmoved or before == asked
        if reply is None or before == asked:
            return True
        past = await self.judge(reply, question, before)
        holds = past is not None and (
            measured_draft(past) == measured_draft(reply)
        )

        return holds

    async def look(
        self,
        problem: str,
        attached: Optional[Attached],
        method: Optional[str],
        source: Source,
        asked: Asked,
        reuse: bool = False,
        wait: bool = True,
    ) -> Standing:
        """
        測る問いなら測り, 今の結果から言えることを決める関数

        画面に出すときも, 答えを確定するときも, 「このままでよい」を選んだとき
        も, この関数で決める

        Parameters
        ----------
        problem: str
            問題の識別子
        attached: Optional[Attached]
            問題の付いたテーマと問い. まだ付いていなければ None
        method: Optional[str]
            評価の測り方. 評価が無ければ None
        source: Source
            答えの元にするもの
        asked: Asked
            書きかけの問い方と線
        reuse: bool = False
            覚えている結果があれば, 測る API を呼ばずに答えだけを求め直すか.
            開いている画面で, 線や問い方だけを直したときに使う
        wait: bool = True
            前に時間内に測り終わらなかったものを, もう一度待つか

        Returns
        ----------
        standing: Standing
            測った結果, 選べる答え, 根拠と, 前の答えのままでよいか
        """
        measured = evidence = None
        attached = await self.counted(attached)
        used = used_evaluation(*attached) if attached else None
        pair = await self.sides.pair(attached, source)
        match = await self.trials.match(attached, source)
        if attached is not None and match is not None:
            measured = await self.trials.read(attached, match, asked)
            if measured.reply is not None:
                evidence = trial_evidence(measured, problem)
        elif pair is not None:
            measured = await self.sides.read(pair, used)
            if measured.reply is not None:
                evidence = sided_evidence(measured, problem)
        elif (
            attached is not None
            and source.result is not None
            and is_measured(attached, source)
        ):
            async with self.locks[problem]:
                measured = await self.read_all(
                    problem, attached, source, asked, reuse, wait
                )
            if measured.reply is not None:
                evidence = measured_evidence(
                    measured.reply,
                    evaluation_rows(attached, source.origin(problem)),
                    problem,
                )
        if measured is not None and measured.trials is not None:
            choices = trial_choices(source, method, measured, asked)
        elif measured is not None and measured.sides is not None:
            choices = sided_choices(source, method, measured, asked.kind)
        else:
            choices = decide(
                source,
                method,
                measured,
                asked.kind,
                attached is not None
                and is_first(attached[0].theme, attached[1]),
                data_unit(used.data if used else None),
            )
        left = (
            await run_in_threadpool(self.store.left_records, attached)
            if attached is not None
            else []
        )
        unit = data_unit(used.data if used else None)
        limit = left_words(LEFT_LIMIT, left, unit)
        notes = added_notes(used.added if used and evidence else [])
        told = added_notes(
            [*used.added, *(item.added for item in used.dropped)]
            if used
            else []
        )
        reply = measured.reply if measured and evidence else None
        plain = plain_words(measured.reply if measured else None, asked)
        looked = looked_limits(used, evidence is not None, plain)
        standing = Standing(
            measured,
            choices,
            evidence,
            await self.holds(attached, source, asked, measured, evidence),
            is_unchecked(source, measured, asked),
            looked=[
                *looked,
                *chosen_limits(reply, "" if looked else plain),
                *notes,
                *([limit] if limit else []),
            ],
            left=left_words(LEFT_ADDED, left, unit),
            gone=[note for note in told if note not in notes],
        )

        return standing

    async def counted(
        self, attached: Optional[Attached]
    ) -> Optional[Attached]:
        """
        行を足して測り直した回数を, 今の評価で測るときにも引き継ぐ関数

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い. まだ付いていなければ None

        Returns
        ----------
        counted: Optional[Attached]
            今の評価の記録より回数が多ければ, 評価だけを ThemeStore.looked_with の値に替
            えたテーマと問い (ファイルには書かない). ほかはそのまま
        """
        if attached is None or attached[0].theme is None:
            return attached
        (stored, question), theme = attached, attached[0].theme
        used = used_evaluation(stored, question)
        if used is None:
            return attached
        renewed = await run_in_threadpool(
            self.store.looked_with, theme, question, used
        )
        if len(renewed.dropped) <= len(used.dropped):
            return attached
        evaluations = [
            renewed if item.id == used.id else item
            for item in theme.evaluations
        ]
        moved = theme.model_copy(update={"evaluations": evaluations})
        counted = (stored._replace(theme=moved), question)

        return counted

    async def look_saved(
        self, stored: StoredTheme, question: Question, wait: bool
    ) -> tuple[Source, Standing]:
        """
        テーマに書いてある問いについて, 今の結果から言えることを決める関数

        Parameters
        ----------
        stored: StoredTheme
            問いのあるテーマ
        question: Question
            テーマの中の, 問題の付いた問い
        wait: bool
            前に時間内に測り終わらなかったものを, もう一度待つか

        Returns
        ----------
        found: tuple[Source, Standing]
            答えの元にするものと, look の値

        Raises
        ----------
        StageError
            問題の設定か推論の段階が答えない場合
        """
        problem, used = (
            str(question.problem),
            used_evaluation(stored, question),
        )
        source = await read_used(
            self.problems, problem, (stored, question), used
        )
        standing = await self.look(
            problem,
            (stored, question),
            used.method if used else None,
            source,
            Asked(question.kind, question.line, question.margin),
            wait=wait,
        )

        return source, standing


def changed_text(measured: Optional[Measured], seen: bool) -> str:
    """
    人が見ていた測った結果と, 今測ったものが違うときの文を返す関数

    Parameters
    ----------
    measured: Optional[Measured]
        今の測った結果. 測らない問いでは None
    seen: bool
        人が, 測った結果を見ていたか

    Returns
    ----------
    sentence: str
        起きたことと, 次にすること
    """
    if measured is not None and measured.trials is not None:
        return CHANGED_TRIALS
    if measured is not None and measured.sides is not None:
        return CHANGED_SIDES
    if measured is not None and measured.reply is None:
        reasons = split_sentences(measured.reason or "")
        return UNCONFIRMED_ROWS.format("".join(reasons[:1]))
    sentence = CHANGED_ROWS if seen or measured is None else UNSEEN_ROWS

    return sentence


def check_measured(measured: Optional[Measured], seen: Optional[str]) -> None:
    """
    人が見ていた測った結果から, 替わっていないかを確かめる関数

    Parameters
    ----------
    measured: Optional[Measured]
        今の測った結果. 測らない問いでは None
    seen: Optional[str]
        人が見ていた測った結果の番号. 見ていなければ None

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        違う結果になっていれば 409
    """
    if seen != (measured.number() if measured else None):
        raise ThemeError(409, changed_text(measured, seen is not None))


def check_answer(
    standing: Standing, kind: str, conclusion: ConclusionBase
) -> None:
    """
    答えを, 今の結果から確定してよいかを確かめる関数

    Parameters
    ----------
    standing: Standing
        今の結果から言えること (Measures.look の値)
    kind: str
        問い方
    conclusion: ConclusionBase
        確定する答え

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        まだ言い切れない場合と, 選べない答えの場合は 400, 根拠に入っている
        測った結果が, 今測ったものと違う場合は 409
    """
    check_decided(standing.choices, kind, conclusion.verdict)
    evidence = conclusion.evidence
    if not has_measured(evidence, standing.evidence):
        seen = is_answered(evidence)
        raise ThemeError(409, changed_text(standing.measured, seen))


def other_rows_text(
    source: Source, standing: Standing, conclusion: ConclusionBase
) -> str:
    """
    前に確定した答えの測った結果が, 今測ったものと違う理由の文を返す関数

    Parameters
    ----------
    source: Source
        答えの元にするもの
    standing: Standing
        今の結果から言えること (Measures.look の値)
    conclusion: ConclusionBase
        前に確定した答え

    Returns
    ----------
    reason: str
        起きたこと. 時間を置けば測れるかもしれないときは, 次にすることまで
    """
    measured = standing.measured
    reason = OTHER_ROWS
    if source.result is None:
        gone = NO_LENT if source.missing else LOST_RESULT
        reason = UNCHECKED_ROWS.format(gone)
    elif measured is None:
        reason = UNSET_ROWS
    elif measured.trials is not None and measured.reply is None:
        reason = LOST_TRIALS
    elif measured.trials is not None:
        seen = is_answered(conclusion.evidence)
        reason = OTHER_TRIALS if seen else LATER_TRIALS
    elif measured.sides is not None:
        reason = OTHER_SIDES if measured.reply else LOST_SIDES
    elif measured.reply is None:
        reason = UNCHECKED_ROWS.format(measured.reason or "")
    elif not is_answered(conclusion.evidence):
        reason = FIRST_ROWS
    elif reasons := gap_reasons(measured.reply):
        reason = ALONE_ROWS_NOW.format("".join(reasons))

    return reason


def check_kept(source: Source, standing: Standing, question: Question) -> None:
    """
    最後に確定した答えを「このままでよい」としてよいかを確かめる関数

    確定するときと同じ確認に通し, 測って答えた問いでは, 答えの文が今の線でも
    合うかまで確かめる

    Parameters
    ----------
    source: Source
        答えの元にするもの
    standing: Standing
        今の結果から言えること (Measures.look の値)
    question: Question
        答えを確定した問い

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        このままにできなければ 409
    """
    latest, measured = question.latest(), standing.measured
    if latest is None:
        return
    # 見直す画面でも確定できない理由 (確定できるなら None)
    undecided = undecided_of(standing.choices, question.kind)
    reason = None
    if source.renewed:
        reason = NEW_RESULT if source.lent is None else OTHER_PICK
    elif not has_measured(latest.evidence, standing.evidence, ("text",)):
        if measured is not None and measured.passing:
            reasons = split_sentences(measured.reason or "")
            raise ThemeError(409, KEEP_LATER.format("".join(reasons[:1])))
        reason = other_rows_text(source, standing, latest)
    elif source.result is None:
        # 推論の結果が消えた後は, 確かめ直す元が無い. 測って答えたのでなければ,
        # 答えと食い違うものも無い
        return
    elif undecided is not None:
        reason = f"{undecided['reason']}{undecided['next']}"
    else:
        try:
            check_decided(standing.choices, question.kind, latest.verdict)
        except ThemeError as error:
            reason = error.detail
        if reason is None and measured is not None and not standing.keeps:
            reason = OTHER_ANSWER
    if reason is not None:
        step = KEEP_NOTHING if undecided is None else KEEP_UNDECIDED
        raise ThemeError(409, reason + step)
