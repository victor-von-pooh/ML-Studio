import { useCallback, useEffect, useState } from 'react'

import { STAGES, stageApiBase, type StageKey } from '../stages'

/** 段階の状態 (docs/DESIGN.md 9 の節の R13) */
export type ProgressState = 'skip' | 'blocked' | 'running' | 'stale' | 'done' | 'none'

/** 段階の状態の名前 (印と段階の名前に出す語) */
export const STATE_LABELS: Record<ProgressState, string> = {
  skip: '要らない',
  blocked: '前提が足りない',
  running: '動いている',
  stale: '古い',
  done: 'ある',
  none: 'まだ無い',
}

/** 段階の進み (各アプリの `GET /progress` の応答から殻が読む分) */
export interface StageProgress {
  state: ProgressState
  /** 状態の短い文 */
  summary: string
}

/** 段階ごとの進み (読めない段階と問題を選んでいないときは null) */
export type ProgressMap = Record<StageKey, StageProgress | null>

/** どの段階も印を出さない形 */
const EMPTY: ProgressMap = { problem: null, data: null, model: null, train: null, infer: null }

/** 応答から状態と文だけを取り出す (形が合わなければ印を出さない) */
function toProgress(body: unknown): StageProgress | null {
  if (!body || typeof body !== 'object') return null
  const { state, summary } = body as { state?: unknown; summary?: unknown }
  if (typeof state !== 'string' || !Object.hasOwn(STATE_LABELS, state)) return null
  return { state: state as ProgressState, summary: typeof summary === 'string' ? summary : '' }
}

/** 1 つの段階の進みを読む (404 と 422 を含む読めない場合は null) */
async function readProgress(
  stage: StageKey,
  project: string,
  signal: AbortSignal,
): Promise<StageProgress | null> {
  try {
    const url = `${stageApiBase(stage)}/progress?problem=${encodeURIComponent(project)}`
    const response = await fetch(url, { signal })
    if (!response.ok) return null
    return toProgress(await response.json())
  } catch {
    return null
  }
}

/**
 * 次にする段階 (最初の「まだ無い」の段階. 要らない段階は状態が違うので選ばない)
 *
 * @param progress - 段階ごとの進み
 * @returns 段階の鍵 (無ければ null)
 */
export function nextStageOf(progress: ProgressMap): StageKey | null {
  return STAGES.find((stage) => progress[stage.key]?.state === 'none')?.key ?? null
}

/**
 * 今の段階より後で, 要らない (`skip`) でない最初の段階 (R14 の `nextStage`)
 *
 * 進みを読めない段階 (null) は要るものとして扱う
 *
 * @param progress - 段階ごとの進み
 * @param stage - 今の段階
 * @returns 段階の鍵 (後ろに要る段階が無ければ null)
 */
export function nextRequiredStage(progress: ProgressMap, stage: StageKey): StageKey | null {
  const index = STAGES.findIndex((item) => item.key === stage)
  return STAGES.slice(index + 1).find((item) => progress[item.key]?.state !== 'skip')?.key ?? null
}

/**
 * 選んだ問題の 5 つの段階の進みを読む
 *
 * 問題を選んだとき (`project` が替わったとき) と `visit` が替わったとき (段階を移ったとき),
 * 返す `reload` を呼んだとき (部品の `onProgressChange`) に読み直す. 殻は返った状態を
 * そのまま使い, 古さを判定しない
 *
 * @param project - 進みを読む問題 (null は読まない)
 * @param visit - 段階を移るたびに替わる値 (段階の鍵. 同じ段階の押し直しでは読み直さない)
 * @returns 段階ごとの進みと, 読み直す関数
 */
export function useProgress(project: string | null, visit: string): [ProgressMap, () => void] {
  const [loaded, setLoaded] = useState<{ project: string; map: ProgressMap } | null>(null)
  // 読み直すたびに増やす (増えたら読む)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (project === null) return
    const controller = new AbortController()
    void Promise.all(
      STAGES.map((stage) => readProgress(stage.key, project, controller.signal)),
    ).then((rows) => {
      if (controller.signal.aborted) return
      const map = { ...EMPTY }
      STAGES.forEach((stage, index) => {
        map[stage.key] = rows[index] ?? null
      })
      setLoaded({ project, map })
    })
    return () => controller.abort()
  }, [project, visit, version])

  const reload = useCallback(() => setVersion((count) => count + 1), [])
  // 別の問題の進みは出さない (選び直した直後に前の問題の印を見せないため)
  const map = project !== null && loaded?.project === project ? loaded.map : EMPTY
  return [map, reload]
}
