import { useCallback, useEffect, useRef, useState } from 'react'

import { measureBody, type AnswerForm, type AnswerSource, type MeasureBody } from './answer'
import { readStorage, writeStorage } from './storage'
import { callStudio, type EvaluationData } from './themes'
import { countText, nounOf, type Unit } from './units'

// まだ言い切れない答えの評価に, 後から集めた行を足すこと. 足し終わるまで数分かかることがあり, ML-Studio は,
// 画面を閉じても足し終える. 同じ頼みを送り直すと, 足さずに同じ結果を返すので, 送った頼みをこのブラウザに残し,
// 画面に戻ったときに送り直して続きを出す

/** 前に足したのに, 今測っている評価に入っていない行 */
export interface LeftItems {
  /** 足したときのデータ */
  data: EvaluationData
  key_columns: string[]
  /** 入っていない行の数 */
  count: number
}

/** 評価に行を足せるか */
export interface Items {
  /** 足せない理由と, 代わりにできること (足せるなら null) */
  reason: string | null
  /** 同じデータから足し直せる行 (`reason` があっても足し直せる) */
  left: LeftItems[]
}

/** 足す前に画面に出すもの */
export interface Growth {
  /**
   * あと何行足せば言い切れそうかの目安 (`rows` が null なら見積もれない. そのうち `small` が真なら, 違いが小さすぎて,
   * どれだけ足しても言い切れそうにない)
   */
  needed: { rows: number | null; small: boolean }
  /** 結果を見てから行を足した回数 */
  looks: number
  /** 同じ人や物を表す列に選べる列 (選べなければ空) */
  columns: string[]
  /** そのうち, 初めから選んでおく列 */
  key_columns: string[]
  /** 画像と領域の組か */
  pair: boolean
}

/** 行を足すように頼む内容 (足す前に見ていた問い方と線と, 測った結果も送る) */
export interface ItemsBody extends MeasureBody {
  data: Pick<EvaluationData, 'source' | 'options'> & Partial<EvaluationData>
  key_columns: string[]
  measurement: string | null
  revision: string | null
}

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
 * @param data - 足すデータと, 同じ人や物を表す列
 */
export const itemsBody = (
  source: AnswerSource,
  form: AnswerForm,
  { data, key_columns }: Pick<ItemsBody, 'data' | 'key_columns'>,
): ItemsBody => ({
  ...measureBody(source, form),
  data,
  key_columns,
  measurement: source.measurement ?? null,
  revision: source.theme?.revision ?? null,
})

/** 足すデータの欄を, 送る形にする (書いていない設定は送らない) */
export const writtenItems = ({
  source,
  keyColumns,
  options,
}: ItemsForm): Pick<ItemsBody, 'data' | 'key_columns'> => ({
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

const TABLE_FIELDS: readonly OptionField[] = [
  {
    name: 'sep',
    label: '区切り文字',
    options: [SAME, [',', 'カンマ'], ['\t', 'タブ'], [';', 'セミコロン']],
  },
  {
    name: 'encoding',
    label: '文字コード',
    options: [SAME, ['utf-8', 'UTF-8'], ['cp932', 'Shift_JIS（Windows の日本語）']],
  },
  {
    name: 'sheet',
    label: 'シート',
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
export const optionFields = (unit: Unit, pair: boolean): readonly OptionField[] =>
  pair ? PAIR_FIELDS : unit === '行' ? TABLE_FIELDS : []

/** 行を足す囲みの見出し (答えの囲みからも, この名前で指す) */
export const addItemsTitle = (unit: Unit) => `${nounOf(unit)}を足して測り直す`

/** 足す数の目安の文 (言い切れるとは約束しない) */
export function neededText({ rows, small }: Growth['needed'], unit: Unit): string {
  const noun = nounOf(unit)
  if (rows !== null)
    return `足す数の目安は、あと ${countText(rows, unit)}ほどです。足した${noun}でも値が今と変わらないとしたときの見積もりなので、足りないことも、もっと少なくて済むこともあります。`
  if (small)
    return `比べている違いが、気にする大きさより小さそうです。${noun}をどれだけ足しても言い切れない見込みなので、足すことは勧めません。`
  return `あとどれだけ足せば言い切れそうかは、見積もれませんでした。${noun}を足しても、言い切れないことがあります。`
}

/** 足した結果の見出し */
export const addedText = ({ added, unit }: AddedItems): string =>
  added > 0
    ? `評価に ${countText(added, unit)}を足しました。`
    : `${nounOf(unit)}は足していません。評価は元のままです。`

/** 送った頼みを残す localStorage の鍵 */
const orderKey = (project: string) => `studio-adding:${project}`

/** 返事をまだ受け取っていない頼みを読む (無いか, 読めなければ null) */
export function readOrder(project: string): ItemsBody | null {
  try {
    const saved: unknown = JSON.parse(readStorage(orderKey(project)) ?? 'null')
    if (typeof saved !== 'object' || saved === null || !('data' in saved)) return null
    return saved as ItemsBody
  } catch {
    return null
  }
}

const writeOrder = (project: string, order: ItemsBody | null) =>
  writeStorage(orderKey(project), order === null ? null : JSON.stringify(order))

/** 思ったとおりに進まなかったときの様子 */
export interface AddingFailure {
  /**
   * `lost` は返事が無い (足せたか分からない), `changed` は見ていたものが変わっていた, `refused` はほかの理由で断られた,
   * `unread` は, 足し終えたか断られた後に, 新しい結果を読めない
   */
  kind: 'lost' | 'changed' | 'refused' | 'unread'
  message: string
}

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
  /** 頼みを送る (`left` は, 前に足して外れた行があるか) */
  start: (body: ItemsBody, left: boolean) => void
  /** 足せたか分からない頼みを, もう一度送る */
  again: () => void
  /** 新しい結果を読み直す */
  refresh: () => void
}

/** 断られた理由の種類 (5xx は, 足し終えてから止まったことがあるので, 足せたか分からないものとする) */
const failureKind = (status: number | null): AddingFailure['kind'] => {
  if (status === null || status >= 500) return 'lost'
  return status === 409 ? 'changed' : 'refused'
}

/** まだ何も送っていないときの様子 */
const IDLE = { busy: false, reading: false, renewed: false, outcome: null, failure: null }

/**
 * 評価に行を足す. 返事を受け取っていない頼みが残っていれば, 画面を開いたときに送り直して続きを出す
 *
 * @param project - 問題の識別子
 * @param onReload - 画面の元の値を読み直して, 測り直す関数 (読めなければ, 理由の文を返す)
 */
export function useAdding(project: string, onReload: () => Promise<string | null>): Adding {
  const [state, setState] = useState<
    Pick<Adding, 'busy' | 'reading' | 'renewed' | 'outcome' | 'failure'>
  >(() => ({ ...IDLE, busy: readOrder(project) !== null }))
  // 描き直すより早く 2 回押しても, 2 回は送らない
  const sending = useRef(false)
  const alive = useRef(false)
  // 最後に送った頼み (ブラウザに残せない環境でも送り直せるように持つ)
  const latest = useRef<ItemsBody | null>(null)
  const reload = useRef(onReload)
  useEffect(() => {
    reload.current = onReload
  }, [onReload])

  const refresh = useCallback(async () => {
    setState((before) => ({ ...before, reading: true, failure: null }))
    const message = await reload.current()
    if (!alive.current) return
    const failure = message === null ? null : ({ kind: 'unread', message } as const)
    setState((before) => ({ ...before, reading: false, renewed: message === null, failure }))
  }, [])
  const send = useCallback(
    async (order: ItemsBody, renew: boolean) => {
      if (sending.current) return
      sending.current = true
      latest.current = order
      writeOrder(project, order)
      const path = `/problems/${encodeURIComponent(project)}/evaluation-items`
      const reply = await callStudio<AddedItems>('POST', path, order)
      sending.current = false
      // 画面を離れた後の返事は使わない. 頼みは残し, 戻ったときに送り直して結果を出す
      if (!alive.current) return
      if (!reply.ok) {
        const kind = failureKind(reply.status)
        if (kind !== 'lost') writeOrder(project, null)
        setState({ ...IDLE, failure: { kind, message: reply.message } })
        return
      }
      writeOrder(project, null)
      setState({ ...IDLE, outcome: reply.body })
      const { added, revision } = reply.body
      if (renew || added > 0 || revision !== order.revision) await refresh()
    },
    [project, refresh],
  )
  useEffect(() => {
    alive.current = true
    const timer = setTimeout(() => {
      const order = readOrder(project)
      if (order !== null) void send(order, true)
    }, 0)
    return () => {
      clearTimeout(timer)
      alive.current = false
    }
  }, [project, send])

  const press = (order: ItemsBody, renew: boolean) => {
    setState({ ...IDLE, busy: true })
    void send(order, renew)
  }
  return {
    ...state,
    // 前に足して外れた行は, もう全て評価にあると分かっただけでも, 外れているという知らせが消える
    start: press,
    again: () => {
      if (latest.current !== null) press(latest.current, true)
    },
    refresh: () => void refresh(),
  }
}
