import { expect, test } from '@playwright/test'

import {
  exportAndGo,
  escapeRegExp,
  problemName,
  proceedToStage,
  reachBundle,
  expectResultBar,
  showConclusion,
  openResultDetails,
  STAGE_SHOWN,
  placeTrainingPython,
  openLaunchDetails,
  openSample,
  openStudio,
} from './problems.ts'
import { checkEnglish } from './english.ts'
import { expectMarks } from './stage-marks.ts'

// 画像の分類 (テスト用の問題の設定「図形の写真の仕分け (自前の学習)」) を 5 つの段階で画面から通す. journey.spec.ts と
// 同じ決まりで, 段階の間で値やファイルを手で写さない. テストが決める手元の場所は, 画像のフォルダ
// (e2e/serve.sh が作る. 学習に入れるデータと推論で選ぶデータを兼ねる) の 1 つだけ

test('画像の分類を 5 つの段階で通す', async ({ page }) => {
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  const images = `${process.cwd()}/e2e/.work/home/data/shapes`

  // 1. 問題の設定
  await openStudio(page)
  await openSample(page, '図形の写真の仕分け (自前の学習)', 'shapes')
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  // 開いた問題の名前 (やり直しなどで同じ問題が先に作られていると「 (2)」などが付く)
  const sample = '図形の写真の仕分け (自前の学習)'
  const name = await problemName(page, opened)
  expect(name).toMatch(new RegExp(`^${escapeRegExp(sample)}( \\(\\d+\\))?$`))
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  // e2e/serve.sh が作った画像のフォルダが入っている
  await expect(page.getByText(/40 行/)).toBeVisible({ timeout: 20_000 })
  // 主なボタンの 1 回で既定の場所に書き出し, データの分析の段階へ移る
  const projectDir = await exportAndGo(page, name, 'データの分析')
  await expectMarks(page, ['done', 'none', 'waiting', 'waiting', 'waiting'], 'データの分析')

  // 2. データの分析: 問題のデータがまだ無いので, 段階を開くと押さずに問題から始まり,
  // 前処理と書き出しのタブが開く
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  await expect(page.getByRole('tab', { name: '前処理と書き出し' })).toHaveAttribute(
    'aria-selected',
    'true',
    { timeout: 20_000 },
  )
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(exportDataset).toBeVisible()
  const arrayHint = page.getByText('中身を配列にする手順がありません', { exact: true })
  await expect(arrayHint).toBeVisible()
  await page.getByRole('button', { name: '分析から作る', exact: true }).click()
  await expect(page.getByText('1 件ごとの前処理 (2)', { exact: true })).toBeVisible()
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
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定 (定義をまだ保存していないので, ダイアログが開いた状態で始まる)
  await expect(page.locator('.react-flow')).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByLabel('データセットのフォルダ')).toHaveValue(
    `${projectDir}/outputs/dataset`,
    { timeout: 20_000 },
  )
  // 役割に合う雛形として, 画像の分類の例 (28x28 の白黒の画像の畳み込みのモデル) が開く.
  // 開いてから入力と出力を作る (先に押すと白紙の決まりで head だけが置かれるため)
  await expect(project.getByText(/役割に合う雛形 cnn_classifier を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.locator('[data-id="head"]')).toBeAttached()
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
  await expect(page.locator('header').getByText('エラー 0 件')).toBeVisible({ timeout: 20_000 })
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価
  // 段階を開くと, 選んだ問題が記録した学習のプロジェクトを押さずに登録し, そのプロジェクトの画面へ移る.
  // 学習を起動する画面へは, 次にすることのバーのボタンで移る
  await expect(page).toHaveURL(/\/train\/projects\/[^/?]+(\?.*)?$/, { timeout: 30_000 })
  await page
    .getByRole('region', { name: '次にすること', exact: true })
    .getByRole('link', { name: '学習を開始', exact: true })
    .click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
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
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論: 段階を開くと, 学習した実験の推論パッケージを押さずに登録してその画面へ移る
  // (赤の実験しか無ければ「実験の一覧から登録」で承知の上で登録する)
  const { bundleName } = await reachBundle(page, name)
  await expect(page.getByText(`選んだ問題 ${name} につないだ。`, { exact: false })).toBeVisible()
  // 推論するデータはダイアログで選ぶ (「選ぶ」→ パスを打って「移動」→ フォルダの行を選んで「選ぶ」)
  const source = page.getByLabel(/^推論するデータ/)
  await source.locator('xpath=..').getByRole('button', { name: '選ぶ', exact: true }).click()
  const chooser = page.getByRole('dialog', { name: /^推論するデータ/ })
  await chooser.getByLabel('パス', { exact: true }).fill(`${process.cwd()}/e2e/.work/home/data`)
  await chooser.getByRole('button', { name: '移動' }).click()
  await chooser
    .getByRole('list', { name: 'フォルダの中身' })
    .getByRole('button', { name: 'shapes', exact: true })
    .click()
  await chooser.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(source).toHaveValue(images)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  // 結果の入力が, 選んだ画像のフォルダであること (結果の見出しの下の行の末尾. 画面はホームの下を
  // ~ にした短い形なので, 全体のパスを持つ title で確かめる)
  await expect(page.getByTitle(images, { exact: true })).toBeVisible()
  // 小さなデータの学習の結果が赤なら結論が止まるので, 判定の見出しを確かめてから承知の上で出す
  await showConclusion(page)
  // 分類の結果の内訳, 表, 決め直しの置き場所は, 結論, 理由, 前提の下の「詳しく」(開いてから確認)
  await openResultDetails(page)
  // 予測の値の表示 (画面に出る結論): フォルダの 40 枚が全て予測され, クラスごとの件数の結論
  // (件数の多い順で, 片方のクラスだけのこともある) と予測の表の行が出る. 件数は学習の結果で
  // 変わるので形と合計で確かめる. この問題は意思決定をしない (人が予測を見て仕分ける) ので,
  // 対象を選ぶ文と判断の列は確かめない
  const shown = { timeout: 20_000 }
  await expect(page.getByText(/^40 件のうち 40 件を予測。$/)).toBeVisible(shown)
  const breakdown = page.getByText(/^(?:(?:circle|square) \d+ 件 \(\d+\.\d %\)(?:、)?){1,2}。$/)
  await expect(breakdown).toBeVisible(shown)
  const classCounts = [...(await breakdown.innerText()).matchAll(/ (\d+) 件/g)].map((m) =>
    Number(m[1]),
  )
  expect(classCounts.reduce((sum, n) => sum + n, 0)).toBe(40)
  const predictions = page.getByRole('table', { name: '予測と判断の表', exact: true })
  await expect(
    predictions.getByRole('columnheader', { name: 'prediction', exact: true }),
  ).toBeVisible(shown)
  await expect(predictions.getByRole('row')).toHaveCount(41)
  await expect(select).toHaveValue(opened)
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)
  // 結果の画面にいる間の次にすることのバーは, 結論の画面への案内を文で出す
  await expectResultBar(page)
  await checkEnglish(page, '画像の分類の通し: 推論の結果の画面の詳しく', [name, bundleName])

  expect(errors).toEqual([])
})
