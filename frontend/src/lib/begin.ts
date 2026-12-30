import { dataLabel } from './layers'
import { isMeasured, type AnswerTable } from './numbers'
import {
  dataSourceOf,
  layerText,
  orderOf,
  runsPolicies,
  sourceEvaluation,
  unusedText,
  wordsOf,
  type LayerStart,
  type Question,
  type StartLayer,
  type Theme,
} from './themes'

// 問いの問題を, 前提の答えで選んだ層から始めるか, 前の問題から続けるかの値

/** 前提の答えで選んだ層を使わずに問題を作ると選んだときの値 */
export const WITHOUT_LAYER = 'none'

/** 何から始めるかの選択 (層の鍵か `WITHOUT_LAYER`. まだ選んでいなければ null) */
export type BeginChoice = string | null

/** 選ぶ欄の 1 つ (`layer` は, 層を使わないなら null) */
export interface BeginOption {
  key: string
  label: string
  layer: StartLayer | null
}

/** 層の鍵 */
const keyOf = ({ question, measure }: Pick<LayerStart, 'question' | 'measure'>) =>
  `${question}:${measure}`

/**
 * 層を測ったデータの呼び方. 同じ名前の別のデータで測った層も選べるなら, 見分けられるように場所を全て出す
 *
 * @param theme - テーマ
 * @param layers - 始められる層
 * @param layer - そのうちの 1 つか, 始めた層
 */
export const measuredName = (
  theme: Theme,
  layers: Pick<StartLayer, 'data'>[],
  { data }: Pick<StartLayer, 'data'>,
): string =>
  dataLabel(
    theme,
    layers.map((item) => item.data),
    data,
  )

/**
 * 答えの欄に付けた表で選んでいる, 公開のモデルの層 (答えを確定すると, 次の問いの前提の層になるもの)
 *
 * @param question - 答えている問いの識別子
 * @param tables - 答えの欄に付けた数の表
 */
const writtenLayers = (question: string, tables: AnswerTable[]): StartLayer[] =>
  tables
    .filter(isMeasured)
    .flatMap(({ source: { id, model, layer, data, target } }) =>
      layer === null || model.name === null
        ? []
        : [{ question, measure: id, model, layer, data, target }],
    )

/**
 * 次の問いの問題を始められる層. 近い答えで選んだものを先に並べる
 *
 * @param question - 答えている問い
 * @param tables - 答えの欄に付けた数の表
 */
export const nextLayers = (question: Question, tables: AnswerTable[]): StartLayer[] => {
  const written = writtenLayers(question.id, tables)
  const keys = new Set(written.map(keyOf))
  return [
    ...written.filter(
      (item, index) => written.findIndex((one) => keyOf(one) === keyOf(item)) === index,
    ),
    ...question.layers.filter((item) => !keys.has(keyOf(item))),
  ]
}

/**
 * 何から始めるかの選択肢. 選んでいないときに使うものを先頭に並べる
 *
 * 引き継ぐ問題があれば, 前のモデルから続けるのが先. 無ければ, データもモデルも一から選ぶより, 選んだ層から組む
 * ほうが先
 *
 * @param theme - テーマ
 * @param asked - 問題を付ける問いか, 次の問いの始まり方
 * @param layers - 始められる層
 * @returns 選択肢 (層が無いか, 問題を作れなければ空)
 */
export function beginOptions(
  theme: Theme,
  asked: Pick<Question, 'source' | 'start'>,
  layers: StartLayer[],
): BeginOption[] {
  if (asked.start === null || layers.length === 0) return []
  const texts = layers.map(layerText)
  const options = layers.map((layer): BeginOption => {
    const text = layerText(layer)
    // 同じモデルの同じ層を 2 度選んでいれば, どこで何を測って選んだかも出す
    const order = theme.questions.findIndex((item) => item.id === layer.question) + 1
    const twin = texts.indexOf(text) !== texts.lastIndexOf(text)
    const where = twin ? `${orderOf(order)}の問いで「${layer.target}」を測った層。` : ''
    const data = `測ったデータ: ${measuredName(theme, layers, layer)}`
    return { key: keyOf(layer), label: `${text} から組む (${where}${data})`, layer }
  })
  const without = { key: WITHOUT_LAYER, layer: null }
  if (asked.start.kind === 'blank') return [...options, { ...without, label: '層を使わずに作る' }]
  const evaluation = sourceEvaluation(theme, asked)
  const { thing } = wordsOf(evaluation !== undefined && runsPolicies(evaluation))
  return [{ ...without, label: `前の${thing}から続ける` }, ...options]
}

/** 選んでいるもの (選んでいないか, もう選べなければ先頭. 選択肢が無ければ null) */
export const chosenBegin = (options: BeginOption[], choice: BeginChoice): BeginOption | null =>
  options.find((item) => item.key === choice) ?? options[0] ?? null

/**
 * 選んだ層から始めた問いのカードに出す文 (何から始めたかと, まだ入っていないものと理由と, 層を使わない理由).
 * 層を使わずに学習したモデルの結果を, その層から組んだものとして読まないようにする
 *
 * @param theme - テーマ
 * @param question - テーマの中の問い
 * @returns 文 (層から始めていないか, 問題が消えていれば空)
 */
export function begunNotes(
  theme: Theme,
  { begun, problem }: Pick<Question, 'begun' | 'problem'>,
): string[] {
  if (begun === null || problem?.missing !== false) return []
  const all = theme.questions.flatMap((item) => item.begun ?? [])
  const data = measuredName(theme, all, begun)
  const from = `${layerText(begun)} から始めた問題です。この層は、データ (${data}) で測って選びました。`
  const unused = begun.unused === null ? null : unusedText(begun.unused)
  return [from, begun.left, begun.unset ?? unused].filter((text) => text !== null)
}

/** 選んだ層を, 問題を作る API に送る形にする (層を使わなければ null) */
export const startBody = (option: BeginOption | null): LayerStart | null =>
  option?.layer
    ? {
        question: option.layer.question,
        measure: option.layer.measure,
        layer: option.layer.layer,
      }
    : null

/**
 * テーマの評価に使うデータがあるか. あれば, 層を測ったデータからその分を除いて入れる. 同じ分が入っているかは, 中身
 * を比べるまで分からない
 */
export const hasEvaluationData = (theme: Theme): boolean =>
  theme.evaluations.some((item) => item.data !== null && !runsPolicies(item))

/**
 * 引き継ぐ前の問題のデータが, 層を測ったデータと同じだと分かっているか
 *
 * @param theme - テーマ
 * @param asked - 問題を付ける問いか, 次の問いの始まり方
 * @param layer - 選んだ層
 */
export function carriesLayerData(
  theme: Theme,
  asked: Pick<Question, 'source' | 'start'>,
  layer: Pick<StartLayer, 'data'>,
): boolean {
  const evaluation = sourceEvaluation(theme, asked)
  return evaluation !== undefined && dataSourceOf(evaluation) === layer.data.source
}
