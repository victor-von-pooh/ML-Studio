import { expect, type Page } from '@playwright/test'

import { STATE_LABELS, type ProgressState } from '../src/stateLabels.ts'
import { STAGES } from '../src/stages.ts'

// 段階の並びの目印の確認 (journey.spec.ts と studio.spec.ts で使う)

/**
 * 段階の並びの目印. 状態の値か, 戻る段階が済んでいない前提が不足 (`waiting`. 「未着手」と薄く出す.
 * docs/DESIGN.md 9 の節の R13)
 */
export type Mark = ProgressState | 'waiting'

/** 段階の並びのリンクの名前 (目印の文字と次にする段階の文字を含む. 画面の文字で確かめるため) */
export function markedName(label: string, mark: Mark, next: boolean): string {
  const text = mark === 'waiting' ? STATE_LABELS.none : STATE_LABELS[mark]
  return `${label} (${text}${next ? ', 次にする段階' : ''})`
}

/**
 * 段階の並びの目印を, リンクの名前の文字 (「データの分析 (未着手, 次にする段階)」など) で確かめる.
 * 段階の並びの順に 5 つの目印を渡し, 次にする段階は名前か null (無い). `waiting` は応答の状態が
 * `blocked` のまま「未着手」と出て, 理由の文が出ないことも確かめる. 進捗は段階を移るなどで
 * 読み直されるので待って確かめる
 */
export async function expectMarks(
  page: Page,
  states: [Mark, Mark, Mark, Mark, Mark],
  next: string | null,
) {
  const stages = page.getByRole('navigation', { name: '段階' })
  for (const [index, stage] of STAGES.entries()) {
    const mark = states[index]!
    const link = stages.getByRole('link', {
      name: markedName(stage.label, mark, stage.label === next),
      exact: true,
    })
    await expect(link).toBeVisible()
    if (mark === 'waiting') {
      await expect(link).toHaveAttribute('data-state', 'blocked')
      await expect(link).toHaveAttribute('data-waiting', 'true')
      await expect(page.getByTestId(`stage-summary-${stage.key}`)).toHaveCount(0)
    } else await expect(link).not.toHaveAttribute('data-waiting')
  }
  expect(next === null || STAGES.some((stage) => stage.label === next)).toBe(true)
}
