import { expect, type Page } from '@playwright/test'

// 段階の並びの印の確かめ (journey.spec.ts と studio.spec.ts で使う)
export type StageState = 'skip' | 'blocked' | 'running' | 'stale' | 'done' | 'none'

/**
 * 段階の並びの印 (data-state) と次にする段階 (data-next) を確かめる. 段階の名前の順に 5 つの
 * 状態を渡し, 次にする段階は名前か null (無い). 進みは段階を移るなどで読み直されるので
 * 待って確かめる
 */
export async function expectMarks(
  page: Page,
  states: [StageState, StageState, StageState, StageState, StageState],
  next: string | null,
) {
  const stages = page.getByRole('navigation', { name: '段階' })
  const names = ['問題の設定', 'データの分析', 'モデルの作成・選定', '学習・評価', '推論']
  for (const [index, name] of names.entries())
    await expect(stages.getByRole('link', { name: new RegExp(`^${name} `) })).toHaveAttribute(
      'data-state',
      states[index]!,
    )
  const marked = stages.locator('a[data-next="true"]')
  if (next === null) await expect(marked).toHaveCount(0)
  else await expect(marked).toHaveText(new RegExp(`^${next}`))
}
