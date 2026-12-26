"""
問題の設定の答えと推論の結果から, 答えを確定する画面の下書きを作るモジュール

使う人が白紙から書かずに済むように, 分かることは全て先に入れておく. 下書きは
保存しない. 画面が開くたびに作り, 使う人が直して確定したものだけを残す
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, NamedTuple, Optional

from pydantic import ValidationError

from ml_studio.stages import dicts, number, run_api_path, text
from ml_studio.theme_records import MAX_TEXT_CHARS, EvaluationInput

# 後ろの時期で確かめる分け方 (同じ評価でも, 測るデータが時間とともに進む)
TIME_SPLITS = ("time", "group_time")

# 測る項目が問題の設定から決まらないときの, 仮の項目
EYE_METRIC = {"name": "人の目で見た良さ", "better": "higher"}

# 答えの下書きに使う, 推論の結果の理由の文の数 (残りは根拠の説明に入れる)
REASON_SENTENCES = 2

# 比べる相手に選んだのに比べていないことを言う文の終わり (限界の下書きに使う)
UNTESTED_ENDING = "とは比べていません。"

# 答えを確定できない理由と, 次にすることの文
NO_RESULT = "この問題には、推論の結果がまだありません。"
NO_RESULT_NEXT = "推論まで進めてから、もう一度開いてください。"
UNKNOWN_RESULT = "最も新しい推論の結果が「判定できない」になっています。"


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
    verb = (
        "上げる" if answers.get("issue.kpi.better") == "higher" else ("下げる")
    )
    target = number(answers.get("issue.kpi.target"))
    if target is None:
        return f"{name}を{verb}"
    unit = first_line(answers.get("issue.kpi.unit"))
    amount = number_text(target) + (f" {unit}" if unit else "")
    goal = f"{name}を {amount}まで{verb}"

    return goal


def question_draft(settings: Settings) -> dict[str, str]:
    """
    問題が答えようとしている問いの下書きを作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定

    Returns
    ----------
    question: dict[str, str]
        text (問いの文) と kind (問い方). 知るための課題とグループ分けは
        「どうなっているか」, ほかは「使ってよいか」
    """
    answers = settings.answers
    what = first_line(answers.get("action.what"))
    pain = first_line(answers.get("issue.pain"))
    aim = f"{what}を決めるのに" if what else f"「{settings.name}」に"
    kind = "usable"
    if answers.get("ml.use") is False:
        kind, words = "describe", f"{aim}、機械学習は必要か"
    elif answers.get("issue.kind") == "learn" or settings.handoff.get("group"):
        kind, words = "describe", pain or settings.name
    else:
        words = f"{aim}、作ったモデルを使ってよいか"
    question = {"text": words, "kind": kind}

    return question


def evaluation_draft(settings: Settings) -> dict[str, Any]:
    """
    問題の設定から, 評価の下書きを作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定

    Returns
    ----------
    evaluation: dict[str, Any]
        EvaluationInput の項目. 学習の指標と問題のデータで測る. 指標を
        選ばない問題は, 課題の数字か人の目で見る評価にする
    """
    answers, handoff = settings.answers, settings.handoff
    training = mapping(handoff.get("training"))
    other = mapping(training.get("other"))
    data = mapping(handoff.get("data"))
    source = mapping(data.get("source"))
    name = text(other.get("name")) or text(training.get("metric"))
    better = text(other.get("better")) or (
        "higher" if training.get("mode") == "max" else "lower"
    )
    kpi = first_line(answers.get("issue.kpi.name"))
    method = "human"
    if name and text(source.get("source")):
        method = "moving" if data.get("split") in TIME_SPLITS else "fixed"
    if name:
        metric = {"name": name, "better": better}
    elif kpi:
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
    reasons = split_sentences(text(brief.get("reason")) or "")
    answer = "".join([decided, *reasons[:REASON_SENTENCES]])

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


def undecided_of(
    result: Optional[Mapping[str, Any]],
) -> Optional[dict[str, Optional[str]]]:
    """
    推論の結果から答えを言い切れない理由と, 次にすることを返す関数

    Parameters
    ----------
    result: Optional[Mapping[str, Any]]
        最も新しい推論の結果. 無ければ None

    Returns
    ----------
    undecided: Optional[dict[str, Optional[str]]]
        reason (何が足りないか), next (次にすること), path (推論の段階の中の
        結果の画面. 結果が無ければ None). 言い切れるときは None
    """
    if result is None:
        return {"reason": NO_RESULT, "next": NO_RESULT_NEXT, "path": None}
    brief = mapping(result.get("brief"))
    if brief.get("level") not in (None, "unknown"):
        return None
    undecided: dict[str, Optional[str]] = {
        "reason": UNKNOWN_RESULT + (text(brief.get("reason")) or ""),
        "next": text(brief.get("next")) or "",
        "path": f"/results/{result['id']}",
    }

    return undecided


def verdict_draft(result: Optional[Mapping[str, Any]]) -> Optional[str]:
    """
    推論の結果の判定の色から, 「使ってよいか」の答えの下書きを決める関数

    Parameters
    ----------
    result: Optional[Mapping[str, Any]]
        最も新しい推論の結果. 無ければ None

    Returns
    ----------
    verdict: Optional[str]
        good, unclear, bad のどれか. 判定できなければ None
    """
    level = mapping(result.get("brief")).get("level") if result else None
    verdict = level if level in ("good", "unclear", "bad") else None

    return verdict
