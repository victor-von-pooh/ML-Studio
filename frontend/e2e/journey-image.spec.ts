import { mkdirSync, rmSync } from 'node:fs'

import { expect, test } from '@playwright/test'

import { expectMarks } from './stage-marks.ts'

// 画像の分類 (見本「図形の写真の仕分け (学習する)」) を 5 つの段階で画面から通す. journey.spec.ts と
// 同じ決まりで, 段階の間で値やファイルを手で写さない. テストが決める手元の場所は, 画像のフォルダ
// (e2e/serve.sh が作る. 学習に入れるデータと推論で選ぶデータを兼ねる) と学習のプロジェクトの書き出し先の 2 つだけ

test('画像の分類を 5 つの段階で通す', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  const work = `${process.cwd()}/e2e/.work/journey-image-${testInfo.repeatEachIndex}-${testInfo.retry}`
  rmSync(work, { recursive: true, force: true })
  mkdirSync(work, { recursive: true })
  const projectDir = `${work}/project`
  const images = `${process.cwd()}/e2e/.work/shapes`

  // 1. 問題の設定
  await page.goto('/api/auth?token=e2e-token')
  await page.getByRole('button', { name: '図形の写真の仕分け (学習する)' }).click()
  await expect(page.getByRole('heading', { name: '図形の写真の仕分け (学習する)' })).toBeVisible()
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  await page.getByRole('button', { name: 'データを入れる' }).click()
  const picker = page.getByRole('dialog', { name: '手元のデータを選ぶ' })
  await picker.getByLabel('パス').fill(`${process.cwd()}/e2e/.work`)
  await picker.getByRole('button', { name: '移動' }).click()
  await picker.getByRole('button', { name: 'shapes', exact: true }).click()
  await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(page.getByText(/40 行/)).toBeVisible({ timeout: 20_000 })
  const write = page.getByRole('button', { name: '学習のプロジェクトを書き出す' })
  await expect(write).toBeEnabled()
  await write.click()
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await exporting.getByLabel('書き出すディレクトリ (無ければ作る)').fill(projectDir)
  await exporting.getByRole('button', { name: '書き出す' }).click()
  await expect(exporting.getByRole('status')).toContainText('この場所を問題に記録しました')
  await expectMarks(page, ['done', 'none', 'blocked', 'blocked', 'blocked'], 'データの分析')
  await page.getByRole('button', { name: 'データの分析の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${opened}$`), { timeout: 30_000 })

  // 2. データの分析
  const card = page.getByRole('region', { name: '選んだ問題', exact: true })
  await card.getByRole('button', { name: 'この問題から始める', exact: true }).click()
  await expect(page).toHaveURL(/\/data\/sources\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  await page.getByRole('tab', { name: '前処理と書き出し' }).click()
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(exportDataset).toBeVisible()
  const arrayHint = page.getByText('中身を配列にする手順がありません', { exact: true })
  await expect(arrayHint).toBeVisible()
  await page.getByRole('button', { name: '分析から作る', exact: true }).click()
  await expect(page.getByText('中身の手順 (2)', { exact: true })).toBeVisible()
  await expect(arrayHint).toHaveCount(0)
  await expect(
    exportDataset.getByText(`${projectDir}/outputs/dataset`, { exact: true }),
  ).toBeVisible()
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await expectMarks(page, ['done', 'done', 'none', 'blocked', 'blocked'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定
  await expect(page.locator('.react-flow')).toBeVisible()
  await page.getByRole('button', { name: 'データセットと学習のプロジェクト', exact: true }).click()
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByLabel('データセットのディレクトリ')).toHaveValue(
    `${projectDir}/outputs/dataset`,
    { timeout: 20_000 },
  )
  await project.getByRole('button', { name: '閉じる' }).click()
  // 画像の分類の例 (28x28 の白黒の画像の畳み込みのモデル) を開く
  await page.getByRole('button', { name: '開く', exact: true }).click()
  await page.getByRole('button', { name: /^cnn_classifier/ }).click()
  await expect(page.locator('[data-id="head"]')).toBeVisible()
  await page.getByRole('button', { name: 'データセットと学習のプロジェクト', exact: true }).click()
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  await expect(
    project.getByText('head の out_features を 2 にしました', { exact: false }),
  ).toBeVisible()
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await expect(
    saving
      .getByRole('group', { name: '保存先' })
      .getByText(`${projectDir}/models/model.yaml`, { exact: true }),
  ).toBeVisible()
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  await expect(page.locator('header').getByText('誤り 0 件')).toBeVisible({ timeout: 20_000 })
  await expectMarks(page, ['done', 'done', 'done', 'none', 'blocked'], '学習・評価')
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価
  const note = page.getByRole('region', { name: '選んだ問題', exact: true })
  await expect(note.getByRole('group', { name: '記録したプロジェクト' })).toHaveText(
    `記録したプロジェクト: ${projectDir}`,
  )
  await note.getByRole('button', { name: '登録して開く' }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  await page.getByRole('link', { name: '学習を起動', exact: true }).click()
  await expect(page).toHaveURL(/\/launch(\?.*)?$/, { timeout: 30_000 })
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('2')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await expectMarks(page, ['done', 'done', 'done', 'done', 'none'], '推論')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//, { timeout: 30_000 })
  await page.getByRole('button', { name: '推論の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論
  await page.getByRole('button', { name: '実験の一覧から登録' }).click()
  const experiments = page.getByRole('dialog', { name: '実験の一覧から登録' })
  await expect(
    experiments.getByText(
      `選んだ問題 図形の写真の仕分け (学習する) の実験から登録した一式は, 登録と同時にその問題につなぎます`,
      {
        exact: false,
      },
    ),
  ).toBeVisible()
  await experiments
    .getByRole('button', { name: /^図形の写真の仕分け \(学習する\) \(.+\) を登録$/ })
    .click()
  await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  await expect(
    page.getByText(`選んだ問題 図形の写真の仕分け (学習する) につなぎました`, { exact: false }),
  ).toBeVisible()
  // 推論するデータは対話で選ぶ (「選ぶ」→ パスを打って「移動」→ フォルダの行を選んで「選ぶ」)
  const source = page.getByLabel(/^推論するデータ/)
  await source.locator('xpath=..').getByRole('button', { name: '選ぶ', exact: true }).click()
  const chooser = page.getByRole('dialog', { name: /^推論するデータ/ })
  await chooser.getByLabel('パス', { exact: true }).fill(`${process.cwd()}/e2e/.work`)
  await chooser.getByRole('button', { name: '移動' }).click()
  await chooser
    .getByRole('list', { name: 'ディレクトリの中身' })
    .getByRole('button', { name: 'shapes', exact: true })
    .click()
  await chooser.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(source).toHaveValue(images)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  // 結果の入力が, 選んだ画像のフォルダであること
  // (結果の見出しの下の行の末尾. 日時と「 · 」で並ぶ)
  await expect(
    page.getByText(new RegExp(` · ${images.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`)),
  ).toBeVisible()
  // 予測の値と意思決定の表示 (画面に出る結論): フォルダの 40 枚が全て予測され, クラスごとの件数の結論
  // (件数の多い順で, 片方のクラスだけのこともある), 損得から対象を選んだ件数の文 (0 件もありうる),
  // 予測と判断の表の行が出る. 件数は学習の結果で変わるので形と合計で確かめ, 対象の件数は表の
  // action 列の true の数と突き合わせる
  const shown = { timeout: 20_000 }
  await expect(page.getByText(/^40 件のうち 40 件を予測$/)).toBeVisible(shown)
  const breakdown = page.getByText(/^(?:(?:circle|square) \d+ 件 \(\d+\.\d %\)(?:, )?){1,2}$/)
  await expect(breakdown).toBeVisible(shown)
  const classCounts = [...(await breakdown.innerText()).matchAll(/ (\d+) 件/g)].map((m) =>
    Number(m[1]),
  )
  expect(classCounts.reduce((sum, n) => sum + n, 0)).toBe(40)
  const chosenText = page.getByText(
    /見込みの得が正の行を上限まで選ぶと, 40 件のうち \d+ 件 \(費用の合計 [\d,]+\)/,
  )
  await expect(chosenText).toBeVisible(shown)
  const chosen = Number(/40 件のうち (\d+) 件 \(費用/.exec(await chosenText.innerText())![1])
  const predictions = page.getByRole('table', { name: '予測と判断の表', exact: true })
  await expect(
    predictions.getByRole('columnheader', { name: 'prediction', exact: true }),
  ).toBeVisible(shown)
  await expect(
    predictions.getByRole('columnheader', { name: 'decision', exact: true }),
  ).toBeVisible()
  await expect(predictions.getByRole('row')).toHaveCount(41)
  const actionAt = (await predictions.getByRole('columnheader').allInnerTexts()).indexOf('action')
  expect(actionAt).toBeGreaterThanOrEqual(0)
  const acted = await predictions.evaluate(
    (table, at) =>
      [...table.querySelectorAll('tr')].filter(
        (row) => row.querySelectorAll('td')[at]?.textContent?.trim() === 'true',
      ).length,
    actionAt,
  )
  expect(acted).toBe(chosen)
  await expect(select).toHaveValue(opened)
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)

  expect(errors).toEqual([])
})
