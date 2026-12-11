import { expect, type Page } from '@playwright/test'

import { STAGES } from '../src/stages.ts'

// 何もしていない段階を「済み」と出さないことの確認 (studio.spec.ts と journey-states.spec.ts で使う).
// 「済み」は, ユーザーがその段階ですることを終え, 結果が残っているときだけ出す.

/**
 * 段階の並びで, 段階の状態が「済み」でないことを確認する. 進捗は読み直されるので, 状態が 2 回続けて
 * 同じになるまで待ってから比べる (読み直す前の古い状態で通さないため)
 *
 * @param page - ページ
 * @param label - 段階の名前 (例「推論」)
 */
export async function expectNotDone(page: Page, label: string): Promise<void> {
  expect(STAGES.some((stage) => stage.label === label)).toBe(true)
  const link = page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: new RegExp(`^${label} \\(`) })
  let last: string | null = null
  let state: string | null = null
  await expect
    .poll(
      async () => {
        state = await link.getAttribute('data-state')
        const same = state !== null && state === last
        last = state
        return same
      },
      { message: `${label}の段階の状態が決まりませんでした`, intervals: [1_000], timeout: 30_000 },
    )
    .toBe(true)
  expect(state, `${label}の段階が済みと出ました`).not.toBe('done')
  await expect(link).not.toHaveAccessibleName(new RegExp(`^${label} \\(済み`))
}
