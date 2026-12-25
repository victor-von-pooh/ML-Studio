import { expect, test } from '@playwright/test'

import {
  exportAndGo,
  modelDecide,
  openProblemStage,
  openSample,
  problemName,
  STAGE_SHOWN,
} from './problems.ts'
import { expectMarks } from './stage-marks.ts'

// 前の段階を作り直した後に, 後ろの済みの段階を古いかもしれないと薄く出す (docs/DESIGN.md の「進捗と次にすること」).
// 小さな表 (テスト用の問題の設定「解約の引き止め」) をモデルの定義の保存まで進め, 問題の設定の答えを
// 変えて書き出し直す. データの分析の段階が古いと出ることを確認する. モデルの作成・選定の段階は
// 済みのまま薄く出る. 段階の並びの下には添える文が出る. 流れは journey-states.spec.ts の頭と同じ
test('前の段階を作り直すと, 後ろの済みの段階を古いかもしれないと薄く出す', async ({ page }) => {
  test.setTimeout(180_000)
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
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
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
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')

  // 4. 問題の設定の答えのうち, データセットに効くもの (予測の時点で分かっている列) を変える.
  // 問題の設定の画面は作り替えている途中なので, 答えと書き出しは API で行い, 段階の並びを画面で見る
  const problemApi = `/api/problem/problems/${encodeURIComponent(opened)}`
  const answered = await page.request.put(`${problemApi}/answers`, {
    data: { id: 'information.known', value: ['months', 'inquiries', 'monthly_fee'] },
  })
  expect(answered.ok(), await answered.text()).toBe(true)
  await page.goto(`/problem/problems/${encodeURIComponent(opened)}?project=${opened}`)
  // 書き出し直す前は, 問題の設定の段階とデータの分析の段階が古く, モデルの作成・選定の段階が薄く出る
  await expectMarks(page, ['stale', 'stale', 'done', 'none', 'waiting'], '問題の設定')

  // 5. 書き出し直すと, 問題の設定の段階は済みに戻る. データの分析の段階は古いまま残る.
  // その後ろのモデルの作成・選定の段階は済みのまま薄く出る. 段階の並びの下には添える文が出る
  const exported = await page.request.post(`${problemApi}/project`, {
    data: { path: projectDir, overwrite: true },
  })
  expect(exported.ok(), await exported.text()).toBe(true)
  await page.goto(`/data?project=${opened}`)
  await expectMarks(page, ['done', 'stale', 'done', 'none', 'waiting'], 'データの分析')
  await expect(page.getByTestId('stage-after-stale-note')).toHaveText(
    '前の段階を作り直すと、この後の段階も古くなることがあります。',
  )

  // 問題のページの進み具合も, 同じ段階を薄く出して同じ文を添える
  await page.getByRole('link', { name: '問題のページ', exact: true }).click()
  await expect(page.getByTestId('overview-row-model')).toHaveAttribute('data-after-stale', 'true')
  await expect(page.getByTestId('overview-row-data')).not.toHaveAttribute('data-after-stale')
  await expect(page.getByTestId('overview-after-stale-note')).toHaveText(
    '前の段階を作り直すと、この後の段階も古くなることがあります。',
  )
  expect(errors).toEqual([])
})
