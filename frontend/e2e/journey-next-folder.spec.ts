import { readdirSync } from 'node:fs'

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
import { solveShapes } from './solve.ts'

/** フォルダの下にある画像の, フォルダからの相対の場所 */
const imagesOf = (folder: string) =>
  readdirSync(folder, { recursive: true })
    .map((name) => `${name}`)
    .filter((name) => name.endsWith('.png'))
    .sort()

/** 測るデータの場所と, 取り分けた後の問題のデータの場所 */
async function placesOf(page: Page, id: string) {
  const answer = await page.request.get(`/api/studio/problems/${id}/answer`)
  const { theme } = (await answer.json()) as {
    theme: { evaluations: { data: { source: string } }[] }
  }
  const store = `${PROBLEM_STORE}/${id}/data`
  const [place] = readdirSync(store)
  const [name] = readdirSync(`${store}/${place}`)
  return { held: theme.evaluations[0]!.data.source, given: `${store}/${place}/${name}` }
}

// 画像をフォルダで持ち込む分類の課題で, 1 つ目の問いの答えから次の問いへ進み, 新しいモデルを前のモデルと
// 同じ画像で比べるまでの通し. 表の課題の通し (journey-next-question.spec.ts) と同じ流れなので, フォルダで
// 変わる所 (取り分けたフォルダの中身と, 「行」でなく「件」で数えること) を確かめる
test('画像のフォルダの分類で次の問いへ進み, 前のモデルと同じ画像で比べる', async ({ page }) => {
  // 学習を 2 回含むので長めに待つ
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 1. 1 つ目の問題を, 推論まで進める
  await openProblemStage(page)
  const opened = await openSample(page, '図形の写真の仕分け (自前の学習)', 'shapes')
  const name = await problemName(page, opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  await solveShapes(page, opened, name, projectDir, false)

  // 2. モデルが学習に使っていない画像を取り分けて測り, 答えを確定して次の問いへ進む
  await page
    .getByRole('region', { name: '次にすること' })
    .getByRole('link', { name: '結論を確定して、次の問いへ進む' })
    .click()
  await expect(page).toHaveURL(new RegExp(`/themes/next\\?project=${opened}$`))
  const headline = page.getByTestId('measured-headline')
  await expect(headline).toHaveText(/^accuracy は \d\.\d+（\d\.\d+〜\d\.\d+）です。$/, {
    timeout: 60_000,
  })
  const first = page.getByRole('region', { name: '測った結果' })
  await expect(first).toContainText(/モデルが学習に使っていない \d+ 件で測りました。/)
  await expect(first).not.toContainText('行')
  const value = /\d\.\d+/.exec(await headline.innerText())![0]
  await page.getByRole('textbox', { name: '線', exact: true }).fill('0.01')
  // 下書きが線に合わせて替わるのを待ってから, 答えを書く (先に書くと, どちらの文を使うかを聞かれる)
  const verdict = page.getByRole('group', { name: '使ってよいか', exact: true })
  await expect(verdict.getByRole('radio', { name: '条件付き' })).toBeChecked()
  await page.getByRole('textbox', { name: '分かったこと' }).fill('もっと当てたい。')
  const question = `学習を長くすると良くなるか ${opened}`
  await page.getByRole('textbox', { name: '次の問い' }).fill(question)
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname.startsWith('/problem') &&
      ![null, opened].includes(url.searchParams.get('project')),
  )
  const next = new URL(page.url()).searchParams.get('project')!

  // 3. 評価用の画像を除いたフォルダだけが, 次の問題に渡っている
  await page.goto(`/overview?project=${next}`)
  const passed = page.getByTestId('overview-note-data')
  await expect(passed).toContainText(
    /評価に使う \d+ 件を除いた \d+ 件を、この問題に渡しました。/,
    STAGE_SHOWN,
  )
  const [held, rest] = [...(await passed.innerText()).matchAll(/(\d+) 件/g)].map((found) =>
    Number(found[1]),
  ) as [number, number]
  const places = await placesOf(page, next)
  const measured = imagesOf(places.held)
  const learned = imagesOf(places.given)
  expect([measured.length, learned.length]).toEqual([held, rest])
  expect([...measured, ...learned].sort()).toEqual(imagesOf(`${SAMPLE_DATA}/shapes`))

  // 4. 評価用の画像も入った元のフォルダに選び直すと, 学習の前に知らせ, 除いたフォルダに替えられる
  const answered = await page.request.put(`/api/problem/problems/${next}/answers`, {
    data: { id: 'verification.success', value: '前のモデルより多く当たる' },
  })
  expect(answered.ok()).toBe(true)
  const replaced = await page.request.post(`/api/problem/problems/${next}/data`, {
    data: { path: `${SAMPLE_DATA}/shapes`, options: {} },
  })
  expect(replaced.ok(), await replaced.text()).toBe(true)
  await page.goto(`/overview?project=${next}`)
  const holding = page.getByTestId('held-rows')
  await expect(holding).toContainText(
    `学習の前に、評価用の ${held} 件をデータから除く`,
    STAGE_SHOWN,
  )
  await holding.getByRole('button', { name: '評価用のデータを除いたフォルダに替える' }).click()
  await expect(page.getByTestId('held-rows-note')).toHaveText(
    `評価用の ${held} 件を除いた ${rest} 件に替えました。`,
    { timeout: 60_000 },
  )
  await expect(holding).toHaveCount(0)
  expect(imagesOf((await placesOf(page, next)).given)).toEqual(learned)

  // 5. 次の問題でもモデルを作り, 2 つのモデルを同じ画像で比べる
  await declineRest(page, next)
  await page.goto(`/problem/problems/${next}?project=${next}`)
  const nextDir = await exportAndGo(page, question, 'データの分析')
  await solveShapes(page, next, question, nextDir, true)
  await page.goto(`/themes/next?project=${next}`)
  await expect(headline).toContainText('前のモデル', { timeout: 60_000 })
  const card = page.getByRole('region', { name: '前のモデルとの比較' })
  await expect(card).toContainText(
    `どのモデルも学習に使っていない、評価用の同じ ${held} 件で測りました。`,
  )
  await expect(card).not.toContainText('行')
  await expect(card.getByRole('row', { name: /^新しいモデル \d/ })).toHaveCount(1)
  // 前のモデルの値は, 1 つ目の問いに答えたときの値と同じ
  await expect(card.getByRole('row', { name: new RegExp(`^前のモデル ${value}`) })).toHaveCount(1)
  expect(errors).toEqual([])
})
