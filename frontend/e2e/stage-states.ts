import { expect, test, type Page } from '@playwright/test'

import { STAGES } from '../src/stages.ts'

// 何もしていない段階を「済み」と出さないことの検査 (studio.spec.ts と journey.spec.ts で使う).
// 「済み」は, ユーザーがその段階ですることを終え, 結果が残っているときだけ出す.
// 直しが各アプリにあり, ML-Studio に取り込むまでは「済み」と出るので, 取り込むまでは確かめない.
// 取り込んだら, その鍵を false にする

/** 直しの取り込みを待っている検査 (true の間は確かめない) */
export const WAITING_FIX = {
  /**
   * 問題の設定の段階が書き出した直後のデータの分析 (クラスタリングとランキングでは, 問題の設定の段階が
   * 元の表を書き出し先に写すので, ML-Fathom がこの段階で書き出したとみなしていた)
   */
  dataAfterProblemExport: true,
  /** 推論パッケージを登録しただけで, まだ推論していない推論 (ML-Provide が済みとみなしていた) */
  inferAfterRegister: true,
}

/** 待っている直しの鍵 */
export type WaitingFix = keyof typeof WAITING_FIX

/**
 * 段階の並びで, 段階の状態が「済み」でないことを確かめる. 直しを待っている間は確かめず, 注記だけを残す
 *
 * @param page - ページ
 * @param label - 段階の名前 (例「推論」)
 * @param fix - 待っている直しの鍵
 */
export async function expectNotDone(page: Page, label: string, fix: WaitingFix): Promise<void> {
  if (WAITING_FIX[fix]) {
    test.info().annotations.push({
      type: 'fixme',
      description: `${label}の段階が済みと出ないことは, 直しを取り込むまで確かめない (${fix})`,
    })
    return
  }
  expect(STAGES.some((stage) => stage.label === label)).toBe(true)
  const link = page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: new RegExp(`^${label} \\(`) })
  // 進捗は読み直されるので, 状態の目印が出るのを待ってから比べる
  await expect(link).toHaveAttribute('data-state', /.+/)
  await expect(link).not.toHaveAttribute('data-state', 'done')
  await expect(link).not.toHaveAccessibleName(new RegExp(`^${label} \\(済み`))
}
