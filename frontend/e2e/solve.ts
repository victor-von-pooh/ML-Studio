import { writeFileSync } from 'node:fs'

import { expect, type Page } from '@playwright/test'

import {
  modelDecide,
  openLaunchDetails,
  placeTrainingPython,
  pressExport,
  proceedToStage,
  reachBundle,
  SAMPLE_DATA,
  showConclusion,
  STAGE_SHOWN,
} from './problems.ts'

// 次の問いへ進む通し (journey-next-question, journey-next-candidates, journey-next-measure, journey-next-folder の
// spec) と, 評価に行を足す通し (journey-add-items の spec) で使う, 表の問題と画像の問題のモデルを作る手順

/** 問い合わせの数と入ってからの月で解約が決まる, 会員の表を書く (幅が狭くなるように行を増やす) */
export function writeMembers(path: string, rows: number) {
  const lines = Array.from({ length: rows }, (_, i) => {
    const [months, inquiries] = [1 + ((i * 7) % 36), (i * 5) % 11]
    const churned = inquiries >= 5 && months < 26 ? 'yes' : 'no'
    const plan = ['basic', 'standard', 'premium'][i % 3]
    return `m${i},${plan},${months},${inquiries},${1000 + (i % 3) * 500},${churned}`
  })
  writeFileSync(
    path,
    ['member_id,plan,months,inquiries,monthly_fee,churned', ...lines, ''].join('\n'),
  )
}

/**
 * 学習を起動する画面から 1 つのモデルを学習し, 推論の結果の結論の画面まで進める. 起動する画面で設定を直した
 * 後に呼ぶ
 */
export async function learnAndInfer(page: Page, id: string, name: string) {
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//)
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${id}$`))

  // 推論: 推論パッケージを登録し, 学習に使ったデータセットのテスト用の分割で推論する
  await reachBundle(page, name)
  const split = page.getByRole('radio', { name: '元のデータセットのテスト用の分割' })
  await expect(split).toBeVisible(STAGE_SHOWN)
  if (!(await split.isChecked())) await split.check()
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  await showConclusion(page)
}

/** 問いごとに聞く成功の基準に, API で答える */
export async function answerSuccess(page: Page, id: string) {
  const success = await page.request.put(`/api/problem/problems/${id}/answers`, {
    data: { id: 'verification.success', value: '前のモデルより多く当たる' },
  })
  expect(success.ok()).toBe(true)
}

/**
 * 書き出した問題を, データの分析の段階を開いた所から, 1 エポックだけ学習したモデルの結論の画面まで進める.
 * ready は, 分析を開いたときに, 書き出せる手順がそろったことを伝える文で, started は, モデルの作成・選定
 * を開いたときに, 何から始めたかを伝える文. tuned は, 前の問題の学習の設定を引き継いでいるか (エポック数
 * と学習率を直さずに学習する)
 */
export async function solve(
  page: Page,
  id: string,
  name: string,
  projectDir: string,
  ready: RegExp,
  started: RegExp,
  tuned: boolean,
) {
  // データの分析: 開くと手順がそろっているので, データセットを書き出す
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  await expect(page.getByText(ready)).toBeVisible({ timeout: 30_000 })
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await pressExport(page)
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${id}$`))

  // モデルの作成・選定: テンプレートか, 前の問題の定義が開いてから入力と出力を作り, 学習のプロジェクトに保存する
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByText(started)).toBeVisible({ timeout: 20_000 })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${id}$`))

  // 学習・評価: 段階を開くと学習を起動する画面へ直接移る. 1 エポックだけ学習し, 実験から推論の段階へ進む
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  const rate = page.getByLabel('lr', { exact: true })
  if (tuned) {
    await expect(epochs).toHaveValue('1')
    await expect(rate).toHaveValue('0.002')
    const entries = page.getByRole('list', { name: '前の問題から入れた設定' })
    await expect(entries.getByRole('listitem')).toHaveCount(2)
    await expect(entries).toContainText(/エポック数.*: 1（テンプレートは \d+）/)
  } else {
    for (const [field, value] of [
      [epochs, '1'],
      [rate, '0.002'],
    ] as const) {
      await field.fill(value)
      await field.press('Enter')
    }
  }
  await learnAndInfer(page, id, name)
}

/**
 * 書き出した図形の画像の問題を, データの分析の段階を開いた所から, 学習したモデルの結論の画面まで進める. again は, 前の
 * 問題から手順とモデルの定義を引き継いだ問題か
 */
export async function solveShapes(
  page: Page,
  id: string,
  name: string,
  projectDir: string,
  again: boolean,
) {
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  if (again)
    await expect(page.getByText(/^前の問題「.+」の手順を引き継ぎました。$/)).toBeVisible({
      timeout: 30_000,
    })
  else await page.getByRole('button', { name: '分析から作る', exact: true }).click()
  await expect(page.getByText('1 件ごとの前処理 (2)', { exact: true })).toBeVisible(STAGE_SHOWN)
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await pressExport(page)
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${id}$`), { timeout: 30_000 })

  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project.getByText(
      again
        ? /^前の問題「.+」で選んだモデルの定義を開きました。/
        : /役割に合うテンプレート cnn_classifier を開きました/,
    ),
  ).toBeVisible(STAGE_SHOWN)
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()

  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill(again ? '3' : '1')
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

  await reachBundle(page, name)
  await page.getByLabel(/^推論するデータ/).fill(`${SAMPLE_DATA}/shapes`)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  await showConclusion(page)
}
