import { expect, type Page } from '@playwright/test'

import { STATE_LABELS, type ProgressState } from '../src/stateLabels.ts'
import { STAGES } from '../src/stages.ts'

// 段階の並びの印の確かめ (journey.spec.ts と studio.spec.ts で使う)

/** 段階の並びのリンクの名前 (印の文字と次にする段階の文字を含む. 画面の文字で確かめるため) */
export function markedName(label: string, state: ProgressState, next: boolean): string {
  return `${label} (${STATE_LABELS[state]}${next ? ', 次にする段階' : ''})`
}

/**
 * 段階の並びの印を, リンクの名前の文字 (「データの分析 (まだ無い, 次にする段階)」など) で確かめる.
 * 段階の並びの順に 5 つの状態を渡し, 次にする段階は名前か null (無い). 進みは段階を移るなどで
 * 読み直されるので待って確かめる
 */
export async function expectMarks(
  page: Page,
  states: [ProgressState, ProgressState, ProgressState, ProgressState, ProgressState],
  next: string | null,
) {
  const stages = page.getByRole('navigation', { name: '段階' })
  for (const [index, stage] of STAGES.entries())
    await expect(
      stages.getByRole('link', {
        name: markedName(stage.label, states[index]!, stage.label === next),
        exact: true,
      }),
    ).toBeVisible()
  expect(next === null || STAGES.some((stage) => stage.label === next)).toBe(true)
}
