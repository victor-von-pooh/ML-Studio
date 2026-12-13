import { readFileSync } from 'node:fs'

import { expect, test } from '@playwright/test'

import {
  exportAndGo,
  escapeRegExp,
  problemName,
  proceedToStage,
  reachBundle,
  expectResultBar,
  showConclusion,
  STAGE_SHOWN,
  placeTrainingPython,
  openLaunchDetails,
  openResultDetails,
  openSample,
  openStudio,
} from './problems.ts'
import { checkEnglish } from './english.ts'
import { expectMarks } from './stage-marks.ts'

// 効果を見積もる (テスト用の問題の設定「クーポンを配る相手 (効果の見積もり)」) を 5 つの段階で画面から通す.
// journey.spec.ts と同じ決まりで, 段階の間で値やファイルを手で写さない. テストが決める手元の場所は,
// 記録の表 2 つ (e2e/serve.sh が作る. 学習に入れる記録と, 推論で使う別の記録) だけ

test('効果を見積もるを 5 つの段階で通す', async ({ page }) => {
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  // 手順を置き換える確認ダイアログだけ受け, 他はエラーとして落とす
  // ML-Fathom の文の句読点が「, 」から「、」に替わる途中なので, 両方の形を許可
  const recipeReplace = /^今の手順を[,、] ?列の型から作った手順に置き換えて保存しますか。?$/
  page.on('dialog', (dialog) => {
    if (recipeReplace.test(dialog.message())) {
      void dialog.accept()
      return
    }
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  const records = `${process.cwd()}/e2e/.work/home/data/coupons/coupons.csv`
  const trial = `${process.cwd()}/e2e/.work/home/data/coupons/coupons_trial.csv`
  // 推論で使う記録の行数と, 問題に答えてある配る数の上限 (e2e/serve.sh が 400 行の記録を作る)
  const trialRows = 400
  const budget = 100

  // 1. 問題の設定
  await openStudio(page)
  await openSample(page, 'クーポンを配る相手 (効果の見積もり)', 'coupons/coupons.csv')
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  // 開いた問題の名前 (やり直しなどで同じ問題が先に作られていると「 (2)」などが付く)
  const sample = 'クーポンを配る相手 (効果の見積もり)'
  const name = await problemName(page, opened)
  expect(name).toMatch(new RegExp(`^${escapeRegExp(sample)}( \\(\\d+\\))?$`))
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  // e2e/serve.sh が作った記録が入っている
  await expect(page.getByText('600 行、7 列')).toBeVisible({ timeout: 20_000 })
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
  // 介入の記録の要約: 配った後に決まる列 used が気付きに出て, 釣り合いの表で崩れている
  await expect(page.getByText('介入の記録の要約', { exact: true })).toBeVisible()
  // 処置群と対照群の行の数は, 入れた記録 (e2e/serve.sh が作る) の処置の列から数えた値と比べる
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
  const balance = page.getByRole('table', { name: /^処置群と対照群のバランス/ })
  await expect(balance.getByRole('row', { name: /^used / })).toContainText('バランスが崩れ')
  // region は数でないので, ML-Studio で開くと, 開いた直後の雛形の手順を, 学習できる形にする手順に自動で
  // 置き換えて保存する (雛形の手順は列の削除と型から列を選ぶ標準化だけで, 置き換えても失うものが無いため).
  // 置き換えた手順は配った後に決まる列 used も落とすので, used が学習に使う列から消える.
  // 置き換えが終わったことは, 「…作って保存しました」の文と「ワンホットエンコード」の行で待つ
  const encodeHint = page.getByText('region は数値ではありません', { exact: false })
  await expect(
    page.getByText(/^学習に使う列を学習できる形にする手順を作って保存しました/),
  ).toBeVisible({ timeout: 30_000 })
  // ML-Fathom は手順を日本語の名前で出し, 関数名 (one_hot) を title に置く
  await expect(
    page
      .getByRole('list', { name: 'レシピの手順' })
      .getByText('ワンホットエンコード', { exact: true }),
  ).toHaveAttribute('title', 'one_hot')
  await expect(encodeHint).toHaveCount(0)
  // 学習に使う列の数は, 置き換えた手順の保存を待ってから見る (開いた直後に雛形の手順が数えた列は,
  // 置き換えた手順の保存が先に終わると, 見る前に替わるため). 手順は配った後に決まる列 used と
  // 顧客の ID の列を落とすので, 学習に使う列は age, visits と region の 3 つの値で, 合わせて 5 つ.
  // 削除の手順は列ごとに分かれていても, 1 つにまとまっていてもよい
  const drops = page
    .getByRole('list', { name: 'レシピの手順' })
    .getByRole('listitem')
    .filter({ hasText: '列の削除' })
  await expect(drops.filter({ hasText: /\bused\b/ }).first()).toBeVisible()
  await expect(drops.filter({ hasText: /\bcustomer_id\b/ }).first()).toBeVisible()
  // 列の数は保存した手順で前と後を出し直してから替わるので, 段階の画面の初回の描画と同じだけ待つ
  await expect(page.getByText('学習に使う列: 5')).toBeVisible(STAGE_SHOWN)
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

  // 3. モデルの作成・選定: 定義をまだ保存していないので, 「データセットと学習のプロジェクト」が
  // 開いた状態で始まり, 白紙なので役割に合う効果の雛形 (tabular_uplift) も開く. 「入力と出力を作る」
  // で作って「この場所に保存」で保存する
  await expect(page.locator('.react-flow')).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByText(/役割に合う雛形 tabular_uplift を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.locator('[data-id="treated2"]')).toBeAttached()
  await expect(project.getByLabel('データセットのフォルダ')).toHaveValue(
    `${projectDir}/outputs/dataset`,
    { timeout: 20_000 },
  )
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  const made = project
    .getByRole('region', { name: 'データセットから入力と出力を作る' })
    .getByRole('status')
  await expect(made).toContainText('データセットから入れました', { timeout: 20_000 })
  await expect(made).toContainText('タスク 効果を見積もる')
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

  // 5. 推論: 段階を開くと, 学習した実験の推論パッケージを押さずに登録してその画面へ移る
  // (赤の実験しか無ければ「実験の一覧から登録」で承知の上で登録する). 別の記録をダイアログで選んで推論する
  const { bundleName } = await reachBundle(page, name)
  // 効果の推論パッケージも問題につなぐ (問題の今の判断を推論の欄の既定にする)
  await expect(page.getByText(`選んだ問題 ${name} につないだ。`, { exact: false })).toBeVisible()
  // 推論するデータはダイアログで選ぶ (「選ぶ」→ パスを打って「移動」→ ファイルを選んで「選ぶ」)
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
  // 結果の入力が, 選んだ別の記録であること (結果の見出しの下の行の末尾. 画面はホームの下を
  // ~ にした短い形なので, 全体のパスを持つ title で確かめる)
  await expect(page.getByTitle(trial, { exact: true })).toBeVisible({ timeout: 30_000 })
  // 小さなデータの学習の結果が赤なら結論が止まるので, 判定の見出しを確かめてから承知の上で出す
  await showConclusion(page)
  // 効果の値は学習の結果で変わるので, 件数の関係で確かめる. 記録の全行の効果を見積もり (全て出せる),
  // 配る行は効果が正の行を上限まで選んだ数 (0 のこともある) で, 配る行の見出し, 表, 順の送りが合う
  const shown = { timeout: 30_000 }
  // 効果の結果は, 結論のカードに配る件数を出し, 内訳と配る行と評価を「詳しく」に畳む
  // (取り込む前の ML-Provide は, 頭の要約のカードと「くわしく見る」に畳む)
  const oldBrief = page.getByRole('region', { name: '要約', exact: true })
  const more = page.getByRole('region', { name: '詳しく', exact: true })
  await expect(oldBrief.or(more)).toBeVisible(shown)
  if ((await oldBrief.count()) > 0) {
    await page.getByText('くわしく見る', { exact: true }).click()
  } else {
    await expect(page.getByRole('region', { name: '結論', exact: true })).toContainText(
      /効果の高い [\d,]+ 件に配る|配る相手はいない/,
    )
    await openResultDetails(page)
  }
  await expect(
    page.getByText(new RegExp(`^${trialRows} 行のうち ${trialRows} 行の効果`)),
  ).toBeVisible(shown)
  const positiveText = page.getByText(/^効果の中央 .*効果が 0 より大きい行は \d+ 行/)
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
  // 結果の画面にいる間の次にすることのバーは, 結論の画面への案内を文で出す
  await expectResultBar(page)
  await checkEnglish(page, '効果の見積もりの通し: 推論の結果の画面の詳しく', [name, bundleName])

  expect(errors).toEqual([])
})
