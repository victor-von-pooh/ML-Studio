/**
 * 傘の課題の問題の設定の答え (docs/TUTORIAL.md の付録と同じ). 画面の案内 (script.ts) が画面に入れる値と,
 * e2e (tutorial.spec.ts, tutorial-guide.spec.ts) が API で入れる値と確かめる値を, ここ 1 か所に置く
 * (案内と e2e と付録が, 違う答えを持たないようにするため)
 */

/** 傘の課題の問題の名前 */
export const UMBRELLA_NAME = '3 日後に折り畳み傘を持っていくか'

/**
 * 1〜4 の節と, 5 の節の手元のデータの前までの付録の答え (問いの識別子と答え). 問いは答えた順に出るので,
 * 並びは画面で問いが出る順にする
 */
export const BEFORE_DATA: readonly (readonly [string, unknown])[] = [
  ['issue.owner', '自分'],
  ['issue.pain', '傘を持っていくかを決められず、濡れたり無駄に持ち歩いたりする'],
  ['issue.current', '前の日の天気予報を見て決める'],
  ['issue.kpi.name', '濡れた日と、持っていったのに降らなかった日の数'],
  ['issue.kpi.unit', '日'],
  ['issue.kpi.better', 'lower'],
  [
    'decomposition',
    [
      {
        cause: '3 日後の天気が分からない',
        lever: '3 日後の天気を予測して傘が要るかを決める',
        ml: true,
      },
    ],
  ],
  ['action.what', '3 日後に折り畳み傘を持っていくか'],
  ['action.who', '自分'],
  ['action.when', 'その日の朝'],
  ['ml.use', true],
  ['ml.parts.0.role', 'predict'],
  // 付録は型の「時系列予測」を選ぶので, 1 件の単位は型と同じ行にする
  ['ml.parts.0.unit', 'row'],
  ['ml.parts.0.output', 'value'],
  ['ml.parts.0.target.source', 'column'],
  ['ml.parts.0.method', 'scratch'],
  ['ml.parts.0.target.kind', 'column'],
  ['ml.parts.0.what', '3 日後の気温、湿度、気圧'],
]

/**
 * 「読み方を決める」で付ける列の名前 (気象庁の CSV の列の名前の行の名前と, 付ける名前). 2 章の手順と同じ.
 * 気象庁の CSV は 1 つの項目が値と品質情報の列に分かれ, 品質情報の列は最初から使わない列に分けてある
 */
export const SHAPE_NAMES: readonly (readonly [string, string])[] = [
  ['年月日', 'date'],
  ['平均気温(℃)', 'temp_mean'],
  ['最高気温(℃)', 'temp_max'],
  ['最低気温(℃)', 'temp_min'],
  ['降水量の合計(mm)', 'rain'],
  ['日照時間(時間)', 'sunshine'],
  ['平均風速(m/s)', 'wind'],
  ['平均湿度(％)', 'humidity'],
  ['平均海面気圧(hPa)', 'pressure_sea'],
  ['平均現地気圧(hPa)', 'pressure'],
  ['平均雲量(10分比)', 'cloud'],
]

/** 「読み方を決める」で「使う」のチェックを外す列の名前の行の名前 (2 章の手順の天気概況) */
export const SHAPE_UNUSED = /^天気概況/

/** 「読み方を決める」で足す作る列 (降水量が 1 mm 以上の日を 1 にする, 傘が要るかの列) */
export const SHAPE_DERIVE = { name: 'umbrella', from: 'rain', value: '1' } as const

/** 観測の列のうち, 予測の時点では分からない列 (2 段目. 1 段目はこれに `umbrella` を足す) */
const UNKNOWN = ['temp_max', 'temp_min', 'rain', 'sunshine', 'wind', 'pressure_sea', 'cloud']

/** 手元のデータを入れた後の, 5 の節の 1 段目の残りの付録の答え (問いが出る順) */
export const FIRST_PART_AFTER_DATA: readonly (readonly [string, unknown])[] = [
  ['ml.parts.0.task', 'forecasting'],
  ['ml.parts.0.target.column', 'temp_mean'],
  ['ml.parts.0.target.extra', ['humidity', 'pressure']],
  ['ml.parts.0.time_column', 'date'],
  ['ml.parts.0.available_lag', 1],
  ['ml.parts.0.horizon', 3],
  ['ml.parts.0.horizon_mode', 'point'],
  ['ml.parts.0.baseline', '3 日後も前の日と同じと答える'],
]

/** 2 段目の名前 (「段を足す」で付ける) */
export const SECOND_PART_NAME = '傘'

/**
 * 2 段目の付録の答え (問いが出る順). 段のつなぎ (`ml.parts.1.from`) は, 前の段の出力の列ごとに入れる列の
 * 名前で持つ (前の段の名前は使う人が付けるので持たない). 型の「クラス分類」で入る答えも含める
 */
export const SECOND_PART: readonly (readonly [string, unknown])[] = [
  [
    'ml.parts.1.from',
    [
      { output: 'temp_mean', column: 'temp_mean' },
      { output: 'humidity', column: 'humidity' },
      { output: 'pressure', column: 'pressure' },
    ],
  ],
  ['ml.parts.1.role', 'predict'],
  ['ml.parts.1.unit', 'row'],
  ['ml.parts.1.output', 'class'],
  ['ml.parts.1.target.source', 'column'],
  ['ml.parts.1.method', 'scratch'],
  ['ml.parts.1.target.kind', 'column'],
  ['ml.parts.1.task', 'classification'],
  ['ml.parts.1.what', 'その日に傘が要るか'],
  ['ml.parts.1.target.column', 'umbrella'],
  ['ml.parts.1.positive', '1'],
  // 2 段目はクラス分類なので, 時刻の列は「時刻の順で分けて確かめるなら、その時刻の列はどれですか」で答える
  ['ml.parts.1.split_time_column', 'date'],
  ['ml.parts.1.baseline', 'いつも傘を持っていかない'],
]

/** 6〜9 の節の付録の答え (「調整する」の欄の問いは LATER_ADJUSTED) */
export const LATER_SECTIONS: readonly (readonly [string, unknown])[] = [
  // 段に分けた問題では, 6 の節の問いは段ごとに問う
  ['ml.parts.0.information.known', ['date']],
  ['ml.parts.0.information.unknown', [...UNKNOWN, 'umbrella']],
  ['ml.parts.1.information.unknown', UNKNOWN],
  // 7 の節の 1 段目の比べる相手 (k 期前と同じ. 3 日先と 1 日前で k は 4)
  ['ml.parts.0.current', { type: 'lag', periods: 4 }],
  ['action.part', SECOND_PART_NAME],
  ['action.decision', { type: 'triage', miss_cost: 5, false_alarm_cost: 1 }],
  ['ml.parts.0.evaluation.metric', 'mae'],
  ['ml.parts.1.evaluation.metric', 'loss'],
  ['verification.success', '損がいつも持っていく場合より小さい'],
]

/** 7 の節の「調整する」の欄の付録の答え */
export const LATER_ADJUSTED: readonly (readonly [string, unknown])[] = [
  ['action.terms.action', 'に傘を持っていく'],
  ['action.terms.unit', '日'],
  ['action.basis', '濡れるのは持ち歩く手間の 5 倍くらい嫌だから'],
]

/** 3 章の付録の答えの全て (問いの識別子は重ならない) */
export const UMBRELLA_ANSWERS: readonly (readonly [string, unknown])[] = [
  ...BEFORE_DATA,
  ...FIRST_PART_AFTER_DATA,
  ...SECOND_PART,
  ...LATER_SECTIONS,
  ...LATER_ADJUSTED,
]

/** 問いの識別子から付録の答えを引く (無ければ undefined) */
export function umbrellaAnswer(id: string): unknown {
  return UMBRELLA_ANSWERS.find(([key]) => key === id)?.[1]
}

/** 6 章で「前提を変えて試す」の見逃しの損に入れる値 (付録の損得の 5 から下げる) */
export const TRIAL_MISS_COST = '2'

/** 問題の見逃しの損が既に TRIAL_MISS_COST のとき (前に試した値を問題に反映したとき) に代わりに入れる値 */
export const TRIAL_MISS_COST_ELSE = '3'

/** 6 章で傘の決め方を変えるときの, 作る列 `umbrella` の比べる値 (降水量が 5 mm 以上の日を 1 にする) */
export const REDO_DERIVE_VALUE = '5'

/** 6 章で作り直した 2 段目を書き出すときの実験の名前 */
export const REDO_EXPERIMENT_NAME = '傘は5mm以上'
