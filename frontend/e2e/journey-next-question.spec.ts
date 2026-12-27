import { readFileSync, readdirSync, writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  declineRest,
  exportAndGo,
  modelDecide,
  openLaunchDetails,
  openProblemStage,
  openSample,
  placeTrainingPython,
  PROBLEM_STORE,
  problemName,
  proceedToStage,
  reachBundle,
  SAMPLE_DATA,
  showConclusion,
  STAGE_SHOWN,
} from './problems.ts'

/** CSV の, 列の名前を除いた行 */
const rowsOf = (path: string) => readFileSync(path, 'utf8').trim().split(/\r?\n/).slice(1)

/** 問いごとに聞く成功の基準に, API で答える */
async function answerSuccess(page: Page, id: string) {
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
async function solve(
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
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${id}$`))

  // モデルの作成・選定: 雛形か, 前の問題の定義が開いてから入力と出力を作り, 学習のプロジェクトに保存する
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
    await expect(entries).toContainText(/エポック数.*: 1（雛形は \d+）/)
  } else {
    for (const [field, value] of [
      [epochs, '1'],
      [rate, '0.002'],
    ] as const) {
      await field.fill(value)
      await field.press('Enter')
    }
  }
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

// 推論まで終えた問題のモデルを, 学習に使っていない行で測り, 書いた線に届いたかで答えを確定して, 次の
// 問いの問題が開くまでと, 次の問題で列を足して作ったモデルを前のモデルと同じ行で比べ, 前のモデルを引き
// 継いで 3 つ目の問いへ進むまでの通し. 小さな表 (テスト用の問題の設定「解約の引き止め」) を推論まで進め
// る所は, journey-states.spec.ts と同じ手順を使う
test('書いた線に届いたかで答えを確定し, 次の問いのモデルを前のモデルと同じ行で比べる', async ({
  page,
}) => {
  // 学習を 2 回含むので長めに待つ
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 1. 問題の設定: テスト用の問題をデータを入れて作り, 書き出してデータの分析の段階へ移る
  await openProblemStage(page)
  const opened = await openSample(page, '解約の引き止め', 'churn.csv')
  const name = await problemName(page, opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')

  // 2〜5. データの分析から推論まで
  const made = /^学習に使う列を学習できる形にする手順を作って保存しました/
  await solve(page, opened, name, projectDir, made, /役割に合う雛形 mlp を開きました/, false)

  // 6. 結論の画面から, 答えと次の問いを決める画面へ進む. 前のモデルが無くても, モデルが学習に使って
  // いない行を取り分けて測り, 値と幅を出す. 損得で連絡する相手を決める問題なので, precision から始まる
  await page
    .getByRole('region', { name: '次にすること' })
    .getByRole('link', { name: '結論を確定して、次の問いへ進む' })
    .click()
  await expect(page).toHaveURL(new RegExp(`/themes/next\\?project=${opened}$`))
  const first = page.getByRole('region', { name: '測った結果' })
  const headline = page.getByTestId('measured-headline')
  await expect(headline).toHaveText(/^precision は \d\.\d+（\d\.\d+〜\d\.\d+）です。$/, {
    timeout: 60_000,
  })
  await expect(first).toContainText(/モデルが学習に使っていない \d+ 行で測りました。/)
  const value = /\d\.\d+/.exec(await headline.innerText())![0]
  await expect(page.getByRole('textbox', { name: '目指すこと' })).not.toHaveValue('')
  await expect(page.getByRole('textbox', { name: '問い', exact: true })).toHaveValue(
    /使ってよいか$/,
  )

  // 線を直すと, 測り直さずに答えが変わる. 幅が線をまたぐと, まだ確定できない
  const line = page.getByRole('textbox', { name: '線', exact: true })
  const verdict = page.getByRole('group', { name: '使ってよいか', exact: true })
  await line.fill('0.999')
  await expect(verdict.getByRole('radio', { name: '使えない' })).toBeChecked()
  await line.fill(value)
  await expect(page.getByRole('alert')).toContainText('まだ答えを確定できません。')
  await expect(page.getByRole('button', { name: /確定/ })).toHaveCount(0)
  await expect(verdict).toHaveCount(0)
  // 誰でも届く線に届いただけでは, 「使ってよい」とは答えられない
  await line.fill('0.01')
  await expect(verdict.getByRole('radio', { name: '条件付き' })).toBeChecked()
  await expect(verdict.getByRole('radio', { name: '使ってよい', exact: true })).toBeDisabled()
  await expect(page.getByRole('textbox', { name: /^限界 \d+$/ }).last()).toHaveValue(
    '使ってよい線は、測った結果を見てから決めました。',
  )

  const answer = page.getByRole('textbox', { name: '分かったこと' })
  await expect(answer).not.toHaveValue('')
  await answer.fill('今のモデルでは、全員に連絡するのと変わらない。')
  // 画面を離れて戻っても, 書いた文と線が残る
  await page.goto('/')
  await page.goto(`/themes/next?project=${opened}`)
  await expect(answer).toHaveValue('今のモデルでは、全員に連絡するのと変わらない。', STAGE_SHOWN)
  await expect(line).toHaveValue('0.01')
  await expect(headline).toContainText(value, STAGE_SHOWN)
  const question = `問い合わせの増え方を足すと得になるか ${opened}`
  await page.getByRole('textbox', { name: '次の問い' }).fill(question)
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()

  // 7. 次の問いの問題の設定が開く. 答えは引き継がれ, 前と違う所 (名前と学習のプロジェクトの場所) だけが替わる
  await page.waitForURL(
    (url) =>
      url.pathname.startsWith('/problem') &&
      ![null, opened].includes(url.searchParams.get('project')),
  )
  const next = new URL(page.url()).searchParams.get('project')!
  await expect(page.getByRole('combobox', { name: '問題' })).toHaveValue(next)
  await expect(page.getByRole('combobox', { name: '問題' }).locator('option:checked')).toHaveText(
    question,
  )
  await expect(page.getByRole('region', { name: '次にすること' })).toBeVisible(STAGE_SHOWN)

  // 前のモデルが学習に使っていない行を評価に取り分け, 残りの行だけを次の問題に渡す
  await page.goto(`/overview?project=${next}`)
  const passed = page.getByTestId('overview-note-data')
  await expect(passed).toContainText(
    /評価に使う \d+ 行を除いた \d+ 行を引き継ぎました。/,
    STAGE_SHOWN,
  )
  const [held, rest] = [...(await passed.innerText()).matchAll(/(\d+) 行/g)].map((found) =>
    Number(found[1]),
  ) as [number, number]
  const { theme } = (await (
    await page.request.get(`/api/studio/problems/${next}/answer`)
  ).json()) as { theme: { evaluations: { data: { source: string } }[] } }
  const measured = rowsOf(theme.evaluations[0]!.data.source)
  const problem = `${PROBLEM_STORE}/${next}/data`
  const learned = rowsOf(
    `${problem}/${readdirSync(problem, { recursive: true }).find((name) => `${name}`.endsWith('.csv'))}`,
  )
  expect([measured.length, learned.length]).toEqual([held, rest])
  expect([...measured, ...learned].sort()).toEqual(rowsOf(`${SAMPLE_DATA}/churn.csv`).sort())

  // 8. 前の問題のページから次の問いへ進め, テーマの画面では前の答えを読み返せる
  await page.goto(`/overview?project=${opened}`)
  const step = page.getByRole('region', { name: '次にすること' })
  await expect(step).toContainText(`次の問い「${question}」へ進む`, STAGE_SHOWN)
  await page.getByTestId('overview-theme').getByRole('link').click()
  const questions = page.getByTestId('theme-question')
  await expect(questions).toHaveCount(2, STAGE_SHOWN)
  await expect(questions.nth(0)).toContainText('使ってよいか')
  await expect(questions.nth(0)).toContainText(
    `モデルが学習に使っていない ${held} 行で測りました。`,
  )
  await expect(questions.nth(0)).toContainText('今のモデルでは、全員に連絡するのと変わらない。')
  await expect(questions.nth(1)).toContainText('調べている途中です。')
  await expect(page.getByTestId('theme-evaluation')).toContainText(
    `${held} 行。次の問題には残りの ${rest} 行を渡しました。`,
  )
  // 行を取り分けただけでは, 確定した答えの見直しは要らない
  await expect(questions.getByText('見直しが必要です')).toHaveCount(0)
  await questions.nth(1).getByRole('link', { name: '続きを進める' }).click()
  await expect(page).toHaveURL(new RegExp(`/overview\\?project=${next}$`))

  // 9. 次の問題でもモデルを作り, 推論まで進める. 成功の基準は問いごとに違うので, 引き継がずにもう一度聞く
  await answerSuccess(page, next)

  // 新しい列を足した表に替える. 書き出し直した表なので, 評価に取り分けた行も入っている
  const grown = `${SAMPLE_DATA}/churn_growth.csv`
  const [columns, ...rows] = readFileSync(`${SAMPLE_DATA}/churn.csv`, 'utf8').trim().split(/\r?\n/)
  writeFileSync(
    grown,
    [`${columns},calls_growth`, ...rows.map((row, place) => `${row},${place % 7}`), ''].join('\n'),
  )
  const replaced = await page.request.post(`/api/problem/problems/${next}/data`, {
    data: { path: grown, options: {} },
  })
  expect(replaced.ok(), await replaced.text()).toBe(true)
  const known = await page.request.put(`/api/problem/problems/${next}/answers`, {
    data: {
      id: 'information.known',
      value: ['plan', 'months', 'inquiries', 'monthly_fee', 'calls_growth'],
    },
  })
  expect(known.ok(), await known.text()).toBe(true)

  // 学習の前に, 評価用の行を除いたデータに替える
  await page.goto(`/overview?project=${next}`)
  const holding = page.getByTestId('held-rows')
  await expect(holding).toContainText(
    `学習の前に、評価用の ${held} 行をデータから除く`,
    STAGE_SHOWN,
  )
  await expect(page.getByTestId('overview-note-data')).toHaveCount(0)
  await holding.getByRole('button', { name: '評価用の行を除いたデータに替える' }).click()
  await expect(page.getByTestId('held-rows-note')).toHaveText(
    `評価用の ${held} 行を除いた ${rest} 行に替えました。`,
    { timeout: 60_000 },
  )
  await expect(holding).toHaveCount(0)

  await declineRest(page, next)
  await page.goto(`/problem/problems/${next}?project=${next}`)
  // 1 つ目の問題で決めた手順と, 選んだモデルの定義と学習の設定を引き継ぐので, 足した列のほかは同じ所
  // から始まる
  const nextDir = await exportAndGo(page, question, 'データの分析')
  await solve(
    page,
    next,
    question,
    nextDir,
    /^前の問題「.+」の手順を引き継ぎました。$/,
    /^前の問題「.+」で選んだモデルの定義を開きました。/,
    true,
  )

  // 10. 答えを決める画面を開くと, 2 つのモデルを取り分けた行で測った結果が出て, 答えの下書きに入る
  await page.goto(`/themes/next?project=${next}`)
  await expect(headline).toContainText('前のモデル', { timeout: 60_000 })
  const card = page.getByRole('region', { name: '前のモデルとの比較' })
  // 足した列の値を評価の行に入れて測るので, 評価の行を 1 つも外さない
  await expect(card).toContainText(`評価用の同じ ${held} 行で測りました。`)
  await expect(card).toContainText('前のデータに無かった列（calls_growth）の値は')
  await expect(card).toContainText('新しいモデルだけが入力に使う列があります（calls_growth）。')
  await expect(card).not.toContainText('前のモデルだけが入力に使う列があります')
  // 学習の設定は引き継いだまま学習したので, 違いの知らせは出ない
  await expect(card).not.toContainText('学習の設定が、前のモデルと違います')
  for (const model of ['新しいモデル', '前のモデル'])
    await expect(card.getByRole('row', { name: new RegExp(`^${model} \\d`) })).toHaveCount(1)
  // 前のモデルの値は, 1 つ目の問いに答えたときの値と同じ
  await expect(card.getByRole('row', { name: new RegExp(`^前のモデル ${value}`) })).toHaveCount(1)
  await page.getByRole('radio', { name: 'どうなっているか' }).first().check()
  await expect(answer).toHaveValue(await headline.innerText())

  // 次の問いには, 前のモデルを引き継ぐ. 前のモデルを作った 1 つ目の問題から, 次の問題を作る
  const carried = page.getByRole('region', { name: '次の問いに引き継ぐモデル' })
  await carried.getByRole('radio', { name: '前のモデル' }).check()
  await expect(carried).toContainText(`前のモデルは、問題「${name}」で作ったモデルです。`)
  const last = `契約の長さで分けると得になるか ${opened}`
  await page.getByRole('textbox', { name: '次の問い' }).fill(last)
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname.startsWith('/problem') &&
      ![null, opened, next].includes(url.searchParams.get('project')),
  )
  const third = new URL(page.url()).searchParams.get('project')!

  // 2 つ目の問いで足した列は無く, 評価に使う行は 2 つ目の問いと同じように除いてある
  const given = `${PROBLEM_STORE}/${third}/data`
  const file = readdirSync(given, { recursive: true }).find((item) => `${item}`.endsWith('.csv'))
  expect(readFileSync(`${given}/${file}`, 'utf8')).not.toContain('calls_growth')
  expect(rowsOf(`${given}/${file}`).sort()).toEqual([...learned].sort())

  // モデルの定義も, 選んだ前のモデルのものを引き継ぐ. 前と同じ種類の問題かは, 成功の基準を答えると決まる
  await answerSuccess(page, third)
  await declineRest(page, third)
  await page.goto(`/model?project=${third}`)
  await expect(page.getByLabel('前の問題からの引き継ぎ')).toContainText(
    `前の問題「${name}」で選んだモデルの定義を引き継ぎます。`,
    STAGE_SHOWN,
  )

  // 11. 確定した答えに, 選んだモデルと, 根拠の同じ行で測った結果が残る
  await page.goto(`/overview?project=${third}`)
  await expect(page.getByTestId('overview-row-model')).toBeVisible(STAGE_SHOWN)
  await expect(page.getByTestId('overview-note-model')).toHaveCount(0)
  await expect(page.getByTestId('overview-note-train')).toHaveCount(0)
  await page.getByTestId('overview-theme').getByRole('link').click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]+(\?.*)?$/)
  await expect(questions.nth(1)).toContainText(
    `次の問いに引き継ぐモデル: 前のモデル（問題「${name}」で作ったモデル）`,
    STAGE_SHOWN,
  )
  await expect(questions.nth(1)).toContainText(
    `評価用の同じ ${held} 行で測りました。前のデータに無かった列（calls_growth）の値は`,
  )
  await expect(questions.nth(1)).toContainText('precision は、新しいモデルが')
  await expect(questions.getByText('見直しが必要です')).toHaveCount(0)
  expect(errors).toEqual([])
})
