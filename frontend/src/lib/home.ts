import { useCallback, useEffect, useState } from 'react'

import { STAGES } from '../stages'
import { failureText } from './auth'
import {
  PART_STAGES,
  answerStepOf,
  isLeading,
  overviewStepOf,
  stepPartOf,
  toOverview,
  type AnswerStep,
  type Overview,
  type ThemeLink,
} from './overview'
import { labelOf } from './progress'
import { callStudio, hasNoProblem, latestOf, mainQuestionOf, type Theme } from './themes'

// ホームの値. `GET /api/studio/problems` の応答を読み,
// 1 行に出す次にすることと古い段階の数を決める

/** 一覧の 1 行に出す次にすることの文 (問題のページと同じ規則で選ぶ) */
export interface HomeStep {
  /** 段の名前 (段に分けた問題の段の段階だけ. 他は null) */
  part: string | null
  /** 何をするかの文 */
  text: string
}

/** 読めない段階があって次にすることを選べないときの文 (ホームと問題のページで同じ文にする) */
export const NO_STEP =
  '読めない段階があるので、次にすることを選べませんでした。再読み込みしてください。'

/** 答えを確定した問題の行に出す短い文 (無い行き先は, 問題のページのボタンと同じ文) */
const HOME_ANSWER: Partial<Record<AnswerStep['to'], string>> = {
  problem: '答えを確定しました。',
  theme: 'テーマの画面で次の問いへ進む',
}

/**
 * 一覧の 1 行に出す次にすること
 *
 * 問題のページの次にすること (`overviewStepOf`) を, 開いている段を決めずに選ぶ. 段階の `next` なら
 * 「<段階の名前>の段階で、<label>」, 段階が動いていれば「<段階の名前>が動いています。」,
 * 段階を開くだけの既定なら `label` (「<段階の名前>を開く」) にする. 全ての段階が済んでいれば
 * 「全ての段階が済みました。」 (後ろの段階が全て不要なら問題の設定の段階の短い文). 答えを確定した
 * 問題は, 次の問いへ進むことか答えの見直しを出し, 次の問いの問題がもうあれば, 確定したことだけを出す
 * (次にすることは, 次の問いの行に出るため). 読めない段階があって選べなければ, 問題のページと同じ文で
 * 読めなかったことを出す. 前の問いで選んだモデルを作り直さずに使う問いでは, 段階が残っていても, 答えることを出す
 *
 * @param view - 一覧の 1 件
 * @returns 段の名前と文
 */
export function homeStepOf(view: Overview): HomeStep {
  const step = overviewStepOf(view, null)
  if (step === null) return { part: null, text: NO_STEP }
  const answer = answerStepOf(view, step)
  if (answer !== null && isLeading(answer))
    return { part: null, text: HOME_ANSWER[answer.to] ?? answer.label }
  if (step.stage === null) return { part: null, text: step.detail }
  const label = labelOf(step.stage)
  const text = !step.opens
    ? `${label}の段階で、${step.label}`
    : step.running === true
      ? `${label}が動いています。`
      : step.label
  return { part: stepPartOf(step), text }
}

/**
 * 古い段階の数 (段と段階の組のうち状態が `stale` のもの. 推論の段階は問題に 1 つ)
 *
 * @param view - 一覧の 1 件
 * @returns 数
 */
export function staleCount(view: Overview): number {
  if (view.progress === null) return 0
  const infer = view.progress.infer?.state === 'stale' ? 1 : 0
  if (view.parts.length < 2)
    return STAGES.filter((stage) => view.progress?.[stage.key]?.state === 'stale').length
  return (
    infer +
    view.partProgress.reduce(
      (count, { progress }) =>
        count + PART_STAGES.filter((stage) => progress[stage]?.state === 'stale').length,
      0,
    )
  )
}

/** ホームの一覧のまとまり (同じテーマの問題か, テーマに付いていない 1 つの問題) */
export interface HomeGroup {
  /** テーマ (付いていなければ null) */
  theme: ThemeLink | null
  /** まとまりの中の問題 (テーマでは問いの順) */
  items: Overview[]
}

/**
 * 同じテーマの問題をまとめる. まとまりは, 中の問題が一覧で最初に出る所に置く (一覧の並びは
 * できるだけ替えない)
 *
 * @param items - 一覧
 * @returns まとまりの並び
 */
export function homeGroupsOf(items: Overview[]): HomeGroup[] {
  const groups: HomeGroup[] = []
  for (const view of items) {
    const found =
      view.theme === null ? undefined : groups.find((group) => group.theme?.id === view.theme?.id)
    if (found) found.items.push(view)
    else groups.push({ theme: view.theme, items: [view] })
  }
  for (const group of groups)
    group.items.sort((a, b) => (a.theme?.order ?? 0) - (b.theme?.order ?? 0))
  return groups
}

/** ホームの一覧を読んだ結果 */
export type HomeLoad =
  | { status: 'loading' }
  | { status: 'ready'; items: Overview[] }
  /** 読めなかった (ネットワークのエラーと, 問題の設定の段階が応答しないときの 502 など). `message` は出す文 */
  | { status: 'error'; message: string }

/** 一覧を読めなかったときの文 (401 のときは開く URL を知らせる文にする) */
const UNREADABLE = '問題の一覧が読めませんでした。再読み込みしてください。'

/**
 * `GET /api/studio/problems` の応答を読む
 *
 * @param body - 応答の本文
 * @returns 一覧 (形が合わなければ null. 形の合わない行は除く)
 */
export function toHomeItems(body: unknown): Overview[] | null {
  if (typeof body !== 'object' || body === null || Array.isArray(body)) return null
  const { items } = body as { items?: unknown }
  if (!Array.isArray(items)) return null
  return items.flatMap((row) => toOverview(row) ?? [])
}

/**
 * ホームの一覧を読む. ホームを開くたび (部品を作るたび) と, 返す `reload` を呼んだときに読み直す
 * (キャッシュしない. 段階の画面で進めた後に戻ると, すぐ新しい状態を見せるため)
 *
 * @param theme - テーマの識別子 (渡すと, このテーマに付いた問題だけを読む)
 * @returns 読んだ結果と, 読み直す関数
 */
export function useHomeList(theme?: string): [HomeLoad, () => void] {
  const [load, setLoad] = useState<{ version: number; value: HomeLoad }>({
    version: 0,
    value: { status: 'loading' },
  })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const query = theme === undefined ? '' : `?theme=${encodeURIComponent(theme)}`
    const read = async (): Promise<HomeLoad> => {
      try {
        const response = await fetch(`/api/studio/problems${query}`, {
          signal: controller.signal,
        })
        if (!response.ok) return { status: 'error', message: failureText(response, UNREADABLE) }
        const items = toHomeItems(await response.json())
        return items === null
          ? { status: 'error', message: UNREADABLE }
          : { status: 'ready', items }
      } catch {
        return { status: 'error', message: UNREADABLE }
      }
    }
    void read().then((value) => {
      if (!controller.signal.aborted) setLoad({ version, value })
    })
    return () => controller.abort()
  }, [theme, version])

  const reload = useCallback(() => setVersion((count) => count + 1), [])
  // 読み直しの前の値は出さない
  const value = load.version === version ? load.value : { status: 'loading' as const }
  return [value, reload]
}

/** 今ある問題が 1 つも付いていないテーマを読んだ結果 */
export type OpenThemesLoad =
  { status: 'loading' } | { status: 'ready'; items: Theme[] } | { status: 'error'; message: string }

/**
 * `GET /api/studio/themes` の応答から, 今ある問題が 1 つも付いていないテーマを選ぶ. 問題の付いたテーマは
 * 問題の一覧に出るので, 一覧に出ないものだけを返す
 *
 * @param body - 応答の本文
 * @returns テーマの並び (読めないファイルのテーマと, 形の合わない項目は除く)
 */
export function toOpenThemes(body: unknown): Theme[] {
  const { items } = (body ?? {}) as { items?: unknown }
  if (!Array.isArray(items)) return []
  return (items as Partial<Theme>[]).filter(
    (item): item is Theme =>
      Array.isArray(item?.questions) &&
      item.broken !== true &&
      hasNoProblem({ questions: item.questions }),
  )
}

/** 問題の無いテーマで, 次にすることの文 */
export function openThemeStep(theme: Theme): string {
  const main = mainQuestionOf(theme)
  if (main === undefined) return '問いを確かめる'
  if (latestOf(main) === null) return `「${main.text}」に答える`
  return main.marks.length > 0 ? `「${main.text}」の答えを見直す` : '次の問いへ進む'
}

/** 今ある問題が 1 つも付いていないテーマを, ホームの一覧と同じく開くたびに読む */
export function useOpenThemes(): [OpenThemesLoad, () => void] {
  const [load, setLoad] = useState<{ version: number; value: OpenThemesLoad } | null>(null)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    void callStudio<unknown>('GET', '/themes', undefined, controller.signal).then((reply) => {
      if (controller.signal.aborted) return
      const value: OpenThemesLoad = reply.ok
        ? { status: 'ready', items: toOpenThemes(reply.body) }
        : { status: 'error', message: reply.message }
      setLoad({ version, value })
    })
    return () => controller.abort()
  }, [version])
  const reload = useCallback(() => setVersion((count) => count + 1), [])
  return [load?.version === version ? load.value : { status: 'loading' }, reload]
}
