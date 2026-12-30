import { useEffect, useRef, useState } from 'react'

import {
  asksMargin,
  measureBody,
  type AnswerForm,
  type AnswerSource,
  type MeasureBody,
} from './answer'
import type { Measuring } from './measuring'
import { nameOf, type ScreenNames } from './names'
import { readStorage, writeStorage } from './storage'
import { callStudio, type EvaluationData } from './themes'
import { countText, nounOf, type Unit } from './units'

// まだ言い切れない答えの評価に, 後から集めた行を足すこと. 足し終わるまで数分かかることがあり, ML-Studio は,
// 画面を閉じても足し終える. 同じ頼みを送り直すと, 足さずに同じ結果を返すので, 送った頼みをこのブラウザに残し,
// 画面に戻ったときに, 送り直して結果を確かめられるようにする. 届いていなかった頼みを送り直すと, そのとき初めて足
// すので, 人が押すまでは送らない

/** 前に足したのに, 今測っている評価に入っていない行 */
export interface LeftItems {
  /** 足したときのデータ */
  data: EvaluationData
  key_columns: string[]
  /** 入っていない行の数 */
  count: number
  /** 足したときのデータの中身の値 (足し直すときに `left_digest` で送る) */
  digest: string
}

/** 評価に行を足せるか */
export interface Items {
  /** 足せない理由と, 代わりにできること (足せるなら null) */
  reason: string | null
  /** 同じデータから足し直せる行 (`reason` があっても足し直せる) */
  left: LeftItems[]
  /** 足す前に知らせる文 (足すと, 比べるモデルから外れる候補など) */
  notes: string[]
}

/** 足す前に画面に出すもの (足す数の目安は, 時間がかかることがあるので別に頼む) */
export interface Growth {
  /** 言い切れない訳と, 行を増やすことのほかに次にすること (答えの囲みに出す) */
  next: string
  /** 気にしない差の範囲を決めると, 言い切れることがあるか */
  widens: boolean
  /** 結果を見てから行を足した回数 */
  looks: number
  /** 同じ人や物を表す列に選べる列 (選べなければ空) */
  columns: string[]
  /** そのうち, 初めから選んでおく列 */
  key_columns: string[]
  /** 画像と領域の組か */
  pair: boolean
}

/**
 * `POST /api/studio/problems/{識別子}/needed-items` の応答. あと何行足せば言い切れそうかの目安 (`rows` が null なら見
 * 積もれない. そのうち `small` が真なら, 今の行の `times` 倍に増やしても, 言い切れない見込み)
 */
export interface Needed {
  rows: number | null
  small: boolean
  times: number
}

/** 足すデータ (場所と読み込みの設定だけでも頼める) */
export type AddedData = Pick<EvaluationData, 'source' | 'options'> & Partial<EvaluationData>

/** 行を足すように頼む内容 (足す前に見ていた問い方と線と, 測った結果も送る) */
export interface ItemsBody extends MeasureBody {
  data: AddedData
  key_columns: string[]
  measurement: string | null
  revision: string | null
  /**
   * 外れた行を足し直すなら, その行の `digest`. 中身がこの値と違うデータは, 言い切れていてもいなくても足さない (新しい
   * データなら null か, 無い)
   */
  left_digest?: string | null
}

/** 足すデータを決める項目 */
export type ChosenItems = Pick<ItemsBody, 'data' | 'key_columns' | 'left_digest'>

/** `POST /api/studio/problems/{識別子}/evaluation-items` の応答 (数えていない数は null) */
export interface AddedItems {
  /** 足した数 (足せなければ 0) */
  added: number
  /** 選んだデータの数 */
  given: number | null
  /** 足さなかった理由ごとの数 (`text` は「正解の無い行」のように, 数の前に置く形) */
  left_out: { name: string; text: string; count: number }[]
  /** 足す前と後の, 評価の数 */
  before: number | null
  after: number | null
  /** 今の評価に無いので使わなかった列 */
  unused_columns: string[]
  notes: string[]
  unit: Unit
  /** 足せなかった理由 (足せたら null) */
  reason: string | null
  /**
   * 1 行も足せなかったときの, 選んだデータの様子. `gone` は見つからないか読めない, `other` は前に足したときと中身が
   * 違う, `same` は中身が同じ (足せたか, 比べるものが無ければ null). 新しいデータは, 外れた行のある全てのデータと比べる
   */
  source: 'gone' | 'other' | 'same' | null
  /** 次に送るテーマのバージョン (テーマに付いていなければ null) */
  revision: string | null
}

/** 足すデータの欄の値 */
export interface ItemsForm {
  source: string
  keyColumns: string[]
  /** 読み込みの設定 (空の項目は送らず, 学習のときと同じ読み方にする) */
  options: Record<string, string>
}

/**
 * 行を足すように頼む内容を作る
 *
 * @param source - 測った結果を重ねた, 画面の元の値
 * @param form - 答えの欄の値
 * @param items - 足すデータと, 同じ人や物を表す列と, 足し直すなら, どの外れた行か
 */
export const itemsBody = (
  source: AnswerSource,
  form: AnswerForm,
  { data, key_columns, left_digest = null }: ChosenItems,
): ItemsBody => ({
  ...measureBody(source, form),
  data,
  key_columns,
  left_digest,
  measurement: source.measurement ?? null,
  revision: source.theme?.revision ?? null,
})

/** 足すデータの欄を, 送る形にする (書いていない設定は送らない) */
export const writtenItems = ({ source, keyColumns, options }: ItemsForm): ChosenItems => ({
  data: {
    source: source.trim(),
    options: Object.fromEntries(Object.entries(options).filter(([, value]) => value !== '')),
  },
  key_columns: keyColumns,
})

/** 読み込みの設定の欄 (`options` があれば選び, 無ければ書く) */
export interface OptionField {
  name: string
  label: string
  hint?: string
  options?: readonly (readonly [string, string])[]
}

/** 学習のときと同じ読み方にする選択肢 */
const SAME: readonly [string, string] = ['', '学習のときと同じ']

/** 表の読み方の設定 (欄の名前は, 名前の表の data_options から引く) */
const TABLE_FIELDS: readonly Omit<OptionField, 'label'>[] = [
  {
    name: 'sep',
    options: [SAME, [',', 'カンマ'], ['\t', 'タブ'], [';', 'セミコロン']],
  },
  {
    name: 'encoding',
    options: [SAME, ['utf-8', 'UTF-8'], ['cp932', 'Shift_JIS（Windows の日本語）']],
  },
  {
    name: 'sheet',
    hint: 'Excel のファイルで、学習のときと違うシートを使うときに、シートの名前を書きます。',
  },
]

const PAIR_FIELDS: readonly OptionField[] = [
  {
    name: 'masks',
    label: '領域のフォルダ',
    hint: '画像の images と領域の masks が並んでいれば、書かなくても見つかります。',
  },
  {
    name: 'mask_suffix',
    label: '領域の名前の終わり',
    hint: '画像が cell.png で領域が cell_mask.png なら、_mask と書きます。',
  },
]

/** 読み込みの設定の欄の並び (フォルダは, 画像と領域の組でなければ, 決めることが無い) */
export function optionFields(
  unit: Unit,
  pair: boolean,
  names: ScreenNames | null,
): readonly OptionField[] {
  if (pair) return PAIR_FIELDS
  if (unit !== '行') return []
  return TABLE_FIELDS.map((field) => ({ ...field, label: nameOf(names?.data_options, field.name) }))
}

/** 行を足す囲みの見出し (答えの囲みからも, この名前で指す) */
export const addItemsTitle = (unit: Unit) => `${nounOf(unit)}を足して測り直す`

/** 足す数の目安を求めている様子 (`stale` は, 見ていた結果が今のものでないと断られた, `failed` は返事が無い) */
export type Estimate = Needed | 'waiting' | 'stale' | 'failed'

/**
 * 足す数の目安の文 (言い切れるとは約束しない)
 *
 * @param estimate - 目安か, 求めている様子
 * @param unit - データの数え方
 * @param margin - 気にしない差の範囲を決めてあるか (`open` は, 決めると言い切れることがある)
 */
export function neededText(
  estimate: Estimate,
  unit: Unit,
  margin: 'open' | 'decided' | null,
): string {
  const noun = nounOf(unit)
  if (estimate === 'waiting') return '足す数の目安を、見積もっています。'
  if (estimate === 'stale')
    return '見ていた結果が、変わっているかもしれません。新しい結果を読むと、足す数の目安も見積もります。'
  if (estimate !== 'failed' && estimate.rows !== null)
    return `足す数の目安は、あと ${countText(estimate.rows, unit)}ほどです。足した${noun}でも値が今と変わらないとしたときの見積もりなので、足りないことも、もっと少なくて済むこともあります。`
  if (estimate === 'failed' || !estimate.small)
    return `あとどれだけ足せば言い切れそうかは、見積もれませんでした。${noun}を足しても、言い切れないことがあります。`
  const enough = `今の${noun}の ${estimate.times} 倍に増やしても、言い切れない見込み`
  if (margin === 'decided') return `${enough}なので、足すことは勧めません。`
  if (margin === 'open')
    return `${enough}です。${noun}を足す代わりに、上の「気にしない差の範囲」を決めると、答えられることがあります。`
  return `${enough}です。`
}

/**
 * 気にしない差の範囲を決めてあるか
 *
 * @returns `decided` は決めてある, `open` は決めると言い切れることがある (範囲の欄が無いか, 決めても変わらなければ null)
 */
export function marginState(
  source: AnswerSource,
  form: AnswerForm,
  growth: Growth,
): 'open' | 'decided' | null {
  if (!asksMargin(source, form)) return null
  if (measureBody(source, form).margin !== null) return 'decided'
  return growth.widens ? 'open' : null
}

/**
 * 足す数の目安を頼む. 測った結果を出し終えてから頼み, 線や問い方が替わったら, 前の頼みの返事は使わない. ほかの画面で
 * 行を足した後に, 見ている結果と合わない目安を出さないように, 見ている結果の番号も送る
 *
 * @param project - 問題の識別子
 * @param source - 測った結果を重ねた, 画面の元の値
 * @param form - 答えの欄の値
 * @param measuring - 測っている様子
 */
export function useEstimate(
  project: string,
  source: AnswerSource,
  form: AnswerForm,
  { measured, waiting }: Measuring,
): Estimate {
  const asked =
    measured?.growth && !waiting
      ? JSON.stringify({ ...measureBody(source, form), measurement: measured.measurement })
      : null
  const [found, setFound] = useState<{ asked: string; estimate: Estimate } | null>(null)
  useEffect(() => {
    if (asked === null) return
    const controller = new AbortController()
    const path = `/problems/${encodeURIComponent(project)}/needed-items`
    void callStudio<Needed>('POST', path, JSON.parse(asked), controller.signal).then((reply) => {
      if (controller.signal.aborted) return
      if (reply.ok) setFound({ asked, estimate: reply.body })
      else setFound({ asked, estimate: reply.status === 409 ? 'stale' : 'failed' })
    })
    return () => {
      controller.abort()
      // 結果を読み直して同じ番号に戻っても, 前の返事を出さずに求め直す
      setFound(null)
    }
  }, [project, asked])
  return found !== null && found.asked === asked ? found.estimate : 'waiting'
}

/** 足した結果の見出し */
export const addedText = ({ added, unit }: AddedItems): string =>
  added > 0
    ? `評価に ${countText(added, unit)}を足しました。`
    : `${nounOf(unit)}は足していません。評価は元のままです。`

/** 選んだ場所のデータが, 外れた行を足したときのものでないか (見つからないか, 中身が違う) */
export const isMoved = ({ source }: AddedItems): boolean => source === 'gone' || source === 'other'

/** 送った頼み */
export interface Order {
  body: ItemsBody
  /** 頼む前の評価に入っていた, 後から足した行の数 (分からなければ null) */
  rows: number | null
}

/** 送った頼みを残す localStorage の鍵 */
const orderKey = (project: string) => `studio-adding:${project}`

/** 返事をまだ受け取っていない頼みを読む (無いか, 読めなければ null) */
export function readOrder(project: string): Order | null {
  try {
    const saved: unknown = JSON.parse(readStorage(orderKey(project)) ?? 'null')
    if (typeof saved !== 'object' || saved === null) return null
    if ('body' in saved) return saved as Order
    // 送る内容だけを残していた頃の形. 新しいデータを足す頼みとして確かめる
    return 'data' in saved ? { body: saved as ItemsBody, rows: null } : null
  } catch {
    return null
  }
}

const writeOrder = (project: string, order: Order | null) =>
  writeStorage(orderKey(project), order === null ? null : JSON.stringify(order))

/** 思ったとおりに進まなかったときの様子 */
export interface AddingFailure {
  /**
   * `held` は前に画面を離れたので返事を受け取っていない, `lost` は返事が無い (どちらも, 足せたか分からない), `changed` は
   * 見ていたものが変わっていた, `doubtful` は確かめ直す間に変わっていたので, 前の頼みで足したかが分からない, `refused`
   * はほかの理由で断られた, `unread` は, 足し終えたか断られた後に, 新しい結果を読めない
   */
  kind: 'held' | 'lost' | 'changed' | 'doubtful' | 'refused' | 'unread'
  message: string
}

/** 足せたか分からない頼みが残っているか (確かめるかやめるまで, ほかの行は足せない) */
export const isOpen = (failure: AddingFailure | null): boolean =>
  failure !== null && (failure.kind === 'held' || failure.kind === 'lost')

/** 行を足している様子 */
export interface Adding {
  /** 足しているか */
  busy: boolean
  /** 足した後の結果を読み直しているか (読めたら, 測り直しが始まる) */
  reading: boolean
  /** 足し終えたか断られた後に, 新しい結果を読んだか */
  renewed: boolean
  /** 今の画面で受け取った, 足した結果 (まだなら null) */
  outcome: AddedItems | null
  failure: AddingFailure | null
  /** 前の頼みで足したかが分からないまま, 新しい結果を読んだか */
  doubtful: boolean
  /** 最後に送ったか, 残してあった頼み (無ければ null) */
  order: Order | null
  /** 頼みを送る (`left` は, 前に足して外れた行があるか) */
  start: (order: Order, left: boolean) => void
  /** 足せたか分からない頼みを, もう一度送る */
  again: () => void
  /** 足せたか分からない頼みを, 確かめるのをやめる (足した行は消さない) */
  drop: () => void
  /** 新しい結果を読み直す */
  refresh: () => void
}

/** 断られた理由の種類 (5xx は, 足し終えてから止まったことがあるので, 足せたか分からないものとする) */
const failureKind = (status: number | null, resent: boolean): AddingFailure['kind'] => {
  if (status === null || status >= 500) return 'lost'
  if (status !== 409) return 'refused'
  return resent ? 'doubtful' : 'changed'
}

/** 様子のうち, 送るたびに替わるもの */
type Progress = Omit<Adding, 'start' | 'again' | 'drop' | 'refresh'>

/** まだ何も送っていないときの様子 */
const IDLE: Progress = {
  busy: false,
  reading: false,
  renewed: false,
  outcome: null,
  failure: null,
  doubtful: false,
  order: null,
}

/** 画面を開いたときの様子 (返事を受け取っていない頼みが残っていれば, そのことを知らせる) */
function openingOf(project: string): Progress {
  const order = readOrder(project)
  return order === null ? IDLE : { ...IDLE, order, failure: { kind: 'held', message: '' } }
}

/**
 * 評価に行を足す. 返事を受け取っていない頼みが残っていれば, 確かめるかやめるかを, 人に選んでもらう
 *
 * @param project - 問題の識別子
 * @param onReload - 画面の元の値を読み直して, 測り直す関数 (読めなければ, 理由の文を返す)
 */
export function useAdding(project: string, onReload: () => Promise<string | null>): Adding {
  const [state, setState] = useState(() => openingOf(project))
  // 描き直すより早く 2 回押しても, 2 回は送らない
  const sending = useRef(false)
  const alive = useRef(false)
  const reload = useRef(onReload)
  useEffect(() => {
    reload.current = onReload
  }, [onReload])
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const refresh = async () => {
    setState((before) => ({ ...before, reading: true, failure: null }))
    const message = await reload.current()
    if (!alive.current) return
    const failure = message === null ? null : ({ kind: 'unread', message } as const)
    setState((before) => ({ ...before, reading: false, renewed: message === null, failure }))
  }
  const send = async (order: Order, left: boolean, resent: boolean) => {
    if (sending.current) return
    sending.current = true
    setState({ ...IDLE, busy: true, order })
    writeOrder(project, order)
    const path = `/problems/${encodeURIComponent(project)}/evaluation-items`
    const reply = await callStudio<AddedItems>('POST', path, order.body)
    sending.current = false
    // 画面を離れた後の返事は使わない. 頼みは残し, 戻ったときに確かめられるようにする
    if (!alive.current) return
    if (!reply.ok) {
      const kind = failureKind(reply.status, resent)
      if (kind !== 'lost') writeOrder(project, null)
      const doubtful = kind === 'doubtful'
      setState({ ...IDLE, order, doubtful, failure: { kind, message: reply.message } })
      return
    }
    writeOrder(project, null)
    setState({ ...IDLE, order, outcome: reply.body })
    // 前に足して外れた行は, もう全て評価にあると分かっただけでも, 外れているという知らせが消える. 前と違うデータを
    // 選んでいたなら, 何も替わっていないので, 選び直せるようにそのまま残す
    const { added, revision } = reply.body
    const told = (left || resent) && !isMoved(reply.body)
    if (told || added > 0 || revision !== order.body.revision) await refresh()
  }
  return {
    ...state,
    start: (order, left) => void send(order, left, false),
    again: () => {
      if (state.order !== null) void send(state.order, false, true)
    },
    drop: () => {
      writeOrder(project, null)
      setState(IDLE)
    },
    refresh: () => void refresh(),
  }
}
