"""
問題の設定の答えと推論の結果から, 答えを確定する画面の下書きを作るモジュール

使う人が白紙から書かずに済むように, 分かることは全て先に入れておく. 下書きは
保存しない. 画面が開くたびに作り, 使う人が直して確定したものだけを残す
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple, Optional

from ml_quest import METRIC_NAMES, decision_threshold
from ml_quest.check import GENERATE_KINDS
from pydantic import ValidationError

from ml_studio.stages import dicts, number, run_api_path, text
from ml_studio.theme_records import MAX_TEXT_CHARS, EvaluationInput
from ml_studio.theme_units import ROWS, loader_unit, worded

# 後ろの時期で確かめる分け方 (同じ評価でも, 測るデータが時間とともに進む)
TIME_SPLITS = ("time", "group_time")

# 測る項目が問題の設定から決まらないときの, 仮の項目
EYE_METRIC = {"name": "人の目で見た良さ", "better": "higher"}

# 答えの下書きと, 言い切れない理由に使う, 推論の結果の理由の文の数 (残りは根拠の
# 説明と, 推論の結果の画面で読める)
REASON_SENTENCES = 2

# 比べる相手に選んだのに比べていないことを言う文の終わり (限界の下書きに使う)
UNTESTED_ENDING = "とは比べていません。"

# 目指すことの下書きの, 良い向きごとの言い方 (目指す値が無いときと, あるとき).
# 良い向きに答えていなければ, 上げるか下げるかを決めつけない
GOAL_VERBS = {
    "higher": ("上げる", "まで上げる"),
    "lower": ("下げる", "まで下げる"),
}
UNKNOWN_VERBS = ("良くする", "にする")

# 評価に使う行で測れる項目の, 選ぶときの説明と良い向き (名前は ML-Inference の
# FORM_METRICS のもの)
METRIC_CHOICES = {
    "accuracy": ("当たった割合", "higher"),
    "loss": ("予測した確率の外れの大きさ", "lower"),
    "precision": ("当たりと予測した中の、本当の当たりの割合", "higher"),
    "recall": ("本当の当たりの中の、見つけられた割合", "higher"),
    "mae": ("外れの大きさの平均", "lower"),
    "rmse": ("大きな外れを重く見た平均", "lower"),
    "cer": ("文字の誤りの割合", "lower"),
    "iou": ("塗り分けた所と正解の領域との重なりの割合", "higher"),
}

# loss を選んだときに添える文 (いつも同じ答えを返すやり方には, 確率が無い) と,
# recall を選んだときに添える文
LOSS_NOTE = (
    "loss では、今のやり方と簡単なやり方を同じ行で測れないので、答えは良くても"
    "「条件付き」までになります。前のモデルとは比べられます。"
)
RECALL_NOTE = (
    "recall は常に「当たり」を返すだけで満点になるので、この項目だけで測ると、"
    "答えは良くても「条件付き」までになります。"
)
METRIC_NOTES = {"loss": LOSS_NOTE, "recall": RECALL_NOTE}

# 画像を塗り分けるモデルで測れる項目. 1 つのクラスだけを見るので, どのクラスで測る
# かも評価に書く
CLASS_METRICS = ("iou",)

# 当たりと答える行を損得で決める問題で, 測る項目の下書きにするものと, 選んだとき
# に添える文. 常に多い方の答えを返すやり方は accuracy が高いので, 損得で決めた答え
# は, 役に立つモデルでも accuracy では負けやすい
GAIN_METRIC = "precision"
GAIN_ACCURACY_NOTE = (
    "この問題は「{positive}」と答える行を損得で決めるので、accuracy は低く出る"
    "のが普通です。この項目だけでは、使ってよいかを決められません。"
)
GAIN_LINE_NOTE = (
    "この問題の損得では、precision が {value:.3g}（{percent:.3g}%）を超えると、"
    "行動 1 件あたりで得が出ます。"
)

# 1 件に 1 つの正解が無い推論の結果に付く節. あれば, 評価に使う行で測れない
SPECIAL_SECTIONS = (
    "ranking",
    "grouping",
    "uplift",
    "price",
    "demand",
    "search",
)


# 問題の設定の答え (問いの識別子から値) と, 受け渡しの値. 段に分けた問題では,
# 最終の答えを決める最後の段の受け渡し
class Settings(NamedTuple):
    name: str
    answers: dict[str, Any]
    handoff: dict[str, Any]


def mapping(value: Any) -> dict[str, Any]:
    """
    辞書だけを通す関数

    Parameters
    ----------
    value: Any
        調べる値

    Returns
    ----------
    result: dict[str, Any]
        辞書ならその値, でなければ空
    """
    result = value if isinstance(value, dict) else {}

    return result


def read_settings(view: Mapping[str, Any]) -> Settings:
    """
    問題の設定の段階の応答から, 下書きに使う値を取り出す関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答

    Returns
    ----------
    settings: Settings
        名前, 問いの答え, 受け渡しの値
    """
    answers = {
        item["id"]: item.get("value")
        for item in dicts(view.get("questions"))
        if isinstance(item.get("id"), str)
    }
    parts = dicts(view.get("parts"))
    handoff = parts[-1].get("handoff") if parts else view.get("handoff")
    settings = Settings(
        text(view.get("name")) or "", answers, mapping(handoff)
    )

    return settings


def first_line(value: Any) -> Optional[str]:
    """
    文の最初の行を, 終わりの句点と疑問符を除いて返す関数

    別の文の中につなげて使うため

    Parameters
    ----------
    value: Any
        問いの答え

    Returns
    ----------
    line: Optional[str]
        最初の行. 文でないか空なら None
    """
    lines = (text(value) or "").strip().splitlines()
    line = lines[0].strip().rstrip("。.？?") if lines else ""

    return line or None


def number_text(value: float) -> str:
    """
    数を画面に出す形にする関数

    Parameters
    ----------
    value: float
        数

    Returns
    ----------
    shown: str
        整数は 3 桁ごとに , を入れた形, ほかはそのままの形
    """
    whole = float(value).is_integer()
    shown = f"{int(value):,}" if whole else str(value)

    return shown


def goal_draft(settings: Settings) -> str:
    """
    目指すことの下書きを作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定

    Returns
    ----------
    goal: str
        課題の数字を目指す値まで変えること. 数字を答えていない問題では,
        困っていること (作りたいもの, 知りたいこと) の最初の行
    """
    answers = settings.answers
    name = first_line(answers.get("issue.kpi.name"))
    if name is None:
        return first_line(answers.get("issue.pain")) or settings.name
    better = text(answers.get("issue.kpi.better")) or ""
    verb, reach = GOAL_VERBS.get(better, UNKNOWN_VERBS)
    target = number(answers.get("issue.kpi.target"))
    if target is None:
        return f"{name}を{verb}"
    unit = first_line(answers.get("issue.kpi.unit"))
    amount = number_text(target) + (f" {unit}" if unit else "")
    goal = f"{name}を {amount}{reach}"

    return goal


def question_draft(settings: Settings) -> dict[str, Any]:
    """
    問題が答えようとしている問いの下書きを作る関数

    問い方を替えたときに問いの文も合うように, 文は問い方ごとに作る

    Parameters
    ----------
    settings: Settings
        問題の設定

    Returns
    ----------
    question: dict[str, Any]
        kind (問い方) と texts (問い方ごとの問いの文). 知るための課題と
        グループ分けは「どうなっているか」, ほかは「使ってよいか」
    """
    answers = settings.answers
    what = first_line(answers.get("action.what"))
    aim = f"{what}を決めるのに" if what else f"「{settings.name}」に"
    kind, known = "usable", f"{aim}、作ったモデルはどこまで役に立つか"
    if answers.get("ml.use") is False:
        kind, known = "describe", f"{aim}、機械学習は必要か"
    elif answers.get("issue.kind") == "learn" or settings.handoff.get("group"):
        pain = first_line(answers.get("issue.pain"))
        kind, known = "describe", pain or settings.name
    question = {
        "kind": kind,
        "texts": {
            "usable": f"{aim}、作ったモデルを使ってよいか",
            "choose": f"{aim}、どれを使うか",
            "describe": known,
        },
    }

    return question


def is_unmeasured(handoff: Mapping[str, Any]) -> bool:
    """
    正解の無い生成 (画像か表を作る役割) の問題かを返す関数

    学習の指標があっても, 作ったものの良し悪しは表さない

    Parameters
    ----------
    handoff: Mapping[str, Any]
        受け渡しの値

    Returns
    ----------
    unmeasured: bool
        画像か表の生成なら True
    """
    part = mapping(handoff.get("part"))
    unmeasured = (
        part.get("role") == "generate"
        and part.get("target_kind") in GENERATE_KINDS
    )

    return unmeasured


def evaluation_draft(settings: Settings, eyed: bool = False) -> dict[str, Any]:
    """
    問題の設定から, 評価の下書きを作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定
    eyed: bool = False
        作ったものを人が見比べて答えられる問題か

    Returns
    ----------
    evaluation: dict[str, Any]
        EvaluationInput の項目. 学習の指標と問題のデータで測る. 指標を
        選ばない問題は, 課題の数字か人の目で見る評価にする. 正解の無い
        生成は, 指標があっても人の目で見る評価にする. 見比べて答えられる
        問題では, 課題の数字も使わない (見比べて分かるのは作ったものの良さ
        で, 課題の数字ではない)
    """
    answers, handoff = settings.answers, settings.handoff
    training = mapping(handoff.get("training"))
    other = mapping(training.get("other"))
    data = mapping(handoff.get("data"))
    source = mapping(data.get("source"))
    name = text(other.get("name")) or text(training.get("metric"))
    if is_unmeasured(handoff):
        name = None
    better = text(other.get("better")) or (
        "higher" if training.get("mode") == "max" else "lower"
    )
    kpi = first_line(answers.get("issue.kpi.name"))
    method = "human"
    if name and text(source.get("source")):
        method = "moving" if data.get("split") in TIME_SPLITS else "fixed"
    if name:
        metric = {"name": name, "better": better}
    elif kpi and not eyed:
        better = text(answers.get("issue.kpi.better")) or "lower"
        metric = {"name": kpi, "better": better}
    else:
        metric = dict(EYE_METRIC)
    content = {
        "name": f"「{settings.name}」の評価",
        "metric": metric,
        "method": method,
        "data": {
            "source": source.get("source"),
            "loader": source.get("loader"),
            "options": source.get("options"),
        },
    }
    # 評価の形にできないデータの場所 (無い, 文字でないなど) は入れない
    try:
        checked = EvaluationInput.model_validate(content)
    except ValidationError:
        checked = EvaluationInput.model_validate(
            {**content, "method": "human", "data": None}
        )
    evaluation = checked.model_dump(mode="json")

    return evaluation


def gain_decision(
    settings: Settings, detail: Mapping[str, Any]
) -> Optional[dict[str, Any]]:
    """
    評価に使う行でも, 当たりと答える行を損得で決めて測る問題の, 決め方を返す関数

    ML-Provide の decision_rule と同じ条件で見る. 損得に直すところが無く, 当たり
    のクラスが推論パッケージにあることは, 推論の段階が同じ型で決められたことで
    分かる

    Parameters
    ----------
    settings: Settings
        問題の設定
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答

    Returns
    ----------
    decision: Optional[dict[str, Any]]
        問題の設定の意思決定. 損得で決めて測らない問題なら None
    """
    # PyTorch を読むので, 使うときに読む
    from ml_provide.decided import DECIDED_TYPES

    asked = mapping(mapping(settings.handoff.get("inference")).get("decision"))
    used = mapping(mapping(detail.get("decision")).get("decision"))
    # 効果が確率の差なら, 当たりの確率だけでは行動するかが決まらない
    same = all(
        rule.get("type") in DECIDED_TYPES
        and rule.get("effect_kind") != "uplift"
        for rule in (asked, used)
    )
    decision = asked if same and asked.get("positive") is not None else None

    return decision


def gain_notes(
    decision: Mapping[str, Any], unit: str = ROWS
) -> dict[str, str]:
    """
    損得で決めて測る問題で, 測る項目を選んだときに添える文を作る関数

    Parameters
    ----------
    decision: Mapping[str, Any]
        gain_decision の値
    unit: str = ROWS
        データの数え方

    Returns
    ----------
    notes: dict[str, str]
        項目の名前から文. precision の文は, 損得が列の名前で境が 1 つに決まらない
        か, どの行も得にならなければ入れない
    """
    notes = {
        "accuracy": worded(GAIN_ACCURACY_NOTE, unit).format(
            positive=decision["positive"]
        )
    }
    line = mapping(decision_threshold(dict(decision))).get("value")
    if line is not None and 0 < line < 1:
        notes[GAIN_METRIC] = GAIN_LINE_NOTE.format(
            value=line, percent=line * 100
        )

    return notes


def metric_choices(
    settings: Settings,
    detail: Mapping[str, Any],
    classes: Sequence[Mapping[str, str]] = (),
) -> list[dict[str, Any]]:
    """
    次の問いで前のモデルと同じ行で測れる, 測る項目の選択肢を作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答
    classes: Sequence[Mapping[str, str]] = ()
        画像を塗り分けるモデルが答えるクラス (theme_pairs.mask_classes の値)

    Returns
    ----------
    choices: list[dict[str, Any]]
        name, label (画面の名前と説明), better, note (選んだときに添える文),
        classes (測るクラスを選ぶ項目だけにある, 選べるクラス). 測れる項目が分からな
        ければ空
    """
    # PyTorch を読むので, 使うときに読む
    from ml_inference.measure import FORM_METRICS, POSITIVE_METRICS

    if any(detail.get(section) for section in SPECIAL_SECTIONS):
        return []
    inference = mapping(settings.handoff.get("inference"))
    positive = mapping(inference.get("decision")).get("positive")
    names = [
        name
        for name in FORM_METRICS.get(str(detail.get("output_form")), ())
        if name in METRIC_CHOICES
        and (positive is not None or name not in POSITIVE_METRICS)
    ]
    if classes:
        names = list(CLASS_METRICS)
    decision = gain_decision(settings, detail)
    source = mapping(mapping(settings.handoff.get("data")).get("source"))
    unit = loader_unit(text(source.get("loader")))
    notes = {key: worded(note, unit) for key, note in METRIC_NOTES.items()}
    if decision:
        notes |= gain_notes(decision, unit)
    choices = [
        {
            "name": name,
            "label": f"{METRIC_NAMES.get(name, name)}（{words}）",
            "better": better,
            "note": notes.get(name),
            **({"classes": list(classes)} if classes else {}),
        }
        for name in names
        for words, better in [METRIC_CHOICES[name]]
    ]

    return choices


def metric_draft(
    metric: Mapping[str, Any],
    choices: Sequence[Mapping[str, Any]],
    gains: bool = False,
) -> dict[str, Any]:
    """
    測れる項目の中から, 測る項目の下書きを選ぶ関数

    Parameters
    ----------
    metric: Mapping[str, Any]
        学習の指標から作った下書き
    choices: Sequence[Mapping[str, Any]]
        metric_choices の値
    gains: bool = False
        当たりと答える行を損得で決めて測る問題か (gain_decision の値があるか)

    Returns
    ----------
    draft: dict[str, Any]
        name と better と positive. 学習の指標が, 測れて, 全てのやり方と比べられ
        るものならそのまま使い, でなければ最初の選択肢 (分類では accuracy) にす
        る. 損得で決めて測る問題では, 線を書ける指標 (loss の他) をそのまま使い,
        でなければ GAIN_METRIC にする. 測るクラスを選ぶ項目なら, positive に 1 つ
        目のクラスを入れる
    """
    hard = {"loss"} if gains else set(METRIC_NOTES)
    names = [item["name"] for item in choices]
    kept = not choices or metric["name"] in set(names) - hard
    first = names.index(GAIN_METRIC) if gains and GAIN_METRIC in names else 0
    chosen = metric if kept else choices[first]
    classes = [
        item
        for choice in choices
        if choice["name"] == chosen["name"]
        for item in choice.get("classes", ())
    ]
    draft = {"name": chosen["name"], "better": chosen["better"]}
    if classes:
        draft["positive"] = classes[0]

    return draft


def split_sentences(value: str) -> list[str]:
    """
    文章を「。」で 1 文ずつに分ける関数

    Parameters
    ----------
    value: str
        文章

    Returns
    ----------
    sentences: list[str]
        「。」まで入れた文 (空の文は除く)
    """
    pieces = value.replace("\n", "").split("。")
    sentences = [
        f"{piece.strip()}。" for piece in pieces[:-1] if piece.strip()
    ]
    if pieces[-1].strip():
        sentences.append(pieces[-1].strip())

    return sentences


def short_reason(brief: Mapping[str, Any]) -> str:
    """
    推論の結果の理由の, 最初の文だけを返す関数

    Parameters
    ----------
    brief: Mapping[str, Any]
        推論の結果の結論

    Returns
    ----------
    reason: str
        理由の最初の REASON_SENTENCES 文. 理由が無ければ空の文字列
    """
    sentences = split_sentences(text(brief.get("reason")) or "")
    reason = "".join(sentences[:REASON_SENTENCES])

    return reason


def answer_draft(
    settings: Settings, result: Optional[Mapping[str, Any]]
) -> str:
    """
    答えの下書きを作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定
    result: Optional[Mapping[str, Any]]
        最も新しい推論の結果 (read_results の項目). 無ければ None

    Returns
    ----------
    answer: str
        推論の結果の結論と, 理由の最初の文. 機械学習を使わないと決めた問題
        は, その理由. 下書きにできるものが無ければ空の文字列
    """
    if settings.answers.get("ml.use") is False:
        reason = text(settings.answers.get("ml.reason")) or ""
        return f"必要ない。{reason}".strip()
    brief = mapping(result.get("brief")) if result else {}
    decided = text(brief.get("decided")) or ""
    answer = decided + short_reason(brief)

    return answer[:MAX_TEXT_CHARS]


def limit_drafts(detail: Mapping[str, Any]) -> list[str]:
    """
    推論の結果の注意の文から, 限界の下書きを作る関数

    Parameters
    ----------
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答

    Returns
    ----------
    limits: list[str]
        注意の文 (同じ文は 1 つにまとめる)
    """
    points = mapping(detail.get("brief")).get("points")
    heads = [
        split_sentences(point)[0]
        for point in (points if isinstance(points, list) else [])
        if isinstance(point, str) and point.strip()
    ]
    found = [head for head in heads if head.endswith(UNTESTED_ENDING)]
    # 注意の文 (notes) は, 結果の種類ごとの節 (decision など) の中にある
    for section in detail.values():
        notes = mapping(section).get("notes")
        if isinstance(notes, list):
            found.extend(
                note.strip()
                for note in notes
                if isinstance(note, str) and note.strip()
            )
    limits = [note[:MAX_TEXT_CHARS] for note in dict.fromkeys(found)]

    return limits


def time_text(value: Optional[str]) -> Optional[str]:
    """
    段階が返した時刻を, 読みやすい形にする関数

    Parameters
    ----------
    value: Optional[str]
        ISO 8601 の時刻

    Returns
    ----------
    shown: Optional[str]
        年-月-日 時:分. 時刻として読めなければ None
    """
    try:
        shown = datetime.fromisoformat(value or "").strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return None

    return shown


def evidence_draft(
    kind: str,
    identifier: str,
    problem: str,
    name: str,
    created_at: Optional[str],
    reason: Optional[str],
    path: Optional[str],
) -> dict[str, Any]:
    """
    根拠の下書きを作る関数

    Parameters
    ----------
    kind: str
        根拠の種類 (experiment か result)
    identifier: str
        実験のジョブか推論の結果の識別子
    problem: str
        元の問題の識別子
    name: str
        実験か推論パッケージの名前
    created_at: Optional[str]
        作った時刻
    reason: Optional[str]
        見た数などの説明
    path: Optional[str]
        中身を開く, 段階の中のパス

    Returns
    ----------
    evidence: dict[str, Any]
        kind, id, problem, text (問題が消えた後も読めるように, 名前と時刻と
        説明を 1 つにした文) と, 画面に出す name, created_at, path
    """
    shown = time_text(created_at)
    head = f"{name}、{shown}" if shown else name
    words = f"{head}: {reason}" if reason else head
    evidence = {
        "kind": kind,
        "id": identifier,
        "problem": problem,
        "text": words[:MAX_TEXT_CHARS],
        "name": name,
        "created_at": created_at,
        "path": path,
    }

    return evidence


def evidence_drafts(
    problem: str, result: Mapping[str, Any], job: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """
    最も新しい推論の結果と, その元の実験を根拠の下書きにする関数

    Parameters
    ----------
    problem: str
        問題の識別子
    result: Mapping[str, Any]
        最も新しい推論の結果 (read_results の項目)
    job: Mapping[str, Any]
        元の実験のジョブ (学習・評価の段階の GET /jobs/{識別子} の応答. 読め
        なければ空)

    Returns
    ----------
    evidence: list[dict[str, Any]]
        evidence_draft の値 (推論の結果, 実験の順. 元の実験が分からなければ
        推論の結果だけ)
    """
    brief = mapping(result.get("brief"))
    evidence = [
        evidence_draft(
            "result",
            result["id"],
            problem,
            text(result.get("bundle")) or result["id"],
            text(result.get("created_at")),
            text(brief.get("reason")),
            f"/results/{result['id']}",
        )
    ]
    origin = text(result.get("job"))
    if origin is not None:
        run = mapping(job.get("run"))
        evidence.append(
            evidence_draft(
                "experiment",
                origin,
                problem,
                text(run.get("name")) or origin,
                text(job.get("created_at")),
                text(mapping(result.get("experiment_verdict")).get("reason")),
                run_api_path(job.get("project_id"), job.get("run_id"))
                or f"/jobs/{origin}",
            )
        )

    return evidence
