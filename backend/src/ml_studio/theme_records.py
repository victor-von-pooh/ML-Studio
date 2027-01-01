"""
テーマの記録の形と, 見直しの印の決め方のモジュール

テーマは, 1 つの問題を超えて問いと結論をつなぐ記録. 目指すこと, 評価,
問いと, 問いごとに確定した結論を持つ. 段階のアプリはテーマを知らず,
ML-Studio だけが読み書きする

見直しの印は記録に書かない. 問いの線, 評価, 前提の結論の今の中身を, 結論を
確定したときに残した中身と比べて, 読むたびに出す (印を書いておくと, 元が
変わったときに食い違うため. 中身のハッシュ値を書いておくと, 比べ方を変えた
ときに全ての問いに印が付くため)
"""

from collections.abc import (
    Callable,
    Collection,
    Iterable,
    Mapping,
    Sequence,
)
from datetime import date, datetime
from typing import Annotated, Any, Literal, NamedTuple, Optional, Union

from ml_eda import OPTION_NAMES
from ml_quest import (
    MEASURE_METHOD_NAMES,
    METRIC_NAMES,
    QUESTION_KIND_NAMES,
    USABLE_NAMES,
    evaluation_version,
)
from ml_quest.problem import content_version
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    ModelWrapValidatorHandler,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from ml_studio.stages import is_identifier

# theme.yaml の形のバージョン. 項目や使える値を足すだけのときも必ず上げる
# (上げないと, 前の ML-Studio で開いたときに, 新しい形のファイルだと伝えられ
# ない). 2 で評価の set_aside と問いの passed を, 3 で根拠の種類の measurement
# と, passed の again と, kept の unmeasured を, 4 で問いの separated を, 5 で
# 結論の carried を, 6 で評価の simulated_at と, 問いの episodes, started, reused を,
# 7 で問いの uncarried を, 8 で問いの inherited を, 9 で問いの uncarried_settings を,
# 10 で評価の主な項目の positive を, 11 で根拠の種類の numbers と数の表を, 12 で
# 残した中身の compared を足した. 13 で問いの評価と, 答えに残す評価を書かなくても
# よくした. 14 で問いの evaluation_choice と held_digests と, passed の dropped_rows
# と left と rest_digest を足した. 15 で数の表の出どころの layers と source を,
# 16 で評価の added と dropped, set_aside の added_rows, 問いの separated の added_rows を
# 足した. 17 で問いの begun を, 18 で問いの borrows と, 結論の borrowed と candidates と,
# 行を足した記録の maker を, 19 で set_aside の bundle を足した
FORMAT_VERSION: Literal[19] = 19

# 方策を比べる環境を替えた問いに, 引き継いだモデルの記録 (inherited) が必ずある, 最も
# 古いバージョン. 評価の違う問いとは比べなくなったので, 前の版の記録には読むときに補う
LINKED_VERSION = 14

# 記録に書く値と名前の表. 値を足すときも名前を変えるときも, ここだけを直す. 問い
# 方と測り方は, 段階のアプリも同じものを読み書きするので ML-Quest の表を使う

# データの場所を必ず書く測り方
DATA_METHODS = ("fixed", "moving")

# 測る項目の良い向き
BETTER_NAMES = {"lower": "小さいほど良い", "higher": "大きいほど良い"}

# 「使ってよいか」の問いの答え (ML-Quest の答えのうち, 結論にしない「まだ分から
# ない」を除いたもの)
VERDICT_NAMES = {
    key: name for key, name in USABLE_NAMES.items() if key != "unknown"
}

# 根拠の種類 (measurement は, 前のモデルと同じ行で測った結果, numbers は, 段階の
# アプリの外で測って人が書いた数か, モデルの層ごとに測った数)
EVIDENCE_NAMES = {
    "experiment": "実験",
    "result": "推論の結果",
    "measurement": "測った結果",
    "numbers": "数の表",
}

# 数の表の数がどこから来たか. 確かめていない数を, ML-Studio が測った数と取り違え
# ないように書く. layers は, 推論の段階がモデルの層ごとに測った数
NUMBER_ORIGINS = {"manual": "手で入れた数", "layers": "層ごとに測った数"}

# 数の表のある答えの限界に, 必ず残す文 (theme_outside). 確かめていないこと (測った表
# も一緒にあれば, 確かめていない表がどれか), 幅を書いていない行があること, 件数を書い
# ていない行があることの順. 確定する前に画面にも出せるように, 名前の表と一緒に返す
NUMBER_LIMITS = {
    "origin": (
        "数の表の数は、使う人が手で入れたものです。ML-Studio では確かめていません。"
    ),
    "mixed": (
        f"「{NUMBER_ORIGINS['manual']}」と書いてある表の数は、使う人が手で入れた"
        "ものです。ML-Studio では確かめていません。"
    ),
    "range": (
        "数の表に、幅を書いていない行があります。その行の値の違いが、たまたまか"
        "どうかは分かりません。"
    ),
    "count": (
        "数の表に、件数を書いていない行があります。その行の値を、何件で測ったかは"
        "分かりません。"
    ),
}

# 前の問いと別のものを測ると決めた問いの, evaluation_choice の値. 何で測るかは, 答え
# を確定するときに決める
NEW_EVALUATION = "new"

# 人の目で見る評価の主な項目. 測る項目が問題の設定から決まらないときの, 仮の項目にも
# 使う
EYE_METRIC = {"name": "人の目で見た良さ", "better": "higher"}

# 次の問いに引き継ぐモデル
PICK_NAMES = {"new": "新しいモデル", "previous": "前のモデル"}

# 行を足す画面で選べる, 表の読み方の設定
TABLE_OPTIONS = ("sep", "encoding", "sheet")

# 画面に出す名前の表 (GET /names で, 判定の名前と一緒に返す)
THEME_NAMES = {
    "question_kinds": QUESTION_KIND_NAMES,
    "measure_methods": MEASURE_METHOD_NAMES,
    "betters": BETTER_NAMES,
    "answer_verdicts": VERDICT_NAMES,
    "evidence_kinds": EVIDENCE_NAMES,
    "number_origins": NUMBER_ORIGINS,
    "number_limits": NUMBER_LIMITS,
    "model_picks": PICK_NAMES,
    "metrics": METRIC_NAMES,
    "data_options": {name: OPTION_NAMES[name] for name in TABLE_OPTIONS},
}

# 文の字数の上限
MAX_TEXT_CHARS = 2000

# データの読み方の設定の入れ子の上限 (深すぎる値は, 読めても比べる途中や返す
# 途中で止まるため. 読み方の設定は 2, 3 段で足りる)
MAX_OPTION_DEPTH = 20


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


def is_deeper(value: Any, limit: int) -> bool:
    """
    並びと辞書の入れ子が, 上限より深いかを返す関数

    Parameters
    ----------
    value: Any
        JSON の値
    limit: int
        入れ子の上限

    Returns
    ----------
    deeper: bool
        上限より深ければ True
    """
    if not isinstance(value, (dict, list)):
        return False
    if limit == 0:
        return True
    items = value.values() if isinstance(value, dict) else value
    deeper = any(is_deeper(item, limit - 1) for item in items)

    return deeper


def check_depth(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """
    深すぎる読み方の設定を断る関数

    Parameters
    ----------
    value: dict[str, JsonValue]
        読み方の設定

    Returns
    ----------
    value: dict[str, JsonValue]
        そのままの設定

    Raises
    ----------
    ValueError
        入れ子が MAX_OPTION_DEPTH より深い場合
    """
    if is_deeper(value, MAX_OPTION_DEPTH):
        raise ValueError(f"入れ子は {MAX_OPTION_DEPTH} 段までにしてください。")

    return value


def check_day(value: str) -> str:
    """
    「2026-12-29」の形の日付だけを通す関数

    Parameters
    ----------
    value: str
        日付

    Returns
    ----------
    value: str
        そのままの日付

    Raises
    ----------
    ValueError
        形が違うか, 無い日付の場合
    """
    try:
        same = date.fromisoformat(value).isoformat() == value
    except ValueError:
        same = False
    if not same:
        raise ValueError("2026-12-29 の形で書いてください。")

    return value


def upgrade_version(value: Any) -> Any:
    """
    前の形のバージョンを, 今のバージョンにする関数

    足した項目は全て任意なので, 中身は直さずに今の形として読める

    Parameters
    ----------
    value: Any
        ファイルの format_version

    Returns
    ----------
    version: Any
        前のバージョンの番号なら FORMAT_VERSION, ほかはそのまま (今の
        バージョンでなければ, 読むときに断る)
    """
    older = type(value) is int and 1 <= value < FORMAT_VERSION
    version = FORMAT_VERSION if older else value

    return version


# 欄の値の型. 必ず書く文, 書かなくてよい文, 有限の数 (真偽値と文字列は数と
# みなさない), 1 行以上の表の行の数, 除いた行の数, モデルの層の番号, ファイルの中身
# の sha256, 段階が付けた識別子, 日付と, 上の表の値.
# 送られた内容と記録の両方をこの型で読むので, 後から厳しくしない (前に保存した
# 記録が読めなくなる). 断る決まりを増やすときは, 送る項目だけのクラス (...Input)
# か保存する側に書く
Text = Annotated[str, Field(min_length=1, max_length=MAX_TEXT_CHARS)]
OptionalText = Annotated[Optional[Text], BeforeValidator(blank_to_none)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Margin = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0)]
RowCount = Annotated[int, Field(strict=True, ge=1)]
Excluded = Annotated[int, Field(strict=True, ge=0)]
LayerNumber = Annotated[int, Field(strict=True, ge=0)]
SampleRate = Annotated[int, Field(strict=True, ge=1)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Identifier = Annotated[str, AfterValidator(check_identifier)]
Kind = Annotated[str, AfterValidator(one_of(QUESTION_KIND_NAMES))]
Method = Annotated[str, AfterValidator(one_of(MEASURE_METHOD_NAMES))]
Better = Annotated[str, AfterValidator(one_of(BETTER_NAMES))]
Verdict = Annotated[str, AfterValidator(one_of(VERDICT_NAMES))]
Pick = Annotated[str, AfterValidator(one_of(PICK_NAMES))]
EvidenceKind = Annotated[str, AfterValidator(one_of(EVIDENCE_NAMES))]
NumberOrigin = Annotated[str, AfterValidator(one_of(NUMBER_ORIGINS))]
Day = Annotated[str, AfterValidator(check_day)]
Options = Annotated[dict[str, JsonValue], AfterValidator(check_depth)]


# 記録と API の値の土台. 知らない項目は断る (読み飛ばすと, 次に保存した
# ときにその項目が消えるため)
class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# 今あるものを直す, 消す, 確定するときに一緒に送る項目. revision は, 人が見て
# いたテーマのバージョン. ほかの画面で先に直されていたら断り, 見ていない直しを
# 元に戻したり, 見ていない中身を認めたりしないようにする
class Seen(Record):
    revision: str


# 測る項目の名前と良い向き
class Item(Record):
    name: Text
    better: Better


# 画像を塗り分ける課題で, 重なりを測るクラス. value は領域の画像に書かれている値,
# name は人が付けた名前 (付けていなければ value と同じ). 測るときに要るのは value
# だけだが, 値が何を指すかはモデルごとに違いうるので, 決めたときの名前も残す
class Positive(Record):
    value: Text
    name: Text


# 評価の主な項目. positive はクラスごとに測る項目だけにある
class Metric(Item):
    positive: Optional[Positive] = None

    @model_serializer(mode="wrap")
    def drop_empty(self, write: SerializerFunctionWrapHandler) -> Any:
        """
        クラスを決めない項目では, positive を書かない関数

        Parameters
        ----------
        write: SerializerFunctionWrapHandler
            項目を全て書く処理

        Returns
        ----------
        written: Any
            書く項目
        """
        written = write(self)
        if self.positive is None and isinstance(written, dict):
            written.pop("positive", None)

        return written


# しきい値 (主な項目のほかに, 越えてはいけない線を決めた項目)
class Guard(Item):
    line: Number


# 評価で測るデータの場所と読み方 (問題の設定の data と同じ名前). 区切り文字の
# タブのように空白だけの設定もあるので, 前後の空白を除かない
class EvaluationData(Record):
    model_config = ConfigDict(str_strip_whitespace=False, allow_inf_nan=False)

    source: Annotated[str, Field(pattern=r"\S")]
    loader: OptionalText = None
    options: Optional[Options] = None


# 評価のうち, 人が書く項目. conditions は測る条件 (何で何回動かしたか, 誰が何人で
# 見たかなど). 名前は直しても見直しの印を付けないので, 測る条件はここに書く
class EvaluationBase(Record):
    name: Text
    metric: Metric
    guards: list[Guard] = []
    method: Method
    conditions: OptionalText = None
    data: Optional[EvaluationData] = None

    def runs_policies(self) -> bool:
        """
        方策を環境で動かして比べる評価かを返す関数

        方策の問題から作った評価には, 動かす環境の場所と, 動かす回数がある. 推論
        の結果から作った評価は, 測り方を「環境で動かした結果」に替えても, 回数が
        無いので方策を比べる評価にしない

        Parameters
        ----------
        None

        Returns
        ----------
        runs: bool
            動かす環境の場所と, 動かす回数があれば True
        """
        options = (self.data and self.data.options) or {}
        runs = self.method == "environment" and "episodes" in options

        return runs

    def fits_line(self, line: Optional[float]) -> bool:
        """
        使ってよい線が, この評価の値と比べられる数かを返す関数

        Parameters
        ----------
        line: Optional[float]
            使ってよい線. 書いていなければ None

        Returns
        ----------
        fits: bool
            方策の成功率の線が 0 から 1 に入っていなければ False
        """
        rated = self.runs_policies() and self.metric.name == "success"
        fits = line is None or not rated or 0 <= line <= 1

        return fits


# 成功率の線を, 百分率で書いたときの文
RATE_LINE = "{}の線が、0 から 1 の数になっていません。"
WRITE_RATE = "例えば 90% は 0.9 と書いてください。"


# 評価を足すときに送る項目
class EvaluationInput(EvaluationBase):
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
                f"「{MEASURE_METHOD_NAMES[self.method]}」で測る評価には、データを"
                "入れてください。"
            )

        return self


# 評価を直すときに送る項目
class EvaluationEdit(EvaluationInput, Seen):
    pass


# 前のモデルが学習に使っていない行を, 評価に取り分けた記録. 取り分けた後の
# 評価のデータは, 評価に使う行の表になる. problem は引き継ぐ元の問題,
# original は取り分ける前のデータ, rest は次の問題に渡す残りの行の表,
# excluded_rows は, 前のモデルが重複として落とすので, 評価にも残りにも入れな
# かった行の数. added_rows は, evaluation_rows のうち, 後から集めて足した行 (取り分け
# る前のデータに無い行) の数で, 評価の行の終わりに並ぶ. evaluation_rows から
# added_rows を引き, ほかの 2 つの行の数を足すと, 取り分ける前の行の数になる.
# 次の問題を作るときに, 元の問題のデータがどちらなのかを中身で見分けるためと,
# 取り分け直した行が前と同じかを確かめるために, ファイルの sha256 も持つ
# (evaluation_digest は, 評価に使う行の表のもの). bundle は, 取り分けたモデルの推論パッケ
# ージ. 取り分けるときに, 学習に使ったものが全て元のデータにあると確かめているので, この
# モデルは後から確かめ直さなくてよい. 記録するようになる前に取り分けたものでは None
class SetAside(Record):
    problem: Identifier
    original: EvaluationData
    original_digest: Digest
    evaluation_digest: Digest
    rest: EvaluationData
    rest_digest: Digest
    evaluation_rows: RowCount
    rest_rows: RowCount
    excluded_rows: Excluded
    added_rows: Excluded = 0
    bundle: Optional[Identifier] = None

    def split_rows(self) -> int:
        """
        評価に使う行のうち, 取り分ける前のデータにある行を数える関数

        Parameters
        ----------
        None

        Returns
        ----------
        rows: int
            後から足した行を除いた数
        """
        rows = self.evaluation_rows - self.added_rows

        return rows


# 測った値か, 2 つのモデルの差と, その幅. 幅を求められなければ low と high は None
class Span(Record):
    value: Number
    low: Optional[Number] = None
    high: Optional[Number] = None


# 行を足す前に測って, 言い切れなかった結果 (外れた行を足し直したときは, 言い切れていた
# こともある). measurement は測った結果の番号 (Measured.number の値), metric は測った項
# 目 (評価の項目は後で直せるので, 値と一緒に残す), value は新しいモデルの値, gap は前の
# モデルとの差 (比べる相手が無ければ None)
class Undecided(Record):
    measurement: Identifier
    metric: Metric
    value: Optional[Span] = None
    gap: Optional[Span] = None


# 足す行を学習に使っていないと確かめた, 1 つのモデル. problem はモデルを作った問題,
# result は推論の結果, bundle は推論パッケージ, data_digest は足す行を照らした, 学習に
# 渡したデータの data_digest の値 (評価を取り分けた問題のモデルでは, 残りの行のもの)
class CheckedModel(Record):
    problem: Identifier
    result: Identifier
    bundle: Identifier
    data_digest: Digest


# 答えが「まだ言い切れない」だったときに, 後から集めた行を評価に足した記録. 元の評価は
# 書き換えず, 足した後のものを新しい評価にするので, 2 つをつなぐのはこの記録だけになる.
# evaluation は元の評価の識別子, evaluation_data と evaluation_digest はその評価に使う行
# の場所と中身の値 (元の評価は, 使う問いが無くなれば消せるので, 場所もここに残す),
# base_digest は実際に行を足した表の中身の値 (問題のデータに列を足した問いでは, 元の評価
# の行に列の値を入れた表). problem は, どの問題の答えを言い切るために足したか. maker は,
# 前の問いで選んだモデルをそのまま測っていたときの, そのモデルを作った問題 (ほかは None で,
# 測ったモデルは problem で作ったもの). source は足したデータ, data は足した後の評価のデ
# ータ, before_rows は元の評価から引き継いだ行の数, lost は列の値を入れられずに引き継が
# なかった行の, 理由ごとの数 (問いの separated の left_out), lost_added_rows はそのうち
# 前に足した行の数, given_rows は足したデータの行の数, added_rows はそのうち足した行の数,
# left_out は足さなかった理由ごとの行の数 (理由の名前は推論の段階のもの. 1 行も無い理由は
# 入れない). key_columns は, 同じ人や物を表す列の
# 名前. models は, 足す行を学習に使っていないと確かめたモデル (確かめられない候補は入らな
# い). unchecked は, 確かめられないので外した候補の, 画面での名前 (行の知らせではないの
# で, 答えの限界には残さない). 足した行は, data の表の終わりに並ぶ.
# unused_columns は今の評価に無いので使わなかった列, notes は推論の段階が足した結果に添
# えた知らせの文 (この評価で測った答えの限界に残す)
class Added(Record):
    evaluation: str
    evaluation_data: EvaluationData
    evaluation_digest: Digest
    base_digest: Digest
    problem: Identifier
    maker: Optional[Identifier] = None
    source: EvaluationData
    source_digest: Digest
    data: EvaluationData
    digest: Digest
    before_rows: RowCount
    lost: dict[Text, RowCount] = {}
    lost_added_rows: Excluded = 0
    given_rows: RowCount
    added_rows: RowCount
    left_out: dict[Text, RowCount] = {}
    key_columns: list[Text] = []
    unused_columns: list[Text] = []
    notes: list[Text] = []
    models: Annotated[list[CheckedModel], Field(min_length=1)]
    unchecked: list[Text] = []
    undecided: Undecided
    added_at: AwareDatetime

    def lost_rows(self) -> int:
        """
        元の評価から引き継がなかった行を数える関数

        Parameters
        ----------
        None

        Returns
        ----------
        rows: int
            理由ごとの数の合計
        """
        rows = sum(self.lost.values())

        return rows


# 評価の行を取り直したか, データを替えたか, 問いの評価を選び直したので外れた, 行を足した
# 記録. missing は, 外れた行のうち, 今の評価の行にも, その行を取り分けた問題のデータにも
# 無いものの数 (評価の行が替わるたびに count_missing で数え直す). 人がデータを丸ごと替え
# たか, 評価を選び直したときは, 前の行の話は当てはまらないので None にして, 回数だけを数
# える
class Dropped(Record):
    added: Added
    missing: Optional[Excluded]


# 評価. set_aside は人が書かず, 次の問いの問題を作るときに ML-Studio が書く.
# simulated_at は, 方策を動かす環境がシミュレータだけで動き, 実機につながらない
# ことを人が確かめた時刻 (確かめるまで, 方策は動かさない). added は, 後から集めた行を足
# した記録で, 初めに取り分けた評価から今の評価までの全ての回を, 足した順に並べる.
# dropped は, added から外れたか, 問いがそれまで使っていた評価にだけある記録. 行が替わっ
# ても, 結果を見てから足して測り直した回数は減らないので残す (回数は looks_of の値)
class Evaluation(EvaluationBase):
    id: str
    set_aside: Optional[SetAside] = None
    simulated_at: Optional[AwareDatetime] = None
    added: list[Added] = []
    dropped: list[Dropped] = []


# 前提にする結論 (問いと, その何番目の結論か)
class Premise(Record):
    question: str
    conclusion: Annotated[int, Field(strict=True, ge=1)]


# 数の表の 1 行. name は比べるもの (層, 条件など), low と high は値の幅, count は
# その値を何件で測ったか
class NumberRow(Record):
    name: Text
    value: Number
    low: Optional[Number] = None
    high: Optional[Number] = None
    count: Optional[RowCount] = None


# 層ごとに測ったモデル. 公開のモデルなら name (Hugging Face の名前か, 保存した場所),
# revision (版), commit (読んだ重みの, 配布元での変更の番号. 分からなければ None). 推
# 論パッケージなら bundle (識別子) と, title (測ったときの名前. 消した後も, どのモデル
# だったかを読めるように残す). kind は公開のモデルに渡したデータの種類 (推論の段階が
# 返さなければ None), rate は公開の音声のモデルが受け取る 1 秒あたりの点の数 (音声でな
# いか, 推論の段階が返さなければ None)
class LayerModel(Record):
    kind: Optional[Literal["audio", "image", "text"]] = None
    rate: Optional[SampleRate] = None
    name: OptionalText = None
    revision: OptionalText = None
    commit: OptionalText = None
    bundle: Optional[Identifier] = None
    title: OptionalText = None

    @model_validator(mode="after")
    def check_one(self) -> "LayerModel":
        """
        どのモデルか決まらない記録を断る関数

        Parameters
        ----------
        None

        Returns
        ----------
        self: LayerModel
            そのままのモデル

        Raises
        ----------
        ValueError
            公開のモデルの名前と推論パッケージの, 両方があるか, 両方とも無い場合
        """
        if (self.name is None) == (self.bundle is None):
            raise ValueError(
                "測ったモデルには、公開のモデルの名前か推論パッケージの、どちらか"
                " 1 つを入れてください。"
            )

        return self


# 答えに選んだ層. name は数の表の行の名前. node (部品の名前. 公開のモデルでは None) と
# layer (部品の中の層の番号. 部品の出口では None) は, 次の問いで, その層から始まるモデ
# ルを組むのに使う
class LayerPick(Record):
    name: Text
    node: OptionalText = None
    layer: Optional[LayerNumber] = None


# 層ごとに測った数の表の元. id は推論の段階の結果の番号, data は評価のデータの場所と
# 読み込みの設定, target はモデルの層から読み取った答えの列, best は一番良い層, even
# は best と差があると言い切れない層 (どちらも行の名前), layer は使う人が選んだ層,
# notes は測った側の知らせ (答えの限界に必ず残す). 比べる相手 (中身を見ない答えと, 重
# みが乱数の同じモデルの層) の表も同じ元を持つが, 選ぶ層が無いので best から後は空
class LayerSource(Record):
    id: Identifier
    model: LayerModel
    data: EvaluationData
    target: Text
    best: OptionalText = None
    even: list[Text] = []
    layer: Optional[LayerPick] = None
    notes: list[Text] = []


# 数の表. what は何の数か, how はどうやって測ったか, counted は件数を何で数えたか
# (人, 事例など), measured_on は測った日, source は ML-Studio が測った表の元 (人が書い
# た表には無い). 行の数や幅の向きの決まりは, 保存する側で確かめる (theme_outside)
class Numbers(Record):
    what: Text
    how: Text
    origin: NumberOrigin = "manual"
    unit: OptionalText = None
    counted: OptionalText = None
    measured_on: Optional[Day] = None
    rows: Annotated[list[NumberRow], Field(min_length=1)]
    source: Optional[LayerSource] = None

    @model_validator(mode="after")
    def check_origin(self) -> "Numbers":
        """
        出どころと元が食い違う表を断る関数

        Parameters
        ----------
        None

        Returns
        ----------
        self: Numbers
            そのままの表

        Raises
        ----------
        ValueError
            人が書いた表に元があるか, 測った表に元が無い場合
        """
        name = NUMBER_ORIGINS[self.origin]
        if self.origin == "manual" and self.source is not None:
            raise ValueError(f"「{name}」の表には、測った元を入れられません。")
        if self.origin != "manual" and self.source is None:
            raise ValueError(f"「{name}」の表には、測った元を入れてください。")

        return self


# 根拠. problem は実験か推論の結果の元の問題で, 問題が消えたことを結論の横に
# 出すために持つ. id は, 実験なら学習のジョブ, 推論の結果ならその結果の
# 識別子. text は見た数などの説明で, 問題が消えた後も読めるように書く. 数の表は
# どの問題のものでもないので, id と problem の代わりに numbers を持つ
class Evidence(Record):
    kind: EvidenceKind
    id: Optional[Identifier] = None
    problem: Optional[Identifier] = None
    text: OptionalText = None
    numbers: Optional[Numbers] = None

    @model_validator(mode="after")
    def check_source(self) -> "Evidence":
        """
        根拠の種類に合わない項目を断る関数

        Parameters
        ----------
        None

        Returns
        ----------
        self: Evidence
            そのままの根拠

        Raises
        ----------
        ValueError
            数の表に表が無いか, 識別子か問題がある場合と, ほかの種類に識別子か
            問題が無いか, 表がある場合
        """
        name, table = EVIDENCE_NAMES[self.kind], EVIDENCE_NAMES["numbers"]
        if self.kind == "numbers":
            if self.numbers is None:
                raise ValueError(f"「{name}」の根拠には、数を入れてください。")
            if self.id is not None or self.problem is not None:
                raise ValueError(
                    f"「{name}」の根拠には、識別子と問題を入れられません。"
                )
        else:
            if self.id is None or self.problem is None:
                raise ValueError(
                    f"「{name}」の根拠には、識別子と問題を入れてください。"
                )
            if self.numbers is not None:
                raise ValueError(
                    f"数は、「{table}」の根拠にだけ入れられます。"
                )

        return self

    def source(self) -> Optional[tuple[str, str, str]]:
        """
        段階のアプリにある, 根拠の元を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        source: Optional[tuple[str, str, str]]
            種類, 識別子, 問題の組. どの問題のものでもない数の表なら None
        """
        if self.id is None or self.problem is None:
            return None
        source = (self.kind, self.id, self.problem)

        return source


# 結論のうち, 人が書く項目. 言い切れないものは結論にせず問いを開いたままに
# するので, 確定した結論は全て言い切れるもの
class ConclusionBase(Record):
    answer: Text
    verdict: Optional[Verdict] = None
    evidence: list[Evidence] = []
    limits: list[Text] = []
    next: OptionalText = None


# 答えを確定するときに送る結論. carries は次の問いに引き継ぐモデルで, 前の
# モデルが無い問いでは送らない
class ConclusionDraft(ConclusionBase):
    carries: Optional[Pick] = None


# 結論だけを確定するときに送る項目. previous は人が見ていた前のモデルの推論の
# 結果で, carries と一緒に送る
class ConclusionInput(ConclusionDraft, Seen):
    previous: Optional[Identifier] = None


# 次の問いに引き継ぐモデル. problem と result は, そのモデルを作った問題と推論の
# 結果 (方策を比べる問いでは, 方策を学習した実験). 後で前の問いの答えが直されて
# も替わらないように, 確定したときのものを残す
class Carried(Record):
    pick: Pick
    problem: Identifier
    result: Identifier


# 結論を確定したときの問いの中身. problem は, 後で別の問題を付けても, どの
# 問題から出た結論かをたどれるように残す
class BasisQuestion(Record):
    text: Text
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    compare: list[Text] = []
    problem: Optional[Identifier] = None


# 結論を確定したとき (か「このままでよい」を選んだとき) の, 問いと評価の中身と,
# 前提にした結論. 後で直されたときに, ここと比べて見直しの印を決める. 評価の無い
# 問いでは evaluation を持たない. compared は, 比べる相手にした前のモデルの問いと, その
# 結論. 直接の前提なら premises にあるので書かない (無いのは, 直接の前提か, 比べる相手
# が無いか, 記録するようになる前の結論)
class Basis(Record):
    question: BasisQuestion
    evaluation: Optional[Evaluation] = None
    premises: list[Premise] = []
    compared: Optional[Premise] = None


# 前の問い (question) で選んだモデルを, 作り直さずに測って答えたときの, そのモデル.
# problem はモデルを作った問題で, 答えた問いの問題とは違う. 後で前の問いでモデルを選び直
# しても替わらないように, 確定したときのものを残す
class Borrowed(Record):
    question: str
    problem: Identifier
    result: Identifier


# 確定した結論. version は問いの中の 1 からの番号. carried が無い結論は, 新しい
# モデルを引き継ぐ (前のモデルが無い問いと, 選べるようになる前に確定した結論).
# borrowed は, 前の問いで選んだモデルで答えたときだけ持つ. candidates は, この問いの問題
# で作って, 確定するまでに推論まで済んだモデルの, 推論パッケージの識別子 (前の問いのモデ
# ルを借りていれば空. 記録するようになる前の結論では None). 次の問いが選んだモデルをその
# まま使うときに, 比べた数を数える元にする. 数で残すと, 結果を消して確定し直したときや,
# 前の問いで足したときに, 合わなくなる
class Conclusion(ConclusionBase):
    carried: Optional[Carried] = None
    borrowed: Optional[Borrowed] = None
    candidates: Optional[list[Identifier]] = None
    basis: Basis
    version: Annotated[int, Field(strict=True, ge=1)]
    confirmed_at: AwareDatetime


# 「このままでよい」を選んだことと, そのときの中身. unmeasured は, 測って答えた
# のに, 測り直さずに認めたときの訳
class Kept(Record):
    basis: Basis
    kept_at: AwareDatetime
    unmeasured: OptionalText = None


# 問いのうち, 人が書く項目. 前提は, 人が見ていた結論の番号まで持つ (その後に
# 答えが変わったことに気付けるようにするため). 評価は, モデルや方策を測る問いだけが
# 持つ. 段階のアプリの外で測った数で答える問いには無い
class QuestionBase(Record):
    text: Text
    kind: Kind
    evaluation: Optional[str] = None
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    compare: list[Text] = []
    problem: Optional[Identifier] = None
    premises: list[Premise] = []


def check_question_kind(
    kind: str, compare: list[str], margin: Optional[float]
) -> None:
    """
    問い方に合わない項目を断る関数

    Parameters
    ----------
    kind: str
        問い方
    compare: list[str]
        比べるもの
    margin: Optional[float]
        気にしない差の範囲

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        「どれにするか」に比べるものが無い場合と, ほかの問い方に気にしない
        差の範囲がある場合
    """
    name = QUESTION_KIND_NAMES["choose"]
    if kind == "choose" and not compare:
        raise ValueError(f"「{name}」の問いには、比べるものを入れてください。")
    if kind != "choose" and margin is not None:
        raise ValueError(
            f"気にしない差の範囲は、「{name}」の問いにだけ入れられます。"
        )


# 問いを足すときに送る項目. evaluation_choice は, 問題を作るときに使う評価の選び方
# で, 評価の識別子か NEW_EVALUATION. 送らなければ, 新しい問いでは前の問いと同じ, 今
# ある問いでは今のまま
class QuestionInput(QuestionBase):
    evaluation_choice: Optional[str] = None

    @model_validator(mode="after")
    def check_kind(self) -> "QuestionInput":
        """
        問い方に合わない項目を断る関数

        Parameters
        ----------
        None

        Returns
        ----------
        self: QuestionInput
            そのままの問い

        Raises
        ----------
        ValueError
            check_question_kind と同じ場合
        """
        check_question_kind(self.kind, self.compare, self.margin)

        return self


# 問いを直すときに送る項目
class QuestionEdit(QuestionInput, Seen):
    pass


# 問いの問題を作ったときに, 前の問題から渡したデータ. 評価に使う行を除いて
# 渡したなら 3 つの行の数 (SetAside と同じもの) を, 除けなかったなら, 前の
# モデルと同じ行では比べられない理由と, 除けるようにする手順 (again. 使う人に
# できることが無ければ None) を持つ. 同じ評価を使う問いでも, 渡したデータは
# 問題ごとに違うので, 評価でなく問いに書く. evaluation_digest は, 除い
# た行の表の sha256. 後から別の行を取り分け直すと, 渡したデータに今の評価に使う
# 行が入っていることがあるので, 今の評価と見比べるために持つ. dropped_rows は, テー
# マのほかの評価に使う行として一緒に除いた行の数 (同じ中身の行は全て除く. この問いの
# 評価の残りの行を渡せないときは, この問いの評価に使う行も数える), left は, それを除け
# なかった理由. この 2 つは, この問いの評価で比べられるかには関わらない. ただし, 入れ直し
# たデータにこの問いの評価に使う行が残ったら, 行の数と evaluation_digest は None に戻し,
# left に, 残っていることと理由も書く. rest_digest は, 渡したデータの data_digest の値.
# 後でデータを入れ直したかを見分けるのに使う (確かめずに渡したときと, この問いの評価に使
# う行が残ったときと, 前の版の記録では None)
class Passed(Record):
    evaluation_digest: Optional[Digest] = None
    evaluation_rows: Optional[RowCount] = None
    rest_rows: Optional[RowCount] = None
    excluded_rows: Optional[Excluded] = None
    reason: OptionalText = None
    again: OptionalText = None
    dropped_rows: Optional[RowCount] = None
    left: OptionalText = None
    rest_digest: Optional[Digest] = None

    def tells_rows(self) -> bool:
        """
        問いの評価に使う行をどう扱って渡したかが, 書いてあるかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        tells: bool
            除いて渡したか, 除けなかった理由があれば True. ほかの評価に使う行のことだ
            けなら False
        """
        tells = self.evaluation_digest is not None or self.reason is not None

        return tells


# 問題のデータに列を足すなどして, 評価に使う行がまた入っていたときに, 除き直し
# た記録. evaluation は, 評価に使う行に足した列の値を入れた表, rest は問題の
# データにした残りの行の表. left_out は, 評価に使う行のうち表に入れられなかった
# 行の理由ごとの数, columns は足した列の名前. 取り分け直した行や, 後で替えたデー
# タのものを使わないように, 元にした評価の行の sha256 (set_aside_digest. SetAside
# の evaluation_digest) と, 2 つの表の sha256 も持つ. numbers は, 値の変わった行も除
# けるように, 評価に使う行と同じ人 (か物) の行を見分けた番号の列の名前 (見分けられな
# かったか, 見分けなくてよければ空). added_rows は, evaluation の表の行のうち, 後から集め
# て足した行の数で, 表の終わりに並ぶ
class Separated(Record):
    set_aside_digest: Digest
    evaluation: EvaluationData
    evaluation_digest: Digest
    added_rows: Excluded = 0
    rest: EvaluationData
    rest_digest: Digest
    rest_rows: RowCount
    left_out: dict[Text, RowCount] = {}
    columns: list[Text] = []
    numbers: list[Text] = []


# 2 つの方策を動かし始めたときの, 気にしない差の範囲. 後から範囲を足したか広げたか
# を, 答えを確定し直すときにも見分けられるように残す
class Started(Record):
    margin: Optional[Margin] = None


# 問いの問題を作ったときに, 前の問い (question) から引き継いだモデル. problem と
# result は Carried と同じもの. 前の問いでは, 別の問いを足すために, 後から別のモデル
# を選び直せる. そのときにこの問いの比べる相手まで替わると, 始まりにしたのとは別の
# モデルと比べることになるので, 作ったときのものを残す
class Inherited(Record):
    question: str
    problem: Identifier
    result: Identifier


# 前提の答えで選んだ層. question は層を選んだ答えのある問い, measure は測った結果の番
# 号, layer は選んだ層 (問題を作るときは, 画面で見ていたものを送る)
class LayerStart(Record):
    question: str
    measure: Identifier
    layer: LayerPick


# 問いの問題を作ったときに, 前提の答えで選んだ公開のモデルの層から始めた記録. 前提の答
# えは後で直せるので, 作ったときのものを残す. conclusion だけは, 選んだ層が替わったこと
# を知らせるために, 見て認めた答えの番号に進める (初めは, 層を選んだ答えの番号). data は
# 層を測ったデータ, placed はそのデータを問題に入れたか (前の問題のデータを引き継いだか,
# 入れられなければ偽), left は入れられなかった理由, unset はモデルと層を問題の設定に書け
# なかった理由
class Begun(LayerStart):
    conclusion: Annotated[int, Field(strict=True, ge=1)]
    model: LayerModel
    data: EvaluationData
    placed: bool = False
    left: OptionalText = None
    unset: OptionalText = None

    def is_blank(self) -> bool:
        """
        前の問題から引き継がずに作った問題かを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        blank: bool
            引き継いでいなければ True. 層を測ったデータは, 引き継がない問題にだけ入れる
        """
        blank = self.placed or self.left is not None

        return blank


# 問い. episodes は, 方策を動かして比べてもどちらが良いか決まらなかったときに, 1 度
# だけ増やした回数. 評価の回数を替えると前の答えに見直しの印が付くので, 問いに書く.
# reused は, 新しい方策を学習した環境が違っても前と同じ環境で比べると選んだときの, その
# 新しい環境の中身の印 (学習し直して環境が変われば, もう一度選んでもらう). uncarried
# は, 問題を作ったときに, 前の問題で選んだモデルの定義を引き継げなかったか (テンプレートから
# 始まることを問題のページで伝える). uncarried_settings は, 段階が答えずに, そのモデル
# の学習の設定を渡せなかったか (渡した後に段階が引き継がなかった理由は, 学習を始める
# 画面が伝えるので入れない). inherited が無いのは, 問題をまだ作っていないか, 記録する
# ようになる前に作ったか, 引き継ぐモデルが無かった問い. evaluation_choice は, 評価がま
# だ決まっていない間だけ持つ (None なら前の問いと同じ). 評価が決まれば evaluation だけ
# を見ればよいように, None に戻す. held_digests は, 問題にテーマのデータを渡したときに,
# テーマの評価に取り分けてあった行の中身の値 (関数の held_digests の値). その行を除いて
# 渡しているので, 後で行を取り直すと, 新しい行がこの問題の学習に入っていることになる.
# 問題のデータから行を除き直したときは, そのとき見た評価の分を足す. テーマのデータを渡し
# ていないか, 記録するようになる前に作った問題では None. begun は, 選んだ層から始めた
# 問題だけが持つ. borrows は, この問いの問題に推論の結果が無い間, 前の問いで選んだモデル
# を作り直さずに測って答えると選んだか
class Question(QuestionBase):
    id: str
    evaluation_choice: Optional[str] = None
    passed: Optional[Passed] = None
    held_digests: Optional[list[Digest]] = None
    separated: Optional[Separated] = None
    uncarried: bool = False
    uncarried_settings: bool = False
    inherited: Optional[Inherited] = None
    begun: Optional[Begun] = None
    borrows: bool = False
    episodes: Optional[RowCount] = None
    started: Optional[Started] = None
    reused: Optional[Digest] = None
    kept: Optional[Kept] = None
    conclusions: list[Conclusion] = []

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


# 答えを確定する問いか, 次の問いとして送る項目. 評価と前提は, 送る人でなく
# 保存する側が決める (評価は evaluation_choice で選んだものか, 選ばなければこの問い
# のものにし, 前提は確定した答えにする)
class QuestionDraft(Record):
    text: Text
    kind: Kind
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    compare: list[Text] = []
    evaluation_choice: Optional[str] = None

    @model_validator(mode="after")
    def check_kind(self) -> "QuestionDraft":
        """
        問い方に合わない項目を断る関数

        Parameters
        ----------
        None

        Returns
        ----------
        self: QuestionDraft
            そのままの問い

        Raises
        ----------
        ValueError
            QuestionInput と同じ場合
        """
        check_question_kind(self.kind, self.compare, self.margin)

        return self


# テーマを新しく置くときに送る項目. question を送れば, 評価も問題も無い 1 つ目の
# 問いを一緒に作る
class ThemeStart(ThemeInput):
    question: Optional[QuestionDraft] = None


# 問題の無い問いに答えて, 次の問いへ進むときに送る項目. conclusion と next_question
# の送り方は AnswerInput と同じ
class QuestionAnswer(Seen):
    question: QuestionDraft
    conclusion: Optional[ConclusionDraft] = None
    next_question: Optional[QuestionDraft] = None


# 答えを確定して次の問いへ進むときに送る項目. goal は問題がまだテーマに付いてい
# ないときだけ, evaluation は問いがまだ評価を持たないときだけ送る. with_problem は,
# 次の問いの問題も一緒に作るか (作らなければ, 次の問いは評価も問題も無い問いにな
# る). revision は人が見ていたテーマのバージョンで, 付いていなければ送らない.
# conclusion を送らなければ, 前に確定した答えのまま次の問いだけを足し,
# next_question を送らなければ, 答えだけを確定する.
# result は人が見ていた推論の結果, chosen は並べたモデルから人が選ん
# だもの (選んでいなければ送らない. 送れば result と同じ), measurement は前のモデルと
# 同じ行で測った結果で, 無ければ送らない (書いている間に新しい結果が出たことに
# 気付けるようにするため). previous は人が見ていた前のモデルの推論の結果で,
# 引き継ぐモデルを選んだときと, 前に確定した答えで選んだ前のモデルから次の問いを
# 始めるときに送る. borrows は, 次の問いで, この問いで選んだモデルを作り直さずに使うか
# (使えない問いなら, 送っても使わない)
class AnswerInput(Record):
    revision: Optional[str] = None
    result: Optional[Identifier] = None
    chosen: Optional[Identifier] = None
    measurement: Optional[Identifier] = None
    previous: Optional[Identifier] = None
    goal: OptionalText = None
    evaluation: Optional[EvaluationInput] = None
    question: QuestionDraft
    conclusion: Optional[ConclusionDraft] = None
    next_question: Optional[QuestionDraft] = None
    with_problem: bool = True
    borrows: bool = False


# 評価用の行で測るときに送る項目. kind, line, margin は書きかけの問いのもの.
# evaluation は, 問いがまだ評価を持たないときだけ送る, 書きかけの評価 (答え
# を確定するときと同じもの). reuse は, 測った結果を出している画面で線や問い方だけ
# を直したときに真にして, 測り直さずに答えだけを求め直す. chosen は, 並べたモデルから
# 人が選んだものの, 推論の結果の識別子 (選んでいなければ None)
class MeasureInput(Record):
    kind: Kind
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    evaluation: Optional[EvaluationInput] = None
    reuse: bool = False
    chosen: Optional[Identifier] = None


# 足す件数の目安を頼むときに送る項目. measurement は見ていた測った結果の番号 (測れてい
# なければ None), ほかは測るときに送った項目と同じ (reuse は見ない)
class NeededInput(MeasureInput):
    measurement: Optional[Identifier]


# 評価に行を足すときに送る項目. data は足すデータの場所と読み込みの設定, key_columns は
# 同じ人や物を表す列の名前. kind から chosen までは, 測るときに送った項目 (MeasureInput)
# と同じ. measurement は見ていた測った結果の番号, revision は見ていたテーマのバージョン
# (まだテーマに付いていない問題では None). left_digest は, 評価から外れた行を足し直すと
# きの, 前に足したデータの中身の値 (items_view の left の digest. 新しいデータでは None)
class ItemsInput(Record):
    # 列の名前の端の空白を落とすと, データの列と合わなくなる
    model_config = ConfigDict(str_strip_whitespace=False)

    data: EvaluationData
    key_columns: list[Text] = []
    kind: Kind
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    evaluation: Optional[EvaluationInput] = None
    measurement: Optional[Identifier] = None
    chosen: Optional[Identifier] = None
    revision: Optional[str] = None
    left_digest: Optional[Digest] = None


# 方策を動かし始めるときに送る項目. simulator は, 環境が実機につながらないことを人が
# 確かめたか (同じ環境では 1 度だけ聞く), more は, 決まらなかったので回数を増やすか
class TrialInput(Record):
    simulator: bool = False
    more: bool = False
    kind: Kind = "choose"
    line: Optional[Number] = None
    margin: Optional[Margin] = None
    environment: Optional[Literal["previous", "own"]] = None


# 層ごとに測ってもらうモデル. 公開のモデルなら name (Hugging Face の名前か, 保存した場
# 所) と revision (版), 推論パッケージなら bundle (識別子). どちらか 1 つかと, 今ある
# かは, 測る推論の段階が確かめる
class AskedModel(Record):
    name: OptionalText = None
    revision: OptionalText = None
    bundle: Optional[Identifier] = None


# モデルの層ごとに測ってもらうときに送る項目. data は評価のデータ, metric は測る項目,
# target は層から読み取る答えの列, positive は当てたいクラス (クラスを 1 つ選ぶ項目だ
# け), id_column は件を見分ける列, group_column は組に分けるときに離さないまとまりの
# 列, untrained は比べる相手として重みが乱数の同じモデルも測るか, limit は測る件数の
# 上限. 書かない項目は, 推論の段階が決める. データの列とクラスの名前は空白で始まること
# があり, 除くと見つからなくなるので, 前後の空白を除かない
class LayersInput(Record):
    model_config = ConfigDict(str_strip_whitespace=False, allow_inf_nan=False)

    model: AskedModel
    data: EvaluationData
    metric: Item
    target: Annotated[str, Field(pattern=r"\S", max_length=MAX_TEXT_CHARS)]
    positive: OptionalText = None
    id_column: OptionalText = None
    group_column: OptionalText = None
    untrained: bool = True
    limit: Optional[RowCount] = None


# どの問いで, 層ごとの何の測定を頼んだか (layers.json の中身). id は推論の段階の結果の
# 番号. 測った結果そのものは推論の段階に残る
class AskedLayers(Record):
    question: str
    id: Identifier
    asked_at: AwareDatetime
    asked: LayersInput


class LayersFile(Record):
    items: list[AskedLayers] = []


# まだテーマに付いていない問題を測るために, 先に取り分けた行 (first.json の中身).
# theme と evaluation は, 答えを確定したときに作るテーマと評価の識別子, bundle は
# 学習に使った行を見分けた推論パッケージ, data は評価に使う行の表, added と dropped は
# Evaluation と同じもの (評価がまだテーマに無いので, 行を足しても識別子は替えない). back
# は, 答えを確定した後に取り直した行を使わず, 元の取り分け方に戻って, テーマの評価の行で
# 測っている間の dropped (戻っていなければ None). 行の表の無い記録は, 測り直した回数だけ
# を残すもの (theme_moves の looks_record)
class FirstRows(Record):
    theme: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
    evaluation: str
    bundle: Identifier
    data: EvaluationData
    made: SetAside
    added: list[Added] = []
    dropped: list[Dropped] = []
    back: Optional[list[Dropped]] = None


# まだテーマに付いていない問題の方策を動かすために, 先に残した環境 (trial.json の中身).
# theme と evaluation は FirstRows と同じ. run は動かす方策を学習した実験, data は残した
# 環境の場所と動かし方, simulated_at は環境が実機につながらないことを人が確かめた時刻,
# episodes は増やした回数
class FirstTrial(Record):
    theme: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
    evaluation: str
    problem: Identifier
    run: Identifier
    data: EvaluationData
    simulated_at: AwareDatetime
    episodes: Optional[RowCount] = None


# テーマを直すときに送る項目
class ThemeEdit(ThemeInput, Seen):
    pass


# テーマ (theme.yaml の中身)
class Theme(ThemeInput):
    format_version: Annotated[
        Literal[19], BeforeValidator(upgrade_version)
    ] = FORMAT_VERSION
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
        するため. 前に保存した記録が読めなくなるので, 後から厳しくしない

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
            if item.evaluation not in {None, *evaluations}:
                raise ValueError("無い評価を使う問いがあります。")
            if item.evaluation_choice not in {
                None,
                NEW_EVALUATION,
                *evaluations,
            }:
                raise ValueError("無い評価を選んだ問いがあります。")
            for premise in item.premises:
                found = questions.get(premise.question)
                if found is None or not found.conclusions:
                    raise ValueError("無い結論を前提にした問いがあります。")
        if has_loop(premise_links(self)):
            raise ValueError("問いの前提が輪になっています。")

        return self

    @model_validator(mode="wrap")
    @classmethod
    def read_older(
        cls, value: Any, read: ModelWrapValidatorHandler["Theme"]
    ) -> "Theme":
        """
        前の版の記録を読んだときに, 今の版で要る記録を補う関数

        Parameters
        ----------
        value: Any
            読む中身
        read: ModelWrapValidatorHandler[Theme]
            中身を確かめて読む処理

        Returns
        ----------
        theme: Theme
            読んだテーマ. 比べる環境を替えた問いに引き継いだモデルの記録が無い版
            (LINKED_VERSION より前) では, link_environments で補ったもの
        """
        theme = read(value)
        version = (
            value.get("format_version") if isinstance(value, Mapping) else None
        )
        if type(version) is int and version < LINKED_VERSION:
            link_environments(theme)

        return theme

    def evaluation(self, evaluation_id: Optional[str]) -> Optional[Evaluation]:
        """
        評価を識別子で探す関数

        Parameters
        ----------
        evaluation_id: Optional[str]
            評価の識別子. 評価の無い問いでは None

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


def ancestors(theme: Theme, question: Question) -> list[Question]:
    """
    前提をさかのぼって着く問いを, 近い順に返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    found: list[Question]
        直接の前提, その前提の前提の順の問い. 同じ近さでは前提に並べた順で, 2 つの
        道から着く問いは近いほうに 1 度だけ入れる
    """
    found: dict[str, Question] = {}
    near = [question]
    while near:
        asked = [
            theme.question(premise.question)
            for item in near
            for premise in item.premises
        ]
        near = []
        for source in asked:
            # 確かめる前の問いでは輪になっていることがあるので, 自分は入れない
            if source and source.id not in {question.id, *found}:
                found[source.id] = source
                near.append(source)

    return list(found.values())


def had_problem(question: Question) -> bool:
    """
    問題を付けたことのある問いかを返す関数

    Parameters
    ----------
    question: Question
        問い

    Returns
    ----------
    had: bool
        今付いているか, 前に確定した答えに問題が残っていれば True. 問題を外した後も,
        その答えはモデルから出たものなので, 問題の無い問いとは分ける. 評価を持たない問い
        の答えは, 根拠にほかの問題の結果を挙げていても, 測ったものではないので False
    """
    if question.problem is not None:
        return True
    had = question.evaluation is not None and any(
        past.basis.question.problem is not None
        or any(item.problem is not None for item in past.evidence)
        for past in question.conclusions
    )

    return had


# 作ったモデルの目印にする根拠の種類. 実験を目印にするのは, 方策を動かして比べる
# 評価の問いだけ. ほかの問いの実験は, 推論の結果が無いまま確定した答えの根拠なので,
# 比べる相手にしない
MODEL_KINDS = ("result", "experiment")


# モデルを作った問題と, そのモデルの推論の結果 (推論パッケージはここからたどる).
# 方策では, 推論の結果の代わりに, 方策を学習した実験
class Model(NamedTuple):
    problem: str
    result: str


def learns_policies(theme: Optional[Theme], question: Question) -> bool:
    """
    方策を環境で動かして比べる評価の問いかを返す関数

    Parameters
    ----------
    theme: Optional[Theme]
        テーマ. 読めなければ None
    question: Question
        テーマの中の問い

    Returns
    ----------
    learns: bool
        問いの評価が, 方策を動かして比べるものなら True. テーマが読めないか, 評価の無
        い問いなら False
    """
    evaluation = theme.evaluation(question.evaluation) if theme else None
    learns = evaluation is not None and evaluation.runs_policies()

    return learns


def evidence_model(
    evidence: Sequence[Evidence],
    problem: Optional[str],
    policy: bool = False,
) -> Optional[Model]:
    """
    答えの根拠から, その問いで作ったモデルを返す関数

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠
    problem: Optional[str]
        問いに付いている問題. 付いていなければ None
    policy: bool = False
        方策を動かして比べる問いか (learns_policies の値)

    Returns
    ----------
    model: Optional[Model]
        根拠にした推論の結果 (方策を比べる問いでは, 学習した実験) のうち, 付い
        ている問題の最初のもの. 無ければ None
    """
    kind = MODEL_KINDS[1 if policy else 0]
    model = next(
        (
            Model(source[2], source[1])
            for item in evidence
            if (source := item.source()) is not None
            and item.kind == kind
            and problem in (None, item.problem)
        ),
        None,
    )

    return model


def made_from_model(theme: Theme, question: Question) -> bool:
    """
    最後に確定した答えが, 評価で測るモデルから出たものかを返す関数

    次の問いで比べる相手, 評価, 次の問題の元を, モデルのある問いから引き継ぐために使う

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    made: bool
        評価を持ち, 答えの根拠に推論の結果 (方策を比べる問いでは, 学習した実験) があれ
        ば True. 評価を持たない問いの根拠にある推論の結果は, 参考にしたものなので数え
        ない
    """
    latest = question.latest()
    if latest is None or question.evaluation is None:
        return False
    policy = learns_policies(theme, question)
    made = evidence_model(latest.evidence, None, policy) is not None

    return made


def nearest_question(theme: Theme, question: Question) -> Optional[Question]:
    """
    前提をさかのぼって一番近い, モデルを作って答えた問いを返す関数

    どの評価で測ったかは見ない. 比べる相手は previous_question で決める

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    nearest: Optional[Question]
        答えがモデルから出た (made_from_model) 一番近い問い. 無ければ None
    """
    nearest = next(
        (
            item
            for item in ancestors(theme, question)
            if made_from_model(theme, item)
        ),
        None,
    )

    return nearest


def link_environments(theme: Theme) -> None:
    """
    方策を比べる環境を前の問いから替えた問いに, 引き継いだモデルの記録を補う関数

    前の版では, 評価が違っても一番近いモデルと比べた. 記録の無いまま今の決まり
    (is_same_evaluation) で読むと, 環境を替えた問いだけが比べる相手を失う

    Parameters
    ----------
    theme: Theme
        テーマ (直接直す)

    Returns
    ----------
    None
    """
    for question in theme.questions:
        before = nearest_question(theme, question)
        latest = before.latest() if before else None
        if (
            before is None
            or latest is None
            or question.inherited is not None
            or question.evaluation in (None, before.evaluation)
            or not learns_policies(theme, question)
            or not learns_policies(theme, before)
        ):
            continue
        model = latest.carried or evidence_model(
            latest.evidence, before.problem, True
        )
        if model is not None:
            question.inherited = Inherited(
                question=before.id, problem=model.problem, result=model.result
            )


def held_digests(theme: Theme) -> frozenset[str]:
    """
    テーマの評価に取り分けた行の, 中身の値を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    digests: frozenset[str]
        SetAside の evaluation_digest の値
    """
    digests = frozenset(
        item.set_aside.evaluation_digest
        for item in theme.evaluations
        if item.set_aside is not None
    )

    return digests


def nearest_evaluation(theme: Theme, question: Question) -> Optional[str]:
    """
    「前の問いと同じ」を選んだ問いが, 前提をさかのぼって引き継ぐ評価を返す関数

    モデルを作った問いから引き継ぐ. 別の問いの評価にすると, 元の問題で取り分けた評価用
    の行が, 次の問題の学習に入ってしまう

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        評価を持たない問い

    Returns
    ----------
    evaluation: Optional[str]
        評価の識別子. モデルを作って答えた一番近い問い (nearest_question) のもの. 無け
        れば, 評価を持つ問いのうち, 問題を付けたことのある一番近いもの, ほかの一番近い
        ものの順に探す. どの問いも持たなければ None
    """
    asked = [item for item in ancestors(theme, question) if item.evaluation]
    source = (
        nearest_question(theme, question)
        or next((item for item in asked if had_problem(item)), None)
        or next(iter(asked), None)
    )
    evaluation = source.evaluation if source else None

    return evaluation


def asked_evaluation(theme: Theme, question: Question) -> Optional[str]:
    """
    問いを測る評価を返す関数

    問いの評価, 比べる相手, 問題の元, 渡すデータは, 全てこの値から決める

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    evaluation: Optional[str]
        評価の識別子. まだ決まっていなければ, evaluation_choice で選んだもの. 選んでい
        なければ nearest_evaluation の値. 新しい評価で測ると選んだか, 引き継ぐ評価が
        無ければ None
    """
    if question.evaluation is not None:
        return question.evaluation
    if question.evaluation_choice == NEW_EVALUATION:
        return None
    evaluation = question.evaluation_choice or nearest_evaluation(
        theme, question
    )

    return evaluation


def copied_choice(theme: Theme, premises: list[Premise]) -> Optional[str]:
    """
    「前の問いと同じ」を選んだ問いに, 前提の問いから写す選び方を返す関数

    「別のものを測る」と決めた後に, 問題を作らずに答えた問いを挟んでも, 決めたことを忘
    れないようにするため. 評価が決まっていない問いは, さかのぼっても見つからない

    Parameters
    ----------
    theme: Theme
        テーマ
    premises: list[Premise]
        問いの直接の前提

    Returns
    ----------
    choice: Optional[str]
        評価か選び方を持つ初めの前提の, evaluation_choice の値. その前提が評価を持つ
        か, どの前提も持たなければ None
    """
    asked = [theme.question(item.question) for item in premises]
    source = next(
        (
            item
            for item in asked
            if item and (item.evaluation or item.evaluation_choice)
        ),
        None,
    )
    choice = (
        source.evaluation_choice
        if source is not None and source.evaluation is None
        else None
    )

    return choice


def kept_choice(
    theme: Theme, question: Question, following: Question
) -> Optional[str]:
    """
    「前の問いと同じ」を選んだ次の問いに残す, evaluation_choice の値を返す関数

    前の問いの答えがモデルから出ていないと, 評価を決めるときに, もっと前の問いまでさ
    かのぼる. 問題を一緒に作っても後で作っても, 画面に出ていた前の問いの評価になるよう
    に, 選んだことにして残す

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        前の問い
    following: Question
        前の問いの答えを前提にした次の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    choice: Optional[str]
        今の値. そのままでは前の問いと違うものか, 違う回数だけ行を足した評価で測ること
        になるなら, 前の問いの評価
    """
    own = theme.evaluation(question.evaluation)
    if own is None:
        return following.evaluation_choice
    used = theme.evaluation(asked_evaluation(theme, following))
    # 行を足す前の評価は同じ評価とみなすが, そのまま引き継ぐと, 足した行が抜ける
    if (
        used is not None
        and is_same_evaluation(theme, following, own.id)
        and added_digests(used) == added_digests(own)
    ):
        return following.evaluation_choice

    return own.id


def is_eye_pair(first: Evaluation, second: Evaluation) -> bool:
    """
    同じ行を, 数字と人の目で測る評価の組かを返す関数

    比べる方法を人の目に替えると, 同じ行を使う別の評価ができる (theme_ways). 別に作っ
    た評価が, たまたま同じファイルを指しているだけのものは組にしない

    Parameters
    ----------
    first: Evaluation
        片方の評価
    second: Evaluation
        もう片方の評価

    Returns
    ----------
    paired: bool
        人の目で見る評価を含み, 取り分けた同じ行を使っていれば True (方法を替えた後
        に, 元の評価の測り方も人の目に直していることがある). 取り分けた行の場所は毎回
        違うので, 同じなら写したもの. まだ取り分けていなければ, 片方だけが人の目で見る
        評価で, 同じデータを, 比べる方法を替えたときの項目で見るものだけ
    """
    eyes = [item for item in (first, second) if item.method == "human"]
    if not eyes or first.data is None:
        return False
    if not same_data(first.data, second.data):
        return False
    taken = [item.set_aside for item in (first, second)]
    if taken[0] is not None and taken[1] is not None:
        return taken[0].evaluation_digest == taken[1].evaluation_digest
    paired = (
        taken == [None, None]
        and len(eyes) == 1
        and same_content(filled(eyes[0].metric), EYE_METRIC)
    )

    return paired


def added_digests(evaluation: Evaluation) -> list[str]:
    """
    行を足した後の評価の行の中身の値を, 足した順に返す関数

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    digests: list[str]
        Added の digest の並び. 足していなければ空
    """
    digests = [item.digest for item in evaluation.added]

    return digests


def looks_of(rows: Union[Evaluation, FirstRows]) -> int:
    """
    結果を見てから評価に行を足して, 測り直した回数を返す関数

    Parameters
    ----------
    rows: Union[Evaluation, FirstRows]
        評価か, まだテーマに無い評価の行

    Returns
    ----------
    looks: int
        今の行に入っている記録の数と, 行を取り直したときなどに外れた記録の数の和
    """
    looks = len(rows.dropped) + len(rows.added)

    return looks


def added_key(added: Added) -> tuple[str, datetime]:
    """
    行を足した記録が同じものかを見分ける値を返す関数

    Parameters
    ----------
    added: Added
        行を足した記録

    Returns
    ----------
    key: tuple[str, datetime]
        足した後の行の中身の値と, 足した時刻. 評価の識別子は, 比べる方法を替えると書き
        替わる (numbers_evaluation) ので使わない
    """
    key = (added.digest, added.added_at)

    return key


def dropped_records(
    rows: Union[Evaluation, FirstRows, None],
    *others: Union[Evaluation, FirstRows, None],
) -> list[Dropped]:
    """
    前に足したのに, 今の行には入っていない, 行を足した全ての記録を集める関数

    測り直した回数を多くも少なくも数えないように, 同じ記録は 1 つにする. 中身が違うとき
    は, 先に渡したものを使う. ただし, 行の話をしない記録 (missing が None) があれば, そ
    れを使う. 行の数はまだ数え直していないので, 評価の行が替わったときは count_missing
    を通す

    Parameters
    ----------
    rows: Union[Evaluation, FirstRows, None]
        今測る評価か行. どの行も使わなければ None
    *others: Union[Evaluation, FirstRows, None]
        同じ問いのための, ほかの行. 無ければ None

    Returns
    ----------
    dropped: list[Dropped]
        外れた記録. 足した順
    """
    given = [item for item in (rows, *others) if item is not None]
    found = [drop for item in given for drop in item.dropped]
    found += [
        Dropped(added=added, missing=added.added_rows)
        for item in given
        for added in item.added
    ]
    used = {added_key(added) for added in (rows.added if rows else ())}
    kept: dict[tuple[str, datetime], Dropped] = {}
    for drop in found:
        key = added_key(drop.added)
        if key not in kept or drop.missing is None:
            kept[key] = drop
    dropped = [
        drop
        for key, drop in sorted(kept.items(), key=lambda item: item[0][1])
        if key not in used
    ]

    return dropped


def adds_looks(evaluation: Evaluation, rows: Optional[FirstRows]) -> bool:
    """
    問題の記録に, 評価にはまだ無い, 行を足した記録があるかを返す関数

    Parameters
    ----------
    evaluation: Evaluation
        評価
    rows: Optional[FirstRows]
        評価の外にある記録. 無ければ None

    Returns
    ----------
    adds: bool
        1 つでもあれば True. その記録を消すと, 測り直した回数が減る
    """
    known = dropped_records(None, evaluation)
    adds = len(dropped_records(None, evaluation, rows)) > len(known)

    return adds


def joined_records(
    rows: Union[Evaluation, FirstRows],
    *others: Union[Evaluation, FirstRows, None],
) -> list[Dropped]:
    """
    ほかの行に足した記録を, 今の行の外れた記録に, 回数だけを数えるものとして加える関数

    人が評価を選び直したか, 問題を付け外したときに使う. 前の行の話は当てはまらない

    Parameters
    ----------
    rows: Union[Evaluation, FirstRows]
        今測る評価か行 (変えない)
    *others: Union[Evaluation, FirstRows, None]
        ほかの行. 無ければ None

    Returns
    ----------
    joined: list[Dropped]
        外れた記録. 足した順. rows の dropped にあったものはそのまま, 加えたものの
        missing は None
    """
    known = {added_key(drop.added): drop for drop in rows.dropped}
    joined = [
        known.get(added_key(drop.added))
        or drop.model_copy(update={"missing": None})
        for drop in dropped_records(rows, *others)
    ]

    return joined


def joined_rows(
    rows: FirstRows, *others: Union[Evaluation, FirstRows, None]
) -> FirstRows:
    """
    同じ問題の, 先に取り分けた行の記録を 1 つにまとめる関数

    Parameters
    ----------
    rows: FirstRows
        使う行の記録 (変えない)
    *others: Union[Evaluation, FirstRows, None]
        使わない行の記録. 無ければ None

    Returns
    ----------
    joined: FirstRows
        dropped を joined_records の値にした rows. 測り直した回数は, どれよりも少なくな
        らない
    """
    joined = rows.model_copy(update={"dropped": joined_records(rows, *others)})

    return joined


def unused_records(
    evaluation: Evaluation, held: Optional[FirstRows]
) -> list[Dropped]:
    """
    先に取り分けた行を使わずに測るか答えるときの, 外れた記録を返す関数

    Parameters
    ----------
    evaluation: Evaluation
        測るか答えるのに使う評価. held の行に替えたもの (renewed_attached) でもよい
    held: Optional[FirstRows]
        先に取り分けた行か, 取り直した行の記録. 無ければ None

    Returns
    ----------
    dropped: list[Dropped]
        外れた記録. held の行に替えた評価なら, その dropped. 元の取り分け方に戻った評価
        なら, そのときに数え直したもの
    """
    if held is None or held.made == evaluation.set_aside:
        return evaluation.dropped
    if held.back is not None and held.evaluation == evaluation.id:
        # 数え直した後で, 問いの評価を選び直したときの記録は, 評価にだけある
        counted = evaluation.model_copy(update={"dropped": held.back})
        return dropped_records(counted, evaluation)
    dropped = dropped_records(evaluation, held)

    return dropped


def first_split(evaluation: Evaluation) -> Optional[tuple[str, str]]:
    """
    後から行を足す前の, 初めに取り分けた評価を見分ける値を返す関数

    元の評価は, 使う問いが無くなれば消せるので, テーマから探さずに記録から決める

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    split: Optional[tuple[str, str]]
        初めの評価の識別子と, その評価に使う行の中身の値. 行を足していなければ, 渡した
        評価のもの. まだ取り分けていなければ None
    """
    made = evaluation.set_aside
    if made is None:
        return None
    first = evaluation.added[0] if evaluation.added else None
    split = (
        (first.evaluation, first.evaluation_digest)
        if first
        else (evaluation.id, made.evaluation_digest)
    )

    return split


def is_added_pair(first: Evaluation, second: Evaluation) -> bool:
    """
    後から行を足した評価と, 元の評価の組かを返す関数

    足した後の評価には元の評価の行が入っていて, 足した行はどのモデルも学習に使っていな
    い. そのため, 元の評価で測ったモデルとも, 足した後の行で測り直して比べられる

    Parameters
    ----------
    first: Evaluation
        片方の評価
    second: Evaluation
        もう片方の評価

    Returns
    ----------
    paired: bool
        行を足した評価を含み, 初めに取り分けた評価が同じなら True. 別々に足した評価どう
        しや, 比べる方法を人の目に替えた評価 (is_eye_pair) から足したものも同じとする.
        元の評価のデータを後で替えたか, 行を取り分け直していれば False
    """
    one, other = first_split(first), first_split(second)
    if one is None or other is None or not (first.added or second.added):
        return False
    eyed = "human" in (first.method, second.method)
    paired = one[1] == other[1] and (one[0] == other[0] or eyed)

    return paired


def origin_marks(evaluation: Evaluation) -> frozenset[str]:
    """
    元が同じ評価かを見分ける値を集める関数

    数を比べられるか (is_added_pair) ではなく, 測り直した回数を引き継ぐかを決めるための
    もの. 外れた記録には, 問題を別の評価で測ったときのものもあるので使わない

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    marks: frozenset[str]
        評価と, 今の行に足した記録に残っている足す前の評価の, 識別子と行の中身の値. 1 つ
        でも同じなら, 元は同じ評価
    """
    made = evaluation.set_aside
    marks = {evaluation.id, *([made.evaluation_digest] if made else [])}
    marks.update(item.evaluation for item in evaluation.added)
    marks.update(item.evaluation_digest for item in evaluation.added)

    return frozenset(marks)


def is_look_at(added: Added, marks: Collection[str]) -> bool:
    """
    行を足した記録が, 元が同じ評価の結果を見て足したものかを返す関数

    Parameters
    ----------
    added: Added
        行を足した記録
    marks: Collection[str]
        評価の origin_marks の値

    Returns
    ----------
    looks: bool
        足す前の評価の識別子か, 行の中身の値が, marks にあれば True
    """
    looks = added.evaluation in marks or added.evaluation_digest in marks

    return looks


def line_marks(
    marks: Collection[str], drops: Iterable[Dropped]
) -> frozenset[str]:
    """
    元が同じ評価を見分ける値に, 続けて足した記録をたどって分かるものを加える関数

    間の評価を消した後も, 2 回目より後に足した記録の元が分かるようにするためのもの

    Parameters
    ----------
    marks: Collection[str]
        評価の origin_marks の値
    drops: Iterable[Dropped]
        外れた記録. 足した順

    Returns
    ----------
    found: frozenset[str]
        marks に, その評価の結果を見て足した後の行の中身の値を, 順に加えたもの
    """
    found = set(marks)
    for drop in drops:
        if is_look_at(drop.added, found):
            found.add(drop.added.digest)

    return frozenset(found)


def origin_pairs(theme: Theme, used: Evaluation) -> list[Evaluation]:
    """
    テーマの中から, 元が同じ評価を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    used: Evaluation
        テーマの中の評価

    Returns
    ----------
    pairs: list[Evaluation]
        origin_marks の値が 1 つでも同じ評価. used も入る
    """
    marks = origin_marks(used)
    pairs = [
        item
        for item in theme.evaluations
        if not marks.isdisjoint(origin_marks(item))
    ]

    return pairs


def fitting_records(
    theme: Theme,
    used: Evaluation,
    problem: Optional[str],
    drops: Sequence[Dropped],
) -> list[Dropped]:
    """
    外れた記録のうち, 評価に書いてよいものを選ぶ関数

    テーマの評価の dropped に, 評価の外の記録か, ほかの評価の記録を書く前に, 必ず通す.
    元の違う評価の結果を見て足した記録まで書くと, その評価を使うほかの問いの回数が増え,
    問題を外しても戻らない. 選ばなかったものは問題の記録に残し, 問題が付いている間だけ
    合わせて数える (ThemeStore.looked_with)

    Parameters
    ----------
    theme: Theme
        テーマ
    used: Evaluation
        書く先の評価. まだ取り分けていないか, データを替えた評価でもよい
    problem: Optional[str]
        問いの問題の識別子. 無ければ None
    drops: Sequence[Dropped]
        外れた記録. 足した順

    Returns
    ----------
    fitting: list[Dropped]
        used か, 元が同じ評価にもうある記録と, 元が同じ評価の結果を見て足した記録. used
        がその問題のデータから取り分けた評価なら, その問題のために足した記録は全て入る
    """
    pairs, made = origin_pairs(theme, used), used.set_aside
    marks = origin_marks(used).union(*(origin_marks(item) for item in pairs))
    known = {
        added_key(drop.added)
        for item in (used, *pairs)
        for drop in dropped_records(None, item)
    }
    family = line_marks(marks, drops)
    owns = made is not None and made.problem == problem
    fitting = [
        drop
        for drop in drops
        if added_key(drop.added) in known
        or is_look_at(drop.added, family)
        or (owns and drop.added.problem == problem)
    ]

    return fitting


def carried_records(
    theme: Theme,
    used: Evaluation,
    left: Optional[Evaluation],
    problem: Optional[str],
    held: Optional[FirstRows],
) -> list[Dropped]:
    """
    問いの評価を選び直したときに, 選んだ評価に残す, 外れた記録を集める関数

    行を足した後も, 足す前の評価はテーマに残るので, 選び直せる. 結果を見て足した回数は減
    らないので, 選んだ評価に書いておく. 後で, 足した評価を消しても, 選んだ評価のデータを
    替えても残る

    Parameters
    ----------
    theme: Theme
        テーマ
    used: Evaluation
        選んだ評価 (変えない)
    left: Optional[Evaluation]
        それまで測っていた評価. 測っていなければ None
    problem: Optional[str]
        問いの問題の識別子. 無ければ None
    held: Optional[FirstRows]
        その問題の, 評価の外にある記録をまとめたもの. 無ければ None

    Returns
    ----------
    carried: list[Dropped]
        used の dropped に, used に入っていない, left と held の記録と, 元が同じ評価の,
        この問いのために足した所までの記録を加えたもの. 人が自分で選び直したので, 加えた
        記録では行の話をせず, 回数だけを数える. left と held の記録は, fitting_records
        で選んだものだけを加える
    """
    pairs = origin_pairs(theme, used)
    moved = dropped_records(None, left, held)
    seen = fitting_records(theme, used, problem, moved)
    for item in pairs:
        records = dropped_records(None, item)
        places = [
            place
            for place, drop in enumerate(records, 1)
            if drop.added.problem == problem
        ]
        seen += records[: max(places, default=0)]
    keys = {added_key(drop.added) for drop in (*used.dropped, *seen)}
    carried = [
        drop
        for drop in joined_records(used, left, held, *pairs)
        if added_key(drop.added) in keys
    ]

    return carried


def loses_looks(
    theme: Theme, evaluation: Evaluation, names: Optional[Collection[str]]
) -> bool:
    """
    評価を消すと, 結果を見てから行を足した回数が分からなくなるかを返す関数

    問いから問題を外して足す前の評価を選び直すと, 問題が無いので, 回数は選んだ評価に移ら
    ない (carried_records). その後で足した評価まで消すと, 足す前の評価を使うほかの問い
    で, 一度も足していないものとして言い切れてしまう

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation: Evaluation
        テーマの中の, 消す評価
    names: Optional[Collection[str]]
        今ある問題の識別子. 分からなければ None

    Returns
    ----------
    loses: bool
        この評価にある記録のうち, 元が同じ評価がほかに残っているのに, そのどれにも無いも
        のがあれば True. 足した問題がもう無い記録は, 数えることが無いので見ない
    """
    marks = origin_marks(evaluation)
    records = dropped_records(None, evaluation)
    others = [
        (
            not marks.isdisjoint(origin_marks(item)),
            line_marks(origin_marks(item), records),
            {added_key(drop.added) for drop in dropped_records(None, item)},
        )
        for item in theme.evaluations
        if item.id != evaluation.id
    ]

    def is_lost(added: Added) -> bool:
        known = [
            added_key(added) in keys
            for paired, line, keys in others
            if paired or is_look_at(added, line)
        ]
        return bool(known) and not any(known)

    loses = any(
        is_lost(drop.added) and (names is None or drop.added.problem in names)
        for drop in records
    )

    return loses


def lineage_digests(evaluation: Evaluation) -> frozenset[str]:
    """
    評価と, 後から行を足す前の全ての評価の, 行の中身の値を集める関数

    評価の行をどの問題のデータから取り分けたかは, 行を足しても変わらない. 問いの記録に
    残した中身の値が, 足す前のものでも同じ評価の行だと分かるようにするためのもの

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    digests: frozenset[str]
        evaluation_digest の値. まだ取り分けていなければ空
    """
    made = evaluation.set_aside
    digests = [item.evaluation_digest for item in evaluation.added]
    if made is not None:
        digests.append(made.evaluation_digest)

    return frozenset(digests)


def included_digests(evaluation: Evaluation) -> frozenset[str]:
    """
    評価の行に全ての行が入っている評価の, 行の中身の値を集める関数

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    digests: frozenset[str]
        渡した評価と, 行を足す前の評価の, evaluation_digest の値. 足すときに引き継がなか
        った行 (lost) があれば, それより前の評価は入れない. まだ取り分けていなければ空
    """
    made = evaluation.set_aside
    digests = [made.evaluation_digest] if made else []
    for item in reversed(evaluation.added):
        if item.lost:
            break
        digests.append(item.evaluation_digest)

    return frozenset(digests)


def extra_rows(evaluation: Evaluation, seen: frozenset[str]) -> int:
    """
    評価に使う行のうち, もう数えた評価に無い行を数える関数

    Parameters
    ----------
    evaluation: Evaluation
        行を取り分けた評価
    seen: frozenset[str]
        もう数えた評価の, 行の中身の値 (included_digests の値)

    Returns
    ----------
    rows: int
        行を足す前の評価を数えてあれば, その後に足した行の数. ほかは全ての行の数. ま
        だ取り分けていなければ 0
    """
    made = evaluation.set_aside
    rows = made.evaluation_rows if made else 0
    for item in reversed(evaluation.added):
        if item.evaluation_digest in seen:
            return rows - item.before_rows
        # その後に足した行のうち, 引き継がなかったものの数は分からない
        if item.lost:
            break

    return rows


def is_replaced(theme: Theme, evaluation: Evaluation) -> bool:
    """
    後から行を足した評価がほかにあり, 元の評価を選ぶことが無くなったかを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation: Evaluation
        テーマの中の評価

    Returns
    ----------
    replaced: bool
        同じ測り方のまま, その評価に行を足した評価がテーマにあれば True
    """
    count = len(evaluation.added)
    replaced = any(
        is_added_pair(item, evaluation)
        and item.method == evaluation.method
        and len(item.added) > count
        and added_digests(item)[:count] == added_digests(evaluation)
        for item in theme.evaluations
    )

    return replaced


def is_same_evaluation(
    theme: Theme, question: Question, evaluation_id: Optional[str]
) -> bool:
    """
    問いを測る評価が, 渡した評価と同じものかを返す関数

    評価の違うモデルどうしは, 値を比べられない. 同じかどうかは, どこでもこの関数で決
    める (所ごとに決めると, 比べる相手と, 画面に出すことが食い違う)

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)
    evaluation_id: Optional[str]
        見比べる評価の識別子

    Returns
    ----------
    same: bool
        同じ識別子か, 比べる方法を替えた組 (is_eye_pair) か, 後から行を足した組
        (is_added_pair) なら True. 方策では, 比べる環境を替えると別の評価になるので, 問
        題を作ったときにモデルを引き継いだ問いの評価も同じとみなす. どちらかの評価が決
        まっていなければ False
    """
    used = theme.evaluation(asked_evaluation(theme, question))
    other = theme.evaluation(evaluation_id)
    if used is None or other is None:
        return False
    if (
        used.id == other.id
        or is_eye_pair(used, other)
        or is_added_pair(used, other)
    ):
        return True
    kept = question.inherited
    before = theme.question(kept.question) if kept else None
    same = (
        before is not None
        and before.evaluation == evaluation_id
        and used.runs_policies()
        and other.runs_policies()
    )

    return same


def previous_question(theme: Theme, question: Question) -> Optional[Question]:
    """
    前のモデルを引き継いで比べる問いを返す関数

    直接の前提にモデルが無いか, 別の評価で測っていれば, その前提へさかのぼる. モデルを
    作らずに答えた問いや, 別のものを測った問いを間に挟んでも, その前のモデルと比べられ
    るようにするため

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    previous: Optional[Question]
        前提をさかのぼって着く問いのうち, 同じ評価で測り (is_same_evaluation), 答えがモ
        デルから出た (made_from_model) 一番近いもの. 問題を作ったときにモデルを引き継
        いだ問いがあれば, それを先に見る. 無ければ None
    """
    kept = question.inherited
    asked = sorted(
        ancestors(theme, question),
        key=lambda item: kept is None or item.id != kept.question,
    )
    previous = next(
        (
            item
            for item in asked
            if made_from_model(theme, item)
            and is_same_evaluation(theme, question, item.evaluation)
        ),
        None,
    )

    return previous


def can_borrow(theme: Theme, question: Question) -> bool:
    """
    前の問いで選んだモデルを, 作り直さずに使える問いかを返す関数

    初めに扱うのは, 取り分けた行で測る評価だけ. 方策, 人の見比べ, 新しい期間で測る評価で
    は使わない

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    can: bool
        「使ってよいか」の問いで, 評価に使う行を取り分けてあり, 同じ評価で測った前の問い
        が「どれにするか」なら True. 言い切れずに「どうなっているか」に替えて答えたなら,
        その問いも含める. モデルが残っているかは見ない
    """
    used, latest = theme.evaluation(question.evaluation), question.latest()
    previous = previous_question(theme, question)
    answered = latest is not None and latest.borrowed is not None
    can = (
        (
            question.kind == "usable"
            or (question.kind == "describe" and answered)
        )
        and used is not None
        and used.method == "fixed"
        and used.set_aside is not None
        and previous is not None
        and previous.kind == "choose"
    )

    return can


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


def compared_premise(theme: Theme, question: Question) -> Optional[Premise]:
    """
    比べる相手にする前のモデルの問いが直接の前提でないときに, その結論を返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    compared: Optional[Premise]
        previous_question の値と, その最後の結論の番号. 直接の前提か, 同じ評価で比べ
        る前のモデルが無いか, 測って比べない, 評価の無い問いなら None
    """
    if question.evaluation is None:
        return None
    previous = previous_question(theme, question)
    latest = previous.latest() if previous else None
    if previous is None or latest is None:
        return None
    direct = {item.question for item in question.premises}
    compared = (
        None
        if previous.id in direct
        else Premise(question=previous.id, conclusion=latest.version)
    )

    return compared


def current_basis(theme: Theme, question: Question) -> Basis:
    """
    問い, 問いが使う評価, 前提と比べる相手の結論の, 今の中身を返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    basis: Basis
        問いと評価の中身と, 直接の前提の問いと, 比べる相手にする問いの, 最後の
        結論の番号. 評価の無い問いでは, 評価の中身は None

    Raises
    ----------
    ValueError
        無い評価か, 結論の無い問いを指す場合 (check_links を通した
        テーマでは起きない)
    """
    evaluation = theme.evaluation(question.evaluation)
    if evaluation is None and question.evaluation is not None:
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
    basis = Basis(
        question=BasisQuestion(
            text=question.text,
            line=question.line,
            margin=question.margin,
            compare=list(question.compare),
            problem=question.problem,
        ),
        evaluation=evaluation and evaluation.model_copy(deep=True),
        premises=premises,
        compared=compared_premise(theme, question),
    )

    return basis


def filled(record: Record, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    """
    記録のうち, 書いてある項目だけを返す関数

    空の項目を除き, 書いていないことと空を書いたことを同じにする. 記録の形に
    任意の項目を後から足しても, 前に残した中身を読むときに既定の値が入るので,
    今の中身と同じになる. データの読み方の設定の中は, 空の値にも意味がある
    のでそのまま残す

    Parameters
    ----------
    record: Record
        記録
    exclude: tuple[str, ...] = ()
        除く項目の名前 (中の記録には効かない)

    Returns
    ----------
    content: dict[str, Any]
        項目の名前から値への表 (中の記録も同じ形にしたもの)
    """
    content: dict[str, Any] = {}
    for name in type(record).model_fields:
        value = getattr(record, name)
        if name in exclude or value is None or value in ("", [], {}):
            continue
        if isinstance(value, Record):
            value = filled(value)
        elif isinstance(value, list):
            value = [
                filled(item) if isinstance(item, Record) else item
                for item in value
            ]
        content[name] = value

    return content


def same_content(first: Any, second: Any) -> bool:
    """
    2 つの中身が同じかを返す関数

    Parameters
    ----------
    first: Any
        片方の中身 (JSON にできる値)
    second: Any
        もう片方の中身

    Returns
    ----------
    same: bool
        辞書のキーの順と, 1 と 1.0 の違いのほかが同じなら True. 0 と false は
        違うものとする
    """
    same = bool(content_version(first) == content_version(second))

    return same


def question_content(question: BasisQuestion) -> dict[str, Any]:
    """
    問いのうち, 変わると答えを見直す項目を返す関数

    Parameters
    ----------
    question: BasisQuestion
        問いの中身

    Returns
    ----------
    content: dict[str, Any]
        線, 気にしない差の範囲, 比べるもの (順をそろえたもの). 文と問題は,
        直しても答えの元が変わらないので除く
    """
    content = filled(question, ("text", "problem"))
    if "compare" in content:
        content["compare"] = sorted(content["compare"])

    return content


def shared_evaluation(evaluation: Evaluation) -> dict[str, Any]:
    """
    評価を, 段階のアプリに渡す形 (ML-Quest の評価の形) にする関数

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    content: dict[str, Any]
        取り分けた記録, 確かめた時刻, 行を足した記録と外れた記録のほかの, 書いてある項
        目
    """
    hidden = ("set_aside", "simulated_at", "added", "dropped")
    content = filled(evaluation, hidden)

    return content


def evaluation_content(
    evaluation: Optional[Evaluation],
) -> Optional[dict[str, Any]]:
    """
    評価のうち, 変わると答えを見直す項目を返す関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        評価

    Returns
    ----------
    content: Optional[dict[str, Any]]
        評価の識別子と, 測り方の中身のバージョン (ML-Quest の
        evaluation_version. 名前を直しただけなら測った数は変わらないので,
        名前は入らない). 取り分けたことは, データの場所に表れる. 識別子は,
        名前にしか違いの出ていない別の評価に替えたことが分かるように入れる.
        評価が無ければ None
    """
    if evaluation is None:
        return None
    content = {
        "id": evaluation.id,
        "version": evaluation_version(shared_evaluation(evaluation)),
    }

    return content


def same_reading(
    first: Optional[EvaluationData], second: Optional[EvaluationData]
) -> bool:
    """
    2 つのデータの読み方が同じかを返す関数 (場所は見ない)

    Parameters
    ----------
    first: Optional[EvaluationData]
        片方のデータ
    second: Optional[EvaluationData]
        もう片方のデータ

    Returns
    ----------
    same: bool
        読み込みと, 読み方の設定が同じなら True. どちらかが無ければ, 両方
        とも無いときだけ True
    """
    if first is None or second is None:
        return first is second
    same = same_content(
        filled(first, ("source",)), filled(second, ("source",))
    )

    return same


def same_data(
    first: Optional[EvaluationData], second: Optional[EvaluationData]
) -> bool:
    """
    2 つのデータの場所と読み方が同じかを返す関数

    Parameters
    ----------
    first: Optional[EvaluationData]
        片方のデータ
    second: Optional[EvaluationData]
        もう片方のデータ

    Returns
    ----------
    same: bool
        場所も読み方も同じなら True
    """
    places = [item.source if item else None for item in (first, second)]
    same = places[0] == places[1] and same_reading(first, second)

    return same


def same_rows(
    evaluation: Evaluation, data: EvaluationData, made: SetAside
) -> bool:
    """
    取り分けた評価の行と残りの行が, 取り分け直したものと同じかを返す関数

    同じデータから取り分け直しても, 前のモデルが分け方を変えて学習し直して
    いれば別の行になる. そのため, 取り分ける前のデータではなく, 取り分けた表
    を比べる

    Parameters
    ----------
    evaluation: Evaluation
        評価
    data: EvaluationData
        取り分け直した, 評価に使う行の表
    made: SetAside
        取り分け直した記録

    Returns
    ----------
    same: bool
        評価に使う行の中身と読み方も, 残りの行の中身も同じなら True. まだ
        取り分けていない評価なら False
    """
    taken = evaluation.set_aside
    same = (
        taken is not None
        and taken.evaluation_digest == made.evaluation_digest
        and taken.rest_digest == made.rest_digest
        and same_reading(evaluation.data, data)
    )

    return same


def kept_evaluations(theme: Theme, evaluation_id: str) -> list[Evaluation]:
    """
    答えに残した評価の中身のうち, 渡した評価のものを集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation_id: str
        評価の識別子

    Returns
    ----------
    kept: list[Evaluation]
        結論と「このままでよい」に残した評価 (テーマの中のものなので, 直すと
        テーマも変わる)
    """
    kept = [
        basis.evaluation
        for question in theme.questions
        for basis in (
            *(past.basis for past in question.conclusions),
            *([question.kept.basis] if question.kept else []),
        )
        if basis.evaluation and basis.evaluation.id == evaluation_id
    ]

    return kept


def use_set_aside(
    theme: Theme, evaluation: Evaluation, data: EvaluationData, made: SetAside
) -> None:
    """
    評価のデータを, 取り分けた評価の行に替える関数

    測る行を決めただけで, 答えも線も変わっていないので, 確定した答えに見直し
    の印を付けない. 答えに残した評価の中身のうち, 替える前の評価と同じデータ
    を指すものと, 前にも全く同じ行を取り分けていたものを一緒に替える. 前と
    違う行になったなら, その答えは別の行で測ったものなので替えず, 印を残す.
    ほかの項目はそのまま残すので, 測る項目などを替えて付いていた印は, その
    項目を元に戻すまで消えない

    Parameters
    ----------
    theme: Theme
        テーマ (中を直す)
    evaluation: Evaluation
        テーマの中の評価
    data: EvaluationData
        評価に使う行の表
    made: SetAside
        取り分けた記録

    Returns
    ----------
    None
    """
    before = evaluation.data
    kept = [
        item
        for item in kept_evaluations(theme, evaluation.id)
        if same_data(item.data, before) or same_rows(item, data, made)
    ]
    for item in (evaluation, *kept):
        item.data = data.model_copy(deep=True)
        item.set_aside = made.model_copy(deep=True)


def use_environment(
    theme: Theme, evaluation: Evaluation, data: EvaluationData
) -> None:
    """
    評価の環境を, テーマに残したコピーに替える関数

    環境の置き場所を替えただけで中身は同じなので, 確定した答えに見直しの印を付け
    ない. 答えに残した評価の中身のうち, 替える前と同じ環境を指すものも一緒に替える

    Parameters
    ----------
    theme: Theme
        テーマ (中を直す)
    evaluation: Evaluation
        テーマの中の評価
    data: EvaluationData
        テーマに残した環境の場所と, 動かし方

    Returns
    ----------
    None
    """
    before = evaluation.data
    kept = [
        item
        for item in kept_evaluations(theme, evaluation.id)
        if same_data(item.data, before)
    ]
    for item in (evaluation, *kept):
        item.data = data.model_copy(deep=True)


def numbers_content(evidence: list[Evidence]) -> list[dict[str, Any]]:
    """
    根拠の数の表を, 並べ方によらずに比べられる形にする関数

    Parameters
    ----------
    evidence: list[Evidence]
        結論の根拠

    Returns
    ----------
    tables: list[dict[str, Any]]
        数の表の, 書いてある項目 (表も行も順をそろえたもの)
    """
    tables = []
    for item in evidence:
        if item.numbers is not None:
            table = filled(item.numbers)
            table["rows"] = sorted(table["rows"], key=content_version)
            tables.append(table)
    tables = sorted(tables, key=content_version)

    return tables


def answer_content(conclusion: Conclusion) -> dict[str, Any]:
    """
    結論のうち, 変わると次の問いに響く項目を返す関数

    Parameters
    ----------
    conclusion: Conclusion
        結論

    Returns
    ----------
    content: dict[str, Any]
        答え, 答えの値, 限界 (順をそろえたもの), 数の表と, 引き継いだ前のモデル
        の推論の結果 (新しいモデルを引き継いだなら None). 答えの成り立つ条件が
        変われば次の問いにも響くので, 限界も入れる. 数の表は答えそのものなので,
        文が同じでも数を直せば次の問いに響く. ほかの根拠と次にすることは入れない
    """
    carried = conclusion.carried
    previous = carried and carried.pick == "previous"
    content = {
        "answer": conclusion.answer,
        "verdict": conclusion.verdict,
        "limits": sorted(conclusion.limits),
        "numbers": numbers_content(conclusion.evidence),
        "previous": carried.result if carried and previous else None,
    }

    return content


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


def same_premise(source: Question, number: Optional[int]) -> bool:
    """
    前提にした結論と, 前提の問いの今の結論の答えが同じかを返す関数

    Parameters
    ----------
    source: Question
        前提の問い
    number: Optional[int]
        前提にした結論の番号. 前提にしていなければ None

    Returns
    ----------
    same: bool
        答えが同じなら True (確定し直していても, 答えが同じなら変わっていない).
        前提にしていないか, その番号の結論が無ければ False
    """
    before, latest = source.conclusion(number), source.latest()
    same = (
        before is not None
        and latest is not None
        and same_content(answer_content(before), answer_content(latest))
    )

    return same


def premise_marks(
    theme: Theme, now: list[Premise], before: list[Premise]
) -> list[dict[str, str]]:
    """
    前に見た結論から答えの変わった前提に, 印を付ける関数

    見るのは直接の前提だけにする. その先の問いにも同時に印を付けると,
    どこから見直せばよいかが分からなくなるため. ただし, その先の問いのモデルと比べ
    て答えた問いは, その問いの答えも直接の元にしているので, source_marks で見る

    Parameters
    ----------
    theme: Theme
        テーマ
    now: list[Premise]
        今の前提
    before: list[Premise]
        前に見た結論の番号

    Returns
    ----------
    marks: list[dict[str, str]]
        変わった前提ごとの印 (review_marks の値と同じ形)
    """
    numbers = premise_numbers(before)
    marks = []
    for premise in now:
        source = theme.question(premise.question)
        if source is not None and not same_premise(
            source, numbers.get(source.id)
        ):
            marks.append({"target": "premise", "id": source.id})

    return marks


def source_marks(
    theme: Theme, question: Question, now: Basis, before: Basis
) -> list[dict[str, str]]:
    """
    前に見た後に答えの変わった前提と, 比べる相手の問いに, 印を付ける関数

    比べる相手の印は, 最後の答えがモデルから出た問いだけに付ける. モデルを作らずに
    答えた問いは何も比べていないので, 直接の前提の印だけで足りる

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    now: Basis
        今の中身
    before: Basis
        残した中身

    Returns
    ----------
    marks: list[dict[str, str]]
        変わったものごとの印 (review_marks の値と同じ形). 比べる相手の結論を残して
        いない中身では, 比べる相手は見ない
    """
    marks = premise_marks(theme, now.premises, before.premises)
    latest = question.latest()
    made = latest and evidence_model(
        latest.evidence, None, learns_policies(theme, question)
    )
    if made and now.compared is not None and before.compared is not None:
        marks.extend(
            {**mark, "target": "compared"}
            for mark in premise_marks(theme, [now.compared], [before.compared])
        )

    return marks


def basis_marks(
    theme: Theme, question: Question, before: Basis
) -> list[dict[str, str]]:
    """
    残した中身から変わった項目に, 印を付ける関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    before: Basis
        残した中身

    Returns
    ----------
    marks: list[dict[str, str]]
        変わったものごとの印 (review_marks の値と同じ形)
    """
    now = current_basis(theme, question)
    marks = []
    if not same_content(
        question_content(before.question), question_content(now.question)
    ):
        marks.append({"target": "question", "id": question.id})
    if not same_content(
        evaluation_content(before.evaluation),
        evaluation_content(now.evaluation),
    ):
        # 評価を外したときは, 前に使っていた評価を指す
        used = now.evaluation or before.evaluation
        marks.append({"target": "evaluation", "id": used.id if used else ""})
    marks.extend(source_marks(theme, question, now, before))

    return marks


def picked_layers(conclusion: Optional[Conclusion]) -> list[LayerSource]:
    """
    答えで選んである公開のモデルの層を集める関数

    推論パッケージの層は入れない. 途中の層から新しく組むテンプレートは, 公開のモデルを読む部
    品を使うため

    Parameters
    ----------
    conclusion: Optional[Conclusion]
        答え. 確定していなければ None

    Returns
    ----------
    picked: list[LayerSource]
        選んだ層を持つ, 測った表の元 (答えに並べた順)
    """
    tables = [
        item.numbers for item in (conclusion.evidence if conclusion else [])
    ]
    picked = [
        table.source
        for table in tables
        if table is not None
        and table.source is not None
        and table.source.layer is not None
        and table.source.model.name is not None
    ]

    return picked


def layer_weights(
    model: LayerModel, layer: Optional[LayerPick]
) -> tuple[Optional[str], Optional[str], Optional[LayerPick]]:
    """
    公開のモデルの, どの重みのどの層かを見分ける値を返す関数

    Parameters
    ----------
    model: LayerModel
        公開のモデル
    layer: Optional[LayerPick]
        層

    Returns
    ----------
    weights: tuple[Optional[str], Optional[str], Optional[LayerPick]]
        モデルの名前, 変更の番号 (分からなければ版), 層
    """
    weights = (model.name, model.commit or model.revision, layer)

    return weights


def begun_marks(theme: Theme, question: Question) -> list[dict[str, str]]:
    """
    問題を始めた層が, その層を選んだ問いの今の答えに無ければ, 印を付ける関数

    層は前提の前提の答えからも選べるので, 直接の前提だけを見ていると, 選んだ層が替わっ
    たことに気付けない

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    marks: list[dict[str, str]]
        印 (review_marks の値と同じ形). 選んだ層から始めていないか, 層が同じか, 見て認
        めた後に替わっていなければ空
    """
    begun = question.begun
    source = theme.question(begun.question) if begun else None
    if begun is None or source is None:
        return []
    now, seen = [
        [
            layer_weights(item.model, item.layer)
            for item in picked_layers(answer)
            if item.model.name == begun.model.name
        ]
        for answer in (source.latest(), source.conclusion(begun.conclusion))
    ]
    if layer_weights(begun.model, begun.layer) in now or now == seen:
        return []
    marks = [{"target": "begun", "id": source.id}]

    return marks


def renewed_begun(theme: Theme, question: Question) -> Optional[Begun]:
    """
    選んだ層から始めた記録の答えの番号を, 見て認めた今の答えに進める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    begun: Optional[Begun]
        番号を進めた記録. 選んだ層から始めていなければ None
    """
    begun = question.begun
    source = theme.question(begun.question) if begun else None
    latest = source.latest() if source else None
    if begun is None or latest is None:
        return begun
    renewed = begun.model_copy(update={"conclusion": latest.version})

    return renewed


def review_marks(theme: Theme, question: Question) -> list[dict[str, str]]:
    """
    問いに付ける見直しの印を, 残した中身と今の中身を比べて決める関数

    結論のある問いは, 最後の結論を確定したときと, その後に「このままでよい」を
    選んだときの中身と比べる. 今の全体がどちらかと同じなら印を付けず, どちら
    とも違えば新しいほうから変わった項目に付ける. 項目ごとに別の時の中身と
    比べると, 誰も見ていない組み合わせに印が付かないため

    結論の無い問いは, まだ何も測っていないので問いの線と評価は比べず, 前提の
    結論を最後に見たときとだけ比べる. 問題を始めた層は, 結論があっても無くても,
    その層を選んだ今の答えと比べる (begun_marks)

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    marks: list[dict[str, str]]
        変わったものごとの target (question, evaluation, premise, compared, begun
        のどれか. compared は, 比べる相手にした, 直接の前提でない問い, begun は, 問
        題を始めた層を選んだ問い) と id (この問い, 評価, 前提か比べる相手か層を選ん
        だ問いの識別子). 見直す所が無ければ空
    """
    latest, begun = question.latest(), begun_marks(theme, question)
    if latest is None:
        premises = question.premises
        return [*premise_marks(theme, premises, premises), *begun]
    seen = [latest.basis, *([question.kept.basis] if question.kept else [])]
    found = [basis_marks(theme, question, basis) for basis in seen]
    marks = [*(found[-1] if all(found) else []), *begun]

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
