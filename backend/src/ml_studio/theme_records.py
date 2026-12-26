"""
テーマの記録の形と, 見直しの印の決め方のモジュール

テーマは, 1 つの問題を超えて問いと結論をつなぐ記録. 目指すこと, 評価,
問いと, 問いごとに確定した結論を持つ. 段階のアプリはテーマを知らず,
ML-Studio だけが読み書きする

見直しの印は記録に書かない. 問いの線, 評価, 前提の結論の今の中身を, 結論を
確定したときと比べて, 読むたびに出す (印を書いておくと, 元が変わったときに
食い違うため)
"""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from ml_quest.problem import content_version
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

from ml_studio.stages import is_identifier

# theme.yaml の形のバージョン
FORMAT_VERSION: Literal[1] = 1

# 記録に書く値と名前の表. 値を足すときも名前を変えるときも, ここだけを直す

# 問い方
KIND_NAMES = {
    "usable": "使ってよいか",
    "choose": "どれにするか",
    "describe": "どうなっているか",
}

# 評価の測り方
METHOD_NAMES = {
    "fixed": "固定のデータ",
    "moving": "時間とともに進むデータ",
    "environment": "環境で動かした結果",
    "human": "人の目",
}

# データの場所を必ず書く測り方
DATA_METHODS = ("fixed", "moving")

# 測る項目の良い向き
BETTER_NAMES = {"lower": "小さいほど良い", "higher": "大きいほど良い"}

# 「使ってよいか」の問いの答え (値は判定の色と同じ. まだ分からないものは結論に
# しないので, 灰の unknown は無い)
VERDICT_NAMES = {
    "good": "使ってよい",
    "unclear": "条件付き",
    "bad": "使えない",
}

# 根拠の種類
EVIDENCE_NAMES = {"experiment": "実験", "result": "推論の結果"}

# 文の字数の上限
MAX_TEXT_CHARS = 2000


def one_of(names: Mapping[str, str]) -> Callable[[str], str]:
    """
    表にある値だけを通す確認を作る関数

    Parameters
    ----------
    names: Mapping[str, str]
        値から名前への表

    Returns
    ----------
    check: Callable[[str], str]
        表に無い値を ValueError にし, ある値をそのまま返す関数
    """

    def check(value: str) -> str:
        if value not in names:
            raise ValueError(f"使える値は {'、'.join(names)} です。")

        return value

    return check


def check_identifier(value: str) -> str:
    """
    段階が付けた識別子の形だけを通す関数

    Parameters
    ----------
    value: str
        問題, ジョブ, 推論の結果の識別子

    Returns
    ----------
    value: str
        そのままの識別子

    Raises
    ----------
    ValueError
        形が違う場合
    """
    if not is_identifier(value):
        raise ValueError("識別子の形が違います。")

    return value


def blank_to_none(value: Any) -> Any:
    """
    空の文を, 書いていないこと (None) にそろえる関数

    Parameters
    ----------
    value: Any
        任意の欄の値

    Returns
    ----------
    result: Any
        空白だけの文なら None, ほかはそのまま
    """
    result = None if isinstance(value, str) and not value.strip() else value

    return result


# 欄の値の型. 必ず書く文, 書かなくてよい文, 有限の数 (真偽値と文字列は数と
# みなさない), 段階が付けた識別子と, 上の表の値
Text = Annotated[str, Field(min_length=1, max_length=MAX_TEXT_CHARS)]
OptionalText = Annotated[Optional[Text], BeforeValidator(blank_to_none)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Margin = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0)]
Identifier = Annotated[str, AfterValidator(check_identifier)]
Kind = Annotated[str, AfterValidator(one_of(KIND_NAMES))]
Method = Annotated[str, AfterValidator(one_of(METHOD_NAMES))]
Better = Annotated[str, AfterValidator(one_of(BETTER_NAMES))]
Verdict = Annotated[str, AfterValidator(one_of(VERDICT_NAMES))]
EvidenceKind = Annotated[str, AfterValidator(one_of(EVIDENCE_NAMES))]


# 記録と API の値の土台. 知らない項目は断る (読み飛ばすと, 次に保存した
# ときにその項目が消えるため)
class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# 評価の主な項目
class Metric(Record):
    name: Text
    better: Better


# 守る線 (主な項目のほかに, 越えてはいけない線を決めた項目)
class Guard(Metric):
    line: Number


# 評価で測るデータの場所と読み方 (問題の設定の data と同じ名前). 区切り文字の
# タブのように空白だけの設定もあるので, 前後の空白を除かない
class EvaluationData(Record):
    model_config = ConfigDict(str_strip_whitespace=False, allow_inf_nan=False)

    source: Annotated[str, Field(pattern=r"\S")]
    loader: OptionalText = None
    options: Optional[dict[str, JsonValue]] = None


# 評価のうち, 人が書く項目
class EvaluationInput(Record):
    name: Text
    metric: Metric
    guards: list[Guard] = []
    method: Method
    data: Optional[EvaluationData] = None

    @model_validator(mode="after")
    def check_data(self) -> "EvaluationInput":
        """
        データで測る評価に, データがあるかを確かめる関数

        環境で動かす評価と人の目で見る評価は, データの場所が無いことも
        あるので求めない

        Parameters
        ----------
        None

        Returns
        ----------
        self: EvaluationInput
            そのままの評価

        Raises
        ----------
        ValueError
            固定のデータか時間とともに進むデータで測るのに, データが無い場合
        """
        if self.method in DATA_METHODS and self.data is None:
            raise ValueError(
                f"「{METHOD_NAMES[self.method]}」で測る評価には、データを"
                "入れてください。"
            )

        return self


# 評価
class Evaluation(EvaluationInput):
    id: str

    def version(self) -> str:
        """
        評価のバージョンを返す関数

        id と name は除く (名前を直しただけなら測った数は変わらず, 結論を
        見直す必要がないため)

        Parameters
        ----------
        None

        Returns
        ----------
        version: str
            id と name を除いた中身の sha256 の 16 進
        """
        version: str = content_version(self.model_dump(exclude={"id", "name"}))

        return version


# 評価とそのバージョン
class EvaluationVersion(Record):
    id: str
    version: str


# 前提にする結論 (問いと, その何番目の結論か)
class Premise(Record):
    question: str
    conclusion: Annotated[int, Field(strict=True, ge=1)]


# 結論を確定したとき (か「このままでよい」を選んだとき) の, 問いの線など,
# 評価, 直接の前提の結論のバージョン
class Versions(Record):
    question: str
    evaluation: EvaluationVersion
    premises: list[Premise] = []


# 根拠. problem は実験か推論の結果の元の問題で, 問題が消えたことを結論の横に
# 出すために持つ. id は, 実験なら学習のジョブ, 推論の結果ならその結果の
# 識別子. text は見た数などの説明で, 問題が消えた後も読めるように書く
class Evidence(Record):
    kind: EvidenceKind
    id: Identifier
    problem: Identifier
    text: OptionalText = None


# 結論のうち, 人が確定するときに送る項目. versions は, 人が見ていた問いの
# バージョン. 言い切れないものは結論にせず問いを開いたままにするので, 確定した
# 結論は全て言い切れるもの
class ConclusionInput(Record):
    answer: Text
    verdict: Optional[Verdict] = None
    evidence: list[Evidence] = []
    limits: list[Text] = []
    next: OptionalText = None
    versions: Versions


# 結論を確定したときの問いの中身
class BasisQuestion(Record):
    text: Text
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    compare: list[Text] = []


# 結論を確定したときの, 問いと評価の中身. 後で直しても, 何が変わったかを
# 比べられるように残す
class Basis(Record):
    question: BasisQuestion
    evaluation: Evaluation


# 確定した結論. version は問いの中の 1 からの番号
class Conclusion(ConclusionInput):
    basis: Basis
    version: Annotated[int, Field(strict=True, ge=1)]
    confirmed_at: AwareDatetime


# 「このままでよい」のうち, 人が送る項目
class KeepInput(Record):
    versions: Versions


# 「このままでよい」を選んだことと, そのときのバージョン
class Kept(KeepInput):
    kept_at: AwareDatetime


# 問いのうち, 人が書く項目と記録とで形の同じ項目
class QuestionBase(Record):
    text: Text
    kind: Kind
    evaluation: str
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    compare: list[Text] = []
    problem: Optional[Identifier] = None

    @model_validator(mode="after")
    def check_kind(self) -> "QuestionBase":
        """
        問い方に合わない項目を断る関数

        Parameters
        ----------
        None

        Returns
        ----------
        self: QuestionBase
            そのままの問い

        Raises
        ----------
        ValueError
            「どれにするか」に比べるものが無い場合と, ほかの問い方に
            気にしない差の範囲がある場合
        """
        name = KIND_NAMES["choose"]
        if self.kind == "choose" and not self.compare:
            raise ValueError(
                f"「{name}」の問いには、比べるものを入れてください。"
            )
        if self.kind != "choose" and self.margin is not None:
            raise ValueError(
                f"気にしない差の範囲は、「{name}」の問いにだけ入れられます。"
            )

        return self


# 問いのうち, 人が書く項目. 前提は問いの識別子だけを送り, どの結論かは
# 保存するときに決める
class QuestionInput(QuestionBase):
    premises: list[str] = []


# 問い
class Question(QuestionBase):
    id: str
    premises: list[Premise] = []
    kept: Optional[Kept] = None
    conclusions: list[Conclusion] = []

    def version(self) -> str:
        """
        問いのバージョンを返す関数

        答えの元になる, 線, 気にしない差の範囲, 比べるものだけから求める.
        問いの文を直しただけなら, 結論を見直す必要がないため

        Parameters
        ----------
        None

        Returns
        ----------
        version: str
            中身の sha256 の 16 進 (比べるものの順は見ない)
        """
        version: str = content_version(
            {
                "line": self.line,
                "margin": self.margin,
                "compare": sorted(self.compare),
            }
        )

        return version

    def conclusion(self, number: Optional[int]) -> Optional[Conclusion]:
        """
        確定した結論を番号で探す関数

        Parameters
        ----------
        number: Optional[int]
            結論の番号

        Returns
        ----------
        found: Optional[Conclusion]
            結論. 番号が無いか, その番号の結論が無ければ None
        """
        found = next(
            (item for item in self.conclusions if item.version == number),
            None,
        )

        return found

    def latest(self) -> Optional[Conclusion]:
        """
        最後に確定した結論を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        latest: Optional[Conclusion]
            最後の結論. まだ確定していなければ None
        """
        latest = self.conclusions[-1] if self.conclusions else None

        return latest


# テーマのうち, 人が書く項目
class ThemeInput(Record):
    goal: Text
    scope: OptionalText = None


# テーマ (theme.yaml の中身)
class Theme(ThemeInput):
    format_version: Literal[1] = FORMAT_VERSION
    id: str
    created_at: AwareDatetime
    updated_at: AwareDatetime
    evaluations: list[Evaluation] = []
    questions: list[Question] = []

    @model_validator(mode="after")
    def check_links(self) -> "Theme":
        """
        評価と前提のつながりが切れているか輪になっている記録を断る関数

        手で直したファイルを読んだときに, 印を決める途中で止まらないように
        するため

        Parameters
        ----------
        None

        Returns
        ----------
        self: Theme
            そのままのテーマ

        Raises
        ----------
        ValueError
            識別子が重なる場合, 無い評価か結論の無い問いを指す場合,
            前提が輪になる場合
        """
        evaluations = {item.id for item in self.evaluations}
        questions = {item.id: item for item in self.questions}
        if len(evaluations) != len(self.evaluations):
            raise ValueError("評価の識別子が重なっています。")
        if len(questions) != len(self.questions):
            raise ValueError("問いの識別子が重なっています。")
        for item in self.questions:
            if item.evaluation not in evaluations:
                raise ValueError("無い評価を使う問いがあります。")
            for premise in item.premises:
                found = questions.get(premise.question)
                if found is None or not found.conclusions:
                    raise ValueError("無い結論を前提にした問いがあります。")
        if has_loop(premise_links(self)):
            raise ValueError("問いの前提が輪になっています。")

        return self

    def evaluation(self, evaluation_id: str) -> Optional[Evaluation]:
        """
        評価を識別子で探す関数

        Parameters
        ----------
        evaluation_id: str
            評価の識別子

        Returns
        ----------
        found: Optional[Evaluation]
            評価. 無ければ None
        """
        found = next(
            (item for item in self.evaluations if item.id == evaluation_id),
            None,
        )

        return found

    def question(self, question_id: str) -> Optional[Question]:
        """
        問いを識別子で探す関数

        Parameters
        ----------
        question_id: str
            問いの識別子

        Returns
        ----------
        found: Optional[Question]
            問い. 無ければ None
        """
        found = next(
            (item for item in self.questions if item.id == question_id), None
        )

        return found


def premise_links(theme: Theme) -> dict[str, list[str]]:
    """
    問いごとの直接の前提の問いを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    links: dict[str, list[str]]
        問いの識別子から, 前提の問いの識別子の並びへの表
    """
    links = {
        item.id: [premise.question for premise in item.premises]
        for item in theme.questions
    }

    return links


def has_loop(links: Mapping[str, list[str]]) -> bool:
    """
    前提をたどると元の問いに戻る組み合わせがあるかを返す関数

    Parameters
    ----------
    links: Mapping[str, list[str]]
        問いの識別子から, 前提の問いの識別子の並びへの表

    Returns
    ----------
    found: bool
        輪があれば True (自分を前提にする問いも含む)
    """
    # 前提が全て片付いた問いを順に外し, 外せない問いが残れば輪がある
    left = {key: set(values) for key, values in links.items()}
    while True:
        settled = [
            key for key, values in left.items() if not values & set(left)
        ]
        if not settled:
            break
        for key in settled:
            del left[key]
    found = bool(left)

    return found


def current_versions(theme: Theme, question: Question) -> Versions:
    """
    問いの線など, 問いが使う評価, 直接の前提の結論の, 今のバージョンを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    versions: Versions
        問いと評価のバージョンと, 前提の問いごとの最後の結論の番号

    Raises
    ----------
    ValueError
        無い評価か, 結論の無い問いを指す場合 (check_links を通した
        テーマでは起きない)
    """
    evaluation = theme.evaluation(question.evaluation)
    if evaluation is None:
        raise ValueError("無い評価を使う問いです。")
    premises = []
    for premise in question.premises:
        found = theme.question(premise.question)
        latest = found.latest() if found else None
        if latest is None:
            raise ValueError("無い結論を前提にした問いです。")
        premises.append(
            Premise(question=premise.question, conclusion=latest.version)
        )
    versions = Versions(
        question=question.version(),
        evaluation=EvaluationVersion(
            id=evaluation.id, version=evaluation.version()
        ),
        premises=premises,
    )

    return versions


def premise_numbers(premises: list[Premise]) -> dict[str, int]:
    """
    前提の並びを, 問いの識別子から結論の番号への表にする関数

    Parameters
    ----------
    premises: list[Premise]
        前提の並び

    Returns
    ----------
    numbers: dict[str, int]
        問いの識別子から結論の番号への表
    """
    numbers = {item.question: item.conclusion for item in premises}

    return numbers


def same_versions(first: Versions, second: Versions) -> bool:
    """
    2 つのバージョンの組が同じかを返す関数 (前提の順は見ない)

    Parameters
    ----------
    first: Versions
        片方の組
    second: Versions
        もう片方の組

    Returns
    ----------
    same: bool
        問いと評価のバージョンと, 全ての前提の結論の番号が同じなら True
    """
    same = (
        first.question == second.question
        and first.evaluation == second.evaluation
        and premise_numbers(first.premises) == premise_numbers(second.premises)
    )

    return same


def same_answer(first: Optional[Conclusion], second: Conclusion) -> bool:
    """
    前提にした問いから見て, 2 つの結論の答えが同じかを返す関数

    限界も比べる (答えの成り立つ条件が変われば, それを前提にした問いにも
    響くため). 根拠と次にすることだけの違いは見ない

    Parameters
    ----------
    first: Optional[Conclusion]
        前に見た結論. 見ていなければ None
    second: Conclusion
        今の結論

    Returns
    ----------
    same: bool
        answer, verdict, limits が同じなら True. 見ていなければ False
    """
    same = first is not None and (
        first.answer,
        first.verdict,
        first.limits,
    ) == (second.answer, second.verdict, second.limits)

    return same


def review_marks(theme: Theme, question: Question) -> list[dict[str, str]]:
    """
    問いに付ける見直しの印を, 今の中身と比べて決める関数

    結論のある問いは, 最後の結論を確定したときと比べる. 結論の無い問いは,
    まだ何も測っていないので問いの線と評価は比べず, 前提に選んだときの結論と
    だけ比べる. 「このままでよい」を選んだときと同じものには印を付けない

    見るのは直接の前提だけにする. その先の問いにも同時に印を付けると,
    どこから見直せばよいかが分からなくなるため

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    marks: list[dict[str, str]]
        変わったものごとの target (question, evaluation, premise のどれか) と
        id (この問い, 評価, 前提の問いの識別子). 見直す所が無ければ空
    """
    now = current_versions(theme, question)
    latest = question.latest()
    kept = question.kept.versions if question.kept else None
    marks = []

    # 問いの線などと評価 (結論のある問いだけ)
    if latest is not None:
        seen = [latest.versions, *([kept] if kept else [])]
        if now.question not in [item.question for item in seen]:
            marks.append({"target": "question", "id": question.id})
        if now.evaluation not in [item.evaluation for item in seen]:
            marks.append({"target": "evaluation", "id": now.evaluation.id})

    # 直接の前提の結論. 確定し直していても, 答えが同じなら変わっていない
    based = premise_numbers(
        latest.versions.premises if latest is not None else question.premises
    )
    agreed = premise_numbers(kept.premises) if kept else {}
    for premise in now.premises:
        source = theme.question(premise.question)
        current = source.latest() if source else None
        if source is None or current is None:
            continue
        numbers = (based.get(source.id), agreed.get(source.id))
        if not any(
            same_answer(source.conclusion(number), current)
            for number in numbers
        ):
            marks.append({"target": "premise", "id": source.id})

    return marks


def now_stamp() -> datetime:
    """
    記録に書く今の時刻を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    stamp: datetime
        時差付きの今の時刻 (秒まで)
    """
    stamp = datetime.now().astimezone().replace(microsecond=0)

    return stamp
