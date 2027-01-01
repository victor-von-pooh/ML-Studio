import { readFileSync, readdirSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  declineRest,
  exportAndGo,
  openProblemStage,
  openSample,
  PROBLEM_STORE,
  problemName,
  SAMPLE_DATA,
  STAGE_SHOWN,
} from './problems.ts'
import { answerSuccess, solve, writeMembers } from './solve.ts'

/** テーマのうち, このテストで見る所 */
interface Shown {
  evaluations: { data: { source: string } }[]
  questions: {
    evaluation: string | null
    evaluation_choice: string | null
    source: { problem: { id: string } } | null
  }[]
}

/** CSV の, 列の名前を除いた行 */
const rowsOf = (path: string) => readFileSync(path, 'utf8').trim().split(/\r?\n/).slice(1)

/** 問題のデータの行 */
function dataOf(id: string) {
  const folder = `${PROBLEM_STORE}/${id}/data`
  const file = readdirSync(folder, { recursive: true }).find((name) => `${name}`.endsWith('.csv'))
  return rowsOf(`${folder}/${file}`)
}

/** 問題が付いているテーマを読む */
async function themeOf(page: Page, id: string) {
  const response = await page.request.get(`/api/studio/problems/${id}/answer`)
  return ((await response.json()) as { theme: Shown }).theme
}

/** テーマの評価に使う行を, 評価の順に読む */
const heldRows = async (page: Page, id: string) =>
  (await themeOf(page, id)).evaluations.map(({ data }) => rowsOf(data.source))

/** テーマの問い */
const questionsOf = async (page: Page, id: string) => (await themeOf(page, id)).questions

/** 問題のデータに, 評価に使う行がいくつ入っているかを, 評価の順に数える */
function leakedRows(id: string, held: string[][]) {
  const learned = new Set(dataOf(id))
  return held.map((rows) => rows.filter((row) => learned.has(row)).length)
}

/** 新しくできた問題の設定が開くまで待ち, その問題の識別子を返す */
async function nextProblem(page: Page, before: string[]) {
  await page.waitForURL((url) => {
    const project = url.searchParams.get('project')
    return url.pathname.startsWith('/problem') && project !== null && !before.includes(project)
  })
  return new URL(page.url()).searchParams.get('project')!
}

/** 前の問題を引き継いだ問題を, 推論まで進める */
async function solveNext(page: Page, id: string, name: string) {
  await answerSuccess(page, id)
  await declineRest(page, id)
  await page.goto(`/problem/problems/${id}?project=${id}`)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  const [ready, started] = [
    /^前の問題「.+」の手順を引き継ぎました。$/,
    /^前の問題「.+」で選んだモデルの定義を開きました。/,
  ]
  await solve(page, id, name, projectDir, ready, started, true)
}

// 1 つ目の問いに答えた後, 別のものを測る 2 つ目の問いへ進み, 3 つ目の問いで 1 つ目の評価に戻って, 1 つ目の問いの
// モデルと同じ行で比べるまでの通し. どの問題のデータにも, テーマの評価に使う行が入らないことも確かめる
test('別のものを測る次の問いへ進み, その次の問いで前の評価に戻る', async ({ page }) => {
  // 学習を 3 回含むので長めに待つ
  test.setTimeout(900_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const headline = page.getByTestId('measured-headline')
  const text = page.getByRole('textbox', { name: '次の問い' })
  const change = page.getByRole('button', { name: '測り方を替える' })
  const measures = page.getByRole('group', { name: '次の問いの測り方' })

  // 1. 1 つ目のモデルを作り, accuracy で測る
  await openProblemStage(page)
  writeMembers(`${SAMPLE_DATA}/measures.csv`, 900)
  const opened = await openSample(page, '解約の引き止め', 'measures.csv', [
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
  await page.goto(`/themes/next?project=${opened}`)
  await expect(headline).toContainText('accuracy は', { timeout: 60_000 })
  const value = /\d\.\d+/.exec(await headline.innerText())![0]
  await page.getByRole('textbox', { name: '線', exact: true }).fill('0.01')
  await expect(change).toHaveCount(0)

  // 2. 初めての答えと一緒に, 別のものを測る次の問いへ進む. 戻る先はまだ無く, 「テーマ」の語も出ない
  const second = `解約する人を見つけられるか ${opened}`
  await text.fill(second)
  await expect(page.getByText('次の問いも、この問いと同じ測り方にします。')).toBeVisible()
  await change.click()
  await expect(measures.getByRole('radio')).toHaveCount(2)
  await measures.getByRole('radio', { name: '別のものを測る' }).check()
  await expect(page.getByText('次の問いにも、この線を引き継ぎます。')).toHaveCount(0)
  await expect(page.getByRole('main').last()).not.toContainText('テーマ')
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  const next = await nextProblem(page, [opened])
  const asked = await questionsOf(page, next)
  expect(asked.map((item) => [item.evaluation === null, item.evaluation_choice])).toEqual([
    [false, null],
    [true, 'new'],
  ])
  expect(asked[1]!.source?.problem.id).toBe(opened)

  // 1 つ目の評価に使う行は, 測るものが違っても, 学習に使わないように除いてある
  await page.goto(`/overview?project=${next}`)
  await expect(page.getByTestId('overview-note-data')).toContainText(
    /テーマの評価に使う \d+ 行を除いた残りを、この問題に渡しました。/,
    STAGE_SHOWN,
  )
  const [first] = await heldRows(page, next)
  expect(first!.length).toBeGreaterThan(0)
  expect([...first!, ...dataOf(next)].sort()).toEqual(rowsOf(`${SAMPLE_DATA}/measures.csv`).sort())

  // 3. 2 つ目の問いには比べる相手が無いので, 新しいモデルだけを測る. 測る項目を loss に替える
  await solveNext(page, next, second)
  await page.goto(`/themes/next?project=${next}`)
  await expect(headline).toContainText('accuracy は', { timeout: 60_000 })
  await expect(page.getByRole('region', { name: '前のモデルとの比較' })).toHaveCount(0)
  await page.getByRole('combobox', { name: '測る項目' }).selectOption('loss')
  await expect(headline).toContainText('loss は', { timeout: 60_000 })
  await page.getByRole('textbox', { name: '線', exact: true }).fill('100')

  // 4. 次の問いでは, 1 つ目の問いの評価に戻す. 1 つ目の問いの問題から始まる
  const third = `契約の長さで分けると当たるか ${opened}`
  await text.fill(third)
  await change.click()
  await measures.getByRole('radio', { name: /に戻す$/ }).check()
  await expect(measures).toContainText('1 つ目の問いのモデルと比べます。')
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  const last = await nextProblem(page, [opened, next])
  const held = await heldRows(page, last)
  expect(held).toHaveLength(2)
  expect(leakedRows(last, held)).toEqual([0, 0])

  // 5. 3 つ目のモデルを, 1 つ目の問いのモデルと, 1 つ目の評価の行で比べる
  await solveNext(page, last, third)
  await page.goto(`/themes/next?project=${last}`)
  const card = page.getByRole('region', { name: '前のモデルとの比較' })
  await expect(card).toContainText(`評価用の同じ ${held[0]!.length} 行で測りました。`, {
    timeout: 60_000,
  })
  await expect(card.getByRole('row', { name: new RegExp(`^前のモデル ${value}`) })).toHaveCount(1)

  // 6. テーマの画面に, 測るものが替わった所と, 1 つ目の評価に戻った所が出る
  await page.goto(`/overview?project=${last}`)
  await page.getByTestId('overview-theme').getByRole('link').click(STAGE_SHOWN)
  const switched = page.getByTestId('question-switched')
  await expect(switched).toHaveText(
    [
      '1 つ目の問いとは測るものが違うので、1 つ目の問いの値とは比べられません。',
      '2 つ目の問いとは測るものが違うので、2 つ目の問いの値とは比べられません。1 つ目の問いと同じ測り方に戻したので、1 つ目の問いのモデルと比べます。',
    ],
    STAGE_SHOWN,
  )
  await expect(page.getByTestId('theme-evaluation')).toHaveCount(2)
  await expect(page.getByTestId('question-left')).toHaveCount(0)
  await expect(page.getByTestId('theme-question').getByText('見直しが必要です')).toHaveCount(0)

  // 7. 答えを確定した 1 つ目の問いからも, 別のものを測る問いをもう 1 つ足せる. 後からできた評価の行も入らない
  await page.goto(`/themes/next?project=${opened}`)
  await text.fill(`いつ解約するか ${opened}`, STAGE_SHOWN)
  await change.click()
  await expect(measures.getByRole('radio')).toHaveCount(3)
  await measures.getByRole('radio', { name: '別のものを測る' }).check()
  await page.getByRole('button', { name: '次の問いへ進む' }).click()
  const branch = await nextProblem(page, [opened, next, last])
  expect(leakedRows(branch, held)).toEqual([0, 0])
  expect(errors).toEqual([])
})
