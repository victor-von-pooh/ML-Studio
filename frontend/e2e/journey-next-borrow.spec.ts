import { expect, test, type Page } from '@playwright/test'

import {
  exportAndGo,
  openLaunchDetails,
  openProblemStage,
  openSample,
  problemName,
  SAMPLE_DATA,
  STAGE_SHOWN,
} from './problems.ts'
import { answerSuccess, learnAndInfer, solve, writeMembers } from './solve.ts'

// 「どれにするか」で選んだモデルを, 次の「使ってよいか」の問いで, 作り直さずに測って答える道と, 作り直して答える道

/** 答えの画面の, 測った結果の見出し */
const headlineOf = (page: Page) => page.getByTestId('measured-headline')

/** 答えの画面の, 前の問いで選んだモデルのカード */
const borrowedOf = (page: Page) => page.getByRole('region', { name: '答えの元にするモデル' })

/**
 * 1 つの問題でモデルを 2 つ作り, よく当たるほうを選んで, 次の「使ってよいか」の問いへ進む. 選んだモデルはそのまま
 * 使うので, 次の問いの答えの画面が開いた所で終わる
 */
async function chooseModel(page: Page) {
  await openProblemStage(page)
  writeMembers(`${SAMPLE_DATA}/members.csv`, 900)
  const opened = await openSample(page, '解約の引き止め', 'members.csv', [
    ['action.decision', { type: 'none' }],
    ['ml.parts.0.evaluation.metric', 'accuracy'],
  ])
  const name = await problemName(page, opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  const made = /^学習に使う列を学習できる形にする手順を作って保存しました/
  await solve(
    page,
    opened,
    name,
    projectDir,
    made,
    /役割に合うテンプレート mlp を開きました/,
    false,
  )

  // 2 つ目は, エポック数と学習率を上げてよく学習させる
  const projects = (await (await page.request.get('/api/train/projects')).json()) as {
    id: string
    path: string
  }[]
  const { id: project } = projects.find((item) => item.path === projectDir)!
  await page.goto(`/train/projects/${project}/launch?project=${opened}`)
  await openLaunchDetails(page)
  for (const [label, value] of [
    ['エポック数', '30'],
    ['lr', '0.02'],
  ] as const) {
    const field = page.getByLabel(label, { exact: true })
    await field.fill(value)
    await field.press('Enter')
  }
  await learnAndInfer(page, opened, name)

  await page.goto(`/themes/next?project=${opened}`)
  const lineup = page.getByRole('region', { name: '作ったモデルの比較' })
  await expect(lineup).toBeVisible({ timeout: 90_000 })
  await page.getByRole('radio', { name: 'どれにするか' }).first().check()
  await lineup.getByRole('row').filter({ hasText: 'エポック数 30' }).getByRole('radio').check()
  const answer = page.getByRole('textbox', { name: '分かったこと' })
  await expect(answer).toHaveValue(/を選びます。/, { timeout: 60_000 })

  // 「選んだモデルをそのまま使う」は, 初めから選んである
  const question = `選んだモデルを使ってよいか ${opened}`
  await page.getByRole('textbox', { name: '次の問い' }).fill(question)
  await expect(page.getByRole('radio', { name: '選んだモデルをそのまま使う' })).toBeChecked()
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname === '/themes/next' && ![null, opened].includes(url.searchParams.get('project')),
  )
  const next = new URL(page.url()).searchParams.get('project')!
  await expect(borrowedOf(page)).toContainText(`問題「${name}」で作ったモデルです。`, STAGE_SHOWN)

  return { opened, name, next, question }
}

test('選んだモデルを作り直さずに測って, 次の「使ってよいか」に答える', async ({ page }) => {
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const { opened, next } = await chooseModel(page)

  // 1. 学習も推論もせずに, 選んだモデルを測った結果が出る. 比べたモデルの数だけ幅を広げている
  await expect(headlineOf(page)).toContainText('accuracy は', { timeout: 60_000 })
  const measured = page.getByRole('region', { name: '測った結果' })
  await expect(measured).toContainText('前の問いで選んだモデルを、作り直さずに測りました。')
  await expect(measured).toContainText('前の問いまでに 2 個のモデルから選んだことに合わせて')
  const row = measured.getByRole('row', { name: /^前の問いで選んだモデル/ })
  const [low] = (await row.innerText()).match(/\d\.\d+(?=〜)/)!

  // 2. 線を決めて答える. 選んだことによる限界が残る
  await page.getByRole('textbox', { name: '線', exact: true }).fill((Number(low) - 0.02).toFixed(3))
  await expect(page.getByRole('radio', { name: '使ってよい', exact: true })).toBeChecked()
  await page.getByRole('button', { name: '確定する', exact: true }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]+$/, { timeout: 60_000 })
  const answered = page.getByTestId('theme-question').nth(1)
  await expect(answered).toContainText('答えの元にしたモデル: 前の問いで選んだモデル', STAGE_SHOWN)
  await answered.getByText('限界と根拠を見る').click()
  await expect(answered).toContainText('2 個のモデルを同じ評価用の行で比べて、選んだものです。')

  // 3. モデルを作った問題を消す前に, 次の問いが使っていることを知らせる
  const owned = await page.request.get(`/api/studio/problems/${opened}/owned`)
  expect(await owned.json()).toMatchObject({ borrowers: [{ answered: true }] })
  const results = await page.request.get(`/api/studio/problems/${next}`)
  expect(await results.json()).toMatchObject({ results: { items: [] } })
  expect(errors).toEqual([])
})

test('選んだモデルを作り直して推論まで進めると, 作り直したモデルで次の問いに答える', async ({
  page,
}) => {
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const { next, question } = await chooseModel(page)

  // 1. 答えの画面から問題のページへ移る. そこからは, 作り直さずに答えることも, 段階を進めることもできる
  await borrowedOf(page).getByRole('link', { name: 'モデルを作り直す' }).click()
  await expect(page).toHaveURL(new RegExp(`/overview\\?project=${next}$`))
  const step = page.getByRole('region', { name: '次にすること' })
  await expect(step.getByRole('link', { name: '前の問いで選んだモデルで答える' })).toBeVisible(
    STAGE_SHOWN,
  )

  // 2. 次の問題で, 引き継いだ手順とモデルの定義から学習し, 推論まで進める
  await answerSuccess(page, next)
  await page.goto(`/problem/problems/${next}?project=${next}`)
  await solve(
    page,
    next,
    question,
    await exportAndGo(page, question, 'データの分析'),
    /^前の問題「.+」の手順を引き継ぎました。$/,
    /^前の問題「.+」で選んだモデルの定義を開きました。/,
    false,
  )

  // 3. 作り直したモデルを, 選んだモデルと同じ行で比べた結果に替わる. 幅は今までどおり
  await page.goto(`/themes/next?project=${next}`)
  await expect(headlineOf(page)).toContainText('前のモデル', { timeout: 60_000 })
  await expect(borrowedOf(page)).toHaveCount(0)
  const card = page.getByRole('region', { name: '前のモデルとの比較' })
  await expect(card).toContainText('幅は 90% 信頼区間です。')
  await expect(card.getByRole('row', { name: /^新しいモデル \d/ })).toHaveCount(1)
  expect(errors).toEqual([])
})
