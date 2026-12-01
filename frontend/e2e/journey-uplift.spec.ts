import { mkdirSync, readFileSync, rmSync } from 'node:fs'

import { expect, test } from '@playwright/test'

import {
  escapeRegExp,
  problemName,
  proceedToStage,
  register,
  registerButton,
  showConclusion,
  STAGE_SHOWN,
} from './problems.ts'
import { expectMarks } from './stage-marks.ts'

// 効果を見積もる (見本「クーポンを配る相手 (効果の見積もり)」) を 5 つの段階で画面から通す.
// journey.spec.ts と同じ決まりで, 段階の間で値やファイルを手で写さない. テストが決める手元の場所は,
// 記録の表 2 つ (e2e/serve.sh が作る. 学習に入れる記録と, 推論で使う別の記録) と学習のプロジェクトの
// 書き出し先の 3 つだけ

test('効果を見積もるを 5 つの段階で通す', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  // 手順を置き換える確かめの窓だけ受け, 他は誤りとして落とす
  const recipeReplace = /^今の手順を, 列の型から作った手順に置き換えて保存しますか$/
  page.on('dialog', (dialog) => {
    if (recipeReplace.test(dialog.message())) {
      void dialog.accept()
      return
    }
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  const work = `${process.cwd()}/e2e/.work/journey-uplift-${testInfo.repeatEachIndex}-${testInfo.retry}`
  rmSync(work, { recursive: true, force: true })
  mkdirSync(work, { recursive: true })
  const projectDir = `${work}/project`
  const records = `${process.cwd()}/e2e/.work/coupons/coupons.csv`
  const trial = `${process.cwd()}/e2e/.work/coupons/coupons_trial.csv`
  // 推論で使う記録の行数と, 見本の配る数の上限 (e2e/serve.sh が 400 行の記録を作る)
  const trialRows = 400
  const budget = 100

  // 1. 問題の設定
  await page.goto('/api/auth?token=e2e-token')
  await page.getByRole('button', { name: 'クーポンを配る相手 (効果の見積もり)' }).click()
  await expect(
    page.getByRole('heading', { name: 'クーポンを配る相手 (効果の見積もり)' }),
  ).toBeVisible()
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  // 開いた問題の名前 (やり直しなどで同じ見本が先に開かれていると「 (2)」などが付く)
  const sample = 'クーポンを配る相手 (効果の見積もり)'
  const name = await problemName(page, opened)
  expect(name).toMatch(new RegExp(`^${escapeRegExp(sample)}( \\(\\d+\\))?$`))
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  // 殻が用意した見本の記録 (R21. e2e/serve.sh が作る records と同じ種で同じ中身) が入っている
  await expect(page.getByText('600 行, 7 列')).toBeVisible({ timeout: 20_000 })
  const write = page.getByRole('button', { name: '学習のプロジェクトを書き出す' })
  await expect(write).toBeEnabled()
  await write.click()
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await exporting.getByLabel('書き出すフォルダ (無ければ作る)').fill(projectDir)
  await exporting.getByRole('button', { name: '書き出す' }).click()
  await expect(exporting.getByRole('status')).toContainText('この場所を問題に記録しました')
  await expectMarks(page, ['done', 'none', 'waiting', 'waiting', 'waiting'], 'データの分析')
  await exporting.getByRole('button', { name: 'データの分析の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${opened}$`), { timeout: 30_000 })

  // 2. データの分析
  const card = page.getByRole('region', { name: '選んだ問題', exact: true })
  await card.getByRole('button', { name: 'この問題から始める', exact: true }).click()
  await expect(page).toHaveURL(/\/data\/sources\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  await page.getByRole('tab', { name: '前処理と書き出し' }).click()
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(exportDataset).toBeVisible()
  // 介入の記録の要約: 配った後に決まる列 used が気付きに出て, 釣り合いの表で崩れている. 見本の手順は
  // その列を落とすので学習に使う列は 3 (age, visits, 数にした region でない列を除く)
  await expect(page.getByText('介入の記録の要約', { exact: true })).toBeVisible()
  // 群の行の数は, 入れた記録 (e2e/serve.sh が作る) の処置の列から数えた値と比べる
  const [header, ...lines] = readFileSync(records, 'utf8').trim().split('\n')
  const treatmentAt = header!.split(',').indexOf('coupon')
  expect(treatmentAt).toBeGreaterThanOrEqual(0)
  const treatedRows = lines.filter((line) => line.split(',')[treatmentAt] === '1').length
  await expect(page.getByText(`処置群 ${treatedRows}`, { exact: true })).toBeVisible({
    timeout: 20_000,
  })
  await expect(
    page.getByText(`対照群 ${lines.length - treatedRows}`, { exact: true }),
  ).toBeVisible()
  await expect(page.getByText('used は処置群か対照群の片方でだけ値が変わります')).toBeVisible()
  const balance = page.getByRole('table', { name: /^群どうしのバランス/ })
  await expect(balance.getByRole('row', { name: /^used / })).toContainText('バランスが崩れ')
  await expect(page.getByText('学習に使う列: 3')).toBeVisible()
  // region は数でないので, 前処理の欄が符号化を案内し, 書き出しの欄に「学習できる形にする手順を作る」が
  // 出る (殻の帯の次の 1 手が指すボタン. 要約が届くまでは出ない). これは配った後に決まる列 used も落とす
  // 手順を作って保存まで済ませるので, 押すだけで used が学習に使う列から消える
  const encodeHint = page.getByText('region は数値ではありません', { exact: false })
  await expect(encodeHint).toBeVisible()
  const build = exportDataset.getByRole('button', {
    name: '学習できる形にする手順を作る',
    exact: true,
  })
  await expect(build).toBeEnabled({ timeout: 20_000 })
  await build.click()
  await expect(page.getByText('保存しました', { exact: true })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('one_hot', { exact: true })).toBeVisible()
  await expect(encodeHint).toHaveCount(0)
  // 学習に使う列は age, visits と region の 3 つの値の 5
  await expect(page.getByText('学習に使う列: 5')).toBeVisible()
  // 気付きの押しボタン (used を落とす) は出ない
  await expect(
    page.getByRole('button', { name: /^処置の後に決まる列 \(used\) を削除する手順を足す$/ }),
  ).toHaveCount(0)
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  // 骨組みが学習のプロジェクトに入っているので, 学習・評価の段階は「前提が不足」でなく「未着手」
  await expectMarks(page, ['done', 'done', 'none', 'none', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 効果の雛形 (tabular_uplift) を開き, 「入力と出力を作る」で作って
  // 「この場所に保存」で保存する
  await expect(page.locator('.react-flow')).toBeVisible(STAGE_SHOWN)
  await page.getByRole('button', { name: '開く', exact: true }).click()
  await page.getByRole('button', { name: 'tabular_uplift', exact: true }).click()
  await expect(page.locator('[data-id="treated2"]')).toBeVisible()
  await page.getByRole('button', { name: 'データセットと学習のプロジェクト', exact: true }).click()
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByLabel('データセットのフォルダ')).toHaveValue(
    `${projectDir}/outputs/dataset`,
    { timeout: 20_000 },
  )
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  const made = project
    .getByRole('region', { name: 'データセットから入力と出力を作る' })
    .getByRole('status')
  await expect(made).toContainText('データセットから入れました', { timeout: 20_000 })
  await expect(made).toContainText('タスク uplift')
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await expect(
    saving
      .getByRole('group', { name: '保存先' })
      .getByText(`${projectDir}/models/model.yaml`, { exact: true }),
  ).toBeVisible()
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  await expect(page.locator('header').getByText('誤り 0 件')).toBeVisible({ timeout: 20_000 })
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価
  const note = page.getByRole('region', { name: '選んだ問題', exact: true })
  await expect(note.getByRole('group', { name: '記録したプロジェクト' })).toHaveText(
    `記録したプロジェクト: ${projectDir}`,
    STAGE_SHOWN,
  )
  await note.getByRole('button', { name: '登録して開く' }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  await page.getByRole('link', { name: '学習を起動', exact: true }).click()
  await expect(page).toHaveURL(/\/launch(\?.*)?$/, { timeout: 30_000 })
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('3')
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

  // 5. 推論: 殻で選んだ問題の実験から一式を登録し, 別の記録を対話で選んで推論する
  await page.getByRole('button', { name: '実験の一覧から登録' }).click()
  const experiments = page.getByRole('dialog', { name: '実験の一覧から登録' })
  await register(experiments, registerButton(experiments, name))
  await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  // 効果の一式は問題を使わない (配る数の上限は一式が持つ) ので, 問題へはつながない
  await expect(
    page.getByText(
      '選んだ問題をつながずに登録しました: この推論パッケージは問題を使わないので, つないでいません',
    ),
  ).toBeVisible()
  // 推論するデータは対話で選ぶ (「選ぶ」→ パスを打って「移動」→ ファイルを選んで「選ぶ」)
  const source = page.getByLabel(/^効果を見積もる行の表/)
  await source.locator('xpath=..').getByRole('button', { name: '選ぶ', exact: true }).click()
  const chooser = page.getByRole('dialog', { name: /^効果を見積もる行の表/ })
  await chooser.getByLabel('パス', { exact: true }).fill(trial)
  await chooser.getByRole('button', { name: '移動' }).click()
  await expect(chooser.getByText(trial, { exact: true })).toBeVisible()
  await chooser.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(source).toHaveValue(trial)
  await expect(page.getByLabel(/^配る数の上限/)).toHaveValue(String(budget))
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  // 結果の入力が, 選んだ別の記録であること (結果の見出しの下の行の末尾. 日時と「 · 」で並ぶ)
  await expect(
    page.getByText(new RegExp(` · ${trial.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`)),
  ).toBeVisible({ timeout: 30_000 })
  // 見本の学習の結果が赤なら結論が止まるので, 判定の見出しを確かめてから承知の上で出す
  await showConclusion(page)
  // 効果の値は学習の結果で変わるので, 件数の関係で確かめる. 記録の全行の効果を見積もり (全て出せる),
  // 配る行は効果が正の行を上限まで選んだ数 (0 のこともある) で, 配る行の見出し, 表, 順の送りが合う
  const shown = { timeout: 30_000 }
  // 効果の結果は頭に要約を出し, 結論と配る行と評価を「くわしく見る」に畳む
  await expect(page.getByRole('region', { name: '要約', exact: true })).toBeVisible(shown)
  await page.getByText('くわしく見る', { exact: true }).click()
  await expect(
    page.getByText(new RegExp(`^${trialRows} 行のうち ${trialRows} 行の効果`)),
  ).toBeVisible(shown)
  const positiveText = page.getByText(/^効果の中央 .* 効果が 0 より大きい行は \d+ 行/)
  await expect(positiveText).toBeVisible(shown)
  const positive = Number(
    /効果が 0 より大きい行は (\d+) 行/.exec(await positiveText.innerText())![1],
  )
  const treatedCard = page.getByRole('region', { name: '配る行', exact: true })
  const treatedTitle = treatedCard.getByRole('heading', { name: /^配る行 \(\d+ 行\)$/ })
  await expect(treatedTitle).toBeVisible(shown)
  const treated = Number(/\((\d+) 行\)/.exec(await treatedTitle.innerText())![1])
  expect(treated).toBe(Math.min(positive, budget))
  await expect(page.getByText(`上限 ${budget} 件`, { exact: true })).toBeVisible()
  // 配る行の表は 1 ページ 100 行 (見出しの行を足す. 配る行が 0 なら表は出ない). 100 行を超えるときは
  // 全体の件数を順の送りが示す
  const pageRows = Math.min(treated, 100)
  await expect(treatedCard.getByRole('row')).toHaveCount(pageRows === 0 ? 0 : pageRows + 1)
  await expect(
    treatedCard.getByRole('status').filter({ hasText: `${treated} 行のうち 1 から 100 行目` }),
  ).toHaveCount(treated > 100 ? 1 : 0)
  // 効果の結果 (Qini の係数) が, 実験の評価と渡した表で数え直した評価に出る
  await expect(
    page
      .getByRole('table', { name: /^実験の評価/ })
      .getByRole('columnheader', { name: 'Qini の係数', exact: true }),
  ).toBeVisible()
  await expect(page.getByText(/^渡した表の処置と結果で数えた Qini の係数 -?\d/)).toBeVisible()
  await expect(page.getByRole('img', { name: /^検証用の Qini の曲線/ })).toBeVisible()
  await expect(select).toHaveValue(opened)
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)

  expect(errors).toEqual([])
})
