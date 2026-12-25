import { expect, type Page } from '@playwright/test'

import { AFTER_STALE_LABEL, STATE_LABELS, type ProgressState } from '../src/stateLabels.ts'
import { STAGES } from '../src/stages.ts'

// 段階の並びの目印の確認 (journey.spec.ts と studio.spec.ts で使う)

/**
 * 段階の並びの目印. 状態の値か, 戻る段階が済んでいない前提が不足 (`waiting`. 「未着手」と薄く出す.
 * docs/DESIGN.md の「進捗と次にすること」)
 */
export type Mark = ProgressState | 'waiting'

/**
 * 段階の並びのリンクの名前 (目印の文字と次にする段階の文字を含む. 画面の文字で確かめるため).
 * `afterStale` は古い段階より後ろの済みの段階で, 「古いかもしれない」を足す
 */
export function markedName(label: string, mark: Mark, next: boolean, afterStale = false): string {
  const text = mark === 'waiting' ? STATE_LABELS.none : STATE_LABELS[mark]
  return `${label} (${text}${afterStale ? `、${AFTER_STALE_LABEL}` : ''}${next ? '、次にする段階' : ''})`
}

/** 正規表現で特別な意味を持つ文字を, 文字そのものとして読ませる */
const escapeRegExp = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/**
 * 段階の並びの目印を, リンクの名前の文字 (「データの分析 (未着手、次にする段階)」など) で確かめる.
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
    // 古い段階より後ろの済みの段階は, 薄く出して「古いかもしれない」を足す (docs/DESIGN.md の「進捗と次にすること」).
    // 開いている段の状態だけで組むので, 段に分けた問題で別の段が古く推論の段階が済みの場面とは食い違う (今その場面を通る e2e は無い)
    const afterStale = mark === 'done' && states.slice(0, index).includes('stale')
    const name = markedName(stage.label, mark, stage.label === next, afterStale)
    // 推論の段階は, 最新の推論の結果が失敗, 注意, 判定できないなら名前の末尾に「最新の結果: …」が付く.
    // 結果の良し悪しはこの関数では見ない
    const link = stages.getByRole('link', {
      name:
        stage.key === 'infer'
          ? new RegExp(
              `^${escapeRegExp(name.slice(0, -1))}(、最新の結果: (失敗|注意|判定できない))?\\)$`,
            )
          : name,
      exact: true,
    })
    // 進捗を読み直すのは段階を移った後なので, 段階を移るのと同じだけ待つ
    await expect(link).toBeVisible({ timeout: 20_000 })
    if (afterStale) await expect(link).toHaveAttribute('data-after-stale', 'true')
    else await expect(link).not.toHaveAttribute('data-after-stale')
    if (mark === 'waiting') {
      await expect(link).toHaveAttribute('data-state', 'blocked')
      await expect(link).toHaveAttribute('data-waiting', 'true')
      await expect(page.getByTestId(`stage-summary-${stage.key}`)).toHaveCount(0)
    } else await expect(link).not.toHaveAttribute('data-waiting')
  }
  // 古い段階より後ろに済みの段階があるときだけ, 並びの下に古いかもしれないと添える
  const note = page.getByTestId('stage-after-stale-note')
  const anyAfterStale = states.some(
    (mark, index) => mark === 'done' && states.slice(0, index).includes('stale'),
  )
  if (anyAfterStale) await expect(note).toBeVisible()
  else await expect(note).toHaveCount(0)
  expect(next === null || STAGES.some((stage) => stage.label === next)).toBe(true)
}
