import { expect, test, type Locator, type Page } from '@playwright/test'

import { openStudio } from './problems.ts'
import { BEFORE_DATA, UMBRELLA_NAME } from '../src/tutorial/answers.ts'
import { CHAPTER3_GUIDE } from '../src/tutorial/script.ts'

// チュートリアルの画面の案内 (docs/DESIGN.md の 12 の節の「画面の案内」). 3 章の欄の「画面で案内する」で始め,
// 吹き出しの「次へ」だけを押して台本の最後まで通し, 付録の答えが問題に入ったことを API で確かめる.
// ファイルを選ぶダイアログが開いた所で, 最後の手順の吹き出しに「次へ」が無く, ダイアログの枠に重ならずに出て,
// 「案内を閉じる」が押せることも確かめる. 自分の問題の画面で案内を始めても, 新しい問題を作り, 元の問題の
// 答えを替えないことも確かめる

/** 案内の 1 つの手順を待つ上限 (1 つの節の問いを 1 字ずつ入れるので, 既定の 5 秒より長い) */
const STEP_DONE = { timeout: 90_000 }

/** 上部のバーの「チュートリアル」で欄を開き, 「次の章」で 3 章まで進めて案内を始める (今開いている画面のまま) */
async function startGuide(page: Page): Promise<Locator> {
  await page.getByRole('button', { name: 'チュートリアル', exact: true }).click()
  const panel = page.getByTestId('tutorial-panel')
  while ((await panel.getByTestId('tutorial-position').innerText()) !== '3 / 7')
    await panel.getByRole('button', { name: '次の章' }).click()
  await panel.getByRole('button', { name: '画面で案内する' }).click()
  const bubble = page.getByRole('region', { name: '画面の案内' })
  await expect(bubble).toContainText(`1 / ${CHAPTER3_GUIDE.length}`)
  return bubble
}

/** 開いた問題の識別子 (問題の画面の URL から) */
function problemId(page: Page): string {
  const match = /\/problem\/problems\/([^/?]+)/.exec(page.url())
  expect(match, `問題の画面が開いていません: ${page.url()}`).not.toBeNull()
  return decodeURIComponent(match![1]!)
}

test('チュートリアルの画面の案内で「次へ」だけを押して 3 章の前半を通せる', async ({ page }) => {
  test.setTimeout(300_000)
  await openStudio(page)
  const bubble = await startGuide(page)
  const total = CHAPTER3_GUIDE.length

  // 最後の手順の前までは, 光らせる所と吹き出しが一番外に出る. 「次へ」で手順を進め, 次の手順の文を待つ
  for (let index = 0; index < total - 1; index++) {
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    await expect(bubble).toContainText(CHAPTER3_GUIDE[index]!.text)
    await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 2} / ${total}`, STEP_DONE)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
  }

  // 最後の手順は, 開いたファイルを選ぶダイアログの中に描き, 吹き出しはダイアログの枠の外に置く
  // (ダイアログの中のボタンと一覧を隠さないため). 「次へ」は出さず, 「案内を閉じる」だけを出す
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  const inDialog = dialog.getByRole('region', { name: '画面の案内' })
  await expect(inDialog).toContainText(CHAPTER3_GUIDE[total - 1]!.text)
  await expect(page.getByTestId('tutorial-spotlight')).toBeVisible()
  await expect(inDialog.getByRole('button', { name: '次へ' })).toHaveCount(0)
  const frame = (await dialog.boundingBox())!
  const place = (await inDialog.boundingBox())!
  const apart =
    place.y >= frame.y + frame.height - 1 ||
    place.y + place.height <= frame.y + 1 ||
    place.x >= frame.x + frame.width - 1 ||
    place.x + place.width <= frame.x + 1
  expect(
    apart,
    `吹き出し ${JSON.stringify(place)} がダイアログ ${JSON.stringify(frame)} に重なる`,
  ).toBe(true)

  // 付録の答えが問題に入った (型で入る答えも含めて, 「何を出させますか」まで)
  const id = problemId(page)
  const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
  expect(response.ok()).toBe(true)
  const problem = (await response.json()) as {
    name: string
    questions: { id: string; value: unknown }[]
  }
  expect(problem.name.startsWith(UMBRELLA_NAME)).toBe(true)
  for (const [key, value] of BEFORE_DATA) {
    const question = problem.questions.find((item) => item.id === key)
    expect(question?.value, `問い ${key} の答え`).toEqual(value)
  }

  // 「案内を閉じる」で吹き出しを消しても, 欄は残る
  await inDialog.getByRole('button', { name: '案内を閉じる' }).click()
  await expect(page.getByRole('region', { name: '画面の案内' })).toHaveCount(0)
  await expect(page.getByTestId('tutorial-panel')).toBeVisible()
})

test('アプリが入れている途中で画面を触ると止まり, 続きを任せると最後まで入れる', async ({
  page,
}) => {
  test.setTimeout(180_000)
  await openStudio(page)
  const bubble = await startGuide(page)
  const total = CHAPTER3_GUIDE.length
  // 問題を作るまでの 2 つの手順は「次へ」で進める
  for (const index of [1, 2]) {
    await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`, STEP_DONE)
  }

  // 1 の節の問いを入れている途中 (2 つ目の問いを入れ始めた所) で, 段階の画面の左の余白を押す.
  // 押す先の要素を待たないよう, 位置で押す (画面は答えるたびに描き直されるため)
  await bubble.getByRole('button', { name: '次へ' }).click()
  await expect(page.locator('[id="q-issue.pain"]')).not.toHaveValue('', STEP_DONE)
  await page.mouse.click(8, 400)
  await expect(bubble.getByRole('button', { name: '続きを任せる' })).toBeVisible()
  await expect(bubble).toContainText(`3 / ${total}`)

  // 続きを任せると, 同じ手順をやり直し, 1 の節を最後まで入れる
  await bubble.getByRole('button', { name: '続きを任せる' }).click()
  await expect(bubble).toContainText(`4 / ${total}`, STEP_DONE)
  const id = problemId(page)
  const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
  const problem = (await response.json()) as { questions: { id: string; value: unknown }[] }
  for (const key of ['issue.owner', 'issue.pain', 'issue.current'])
    expect(problem.questions.find((item) => item.id === key)?.value, `問い ${key} の答え`).toEqual(
      BEFORE_DATA.find(([item]) => item === key)?.[1],
    )
  await bubble.getByRole('button', { name: '案内をやめる' }).click()
  await expect(page.getByRole('region', { name: '画面の案内' })).toHaveCount(0)
})

test('自分の問題の画面で案内を始めても, 新しい問題を作り, 開いていた問題には答えを入れない', async ({
  page,
}) => {
  test.setTimeout(180_000)
  await openStudio(page)
  const created = await page.request.post('/api/problem/problems', { data: { name: '自分の問題' } })
  expect(created.status()).toBe(201)
  const { id: mine } = (await created.json()) as { id: string }
  await page.goto(
    `/problem/problems/${encodeURIComponent(mine)}?project=${encodeURIComponent(mine)}`,
  )
  await expect(page.locator('[id="q-issue.owner"]')).toBeVisible({ timeout: 20_000 })
  const bubble = await startGuide(page)
  const total = CHAPTER3_GUIDE.length

  // 問題を作る 2 つの手順と, 1 の節に答える手順を進める
  for (const index of [1, 2, 3]) {
    await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`, STEP_DONE)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
  }
  // 答えは案内が作った新しい問題に入り, 開いていた問題は答えが空のまま
  const made = problemId(page)
  expect(made).not.toBe(mine)
  const answered = async (id: string) => {
    const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
    expect(response.ok()).toBe(true)
    const problem = (await response.json()) as { questions: { id: string; value: unknown }[] }
    return problem.questions.find((item) => item.id === 'issue.owner')?.value ?? null
  }
  expect(await answered(made)).toEqual(BEFORE_DATA.find(([key]) => key === 'issue.owner')?.[1])
  expect(await answered(mine)).toBeNull()
  await bubble.getByRole('button', { name: '案内をやめる' }).click()
})
