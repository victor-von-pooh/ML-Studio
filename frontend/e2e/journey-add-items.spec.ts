import { readFileSync, writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  exportAndGo,
  openProblemStage,
  openSample,
  problemName,
  SAMPLE_DATA,
  STAGE_SHOWN,
} from './problems.ts'
import { solve, solveShapes, writeMembers } from './solve.ts'

/** 測った結果の見出しから, 値と幅の下の端を読む */
async function measuredValue(page: Page) {
  const headline = page.getByTestId('measured-headline')
  await expect(headline).toHaveText(/^accuracy は \d\.\d+（\d\.\d+〜\d\.\d+）です。$/, {
    timeout: 60_000,
  })
  const [value, low] = (await headline.innerText()).match(/\d\.\d+/g)!.map(Number)
  return { value: value!, low: low! }
}

/** 値と幅の下の端の間に線を引いて, まだ言い切れない答えにする */
async function drawUnsureLine(page: Page) {
  const { value, low } = await measuredValue(page)
  await page.getByRole('textbox', { name: '線', exact: true }).fill(((value + low) / 2).toFixed(4))
  await expect(page.getByText('まだ答えを確定できません。', { exact: true })).toBeVisible()
}

// 1 つ目の問いの答えがまだ言い切れないとき, 後から集めた行を足して測り直し, 言い切れた答えを確定するまでの通し.
// 足している間に画面を離れて戻っても, 確かめると, 1 回だけ足した結果が出ることも確かめる
test('言い切れない答えの評価に, 後から集めた行を足して測り直す', async ({ page }) => {
  // 学習を含むので長めに待つ
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 1. モデルを作って測り, 幅が線をまたぐ所に線を引く
  await openProblemStage(page)
  const source = `${SAMPLE_DATA}/measures.csv`
  writeMembers(source, 900)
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
  await drawUnsureLine(page)
  const measured = page.getByRole('region', { name: '測った結果' })
  const before = Number(/(\d+) 行で測りました/.exec(await measured.innerText())![1])

  // 2. 足す前に, 目安と, 足すたびに条件が厳しくなることが分かる
  const card = page.getByRole('region', { name: '行を足して測り直す' })
  await expect(card.getByTestId('add-items-needed')).toHaveText(
    /^足す数の目安は、あと [\d,]+ 行ほどです。.+足りないことも、もっと少なくて済むこともあります。$/,
    { timeout: 30_000 },
  )
  // 行を増やすかは目安に任せ, 答えの囲みでは勧めない
  const unsure = page.getByRole('alert').filter({ hasText: 'まだ答えを確定できません。' })
  await expect(unsure).toContainText('上の「行を足して測り直す」に出ています。')
  await expect(unsure).not.toContainText('増やすと')
  await expect(card).toContainText('足すたびに、言い切るための条件を厳しくします。')
  const place = card.getByRole('textbox', { name: '足すデータの場所' })
  const add = card.getByRole('button', { name: '行を足して測り直す' })
  const outcome = card.getByTestId('add-items-outcome')

  // 3. 場所を間違えると, 足さずに理由を出す
  await place.fill(`${SAMPLE_DATA}/no-such-file.csv`)
  await add.click()
  await expect(outcome).toContainText('行は足していません。評価は元のままです。', STAGE_SHOWN)
  await expect(outcome).toContainText('見つからないか、読めません。')
  await expect(outcome).toBeFocused()

  // 4. 前からあるデータの後ろに, 新しい会員 1,200 人と, 結果の分からない会員 10 人を足した表を渡す. モデルが当て
  // やすい会員だけにして, 足せば必ず言い切れるようにする
  const later = `${SAMPLE_DATA}/later.csv`
  const [header, ...known] = readFileSync(source, 'utf8').trim().split('\n')
  const added = Array.from({ length: 1200 }, (_, i) => {
    const plan = ['basic', 'standard', 'premium'][i % 3]
    return `n${i},${plan},${30 + (i % 7)},${i % 4},${1000 + (i % 3) * 500},no`
  })
  const unknown = Array.from({ length: 10 }, (_, i) => `u${i},basic,${1 + i},9,1000,`)
  writeFileSync(
    later,
    [`${header},memo`, ...[...known, ...added, ...unknown].map((row) => `${row},x`), ''].join('\n'),
  )
  await card.getByRole('checkbox', { name: 'member_id' }).check()
  await place.fill(later)
  // 押した後すぐに離れ, 戻って確かめると, 続きか結果が出る. 戻っただけでは送らない
  const sent = page.waitForRequest((request) => request.url().endsWith('/evaluation-items'))
  await add.click()
  await sent
  await page.goto(`/overview?project=${opened}`)
  await expect(page.getByTestId('overview-next')).toBeVisible(STAGE_SHOWN)
  let resent = 0
  page.on('request', (request) => {
    if (request.url().endsWith('/evaluation-items')) resent += 1
  })
  await page.goto(`/themes/next?project=${opened}`)
  await expect(outcome).toContainText('前に頼んだ行を足せたかが、まだ分かりません。', STAGE_SHOWN)
  await expect(outcome).toContainText(later)
  await measuredValue(page)
  await expect(place).toBeHidden()
  expect(resent).toBe(0)
  await outcome.getByRole('button', { name: 'もう一度確かめる' }).click()
  await expect(outcome).toContainText('評価に 1,200 行を足しました。', { timeout: 120_000 })
  expect(resent).toBe(1)
  const after = before + 1200
  await expect(outcome).toContainText(
    `評価用の行は、${before} 行から ${after.toLocaleString('ja-JP')} 行になりました。`,
  )
  await expect(outcome).toContainText('選んだデータの 2,110 行のうち、910 行は足していません。')
  await expect(outcome.getByRole('listitem').filter({ hasText: '学習に使った行' })).toHaveCount(1)
  await expect(outcome).toContainText('正解の無い行: 10 行')
  await expect(outcome).toContainText('使わなかった列があります: memo')

  // 5. そのまま測り直して, 言い切れる答えになる. 足した回数の限界は, 消せない所に 1 回と出る
  await expect(outcome).toContainText('測り直しました。言い切れるようになりました。', {
    timeout: 60_000,
  })
  await expect(measured).toContainText(`${after.toLocaleString('ja-JP')} 行で測りました。`)
  await expect(measured).toContainText('1 回')
  await expect(place).toHaveCount(0)
  const limit = /結果を見てから、評価用の行を足して測り直すことが、1 回ありました/
  await expect(page.getByRole('list', { name: '必ず残る限界' })).toContainText(limit)
  await page.getByRole('textbox', { name: '分かったこと' }).fill('足して測ると、線に届いた。')
  await page.getByRole('button', { name: '確定する' }).click()

  // 6. 確定した答えにも, 限界が残る
  await expect(page).toHaveURL(/\/themes\/[^/?]+(\?.*)?$/, { timeout: 30_000 })
  const question = page.getByTestId('theme-question')
  await expect(question).toContainText('足して測ると、線に届いた。', STAGE_SHOWN)
  await expect(question).toContainText(limit)
  expect(errors).toEqual([])
})

// 画像のフォルダでも, 同じ画面から足して測り直せることを確かめる. 表との違いは, 「件」で数えることと, 列や読み込みの
// 設定の欄が無いこと
test('言い切れない答えの評価に, 後から集めた画像のフォルダを足して測り直す', async ({ page }) => {
  test.setTimeout(600_000)
  await openProblemStage(page)
  const opened = await openSample(page, '図形の写真の仕分け (自前の学習)', 'shapes')
  const name = await problemName(page, opened)
  await solveShapes(page, opened, name, await exportAndGo(page, name, 'データの分析'), false)
  await page.goto(`/themes/next?project=${opened}`)
  await drawUnsureLine(page)
  const card = page.getByRole('region', { name: 'データを足して測り直す' })
  await expect(card.getByTestId('add-items-needed')).toBeVisible()
  await expect(card).not.toContainText('行')
  await expect(card.getByRole('checkbox')).toHaveCount(0)
  await expect(card.getByRole('button', { name: /読み込みの設定/ })).toHaveCount(0)
  const place = card.getByRole('textbox', { name: '足すデータの場所' })
  await place.fill(`${SAMPLE_DATA}/shapes_later`)
  await card.getByRole('button', { name: 'データを足して測り直す' }).click()
  const outcome = card.getByTestId('add-items-outcome')
  // 40 枚は, 学習か評価に使ったものと同じ名前で中身が違うので, 保存し直したものかもしれないとして足さない
  await expect(outcome).toContainText('評価に 80 件を足しました。', { timeout: 120_000 })
  await expect(outcome).toContainText('選んだデータの 120 件のうち、40 件は足していません。')
  await expect(outcome).toContainText('同じ場所と名前で中身の違うファイルがあります')
  await expect(outcome).toContainText('足したデータも入れて、測り直しました。', { timeout: 60_000 })
  const [, before, after] = /(\d+) 件から (\d+) 件になりました/.exec(await outcome.innerText())!
  expect(Number(after)).toBe(Number(before) + 80)
  await expect(page.getByRole('region', { name: '測った結果' })).toContainText(
    `${after} 件で測りました。`,
  )
})
