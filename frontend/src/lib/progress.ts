import { useCallback, useEffect, useState } from 'react'

import { STAGES, stageApiBase, type StageKey } from '../stages'
import {
  AFTER_STALE_LABEL,
  AFTER_STALE_NOTE,
  STATE_LABELS,
  type ProgressState,
} from '../stateLabels'

export { AFTER_STALE_LABEL, AFTER_STALE_NOTE, STATE_LABELS, type ProgressState }

/** 段階が返す次にすること (docs/DESIGN.md 9 の節の R13 の `next`) */
export interface StageNext {
  /** 押すボタンの文 */
  label: string
  /** なぜそれをするかの 1 行 */
  detail: string
  /** 段階の中の行き先 (段階の経路の頭からの相対で `/` から始める. 段階の頭は null) */
  path: string | null
  /**
   * 指す段の名前 (段に分けた問題で, 段階が添えたときだけ. 他の段の問いを指すときは, その段の名前に
   * なる)
   */
  part?: string
}

/** 段階の進み (各アプリの `GET /progress` の応答から ML-Studio が読む分) */
export interface StageProgress {
  state: ProgressState
  /** 状態の短い文 */
  summary: string
  /** 戻る段階の鍵 (`blocked` と `stale` のとき. 無ければ null) */
  back: StageKey | null
  /** 次にすること (段階が返さないか, 形が合わなければ null) */
  next: StageNext | null
}

/** 段階ごとの進み (読めない段階と問題を選んでいないときは null) */
export type ProgressMap = Record<StageKey, StageProgress | null>

/** どの段階も目印を出さない形 */
export const EMPTY: ProgressMap = {
  problem: null,
  data: null,
  model: null,
  train: null,
  infer: null,
}

/** 段階の鍵か */
const isStageKey = (value: unknown): value is StageKey =>
  STAGES.some((stage) => stage.key === value)

/** 段階の中の行き先か (`/` から始まり, `//` と `\\` で別の場所を指さない) */
const isStagePath = (value: unknown): value is string =>
  typeof value === 'string' && /^\/(?![/\\])/.test(value) && !value.includes('\\')

/** 応答の `next` を読む (ボタンの文が無いなど形が合わなければ null) */
function toNext(body: unknown): StageNext | null {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return null
  const { label, detail, path, part } = body as {
    label?: unknown
    detail?: unknown
    path?: unknown
    part?: unknown
  }
  if (typeof label !== 'string' || label.trim() === '') return null
  return {
    label,
    detail: typeof detail === 'string' ? detail : '',
    path: isStagePath(path) ? path : null,
    ...(typeof part === 'string' && part !== '' ? { part } : {}),
  }
}

/** 応答から状態と文, 戻る段階, 次にすることを取り出す (状態の形が合わなければ目印を出さない) */
export function toProgress(body: unknown): StageProgress | null {
  if (!body || typeof body !== 'object') return null
  const { state, summary, back, next } = body as {
    state?: unknown
    summary?: unknown
    back?: unknown
    next?: unknown
  }
  if (typeof state !== 'string' || !Object.hasOwn(STATE_LABELS, state)) return null
  return {
    state: state as ProgressState,
    summary: typeof summary === 'string' ? summary : '',
    back: isStageKey(back) ? back : null,
    next: toNext(next),
  }
}

/** 1 つの段階の進みを読む (404 と 422 を含む読めない場合は null) */
async function readProgress(
  stage: StageKey,
  project: string,
  part: string | null,
  signal: AbortSignal,
): Promise<StageProgress | null> {
  try {
    // 段に分けた問題では選んだ段を足す (R25)
    const partQuery = part === null ? '' : `&part=${encodeURIComponent(part)}`
    const url = `${stageApiBase(stage)}/progress?problem=${encodeURIComponent(project)}${partQuery}`
    const response = await fetch(url, { signal })
    if (!response.ok) return null
    return toProgress(await response.json())
  } catch {
    return null
  }
}

/** 戻る段階がまだ済んでいないとみなす状態 (段階の物がまだ無い) */
const UNFINISHED: readonly ProgressState[] = ['none', 'blocked', 'running']

/**
 * 前の段階を進めれば外れる前提の不足か (docs/DESIGN.md 9 の節の R13 の ML-Studio が持つもの)
 *
 * `blocked` で, 戻る段階の状態が未着手, 前提が不足, 実行中のどれかなら真. 段階の並びでは
 * 「未着手」と薄く出し, 短い文を出さない. 戻る段階が無いか読めないときと, 戻る段階が済みか
 * 古いか不要のときは偽 (利用者が直すべき不足として「前提が不足」と出す). 応答の状態は替えない
 *
 * @param progress - 段階ごとの進捗
 * @param key - 見る段階
 * @returns 前の段階が済んでいないための不足なら真
 */
export function isWaiting(progress: ProgressMap, key: StageKey): boolean {
  const item = progress[key]
  if (item?.state !== 'blocked' || item.back === null) return false
  const back = progress[item.back]
  return back !== null && UNFINISHED.includes(back.state)
}

/**
 * 古い段階より後ろにある済みの段階か (docs/DESIGN.md 9 の節の R13 の ML-Studio が持つもの)
 *
 * 段階の並びの順で, 前のどこかに古い (`stale`) 段階がある済み (`done`) の段階なら真. 段階の並びと
 * 問題のページでは薄く出し, 古くなっているかもしれないと添える. 前の段階を作り直しても, 結果が
 * 変わらなければ後ろは済みのままなので (R13 の 2 つ目の決まり), 古いとは言い切らない. 応答の
 * 状態は替えない
 *
 * @param progress - 段階ごとの進捗
 * @param key - 見る段階
 * @returns 前に古い段階がある済みの段階なら真
 */
export function isAfterStale(progress: ProgressMap, key: StageKey): boolean {
  if (progress[key]?.state !== 'done') return false
  const index = STAGES.findIndex((stage) => stage.key === key)
  return STAGES.slice(0, index).some((stage) => progress[stage.key]?.state === 'stale')
}

/** ML-Studio のバーの下に出す次にすること */
export interface NextStep {
  /** 行き先の段階 (全ての段階が済んで次の操作が無いときは null) */
  stage: StageKey | null
  /** ボタンの文 (行き先が無いときは空) */
  label: string
  /** 何をするかと理由の 1 行 */
  detail: string
  /** 段階の中の行き先 (段階の頭は null) */
  path: string | null
  /** 段階の並びで「次にする段階」として目立たせるか (未着手, 古い, 前提が不足から選んだとき) */
  marked: boolean
  /** ボタンの文が段階を開くだけの ML-Studio の既定か (段階の `next` の文なら false) */
  opens: boolean
  /** 段階が動いているので, その段階を開くよう出すときだけ true */
  running?: boolean
}

/** 段階の名前 */
export const labelOf = (key: StageKey) => STAGES.find((stage) => stage.key === key)?.label ?? key

/** 状態の短い文が空のときの理由の文 */
const DEFAULT_DETAIL: Partial<Record<ProgressState, (label: string) => string>> = {
  none: (label) => `${label}の段階はまだ始めていません。`,
  stale: (label) => `${label}の段階の成果物が前の段階より古くなっています。`,
  blocked: (label) => `${label}の段階の前提が足りません。`,
}

/** 理由の 1 行 (段階の短い文. 空なら状態から作る文) */
export const reasonOf = (from: StageKey, progress: StageProgress) =>
  progress.summary || (DEFAULT_DETAIL[progress.state]?.(labelOf(from)) ?? '')

/**
 * 段階が `next` を返さないときの既定 (「<段階の名前>を開く」と状態の短い文)
 *
 * @param key - 開く段階
 * @param from - 理由の文を取る段階 (前提が不足で戻るときは前提が不足の段階)
 * @param progress - 理由の文を取る段階の進み
 */
export const fallback = (key: StageKey, from: StageKey, progress: StageProgress): NextStep => ({
  stage: key,
  label: `${labelOf(key)}を開く`,
  detail: reasonOf(from, progress),
  path: null,
  marked: true,
  opens: true,
})

/**
 * 段階の `next` を次にすることにする (`detail` が空なら理由の文を取る段階の文に戻す)
 *
 * @param key - 行き先の段階
 * @param next - 段階が返した次にすること
 * @param marked - 段階の並びで目立たせるか
 * @param from - 理由の文を取る段階
 * @param progress - 理由の文を取る段階の進み
 */
export const fromNext = (
  key: StageKey,
  next: StageNext,
  marked: boolean,
  from: StageKey,
  progress: StageProgress,
): NextStep => ({
  stage: key,
  label: next.label,
  detail: next.detail.trim() !== '' ? next.detail : reasonOf(from, progress),
  path: next.path,
  marked,
  opens: false,
})

/**
 * 次にすること (docs/DESIGN.md 9 の節の R13 の ML-Studio の使い方)
 *
 * 段階の並びの順に見て, 最初の未着手, 古い, 前提が不足の段階を採る (前提が不足で戻る段階が
 * あれば戻る段階). その段階の `next` を出し, 無ければ「<段階の名前>を開く」と状態の短い文.
 * 実行中の段階が先にあれば, その段階が動いていると出す. 全て済みか不要なら, 後ろから見て
 * `next` を持つ最初の段階. 選んだ段階より前に読めない段階があるとき (戻る段階を読めない
 * ときも) と, 全て済みか不要の形で読めない段階があるときは null (読めない段階が本当は
 * 次にすることかもしれず, 誤った案内をしないため)
 *
 * @param progress - 段階ごとの進み
 * @returns 次にすること (決められなければ null)
 */
export function nextStepOf(progress: ProgressMap): NextStep | null {
  let unknown = false
  for (const stage of STAGES) {
    const item = progress[stage.key]
    if (!item) {
      unknown = true
      continue
    }
    const todo = ['running', 'none', 'stale', 'blocked'].includes(item.state)
    if (todo && unknown) return null
    if (item.state === 'running')
      return {
        stage: stage.key,
        label: `${stage.label}を開く`,
        detail: `${stage.label}が動いています。${item.summary}`,
        path: null,
        marked: false,
        opens: true,
        running: true,
      }
    if (item.state === 'none' || item.state === 'stale')
      return item.next
        ? fromNext(stage.key, item.next, true, stage.key, item)
        : fallback(stage.key, stage.key, item)
    if (item.state === 'blocked') {
      if (item.back === null)
        return item.next
          ? fromNext(stage.key, item.next, true, stage.key, item)
          : fallback(stage.key, stage.key, item)
      const back = progress[item.back]
      if (!back) return null
      // 戻る段階の `next` が無ければ, 戻る段階を開く. 理由は足りない物を書いた前提が不足の段階の文
      return back.next
        ? fromNext(item.back, back.next, true, stage.key, item)
        : fallback(item.back, stage.key, item)
    }
  }
  if (unknown) return null
  for (const stage of [...STAGES].reverse()) {
    const item = progress[stage.key]
    if (item?.next) return fromNext(stage.key, item.next, false, stage.key, item)
  }
  return {
    stage: null,
    label: '',
    detail: '全ての段階が済みました。',
    path: null,
    marked: false,
    opens: true,
  }
}

/**
 * 今の段階より後で, 次に進む段階 (R14 の `nextStage`)
 *
 * 後ろの段階のうち, 不要 (`skip`) と済み (`done`) を除いた最初の段階を選ぶ. 済みの段階を除くのは,
 * 書き出し直してもモデルの定義がそのまま使えるとき, 部品の案内がバーの次にすること (学習・評価) と
 * 同じ段階を指すようにするため. 後ろの要る段階が全て済みなら, 不要でない最初の段階を選ぶ.
 *
 * 選んだ段階が前提が不足 (`blocked`) で, その段階が戻る段階を持ち, 戻る段階が今の段階より後ろなら,
 * 戻る段階を選ぶ. バーの次にすること ({@link nextStepOf}) と同じ行き先になる.
 *
 * 戻る段階が今の段階か前なら, 前提が不足の段階のままにする. 部品のボタンは後ろへ進むもので, 前へは
 * 戻せないため. null にすると, 部品が「後続の段階は無い」と誤って書く.
 *
 * 進みを読めない段階 (null) は要るものとして扱い, 済みでない段階として選ぶ. バーは, 読めない段階の
 * 後ろに次にすることがあるとき, 案内を出さない. ここでは, その場合も揃えない. null を返すと部品が
 * 「後続の段階は無い」と書き, 読めない段階が本当は次にすることかもしれないため.
 *
 * @param progress - 段階ごとの進み
 * @param stage - 今の段階
 * @returns 段階の鍵 (後ろに要る段階が無ければ null)
 */
export function nextRequiredStage(progress: ProgressMap, stage: StageKey): StageKey | null {
  const index = STAGES.findIndex((item) => item.key === stage)
  const required = STAGES.slice(index + 1).filter((item) => progress[item.key]?.state !== 'skip')
  const todo = required.find((item) => progress[item.key]?.state !== 'done')
  if (!todo) return required[0]?.key ?? null
  const item = progress[todo.key]
  if (item?.state === 'blocked' && item.back !== null) {
    const backIndex = STAGES.findIndex((entry) => entry.key === item.back)
    if (backIndex > index) return item.back
  }
  return todo.key
}

/**
 * 選んだ問題の 5 つの段階の進みを読む
 *
 * 問題を選んだとき (`project` が替わったとき) と `visit` が替わったとき (段階を移ったとき),
 * 返す `reload` を呼んだとき (部品の `onProgressChange`) に読み直す. ML-Studio は返った状態を
 * そのまま使い, 古さを判定しない
 *
 * @param project - 進みを読む問題 (null は読まない)
 * @param visit - 段階を移るたびに替わる値 (段階の鍵. 同じ段階の押し直しでは読み直さない)
 * @param part - 段に分けた問題で選んだ段の名前 (段が 1 つなら null. 替わると読み直す)
 * @returns 段階ごとの進みと, 読み直す関数
 */
export function useProgress(
  project: string | null,
  visit: string,
  part: string | null = null,
): [ProgressMap, () => void] {
  const [loaded, setLoaded] = useState<{
    project: string
    part: string | null
    map: ProgressMap
  } | null>(null)
  // 読み直すたびに増やす (増えたら読む)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (project === null) return
    const controller = new AbortController()
    void Promise.all(
      STAGES.map((stage) => readProgress(stage.key, project, part, controller.signal)),
    ).then((rows) => {
      if (controller.signal.aborted) return
      const map = { ...EMPTY }
      STAGES.forEach((stage, index) => {
        map[stage.key] = rows[index] ?? null
      })
      setLoaded({ project, part, map })
    })
    return () => controller.abort()
  }, [project, visit, version, part])

  const reload = useCallback(() => setVersion((count) => count + 1), [])
  // 別の問題の進みは出さない (選び直した直後に前の問題の目印を見せないため)
  const map =
    project !== null && loaded?.project === project && loaded.part === part ? loaded.map : EMPTY
  return [map, reload]
}
