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
  ['ml.reason', '3 日後の天気は観測の並びから予測できるため'],
  ['ml.parts.0.role', 'predict'],
  // 付録は型の「時系列予測」を選ぶので, 1 件の単位は型と同じ行にする
  ['ml.parts.0.unit', 'row'],
  ['ml.parts.0.output', 'value'],
  ['ml.parts.0.target.source', 'column'],
  ['ml.parts.0.method', 'scratch'],
  ['ml.parts.0.target.kind', 'column'],
  ['ml.parts.0.what', '3 日後の気温、湿度、気圧'],
]

/** 問いの識別子から BEFORE_DATA の答えを引く (無ければ undefined) */
export function umbrellaAnswer(id: string): unknown {
  return BEFORE_DATA.find(([key]) => key === id)?.[1]
}
