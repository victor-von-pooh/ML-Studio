import { expect, test } from '@playwright/test'

import {
  exportAndGo,
  openLaunchDetails,
  openProblemStage,
  openSample,
  placeTrainingPython,
  problemName,
  proceedToStage,
  reachBundle,
  STAGE_SHOWN,
} from './problems.ts'
import { expectNotDone, WAITING_FIX } from './stage-states.ts'

// 何もしていない段階を「済み」と出さない (学習が要る場面). 小さな表 (テスト用の問題の設定「解約の引き止め」)
// を推論パッケージの登録まで進め, 推論パッケージを問題につないだ後, まだ推論していないので, 推論の段階を
// 「済み」と出さないことを確認する. 流れは journey.spec.ts の表の通しを短くしたもの
test('推論パッケージを登録しただけでは, 推論の段階を済みと出さない', async ({ page }) => {
  test.fixme(WAITING_FIX.inferAfterRegister, 'ML-Provide の直しを取り込むまでは, 済みと出て落ちる')
  // 学習を含むので長めに待つ
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 1. 問題の設定: テスト用の問題をデータを入れて作り, 書き出してデータの分析の段階へ移る
  await openProblemStage(page)
  const opened = await openSample(page, '解約の引き止め', 'churn.csv')
  const name = await problemName(page, opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')

  // 2. データの分析: 開くと手順が作られるので, データセットを書き出す
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  await expect(
    page.getByText(/^学習に使う列を学習できる形にする手順を作って保存しました/),
  ).toBeVisible({ timeout: 30_000 })
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`))

  // 3. モデルの作成・選定: 雛形が開いてから入力と出力を作り, 学習のプロジェクトに保存する
  await expect(page.locator('.react-flow')).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByText(/役割に合う雛形 mlp を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`))

  // 4. 学習・評価: 1 エポックだけ学習し, 実験から推論の段階へ進む
  await expect(page).toHaveURL(/\/train\/projects\/[^/?]+(\?.*)?$/, { timeout: 30_000 })
  await page
    .getByRole('region', { name: '次にすること', exact: true })
    .getByRole('link', { name: '学習を開始', exact: true })
    .click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/)
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('1')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//)
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`))

  // 5. 推論: 推論パッケージを登録し, 問題につないだことを確認してから, 推論の段階の状態を見る
  // (つなぐ前は問題の推論パッケージが無いので, 済みでないのは当たり前のため)
  await reachBundle(page, name)
  await expect(page.getByText(`選んだ問題 ${name} につないだ。`, { exact: false })).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.getByRole('button', { name: '推論する', exact: true })).toBeVisible()
  await expectNotDone(page, '推論')
  expect(errors).toEqual([])
})
