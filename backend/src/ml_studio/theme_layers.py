"""
モデルの層ごとに測ったものを, 答えの根拠の数の表にするモジュール

知りたい情報がモデルのどの層に残っているかは, 推論の段階 (ML-Provide) が測り, 結果も
そこに残る. ML-Studio は, どの問いで何を頼んだかだけを残し (layers.json), 結果は使うた
びに読み直す

答えを確定するときは, 送られた数をそのまま信じない. 結果を読み直して表を作り, 送られた
表と同じかを確かめる. 測っていない数が, 測った数として答えに残らないようにするため
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any, Literal, NamedTuple, Optional

from ml_quest import METRIC_NAMES
from pydantic import AwareDatetime, BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageClient, StageError, is_identifier
from ml_studio.theme_drafts import mapping
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    BETTER_NAMES,
    MAX_TEXT_CHARS,
    AskedLayers,
    Better,
    Evidence,
    LayerModel,
    LayerNumber,
    LayerPick,
    LayersInput,
    LayerSource,
    Number,
    NumberRow,
    Numbers,
    Question,
    SampleRate,
    Text,
    filled,
    now_stamp,
    same_content,
)
from ml_studio.theme_reports import WIDTH_NOTE
from ml_studio.theme_store import (
    ThemeError,
    ThemeStore,
    get_question,
    open_theme,
)

LOGGER = logging.getLogger(__name__)

# 推論の段階の, 層ごとに測る API の頭
LAYERS_PATH = "/layer-measurements"

# 測り始める呼び出しに許す秒数. 推論の段階は, 同じ測定かを見分けるために, 始める前に
# 評価のデータの中身を全て読む
START_SECONDS = 300.0

# 結果を読む呼び出しに許す秒数. 起動してから初めて読む結果では, 推論の段階が層どうしを
# 比べる計算に数秒かかる
READ_SECONDS = 30.0

# 推論の段階が返す, 測っている様子のうち, まだ終わっていないもの
RUNNING = frozenset({"waiting", "gathering", "reading", "stopping"})

# 推論の段階の様子のほかに ML-Studio が付ける様子. 結果が残っていないか壊れていて, 測り
# 直すしかないもの, 今は読めないもの (結果は残っているかもしれない)
LOST = "lost"
UNREAD = "unread"

# 画面に出す文. 順に, 段階が答えない, 測り始められない, 件数の上限が小さすぎる, 推論パッ
# ケージが無い, 結果が無い, 結果の形が違う, どの層も値を求められない, 頼んでいない測定,
# 測っている途中のものは消せない
UNREACHED = (
    "推論の段階が応答しないので、層ごとの測定の様子を読めません。少し待ってから"
    "、もう一度試してください。"
)
NOT_STARTED = (
    "推論の段階が応答しないので、層ごとに測り始められません。少し待ってから、"
    "もう一度試してください。"
)
TOO_FEW = (
    "この設定では、層ごとに測れません。測る件数の上限を大きくしてから、もう一度"
    "試してください。"
)
LOST_BUNDLE = (
    "測る推論パッケージが見つかりません。推論パッケージを選び直してください。"
)
LOST_RESULT = "層ごとに測った結果が残っていません。もう一度測ってください。"
BROKEN_RESULT = "層ごとに測った結果を読めません。もう一度測ってください。"
VALUELESS = (
    "どの層でも {metric} を求められなかったので、答えの根拠にできません。測る項目"
    "か、読み取る答えの列を替えて、もう一度測ってください。"
)
MISSING_LAYERS = "この測定は、この問いにありません。"
RUNNING_LAYERS = "測っている途中です。先に止めてください。"

# 測れなかった理由を, 推論の段階が返さないときの文
UNMEASURED = "設定を確かめて、もう一度測ってください。"

# 測った表のある答えを断る文. 順に, この問いで頼んでいない, 測り終えていない, 途中で止め
# た, 測れなかった (理由の文が続く), 今の結果と違う
UNASKED = (
    "層ごとに測った数の表の元の測定が、この問いにありません。その表を答えから外し"
    "、この問いで測ってから付け直してください。"
)
UNFINISHED = (
    "層ごとの測定がまだ終わっていません。測り終えてから、もう一度確定してくださ"
    "い。"
)
HALTED = (
    "層ごとの測定が途中で止まっています。もう一度測って、その表を付けてから確定し"
    "てください。"
)
FAILED = "層ごとに測れなかったので、その表を答えの根拠にできません。{reason}"
CHANGED = (
    "層ごとに測った数の表が、今残っている結果と違います。今の表を付け直してから、"
    "もう一度確定してください。"
)

# 測った後に推論パッケージが作り直されているか, もう無いことの知らせ (答えの限界に残る)
REBUILT = (
    "測った後に、推論パッケージ「{title}」が作り直されました。表の数は、作り直す"
    "前のモデルのものです。"
)
GONE = (
    "測った推論パッケージ「{title}」は、測った後に消されたか、読めなくなっていまし"
    "た。同じモデルでは確かめ直せません。"
)

# 「中身を見ない答え」より良ければ, 当てたい答えの手がかりが層にあると言える項目. recall
# と precision は, 中身に関わらず同じ答えを返すだけでも 1 や 0 になるか, 値を求められない
# ので, 手がかりがあるかも, 学習で身に付いたものかも言わない. ここに無い項目では言わない.
# 画面も同じ決まりで文を出すので, 測定の API の応答にも入れる (Layers.look)
CLUE_METRICS = ("accuracy", "loss", "mae", "rmse")

# 表の題と, 比べる相手の表の行の名前
TITLE = "層ごとに「{target}」を読み取ったときの {metric}（{better}）"
BASELINE_TITLE = "層の値と比べる相手の {metric}（{better}）"
BLIND_NAME = "中身を見ない答え"
UNTRAINED_NAME = "{title}（重みが乱数）"

# 値の無い層の名前を並べる数. 多いモデルでも, 表の「どうやって測ったか」が長くならない
# ようにする
MAX_LEFT_NAMES = 5

# 表の「どうやって測ったか」. 順に, 測り方, 手がかりがあるかを言えない項目, 当てたいクラ
# ス, まとまり, 値の無い層
HOW = (
    "モデルの層ごとに、その層の出力から「{target}」を当てる簡単なモデル（線形）を"
    "作って測りました。評価のデータをいくつかの組に分け、1 組ずつ外して作り、外し"
    "た組で値を求めています。分け方は、どの層でも同じです。"
)
HOW_CLUELESS = (
    "{metric} だけでは、その層に「{target}」の手がかりがあるかも、学習で身に付いた"
    "ものかも分かりません。{others} のうち、当てたい答えに合う項目でも測って確かめ"
    "てください。"
)
HOW_POSITIVE = "「{target}」が「{positive}」のものを、当てたいものとしました。"
HOW_GROUP = "「{group}」が同じものは、同じ組に入れました。"
HOW_LEFT = "値を求められなかった層は、入れていません（{names}）。"
LEFT_MORE = "{names} など {count} 個"

# 比べる相手の表の「どうやって測ったか」. 順に, 中身を見ない答え, 重みが乱数の層. それぞ
# れ, 何の値かの文と, その値から言えることの文 (CLUE_METRICS の項目だけで言う)
HOW_BLIND = (
    "「{name}」は、モデルを使わずに、いつも同じ答えを返したときの値です。"
)
BLIND_CLUE = (
    "層の値がこれより良くなければ、その層から「{target}」を読み取れたとは言えま"
    "せん。"
)
HOW_UNTRAINED = (
    "「重みが乱数」の行は、同じ形で、まだ何も学習していないモデルの層の値です"
    "。"
)
UNTRAINED_CLUE = (
    "同じ層の値がこれより良くなければ、学習で身に付いたものとは言えません。"
)
NO_CLUE = "{metric} では、これらの値は、層の良し悪しを決める基準になりません。"


# 推論の段階の応答のうち, 表を作るのに使う項目. 後から項目が足されても読めるように, 知
# らない項目は無視する
class ReplySubject(BaseModel):
    kind: Literal["public", "bundle"]
    name: Optional[str] = None
    revision: Optional[str] = None
    bundle_id: Optional[str] = None
    title: Optional[str] = None


class ReplyReading(BaseModel):
    target: Text
    positive: Optional[str] = None
    group_column: Optional[str] = None


class ReplyMetric(BaseModel):
    name: Text
    better: Better


class ReplyValue(BaseModel):
    value: Optional[Number] = None
    low: Optional[Number] = None
    high: Optional[Number] = None
    count: Optional[int] = None


class ReplyLine(BaseModel):
    title: Text
    metrics: list[ReplyValue] = Field(min_length=1)


class ReplyLayer(ReplyLine):
    name: str
    node: Optional[str] = None
    layer: Optional[LayerNumber] = None


class ReplyResult(BaseModel):
    subject: ReplySubject
    reading: ReplyReading
    measured_at: AwareDatetime
    unit: Text
    metric: ReplyMetric
    layers: list[ReplyLayer] = Field(min_length=1)
    untrained: Optional[list[ReplyLine]] = None
    blind: list[ReplyValue] = Field(min_length=1)
    best: Optional[str] = None
    even: list[str] = []
    notes: list[str] = []
    commit: Optional[str] = None
    data_kind: Optional[Literal["audio", "image", "text"]] = None
    rate: Optional[SampleRate] = None
    rebuilt: Optional[bool] = None


class Found(NamedTuple):
    """
    頼んだ測定の, 今の様子

    Attributes
    ----------
    state: str
        推論の段階の様子 (waiting, gathering, reading, stopping, done, stopped,
        failed) か, LOST か UNREAD
    reason: Optional[str]
        使えない理由と, 次にすること (画面の文. 使えるか, 測っている途中なら None)
    view: dict[str, Any]
        推論の段階の応答 (読めなければ空)
    tables: list[Numbers]
        一番良い層を選んだ, 答えの根拠にする表 (使えなければ空)
    choices: list[LayerPick]
        答えに選べる層
    """

    state: str
    reason: Optional[str] = None
    view: Mapping[str, Any] = {}
    tables: Sequence[Numbers] = ()
    choices: Sequence[LayerPick] = ()


def cut(sentence: str) -> str:
    """
    記録に残せる字数に収まるように, 長すぎる文の後ろを切る関数

    Parameters
    ----------
    sentence: str
        文

    Returns
    ----------
    kept: str
        MAX_TEXT_CHARS 字までの文 (切ったときは, 終わりを「…」にする)
    """
    kept = sentence.strip()
    if len(kept) > MAX_TEXT_CHARS:
        kept = kept[: MAX_TEXT_CHARS - 1] + "…"

    return kept


def number_row(name: str, found: ReplyValue) -> Optional[NumberRow]:
    """
    測った 1 つの値を, 数の表の行にする関数

    Parameters
    ----------
    name: str
        行の名前
    found: ReplyValue
        測った値

    Returns
    ----------
    row: Optional[NumberRow]
        行. 値を求められなければ None
    """
    if found.value is None:
        return None
    ranged = found.low is not None and found.high is not None
    row = NumberRow(
        name=name,
        value=found.value,
        low=found.low if ranged else None,
        high=found.high if ranged else None,
        count=found.count or None,
    )

    return row


def width_note(rows: Sequence[Optional[NumberRow]]) -> str:
    """
    表の幅が何の幅かの文を返す関数

    Parameters
    ----------
    rows: Sequence[Optional[NumberRow]]
        表の行 (値を求められなければ None)

    Returns
    ----------
    note: str
        幅の決め方の文. 幅のある行が無ければ空
    """
    ranged = any(row is not None and row.low is not None for row in rows)
    note = WIDTH_NOTE if ranged else ""

    return note


def layer_choices(result: ReplyResult) -> list[LayerPick]:
    """
    答えに選べる層を返す関数

    Parameters
    ----------
    result: ReplyResult
        測った結果

    Returns
    ----------
    choices: list[LayerPick]
        値を求められた層 (入力に近い順)
    """
    choices = [
        LayerPick(name=layer.title, node=layer.node, layer=layer.layer)
        for layer in result.layers
        if layer.metrics[0].value is not None
    ]

    return choices


def measured_model(result: ReplyResult) -> LayerModel:
    """
    測ったモデルを, 記録に残す形にする関数

    Parameters
    ----------
    result: ReplyResult
        測った結果

    Returns
    ----------
    model: LayerModel
        公開のモデルの名前と版と変更の番号と, 渡したデータの種類と, 音声なら受け取る
        周波数か, 推論パッケージの識別子と名前
    """
    subject = result.subject
    if subject.kind == "bundle":
        return LayerModel(bundle=subject.bundle_id, title=subject.title)
    model = LayerModel(
        kind=result.data_kind,
        rate=result.rate,
        name=subject.name,
        revision=subject.revision,
        commit=result.commit,
    )

    return model


def layer_tables(
    key: str,
    asked: LayersInput,
    result: ReplyResult,
    pick: Optional[LayerPick] = None,
) -> list[Numbers]:
    """
    層ごとに測った結果を, 答えの根拠にする数の表にする関数

    Parameters
    ----------
    key: str
        推論の段階の結果の番号
    asked: LayersInput
        頼んだ内容 (推論の段階は, 評価のデータの場所を返さない)
    result: ReplyResult
        測った結果
    pick: Optional[LayerPick] = None
        使う人が選んだ層. None なら一番良い層

    Returns
    ----------
    tables: list[Numbers]
        層ごとの値の表と, 比べる相手 (中身を見ない答えと, 重みが乱数の同じモデルの層) の
        値の表. どの層でも値を求められなければ空

    Raises
    ----------
    ValueError
        同じ呼び名の層があるか, 一番良い層が, 値のある層の並びに無い場合
    """
    titles = {layer.name: layer.title for layer in result.layers}
    if len(set(titles.values())) < len(result.layers):
        # 選んだ層を呼び名で見分けるので, 同じ呼び名があると別の層を残してしまう
        raise ValueError(BROKEN_RESULT)
    choices = {choice.name: choice for choice in layer_choices(result)}
    if not choices:
        return []
    best = titles.get(result.best or "")
    if best not in choices or not titles.keys() >= {*result.even}:
        raise ValueError(BROKEN_RESULT)
    target = result.reading.target
    words = {
        "target": target,
        "metric": METRIC_NAMES.get(result.metric.name, result.metric.name),
        "better": BETTER_NAMES[result.metric.better],
    }
    model = measured_model(result)
    notes = [*result.notes]
    if model.bundle is not None and result.rebuilt is not False:
        changed = REBUILT if result.rebuilt else GONE
        notes.append(changed.format(title=model.title or model.bundle))
    source = LayerSource(
        id=key,
        model=model,
        data=asked.data,
        target=target,
        best=best,
        even=[titles[name] for name in result.even],
        layer=pick or choices[best],
        notes=[note for note in map(cut, dict.fromkeys(notes)) if note],
    )

    # 2 つの表に同じ, 数え方と測った日
    shared: dict[str, Any] = {
        "origin": "layers",
        "counted": result.unit,
        "measured_on": result.measured_at.date().isoformat(),
    }

    # 層ごとの値. 長い名前のせいで後ろが切られても残るように, 幅と, 値から言えないこと
    # を先に書く
    telling = result.metric.name in CLUE_METRICS
    rows = [
        number_row(layer.title, layer.metrics[0]) for layer in result.layers
    ]
    how = [HOW.format(target=target), width_note(rows)]
    if not telling:
        others = "、".join(METRIC_NAMES[name] for name in CLUE_METRICS)
        how.append(HOW_CLUELESS.format(**words, others=others))
    if result.reading.positive is not None:
        how.append(
            HOW_POSITIVE.format(
                target=target, positive=result.reading.positive
            )
        )
    if result.reading.group_column is not None:
        how.append(HOW_GROUP.format(group=result.reading.group_column))
    left = [
        layer.title
        for layer, row in zip(result.layers, rows, strict=True)
        if row is None
    ]
    if left:
        names = "、".join(left[:MAX_LEFT_NAMES])
        if len(left) > MAX_LEFT_NAMES:
            names = LEFT_MORE.format(names=names, count=len(left))
        how.append(HOW_LEFT.format(names=names))
    main = Numbers(
        what=cut(TITLE.format(**words)),
        how=cut("".join(how)),
        rows=[row for row in rows if row is not None],
        source=source,
        **shared,
    )

    # 比べる相手. 層の値だけでは, 良いのか悪いのかが分からない
    blind = number_row(BLIND_NAME, result.blind[0])
    untrained = [
        number_row(UNTRAINED_NAME.format(title=line.title), line.metrics[0])
        for line in result.untrained or []
    ]
    kept = [row for row in (blind, *untrained) if row is not None]
    if not kept:
        return [main]
    # 値を求められず, 表に行の無い相手の文は書かない
    how = [width_note(kept)]
    if blind is not None:
        how.append(HOW_BLIND.format(name=BLIND_NAME))
        how.extend([BLIND_CLUE.format(target=target)] if telling else [])
    if any(untrained):
        how.append(HOW_UNTRAINED)
        how.extend([UNTRAINED_CLUE] if telling else [])
    if not telling:
        how.append(NO_CLUE.format(**words))
    unset: dict[str, Any] = {
        "best": None,
        "even": [],
        "layer": None,
        "notes": [],
    }
    baseline = Numbers(
        what=cut(BASELINE_TITLE.format(**words)),
        how=cut("".join(how)),
        rows=kept,
        source=source.model_copy(update=unset),
        **shared,
    )

    return [main, baseline]


def read_found(item: AskedLayers, body: Any) -> Found:
    """
    推論の段階の応答から, 頼んだ測定の様子を読む関数

    Parameters
    ----------
    item: AskedLayers
        頼んだもの
    body: Any
        推論の段階の応答

    Returns
    ----------
    found: Found
        今の様子. 測り終えていれば, 答えの根拠にする表も入る
    """
    view = mapping(body)
    state = view.get("state")
    if state in RUNNING:
        return Found(str(state), None, view)
    if state == "stopped":
        return Found("stopped", None, view)
    if state == "failed":
        return Found("failed", str(view.get("error") or UNMEASURED), view)
    if state != "done":
        return Found(LOST, BROKEN_RESULT)
    try:
        result = ReplyResult.model_validate(view.get("result"))
        tables = layer_tables(item.id, item.asked, result)
        choices = layer_choices(result)
    except ValueError as error:
        # 使う人のデータが入りうるので, エラーの中身は残さない
        kind = type(error).__name__
        LOGGER.warning("層ごとに測った結果 %s を読めません: %s", item.id, kind)
        return Found(LOST, BROKEN_RESULT)
    reason = None
    if not tables:
        name = result.metric.name
        reason = VALUELESS.format(metric=METRIC_NAMES.get(name, name))
    found = Found("done", reason, view, tables, choices)

    return found


def item_view(item: AskedLayers, found: Found) -> dict[str, Any]:
    """
    頼んだ測定 1 つを, 画面に返す形にする関数

    Parameters
    ----------
    item: AskedLayers
        頼んだもの
    found: Found
        今の様子

    Returns
    ----------
    view: dict[str, Any]
        id, asked_at, asked (頼んだ内容), state, reason (Found の値), share (今の段の進
        み), left (今の段の残りの秒の見込み), result (測り終えていれば, 推論の段階が返
        した, 層の比べ方まで入った結果), tables (答えの根拠にする数の表. 層を選び直すと
        きは, 初めの表の source.layer を choices のどれかに替えて送る), choices (選べる
        層)
    """
    dumped = item.model_dump(mode="json")
    view = {
        **{key: dumped[key] for key in ("id", "asked_at", "asked")},
        "state": found.state,
        "reason": found.reason,
        "share": found.view.get("share"),
        "left": found.view.get("left"),
        "result": found.view.get("result"),
        "tables": [table.model_dump(mode="json") for table in found.tables],
        "choices": [pick.model_dump(mode="json") for pick in found.choices],
    }

    return view


def start_body(asked: LayersInput) -> dict[str, Any]:
    """
    頼んだ内容を, 推論の段階の測り始める API に送る形にする関数

    書いていない項目は送らず, 推論の段階の既定に任せる

    Parameters
    ----------
    asked: LayersInput
        頼んだ内容

    Returns
    ----------
    body: dict[str, Any]
        送る JSON. 評価は ML-Quest の形 (いつも, 決めたデータで測る)
    """
    data = asked.model_dump(mode="json", exclude={"metric", "data"})
    body = {key: value for key, value in data.items() if value is not None}
    body["model"] = {
        key: value for key, value in data["model"].items() if value is not None
    }
    body["evaluation"] = {
        "metric": asked.metric.model_dump(mode="json"),
        "guards": [],
        "method": "fixed",
        "data": asked.data.model_dump(mode="json"),
    }

    return body


def measured_groups(evidence: Sequence[Evidence]) -> dict[str, list[Numbers]]:
    """
    根拠にある, 層ごとに測った数の表を, 測定ごとにまとめる関数

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠

    Returns
    ----------
    groups: dict[str, list[Numbers]]
        推論の段階の結果の番号から, その測定の表 (根拠の順) への表
    """
    groups: dict[str, list[Numbers]] = {}
    for item in evidence:
        table = item.numbers
        if table is not None and table.source is not None:
            groups.setdefault(table.source.id, []).append(table)

    return groups


def same_tables(first: Sequence[Numbers], second: Sequence[Numbers]) -> bool:
    """
    数の表の並びが, 同じ中身かを返す関数

    Parameters
    ----------
    first: Sequence[Numbers]
        片方の表
    second: Sequence[Numbers]
        もう片方の表

    Returns
    ----------
    same: bool
        表と行の順まで同じなら True
    """
    same = same_content(
        [filled(table) for table in first], [filled(table) for table in second]
    )

    return same


def check_tables(
    item: AskedLayers, found: Found, tables: Sequence[Numbers]
) -> None:
    """
    送られた表が, 今残っている結果から作る表と同じかを確かめる関数

    Parameters
    ----------
    item: AskedLayers
        頼んだもの
    found: Found
        今の様子
    tables: Sequence[Numbers]
        送られた, この測定の表

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        測り終えていないか, 測れていないか, 結果が残っていないか, 送られた表と違う場合は
        409. 推論の段階が答えない場合は 502
    """
    if found.state == UNREAD:
        raise ThemeError(502, found.reason or UNREACHED)
    if found.state in RUNNING:
        raise ThemeError(409, UNFINISHED)
    if found.state == "stopped":
        raise ThemeError(409, HALTED)
    if found.state == "failed":
        raise ThemeError(409, FAILED.format(reason=found.reason))
    if not found.tables:
        raise ThemeError(409, found.reason or BROKEN_RESULT)
    picks = [
        table.source.layer
        for table in tables
        if table.source is not None and table.source.layer is not None
    ]
    if not picks or picks[0] not in found.choices:
        raise ThemeError(409, CHANGED)
    result = ReplyResult.model_validate(found.view["result"])
    now = layer_tables(item.id, item.asked, result, picks[0])
    if not same_tables(tables, now):
        raise ThemeError(409, CHANGED)


class Layers:
    """問いのために, モデルの層ごとに測ってもらうもの"""

    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store

    async def asked(
        self, theme_id: str, question_id: str
    ) -> list[AskedLayers]:
        """
        問いで頼んだ測定を読む関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子

        Returns
        ----------
        items: list[AskedLayers]
            頼んだ順の, 頼んだもの

        Raises
        ----------
        ThemeError
            無いテーマか問いは 404, テーマか記録を読めない場合は 409
        """
        stored = await run_in_threadpool(self.store.read, theme_id)
        get_question(open_theme(stored, None), question_id)
        items = await run_in_threadpool(self.store.read_layers, theme_id)
        items = [item for item in items if item.question == question_id]

        return items

    async def one(
        self, theme_id: str, question_id: str, key: str
    ) -> AskedLayers:
        """
        問いで頼んだ測定の 1 つを読む関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        key: str
            推論の段階の結果の番号

        Returns
        ----------
        item: AskedLayers
            頼んだもの

        Raises
        ----------
        ThemeError
            この問いで頼んでいない番号は 404. ほかは asked と同じ場合
        """
        items = await self.asked(theme_id, question_id)
        item = next((item for item in items if item.id == key), None)
        if item is None:
            raise ThemeError(404, MISSING_LAYERS)

        return item

    async def find(self, stages: StageClient, item: AskedLayers) -> Found:
        """
        頼んだ測定の今の様子を, 推論の段階から読む関数

        Parameters
        ----------
        stages: StageClient
            要求ごとの段階の API を呼ぶもの
        item: AskedLayers
            頼んだもの

        Returns
        ----------
        found: Found
            今の様子. 読めなければ, state が LOST か UNREAD になる
        """
        path = f"{LAYERS_PATH}/{item.id}"
        try:
            body = await stages.get("infer", path, timeout=READ_SECONDS)
        except StageError as error:
            if error.status == 404:
                return Found(LOST, LOST_RESULT)
            if error.status == 400:
                return Found(LOST, error.detail or BROKEN_RESULT)
            return Found(UNREAD, UNREACHED)
        found = await run_in_threadpool(read_found, item, body)

        return found

    async def look(self, theme_id: str, question_id: str) -> dict[str, Any]:
        """
        問いで頼んだ全ての測定の, 今の様子を返す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子

        Returns
        ----------
        view: dict[str, Any]
            items (頼んだ順の, item_view の値), clue_metrics (CLUE_METRICS の値.
            手がかりがあるかを言える項目の名前)

        Raises
        ----------
        ThemeError
            asked と同じ場合
        """
        items = await self.asked(theme_id, question_id)
        stages = self.problems.owner.for_request(READ_SECONDS)
        states = await asyncio.gather(
            *(self.find(stages, item) for item in items)
        )
        view = {
            "items": [*map(item_view, items, states)],
            "clue_metrics": [*CLUE_METRICS],
        }

        return view

    async def start(
        self, theme_id: str, question_id: str, asked: LayersInput
    ) -> None:
        """
        層ごとに測り始めてもらい, 頼んだことを残す関数

        同じモデルを同じ設定で前に測っていれば, 推論の段階がその結果を返すので, 測り直
        さない

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        asked: LayersInput
            頼む内容

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            推論の段階が断った場合は 400 か 404, 答えない場合は 502, 頼んだことを残せな
            い場合は 500 (測り始めたものは止める). ほかは asked と同じ場合
        """
        # 記録を読めないまま測り始めると, 頼んだことを残せない
        await self.asked(theme_id, question_id)
        stages = self.problems.owner.for_request(START_SECONDS)
        try:
            body = await stages.post(
                "infer", LAYERS_PATH, start_body(asked), timeout=START_SECONDS
            )
        except StageError as error:
            if error.status == 404:
                raise ThemeError(404, LOST_BUNDLE) from error
            if error.status in (400, 422):
                raise ThemeError(400, error.detail or TOO_FEW) from error
            raise ThemeError(502, NOT_STARTED) from error
        view = mapping(body)
        key = view.get("id")
        if not is_identifier(key):
            raise ThemeError(502, NOT_STARTED)
        item = AskedLayers(
            question=question_id,
            id=str(key),
            asked_at=now_stamp(),
            asked=asked,
        )

        def add(items: list[AskedLayers]) -> list[AskedLayers]:
            return [
                *(
                    old
                    for old in items
                    if (old.question, old.id) != (question_id, item.id)
                ),
                item,
            ]

        try:
            await run_in_threadpool(
                self.store.change_layers, theme_id, add, question_id
            )
        except ThemeError:
            # 頼んだことが残らないと, 誰も止めることも消すこともできない. 前に測ってあっ
            # たものは, ほかで使っているかもしれないので残す
            if view.get("state") != "done":
                await self.release([item.id])
            raise

    async def stop(self, theme_id: str, question_id: str, key: str) -> None:
        """
        測っている途中のものを止めてもらう関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        key: str
            推論の段階の結果の番号

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            推論の段階が答えない場合は 502. ほかは one と同じ場合
        """
        await self.one(theme_id, question_id, key)
        stages = self.problems.owner.for_request(READ_SECONDS)
        try:
            await stages.post(
                "infer", f"{LAYERS_PATH}/{key}/stop", {}, timeout=READ_SECONDS
            )
        except StageError as error:
            # 消えたか壊れたものは止めるものが無いので, 読み直した様子で伝える
            if error.status not in (400, 404):
                raise ThemeError(502, UNREACHED) from error

    async def remove(self, theme_id: str, question_id: str, key: str) -> None:
        """
        頼んだ測定を問いから外し, ほかの問いが使っていなければ結果も消す関数

        答えの根拠にした数の表は, 消さずに残る

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        key: str
            推論の段階の結果の番号

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            測っている途中なら 409, 推論の段階が答えない場合は 502 (どちらも, 問いから外
            さない). ほかは one と同じ場合
        """
        await self.one(theme_id, question_id, key)
        mine = (theme_id, question_id)
        asks = self.store.asks_layers
        if not await run_in_threadpool(asks, key, mine):
            stages = self.problems.owner.for_request(READ_SECONDS)
            try:
                await stages.delete(
                    "infer", f"{LAYERS_PATH}/{key}", timeout=READ_SECONDS
                )
            except StageError as error:
                if error.status == 409:
                    detail = error.detail or RUNNING_LAYERS
                    raise ThemeError(409, detail) from error
                # 結果がもう無ければ, 問いから外すだけでよい
                if error.status != 404:
                    raise ThemeError(502, UNREACHED) from error

        def drop(items: list[AskedLayers]) -> list[AskedLayers]:
            return [
                item
                for item in items
                if (item.question, item.id) != (question_id, key)
            ]

        await run_in_threadpool(self.store.change_layers, theme_id, drop)

    async def release(self, keys: Sequence[str]) -> None:
        """
        どの問いも使わなくなった測定を, 止めて消してもらう関数

        消せなくても, 残るのは使わない結果だけなので, 使う人の操作は止めない

        Parameters
        ----------
        keys: Sequence[str]
            問いと一緒に消した, 推論の段階の結果の番号

        Returns
        ----------
        None
        """
        stages = self.problems.owner.for_request(self.problems.seconds)
        for key in dict.fromkeys(keys):
            if await run_in_threadpool(self.store.asks_layers, key):
                continue
            path = f"{LAYERS_PATH}/{key}"
            try:
                await stages.post(
                    "infer", f"{path}/stop", {}, timeout=self.problems.seconds
                )
                await stages.delete("infer", path)
            except StageError as error:
                if error.status != 404:
                    LOGGER.warning(
                        "使わない層ごとの測定 %s を消せません (状態 %s)",
                        key,
                        error.status,
                    )

    async def keys(
        self, theme_id: str, question_id: Optional[str] = None
    ) -> list[str]:
        """
        消すテーマか問いで頼んだ測定の番号を返す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: Optional[str] = None
            問いの識別子. None なら, テーマの全ての問い

        Returns
        ----------
        keys: list[str]
            番号. 記録を読めなければ空 (テーマも問いも消せるように, 断らない)
        """
        try:
            items = await run_in_threadpool(self.store.read_layers, theme_id)
        except ThemeError:
            return []
        keys = [
            item.id for item in items if question_id in (None, item.question)
        ]

        return keys

    async def forget(self, theme_id: str, question_id: str) -> None:
        """
        消した問いで頼んだ測定を, 記録から除いて消してもらう関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            消した問いの識別子

        Returns
        ----------
        None
        """
        keys = await self.keys(theme_id, question_id)
        if not keys:
            return

        def drop(items: list[AskedLayers]) -> list[AskedLayers]:
            return [item for item in items if item.question != question_id]

        try:
            await run_in_threadpool(self.store.change_layers, theme_id, drop)
        except ThemeError as error:
            # 問いはもう消えている. 残った記録は, どの問いにも出ない
            LOGGER.warning("層ごとの測定の記録を直せません: %s", error.status)
            return
        await self.release(keys)

    async def check(
        self,
        theme_id: Optional[str],
        question: Optional[Question],
        evidence: Sequence[Evidence],
    ) -> None:
        """
        答えの根拠にする, 層ごとに測った数の表が, 今残っている結果のものかを確かめる関数

        この問いで前に確定した表は, 結果を消した後も答えの文を直せるように, 確かめ直さ
        ない

        Parameters
        ----------
        theme_id: Optional[str]
            テーマの識別子. まだテーマが無ければ None
        question: Optional[Question]
            答えを確定する問い. まだテーマに無ければ None
        evidence: Sequence[Evidence]
            送られた根拠

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            この問いで測ったものでない表は 409. ほかは check_tables と同じ場合
        """
        groups = measured_groups(evidence)
        if not groups:
            return
        if theme_id is None or question is None:
            raise ThemeError(409, UNASKED)
        kept = [
            measured_groups(past.evidence) for past in question.conclusions
        ]
        fresh = {
            key: tables
            for key, tables in groups.items()
            if not any(same_tables(tables, past.get(key, [])) for past in kept)
        }
        if not fresh:
            return
        items = {
            item.id: item for item in await self.asked(theme_id, question.id)
        }
        stages = self.problems.owner.for_request(READ_SECONDS)
        for key, tables in fresh.items():
            if key not in items:
                raise ThemeError(409, UNASKED)
            found = await self.find(stages, items[key])
            check_tables(items[key], found, tables)
