import { useCallback, useEffect, useRef, useState } from 'react'

import { isMeasured, type AnswerTable } from './numbers'
import { usePolls } from './polls'
import {
  callApi,
  callStudio,
  dataNameOf,
  latestOf,
  runsPolicies,
  sameValue,
  tablesOf,
  type Better,
  type EvaluationData,
  type LayerPick,
  type MeasuredTable,
  type Question,
  type Reply,
  type Theme,
} from './themes'
import { countText, type Unit } from './units'

// モデルの層ごとの測定. 1 つの層の値だけから, 答えをどれだけ当てられるかを測ってもらい, 様子を読み, 選んだ層の表を
// 答えの根拠にする. 測るのは推論の段階で, 画面を閉じても続く

/** 測っている様子. 後ろの 2 つは ML-Studio が付ける (結果が残っていない, 今は読めない) */
export type LayersState =
  | 'waiting'
  | 'gathering'
  | 'reading'
  | 'stopping'
  | 'done'
  | 'stopped'
  | 'failed'
  | 'lost'
  | 'unread'

/** 測っている途中の様子 */
const RUNNING: readonly LayersState[] = ['waiting', 'gathering', 'reading', 'stopping']

/** 比べた差の向き (差があると言い切れなければ unsure) */
export type GapSide = 'better' | 'worse' | 'unsure'

/** 1 つの値と, その 90% 信頼区間 (求められなければ null) */
export interface LayerValue {
  value: number | null
  low: number | null
  high: number | null
}

/** 比べた差 (どちらかの値を求められず, 差も求められなければ, value が null で side は unsure) */
export interface LayerGap {
  value: number | null
  side: GapSide
}

/** 1 つの層で測った値と, ほかとの差 (比べる相手が無ければ null) */
export interface MeasuredLayer {
  title: string
  metrics: LayerValue[]
  from_best: LayerGap | null
  from_untrained: LayerGap | null
  from_blind: LayerGap | null
}

/** 測り終えた結果 (画面が使う所だけ) */
export interface LayersResult {
  /** 測ったモデルの名前 */
  subject: { title: string }
  layers: MeasuredLayer[]
  /** 重みが乱数の, 同じ形のモデルの層 (比べていなければ null) */
  untrained: { title: string; metrics: LayerValue[] }[] | null
  /** 中身を見ずに, いつも同じ答えを返したときの値 */
  blind: LayerValue[]
  /** 測った件の数と, その数え方 */
  count: number
  unit: Unit
  /** 測らなかった件の数 (読めなかった件, 答えの無い件, モデルが学習に使った件) */
  left_out: { failed: number; unlabeled: number; learned: number }
  notes: string[]
}

/** 測るように頼む内容 */
export interface LayersBody {
  model: { name: string; revision?: string | null } | { bundle: string }
  data: EvaluationData
  metric: { name: string; better: Better }
  target: string
  positive: string | null
  id_column: string | null
  group_column: string | null
  /** 重みが乱数の, 同じ形のモデルとも比べるか */
  untrained: boolean
  limit: number | null
}

/** 頼んだ内容の, ML-Studio に残っている形 */
export interface AskedLayers extends Omit<LayersBody, 'model'> {
  model: { name: string | null; revision: string | null; bundle: string | null }
}

/** 頼んだ測定 1 つの様子 */
export interface LayersItem {
  id: string
  asked_at: string
  asked: AskedLayers
  state: LayersState
  /** 測れないか, 読めないか, 答えの根拠にできない理由 (無ければ null) */
  reason: string | null
  /** 今の段の進み (0 から 1. 分からなければ null) */
  share: number | null
  /** 今の段の残りの秒数 (分からなければ null) */
  left: number | null
  result: LayersResult | null
  /** 答えの根拠にする数の表 (層の値の表と, 比べる相手の表. 根拠にできなければ空) */
  tables: MeasuredTable[]
  /** 選べる層 */
  choices: LayerPick[]
}

/** まだ終わっていないか (今は読めないものも, 終わったかが分からないので, 読めるまで読み直す) */
const isGoing = ({ state }: LayersItem): boolean => RUNNING.includes(state) || state === 'unread'

/** 測っている途中か (止められるか) */
export const isRunning = ({ state }: LayersItem): boolean => RUNNING.includes(state)

/** 残りの時間の文 (秒まで書くと正確そうに見えすぎるので, 分までにする) */
export function leftText(seconds: number): string {
  if (seconds < 60) return '残り 1 分ほど'
  const minutes = Math.round(seconds / 60)
  const rest = minutes % 60
  return `残り約 ${minutes < 60 ? `${minutes} 分` : `${Math.floor(minutes / 60)} 時間${rest > 0 ? ` ${rest} 分` : ''}`}`
}

// ---- 頼む欄 ----

/** 当てたい答えの種類 (種類か, 数か) */
export type TargetForm = 'classes' | 'values'

/** 測り方の項目 */
export interface LayerMetric {
  name: string
  better: Better
  label: string
  /** 見つけたい種類を 1 つ決める項目か */
  picks: boolean
  /** 層を選ぶ根拠として弱い訳 (「…項目なので」の前に置く文. 訳が無ければ省く) */
  weak?: string
}

/** 選べる測り方の項目 (初めのものを, 選ぶまで使う) */
export const LAYER_METRICS: Readonly<Record<TargetForm, readonly LayerMetric[]>> = {
  classes: [
    { name: 'accuracy', better: 'higher', label: '当たった割合（accuracy）', picks: false },
    {
      name: 'recall',
      better: 'higher',
      label: '見つけたい種類を、見つけられた割合（recall）',
      picks: true,
      weak: '見つけたい種類だと多く答える層ほど、良い値になりやすい',
    },
    {
      name: 'precision',
      better: 'higher',
      label: '見つけたい種類だと答えた中の、当たりの割合（precision）',
      picks: true,
      weak: '見つけたい種類をほとんど見つけられない層でも、良い値になることがある',
    },
    { name: 'loss', better: 'lower', label: '答えの自信の外れ具合（loss）', picks: false },
  ],
  values: [
    { name: 'mae', better: 'lower', label: '外れた大きさの平均（MAE）', picks: false },
    {
      name: 'rmse',
      better: 'lower',
      label: '大きな外れを重く見た、外れの平均（RMSE）',
      picks: false,
    },
  ],
}

/** 項目の名前から, 項目と, 当てたい答えの種類を探す (この画面で選べない項目なら null) */
export function metricNamed(name: string): { form: TargetForm; metric: LayerMetric } | null {
  for (const form of ['classes', 'values'] as const) {
    const metric = LAYER_METRICS[form].find((item) => item.name === name)
    if (metric !== undefined) return { form, metric }
  }
  return null
}

/**
 * 手がかりがあるかまで分かる, 測り方の項目の呼び方を並べる
 *
 * @param form - 当てたい答えの種類
 * @param clues - 手がかりがあるかを言える項目の名前 (ML-Studio が決める)
 * @returns 「…か、…」の文 (無ければ空)
 */
export const clueLabels = (form: TargetForm, clues: readonly string[]): string =>
  LAYER_METRICS[form]
    .filter((item) => clues.includes(item.name))
    .map((item) => item.label)
    .join('か、')

/** 頼む欄の値 (書いたままの文で持つ) */
export interface LayersForm {
  /** 測るモデル (公開のモデルか, ML-Studio で作ったモデルか) */
  model: 'public' | 'bundle'
  /** 公開のモデルの名前か, 保存した場所 */
  name: string
  revision: string
  /** 推論パッケージの識別子 */
  bundle: string
  /** 測るデータの場所と読み方 */
  data: EvaluationData
  /** 前に使ったデータから選ばずに, 場所を書くか */
  written: boolean
  target: string
  /** 当てたい答えの種類 (選んでいなければ null で, 列の中身から決める) */
  form: TargetForm | null
  /** 測り方の項目の名前 (選んでいなければ空で, 初めの項目にする) */
  metric: string
  positive: string
  id_column: string
  group_column: string
  untrained: boolean
  limit: string
}

/** 何も書いていない頼む欄 */
export const EMPTY_LAYERS_FORM: LayersForm = {
  model: 'public',
  name: '',
  revision: '',
  bundle: '',
  data: { source: '', loader: null, options: null },
  written: false,
  target: '',
  form: null,
  metric: '',
  positive: '',
  id_column: '',
  group_column: '',
  untrained: true,
  limit: '',
}

/** 層ごとの測定についての書きかけ (答えの書きかけと一緒に残す) */
export interface LayersDraft {
  /** 頼む欄を開いているか */
  opened: boolean
  form: LayersForm
  /** 測定ごとの, 選んだ層 (選んでいなければ無く, 一番良い層にする) */
  picks: Record<string, string>
}

/** まだ何も触っていない書きかけ */
export const EMPTY_LAYERS_DRAFT: LayersDraft = {
  opened: false,
  form: EMPTY_LAYERS_FORM,
  picks: {},
}

const itemsOf = (value: unknown): Record<string, unknown> | null =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null

const isText = (value: unknown): value is string => typeof value === 'string'

/** 残しておいた値が, 測るデータの場所と読み方の形か */
function isData(value: unknown): value is EvaluationData {
  const data = itemsOf(value)
  return (
    data !== null &&
    isText(data.source) &&
    (data.loader === null || isText(data.loader)) &&
    (data.options === null || itemsOf(data.options) !== null)
  )
}

/** 欄ごとの, 残した値の形の確認 */
const SHAPES: { [Key in keyof LayersForm]: (value: unknown) => boolean } = {
  model: (value) => value === 'public' || value === 'bundle',
  name: isText,
  revision: isText,
  bundle: isText,
  data: isData,
  written: (value) => typeof value === 'boolean',
  target: isText,
  form: (value) => value === null || value === 'classes' || value === 'values',
  metric: isText,
  positive: isText,
  id_column: isText,
  group_column: isText,
  untrained: (value) => typeof value === 'boolean',
  limit: isText,
}

/** 残しておいた値が, 層ごとの測定についての書きかけの形か */
export function isLayersDraft(value: unknown): value is LayersDraft {
  const draft = itemsOf(value)
  const form = itemsOf(draft?.form)
  const picks = itemsOf(draft?.picks)
  return (
    typeof draft?.opened === 'boolean' &&
    form !== null &&
    Object.entries(SHAPES).every(([key, check]) => check(form[key])) &&
    picks !== null &&
    Object.values(picks).every(isText)
  )
}

/** 前に頼んだ内容を, 欄の値にする (少しだけ直して測り直せるように) */
export function layersFormOf({ model, data, ...asked }: AskedLayers): LayersForm {
  return {
    model: model.bundle === null ? 'public' : 'bundle',
    name: model.name ?? '',
    revision: model.revision ?? '',
    bundle: model.bundle ?? '',
    data,
    written: false,
    target: asked.target,
    form: metricNamed(asked.metric.name)?.form ?? null,
    metric: asked.metric.name,
    positive: asked.positive ?? '',
    id_column: asked.id_column ?? '',
    group_column: asked.group_column ?? '',
    untrained: asked.untrained,
    limit: asked.limit === null ? '' : String(asked.limit),
  }
}

/** 前に頼んだ内容を, もう一度送る形にする */
export const askedBody = ({ model, ...asked }: AskedLayers): LayersBody => ({
  ...asked,
  model:
    model.bundle === null
      ? { name: model.name ?? '', revision: model.revision }
      : { bundle: model.bundle },
})

/** 表かフォルダの表の列 (名前と, 初めの何行かの値) */
export interface Column {
  name: string
  values: string[]
}

/** 表の読み方 (推論の段階が受け取る形) */
type Reading = Record<string, unknown>

/** データを読んで分かったこと */
export interface ReadTable {
  columns: Column[]
  /** 測るときに渡す読み方 (説明の行が上にある表など, そのままでは読み違える表だけ. 要らなければ null) */
  options: Reading | null
}

/** まだ読めていないか, 列の無いデータ */
const NO_TABLE: ReadTable = { columns: [], options: null }

/** 音声や画像のフォルダの, 正解を書いた表の名前 */
const FOLDER_TABLE = 'metadata.csv'

/** フォルダの表の, ファイルの名前を書く列 (答えにはならない) */
const FILE_COLUMN = 'file_name'

/** 区切りのある表の, 読み方の案 (画面が使う所だけ) */
interface Shape {
  /** 初めの何行かの, 書いてあるままの値 */
  rows: string[][]
  /** 勧める読み方. header_row は列の名前の行 (rows の位置. 無ければ null), columns と names は使う列の位置と名前 */
  options: { header_row: number | null; columns: number[]; names: string[] }
  /** 読み方を渡さないと, 読めないか, 読み違えるか */
  needed: boolean
  /** 列 (名前は, 前後の空白を除いてある) */
  columns: { position: number; header: string; values: string[] }[]
}

/** `POST /api/data/shape` の応答 (区切りのある表でなければ null) */
interface ShapeReply {
  shape: Shape | null
}

/** 表の中身と, 音声や画像のフォルダの中の表か */
interface Found {
  shape: Shape
  inFolder: boolean
}

/** 読み方が決めた, 使う列の位置と名前 (決めていなければ null) */
function namesIn(reading: Reading | null): { columns: unknown[]; names: unknown[] } | null {
  const { columns, names } = reading ?? {}
  return Array.isArray(columns) && Array.isArray(names) ? { columns, names } : null
}

/**
 * 表の列を, 測るときに探す名前で読む
 *
 * そのまま読める表のファイルは, 書いてあるままの名前で探すので, 「, 」で区切った表の名前の前の空白も残す. 読み方を渡す
 * 表は, その読み方の名前になる. フォルダの表は, 読み方を渡せず, 読み込むときに名前の前後の空白が除かれる (値の空白は,
 * どれも残る)
 *
 * @param found - 表の中身
 * @param kept - 前に使ったときに決めた読み方 (無ければ null)
 */
function tableOf({ shape, inFolder }: Found, kept: Reading | null): ReadTable {
  const { rows, options, needed, columns } = shape
  const written = options.header_row === null ? undefined : rows[options.header_row]
  // 名前とデータの列の数が違う表は, 勧める読み方では名前が隣の列にずれるか, 途中の行で読めなくなる
  const fits = options.header_row === null || written?.length === columns.length
  const told = needed && !inFolder && fits
  const reading = inFolder ? null : (namesIn(kept) ?? (told ? options : null))
  const nameOf = (position: number, header: string) => {
    if (reading) return String(reading.names[reading.columns.indexOf(position)] ?? '')
    const name = inFolder ? undefined : written?.[position]
    return name?.trim() === header ? name : header
  }
  return {
    columns: columns
      .map(({ position, header, values }) => ({ name: nameOf(position, header), values }))
      .filter(({ name }) => name !== '' && name !== FILE_COLUMN),
    options: told ? { ...options } : null,
  }
}

/**
 * データの列の名前と初めの値を読む. 音声や画像のフォルダでは, 直下の metadata.csv を読む
 *
 * @param source - データの場所
 * @param signal - やめる合図
 * @returns 表の中身 (読めないか, 列の無いデータなら null)
 */
async function readTable(source: string, signal: AbortSignal): Promise<Found | null> {
  const inside = `${source.replace(/\/+$/, '')}/${FOLDER_TABLE}`
  for (const path of [source, inside]) {
    const reply = await callApi<ShapeReply>('POST', '/api/data/shape', { path }, signal)
    // 場所が無ければ, その下も無い
    if (!reply.ok) return null
    if (reply.body.shape) return { shape: reply.body.shape, inFolder: path === inside }
  }
  return null
}

/** 場所を書いている途中で何度も読まないように待つ時間 (ミリ秒) */
const WAIT = 400

/**
 * データの列と読み方を読む (場所が替わったら読み直す)
 *
 * @param source - データの場所 (空なら読まない)
 * @param kept - 前に使ったときに決めた読み方 (無ければ null)
 * @returns 列と読み方 (まだか, 読めなければ空)
 */
export function useTable(source: string, kept: Reading | null): ReadTable {
  const [read, setRead] = useState<{ source: string; found: Found | null } | null>(null)
  const place = source.trim()
  useEffect(() => {
    if (place === '') return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      void readTable(place, controller.signal).then((found) => {
        if (!controller.signal.aborted) setRead({ source: place, found })
      })
    }, WAIT)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [place])
  return read?.source === place && read.found ? tableOf(read.found, kept) : NO_TABLE
}

/** 列の, 空でない初めの値 */
const filledOf = (columns: Column[], target: string): string[] =>
  columns.find((item) => item.name === target)?.values.filter((value) => value.trim() !== '') ?? []

const isNumeric = (value: string) => Number.isFinite(Number(value))

/** 列の初めの値が, どれも数か (読めた値が無ければ false) */
export function isNumericColumn(columns: Column[], target: string): boolean {
  const filled = filledOf(columns, target)
  return filled.length > 0 && filled.every(isNumeric)
}

/** 列の初めの値から, 種類か数かを決める (数が 3 通り以上あれば, 数と見る. 分からなければ null) */
export function guessedForm(columns: Column[], target: string): TargetForm | null {
  const filled = filledOf(columns, target)
  if (filled.length === 0) return null
  return filled.every(isNumeric) && new Set(filled).size > 2 ? 'values' : 'classes'
}

/** 書いた名前と, 前後の空白だけが違う名前を探す (同じ名前があるか, 似た名前が無ければ null) */
export const spacedName = (names: readonly string[], written: string): string | null =>
  names.includes(written)
    ? null
    : (names.find((name) => written.trim() !== '' && name.trim() === written.trim()) ?? null)

/**
 * 当てたい答えの列を替えた後の, 欄の値. 種類か数か, 測り方の項目, 見つけたい種類は, 前の列のために決めたものなので,
 * 決め直してもらう
 */
export const withTarget = (target: string): Partial<LayersForm> => ({
  target,
  form: null,
  metric: '',
  positive: '',
})

/** 欄の値の, 当てたい答えの種類 (選んでいなければ, 列の中身から決める) */
export const formOfTarget = (form: LayersForm, columns: Column[]): TargetForm | null =>
  form.form ?? guessedForm(columns, form.target)

/** 欄の値の, 測り方の項目 (選んでいないか, 選べないものなら, 初めの項目) */
export const metricOf = (form: LayersForm, columns: Column[]): LayerMetric | null => {
  const kind = formOfTarget(form, columns)
  if (kind === null) return null
  const choices = LAYER_METRICS[kind]
  return choices.find((item) => item.name === form.metric) ?? choices[0]!
}

/** 測るのに要る件数の下限 (推論の段階が, 5 つの組に 2 件ずつ入る数より少ないと断る) */
const FEWEST = 10

/** 送れない欄と, その理由の文 */
export type LayersErrors = Partial<Record<keyof LayersForm, string>>

/** 足りない欄を探す (足りていれば空) */
export function layersErrors(form: LayersForm, columns: Column[]): LayersErrors {
  const isBlank = (value: string) => value.trim() === ''
  const metric = metricOf(form, columns)
  return {
    ...(form.model === 'public' && isBlank(form.name)
      ? { name: 'モデルの名前を書いてください。' }
      : {}),
    ...(form.model === 'bundle' && form.bundle === ''
      ? { bundle: 'モデルを選んでください。' }
      : {}),
    ...(isBlank(form.data.source) ? { data: 'データの場所を書いてください。' } : {}),
    ...(isBlank(form.target) ? { target: '当てたい答えの列の名前を書いてください。' } : {}),
    ...(metric === null && !isBlank(form.target) ? { form: '種類か数かを選んでください。' } : {}),
    ...(metric?.picks === true && isBlank(form.positive)
      ? { positive: '見つけたい種類を書いてください。' }
      : {}),
    ...(isBlank(form.limit) ||
    (/^\d+$/.test(form.limit.trim()) && Number(form.limit.trim()) >= FEWEST)
      ? {}
      : { limit: `${FEWEST} 以上の整数で書いてください。` }),
  }
}

/** 送る内容を組む (足りない欄は `layersErrors` が先に止める). 前に使ったデータの読み方があれば, そのまま使う */
export function layersBody(form: LayersForm, { columns, options }: ReadTable): LayersBody {
  // 列と種類の名前は, 前後の空白も名前のうちなので, 書いてあるまま送る
  const orNull = (value: string) => (value.trim() === '' ? null : value)
  const { name, better, picks } = metricOf(form, columns)!
  return {
    model:
      form.model === 'bundle'
        ? { bundle: form.bundle }
        : { name: form.name.trim(), revision: orNull(form.revision.trim()) },
    data: {
      ...form.data,
      source: form.data.source.trim(),
      options: form.data.options ?? options,
    },
    metric: { name, better },
    target: form.target,
    positive: picks ? orNull(form.positive) : null,
    id_column: orNull(form.id_column),
    group_column: orNull(form.group_column),
    untrained: form.untrained,
    limit: form.limit.trim() === '' ? null : Number(form.limit.trim()),
  }
}

/**
 * 今のテーマで前に使ったデータ (この問いで測ったもの, 評価のデータ, 答えの根拠にした測定の順). 方策を動かす環境は,
 * 層ごとに測れないので除く
 *
 * @param theme - テーマ
 * @param items - この問いで頼んだ測定
 */
export function usedData(theme: Theme, items: LayersItem[]): EvaluationData[] {
  const measured = theme.questions
    .flatMap((question) => question.conclusions)
    .flatMap((item) => tablesOf(item.evidence))
    .filter(isMeasured)
  const all = [
    ...items.toReversed().map((item) => item.asked.data),
    ...theme.evaluations
      .filter((item) => !runsPolicies(item))
      // 評価に使う行を取り分けた後の data は ML-Studio が書いた表なので, 取り分ける前の場所にする
      .map((item) => item.set_aside?.original ?? item.data)
      .filter((data) => data !== null),
    ...measured.map((table) => table.source.data),
  ]
  return all.filter(
    (data, index) => all.findIndex((other) => other.source === data.source) === index,
  )
}

/** データの呼び方 (同じ名前のものがほかにあれば, 場所を全て出す) */
export function dataLabel(theme: Theme, all: EvaluationData[], { source }: EvaluationData): string {
  const name = dataNameOf(theme, source)
  const doubled = all.some(
    (other) => other.source !== source && dataNameOf(theme, other.source) === name,
  )
  return doubled ? source : name
}

// ---- 測った結果 ----

/** 1 つの層の行 (図と, 選ぶ欄に使う) */
export interface LayerRow {
  name: string
  value: LayerValue
  /** 重みが乱数の, 同じ層 (比べていなければ null) */
  untrained: LayerValue | null
  /** 一番良い層か */
  best: boolean
  /** 一番良い層と, 差があると言い切れない層か */
  even: boolean
  /** 中身を見ない答えと比べた向き (比べられなければ null) */
  blind: GapSide | null
  /** 重みが乱数の同じ層と比べた向き (比べていないか, 比べられなければ null) */
  learned: GapSide | null
}

/** 差の向き (差を求められなければ null) */
const sideOf = (gap: LayerGap | null | undefined): GapSide | null =>
  gap === null || gap === undefined || gap.value === null ? null : gap.side

/** 測り終えた結果を, 選べる層ごとの行にする (根拠にできる表が無ければ空) */
export function layerRows({ tables, result }: LayersItem): LayerRow[] {
  const table = tables.find((item) => item.source.layer !== null)
  if (table === undefined || result === null) return []
  const { best, even } = table.source
  return table.rows.map(({ name, value, low, high }) => {
    const layer = result.layers.find((item) => item.title === name)
    return {
      name,
      value: { value, low, high },
      untrained: result.untrained?.find((item) => item.title === name)?.metrics[0] ?? null,
      best: name === best,
      even: even.includes(name),
      blind: sideOf(layer?.from_blind),
      learned: sideOf(layer?.from_untrained),
    }
  })
}

/** 何件で測り, 何件を除いたかの文 */
export function countedText({ count, unit, left_out }: LayersResult): string {
  const { failed, unlabeled, learned } = left_out
  const left = [
    [failed, '読めなかった'],
    [unlabeled, '答えの無い'],
    [learned, 'モデルが学習に使った'],
  ] as const
  const texts = left.flatMap(([number, why]) =>
    number > 0 ? [`${why} ${countText(number, unit)}`] : [],
  )
  const rest = texts.length === 0 ? '' : `${texts.join('と、')}は、除きました。`
  return `${countText(count, unit)}で測りました。${rest}`
}

/** 値を求められなかった層の名前 (図にも, 選べる層にも出ない) */
export const valuelessLayers = ({ layers }: LayersResult): string[] =>
  layers.filter((layer) => layer.metrics[0]?.value === null).map((layer) => layer.title)

/** 結果を読むときの注意 (測った後にモデルが作り直されたことなど, ML-Studio が表に足した知らせも入れる) */
export const notesOf = ({ tables, result }: LayersItem): string[] =>
  tables.find((table) => table.source.layer !== null)?.source.notes ?? result?.notes ?? []

/** 選んだ層を入れた, 答えの根拠にする表 (比べる相手の表では, 選ぶ層が無いので何も変えない) */
export function pickedTables({ tables, choices }: LayersItem, name: string): MeasuredTable[] {
  const layer = choices.find((item) => item.name === name)
  return tables.map((table) =>
    layer === undefined || table.source.layer === null
      ? table
      : { ...table, source: { ...table.source, layer } },
  )
}

/** 答えに入れた測定の表 */
export const tablesFrom = (tables: AnswerTable[], id: string): MeasuredTable[] =>
  tables.filter(isMeasured).filter((table) => table.source.id === id)

/** 答えに入れた表の, 選んだ層の名前 (表が無ければ null) */
export const layerIn = (tables: MeasuredTable[]): string | null =>
  tables.find((table) => table.source.layer !== null)?.source.layer?.name ?? null

/**
 * 使う層 (答えに入れていればその層, でなければ書きかけで選んだ層. どちらも今の結果に無ければ, 一番良い層)
 *
 * @param item - 測り終えた測定
 * @param tables - 答えに添える数の表
 * @param draft - 層ごとの測定についての書きかけ
 */
export function pickOfLayers(
  item: LayersItem,
  tables: AnswerTable[],
  draft: LayersDraft,
): string | null {
  const best = item.tables.find((table) => table.source.layer !== null)?.source.best ?? null
  const chosen = [layerIn(tablesFrom(tables, item.id)), draft.picks[item.id]]
  return (
    chosen.find((name) => item.choices.some((choice) => choice.name === name)) ??
    best ??
    item.choices[0]?.name ??
    null
  )
}

/**
 * 答えに添える測った表を, 渡した表に替える. 次の問いは答えの層からモデルを組むので, 1 つの答えに入れる測定は 1 つに
 * する. 使う人が書いた表は残す
 *
 * @param tables - 答えに添える数の表
 * @param added - 新しく入れる測定の表 (空なら, 測った表を外すだけ)
 */
export function withLayers(tables: AnswerTable[], added: MeasuredTable[]): AnswerTable[] {
  const at = tables.findIndex(isMeasured)
  const before = at < 0 ? [] : tables.slice(0, at)
  const after = tables.slice(before.length).filter((table) => !isMeasured(table))
  return [...before, ...added, ...after]
}

/** 前に確定した答えごとの, この測定の表 (新しい答えから. この測定の無い答えは除く) */
export const concludedTables = (question: Question, id: string): MeasuredTable[][] =>
  question.conclusions
    .toReversed()
    .map((item) => tablesFrom(tablesOf(item.evidence).filter(isMeasured), id))
    .filter((tables) => tables.length > 0)

/** 前に確定した答えの表と同じか (ML-Studio は, 確定した表を確かめ直さない) */
export const isConcluded = (question: Question, id: string, mine: MeasuredTable[]): boolean =>
  concludedTables(question, id).some((tables) => sameValue(tables, mine))

/**
 * 測定を消した後の, 書きかけの答えの表. 確定していない表はもう確定できないので, 今の (一番新しい) 確定した答えに, この
 * 測定の表があればそれに戻し, 無ければ外す
 *
 * @param question - 答える問い
 * @param tables - 答えに添える数の表
 * @param id - 消す測定
 */
export function withoutItem(question: Question, tables: AnswerTable[], id: string): AnswerTable[] {
  const mine = tablesFrom(tables, id)
  if (mine.length === 0 || isConcluded(question, id, mine)) return tables
  const now = tablesOf(latestOf(question)?.evidence ?? []).filter(isMeasured)
  return withLayers(tables, tablesFrom(now, id))
}

/** 答えに入れた表の, 確定できない訳 (今の結果と違う, まだか途中で終わっている, 測定がこの問いに無い) */
export type Unfit = 'changed' | 'unfinished' | 'missing'

/**
 * 答えに入れた測った表が, 今残っている結果のものかを確かめる. 確定すると ML-Studio が同じことを確かめて断る
 *
 * @param question - 答える問い
 * @param tables - 答えに添える数の表
 * @param items - この問いで頼んだ測定
 * @returns 確定できない測定の番号と, その訳 (確定できるか, 測った表が無ければ null)
 */
export function unfitOf(
  question: Question,
  tables: AnswerTable[],
  items: LayersItem[],
): { id: string; why: Unfit } | null {
  const ids = [...new Set(tables.filter(isMeasured).map((table) => table.source.id))]
  for (const id of ids) {
    const mine = tablesFrom(tables, id)
    if (isConcluded(question, id, mine)) continue
    const item = items.find((other) => other.id === id)
    if (item === undefined) return { id, why: 'missing' }
    // 今は読めないだけの結果は, 変わったとは言えない
    if (item.state === 'unread') continue
    if (item.state !== 'done') return { id, why: 'unfinished' }
    if (!sameValue(pickedTables(item, layerIn(mine) ?? ''), mine)) return { id, why: 'changed' }
  }
  return null
}

// ---- 様子の読み書き ----

/** 層ごとの測定の API の応答 (どの API も, 問いの全ての測定を頼んだ順に返す) */
interface LayersReply {
  items: LayersItem[]
  /** 手がかりがあるかを言える項目の名前 (ほかの項目では, 中身を見ない答えの値が基準にならない) */
  clue_metrics: string[]
}

/** 問いで頼んだ測定の様子 */
export interface Layers {
  /** 頼んだ順の測定 (まだ読めていなければ null) */
  items: LayersItem[] | null
  /** 手がかりがあるかを言える項目の名前 (まだ読めていなければ空で, どの項目でも言わない) */
  clues: string[]
  /** 様子を読めなかった理由 (読めていれば null) */
  failure: string | null
  /** 様子を読み直す */
  reload: () => void
  /** 測り始める (同じ設定で前に測っていれば, その結果になる. 頼んだものは最後) */
  start: (body: LayersBody) => Promise<Reply<LayersReply>>
  /** 途中で止める */
  stop: (id: string) => Promise<Reply<LayersReply>>
  /** 結果を消す */
  remove: (id: string) => Promise<Reply<LayersReply>>
}

/** 読めた様子 */
const readOf = (path: string, { items, clue_metrics }: LayersReply) => ({
  path,
  items,
  clues: clue_metrics,
  failure: null,
})

/**
 * 問いで頼んだ測定の様子を読み, 終わっていない間は読み直す
 *
 * @param theme - テーマの識別子
 * @param question - 問いの識別子
 * @param sending - 答えを送っているか (送り終えたら読み直す. 測り直されていて断られたときに, 今の結果を出すため)
 */
export function useLayers(theme: string, question: string, sending: boolean): Layers {
  const path = `/themes/${encodeURIComponent(theme)}/questions/${encodeURIComponent(question)}/layers`
  const [received, setReceived] = useState<{
    path: string
    items: LayersItem[] | null
    clues: string[]
    failure: string | null
  } | null>(null)
  const now = received?.path === path ? received : null
  const [reads, setReads] = useState(0)
  const polls = usePolls(now?.items?.some(isGoing) === true, received)
  // 操作の返事を受け取った数. 操作より前に読み始めた様子が後から届いても, 古いので使わない
  const changed = useRef(0)
  useEffect(() => {
    if (sending) return
    const controller = new AbortController()
    const before = changed.current
    void callStudio<LayersReply>('GET', path, undefined, controller.signal).then((reply) => {
      if (controller.signal.aborted || changed.current !== before) return
      setReceived((old) => {
        if (reply.ok) return readOf(path, reply.body)
        // 読めない間も, 前に読めた様子は出したままにする
        const kept = old?.path === path ? old : { path, items: null, clues: [] }
        return { ...kept, failure: reply.message }
      })
    })
    return () => controller.abort()
  }, [path, sending, reads, polls])
  const change = useCallback(
    async (method: 'POST' | 'DELETE', suffix: string, body?: unknown) => {
      const reply = await callStudio<LayersReply>(method, `${path}${suffix}`, body)
      if (reply.ok) {
        changed.current += 1
        setReceived(readOf(path, reply.body))
      }
      return reply
    },
    [path],
  )
  return {
    items: now?.items ?? null,
    clues: now?.clues ?? [],
    failure: now?.failure ?? null,
    reload: useCallback(() => setReads((before) => before + 1), []),
    start: (body) => change('POST', '', body),
    stop: (id) => change('POST', `/${encodeURIComponent(id)}/stop`, {}),
    remove: (id) => change('DELETE', `/${encodeURIComponent(id)}`),
  }
}

/** ML-Studio で作ったモデル (推論パッケージ) */
export interface Bundle {
  id: string
  name: string
  /** 今も使えるか */
  ok: boolean
}

/** ML-Studio で作ったモデルの一覧を読む (`needed` が真になってから. まだか, 要らなければ null) */
export function useBundles(needed: boolean): Reply<Bundle[]> | null {
  const [reply, setReply] = useState<Reply<Bundle[]> | null>(null)
  useEffect(() => {
    if (!needed) return
    const controller = new AbortController()
    void callApi<Bundle[]>('GET', '/api/infer/bundles', undefined, controller.signal).then(
      (read) => {
        if (!controller.signal.aborted) setReply(read)
      },
    )
    return () => controller.abort()
  }, [needed])
  return reply
}
