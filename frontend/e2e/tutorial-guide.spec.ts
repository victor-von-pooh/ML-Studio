import { expect, test, type Locator, type Page } from '@playwright/test'

import { instantGuide } from './guide.ts'
import { openStudio } from './problems.ts'
import { writeWeather } from './weather.ts'
import { BEFORE_DATA, UMBRELLA_ANSWERS, UMBRELLA_NAME } from '../src/tutorial/answers.ts'
import {
  APPENDIX_GUIDE,
  CHAPTER0_GUIDE,
  CHAPTER1_GUIDE,
  CHAPTER2_GUIDE,
  CHAPTER7_GUIDE,
  detailButton,
  nextChapter,
  nextStepBar,
  problemSelect,
  stageList,
  topBar,
  tutorialPanel,
} from '../src/tutorial/reading.ts'
import { CHAPTER3_GUIDE, CHAPTER3_PARTS, type GuideStep } from '../src/tutorial/script.ts'
import { GUIDE_TRACE } from '../src/tutorial/trace.ts'

/** 画面の要素の矩形 */
type Box = { x: number; y: number; width: number; height: number }

// チュートリアルの画面の案内 (docs/DESIGN.md の 12 の節の「画面の案内」). 3 章の欄の「画面で案内する」で始め
// (最初の手順が流れる), 手順を終えて止まるたびに吹き出しの「次へ」を押し, ファイルを選ぶ所 (使う人の操作) だけで
// 台本の最後まで通し, 付録の答えが問題に入り,
// 2 つの段の学習のプロジェクトが書き出されたことを API で確かめる. ファイルを選ぶ所では吹き出しに「次へ」が
// 無く, 幅 420px の画面で吹き出しが 1 行に畳まれてダイアログの中の押す所を覆わないことも確かめる.
// 自分の問題の画面で案内を始めても, 新しい問題を作り, 元の問題の答えを替えないことも確かめる.
// 画面を操作しない章 (0 章, 1 章, 2 章, 7 章, 付録) も, 欄の「画面で案内する」で始め, 「次へ」だけで最後の
// 吹き出しまで, 欄の手順の見出しの順に進められることを確かめる. 0 章は問題の段階の画面でも通し, 段階の並びと
// 次にすることのバーを光らせることを確かめる. 入れている途中で画面を触る通し以外は, 案内の待ちを 0 にする (instantGuide)

/** 案内の 1 つの手順を待つ上限 (1 つの節の問いを 1 字ずつ入れるので, 既定の 5 秒より長い) */
const STEP_DONE = { timeout: 180_000 }

/**
 * 上部のバーの「チュートリアル」で欄を開き, 「次の章」で 3 章まで進めて案内を始める (今開いている画面のまま.
 * 最初の手順が流れ始める)
 */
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

/** 2 つの矩形が重なるか */
function overlaps(a: Box, b: Box): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

/** 問題の答えの値が付録の答えと合うか (段のつなぎは出力と入れる列, 型と欄の問いは付録にあるキーだけを比べる) */
function sameAnswer(saved: unknown, expected: unknown): boolean {
  if (Array.isArray(expected) && expected.every((item) => typeof item === 'object')) {
    const links = Array.isArray(saved) ? (saved as Record<string, unknown>[]) : []
    return (
      links.length === expected.length &&
      expected.every((item, index) =>
        Object.entries(item as Record<string, unknown>).every(
          ([key, value]) => String(links[index]?.[key]) === String(value),
        ),
      )
    )
  }
  if (expected !== null && typeof expected === 'object' && !Array.isArray(expected)) {
    const own = (saved ?? {}) as Record<string, unknown>
    return Object.entries(expected).every(([key, value]) => String(own[key]) === String(value))
  }
  if (typeof expected === 'number') return Number(saved) === expected
  return JSON.stringify(saved) === JSON.stringify(expected)
}

/** ファイルを選ぶダイアログを開き, 選ぶのを使う人に任せる手順か */
function picks(index: number): boolean {
  return CHAPTER3_GUIDE[index]!.lines.includes('ファイルを選ぶダイアログが開きます。')
}

/** 手順 index を終えて止まり, 吹き出しの「次へ」が押せるようになるのを待つ */
async function waitReady(bubble: Locator, index: number, total: number): Promise<void> {
  await expect(bubble).toContainText(`${index + 1} / ${total}`, STEP_DONE)
  await expect(bubble.getByRole('button', { name: '次へ' })).toBeEnabled(STEP_DONE)
  await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
}

/**
 * 狭い画面で, ファイルを選ぶダイアログの中の吹き出しが畳んだ 1 行になり, 使う人が押す所 (パスの欄,
 * 「移動」, フォルダの一覧, 「選ぶ」) を覆わず, 「文を読む」で開いて「畳む」で戻せることを確かめる
 */
async function checkNarrow(page: Page, picker: Locator): Promise<void> {
  const bubble = page.getByRole('region', { name: '画面の案内' })
  // 待つ間の文は短いので, 高さに余裕があるとダイアログの外に開いた形で入る. 入らなくなる高さまで縮める
  for (const height of [800, 640, 520]) {
    await page.setViewportSize({ width: 420, height })
    await page.waitForTimeout(300)
    if ((await bubble.getAttribute('data-compact')) !== null) break
  }
  await expect(bubble).toHaveAttribute('data-compact', '')
  const place = (await bubble.boundingBox())!
  expect(place.height).toBeLessThanOrEqual(60)
  for (const target of [
    picker.getByLabel('パス'),
    picker.getByRole('button', { name: '移動' }),
    picker.getByRole('list', { name: 'フォルダの中身' }),
    picker.getByRole('button', { name: '選ぶ', exact: true }),
  ]) {
    await target.scrollIntoViewIfNeeded()
    const box = (await target.boundingBox())!
    expect(
      overlaps(place, box),
      `吹き出し ${JSON.stringify(place)} が ${JSON.stringify(box)} を覆う`,
    ).toBe(false)
  }
  await snap(page, 'narrow-folded')
  await bubble.getByRole('button', { name: '文を読む' }).click()
  await expect(bubble).not.toHaveAttribute('data-compact', '')
  await expect(bubble).toContainText('「選ぶ」を押すと、案内が続きます。')
  await snap(page, 'narrow-open')
  await bubble.getByRole('button', { name: '畳む' }).click()
  await expect(bubble).toHaveAttribute('data-compact', '')
  await page.setViewportSize({ width: 1600, height: 900 })
}

/**
 * ファイルを選ぶのを待つ間に, 使う人がダイアログを閉じて別の節 (1 の節) を開いても, 案内は選んだとは取らずに
 * 同じ手順で待ち続けることを確かめる. その後 5 の節へ戻り, 光っている「データを入れる」でダイアログを開き直す
 */
async function wanderWhilePicking(page: Page, picker: Locator, place: string): Promise<void> {
  const bubble = page.getByRole('region', { name: '画面の案内' })
  await picker.getByRole('button', { name: '閉じる', exact: true }).click()
  await expect(picker).toBeHidden()
  const sections = page.getByRole('navigation', { name: '問いの節' })
  await sections.getByRole('button', { name: /^1(?!\d)/ }).click()
  await expect(page.getByRole('heading', { level: 2, name: /^1\. / })).toBeVisible()
  // 案内が先へ進んでいないことを, 少し置いてから見る
  await page.waitForTimeout(1500)
  await expect(bubble).toContainText(place)
  await expect(bubble).toContainText('「選ぶ」を押すと、案内が続きます。')
  await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
  await sections.getByRole('button', { name: /^5(?!\d)/ }).click()
  await page.getByRole('button', { name: 'データを入れる' }).first().click()
  await expect(picker).toBeVisible()
}

/**
 * 欄の手順の見出しで, 案内が今指している行 (panelStep. 0 から) に今の印が付き, 最初の行が済みになっているか
 * (どの行も指していない手順では見ない). outline (0 章) では, 見出しが後の章でする作業の紹介なので, どの行も
 * 済みにならないかを見る
 */
async function expectPanelMark(
  page: Page,
  panelStep: number | null,
  outline = false,
): Promise<void> {
  if (panelStep === null) return
  const rows = page
    .getByTestId('tutorial-panel')
    .getByRole('list', { name: '手順', exact: true })
    .getByRole('listitem')
  await expect(rows.nth(panelStep)).toHaveAttribute('aria-current', 'step')
  if (outline) await expect(rows.filter({ hasText: '(済み)' })).toHaveCount(0)
  else if (panelStep > 0) await expect(rows.first()).toContainText('(済み)')
}

/** 画面の写真を撮る (写真の置き場所 E2E_SHOTS を渡したときだけ. 画面を目で確かめるため) */
async function snap(page: Page, name: string): Promise<void> {
  const dir = process.env.E2E_SHOTS
  if (dir) await page.screenshot({ path: `${dir}/${name}.png` })
}

test('チュートリアルの画面の案内で「次へ」とファイルを選ぶ所だけで 3 章の最後まで通せる', async ({
  page,
}) => {
  test.setTimeout(900_000)
  const file = writeWeather()
  await instantGuide(page)
  await openStudio(page)
  const bubble = page.getByRole('region', { name: '画面の案内' })
  await startGuide(page)
  const total = CHAPTER3_GUIDE.length
  let narrow = false
  let made = ''

  // 手順を終えて止まるたびに「次へ」で次の手順を流す. ファイルを選ぶ手順では, 使う人としてファイルを選ぶ
  for (let index = 0; index < total; index++) {
    if (index > 0) await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    if (picks(index)) {
      const picker = page.getByRole('dialog', { name: /^手元のデータを選ぶ/ })
      await expect(picker).toBeVisible(STEP_DONE)
      // 選ぶのは使う人なので, 吹き出しに「次へ」を出さずに待つ
      const inPicker = picker.getByRole('region', { name: '画面の案内' })
      await expect(inPicker).toContainText('「選ぶ」を押すと、案内が続きます。')
      await expect(inPicker.getByRole('button', { name: '次へ' })).toHaveCount(0)
      await expect(page.getByTestId('tutorial-spotlight')).toBeVisible()
      if (!narrow) {
        narrow = true
        await snap(page, 'pick')
        await checkNarrow(page, picker)
        await wanderWhilePicking(page, picker, `${index + 1} / ${total}`)
      }
      await picker.getByLabel('パス').fill(file)
      await picker.getByRole('button', { name: '移動' }).click()
      await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
    }
    if (index === total - 1) break
    await waitReady(bubble, index, total)
    await expectPanelMark(page, CHAPTER3_GUIDE[index]!.panelStep)
    // 問題を作る手順の後に, 案内が作った問題を覚える (他の通しが同じ名前の問題を作るため, 名前では探さない).
    // 「作る」を押して終えたので, 「次へ」を待つ間は次の手順で入れる 1 の節の最初の問いを光らせ, 吹き出しも
    // その近くに出す
    if (index === 0) {
      made = problemId(page)
      await expectAhead(page, bubble)
    }
    // 9 の節に答えて終えた後は, 9 の節で最後に押した所でなく, 次の手順で最初に押す節の一覧の 5 の節を光らせる
    if (CHAPTER3_GUIDE[index + 1]!.lines[0] === '5 の節を開きます。')
      await spotlightAround(
        page,
        page.getByRole('navigation', { name: '問いの節' }).getByRole('button', { name: /^5\b/ }),
      )
    // ファイルを選ぶ区切りと読み方を決める区切りは同じ手順にあるので, 「次へ」を待つ間は読み方を決めるダイアログが
    // 閉じていて, 最後に押す「この読み方で読む」は光らない. 1 段目のデータを入れた後は, 次の手順で最初に押す
    // 「調整する」(欄が開いていれば, 最初に入れる「足す段の名前」) を光らせる
    if (picks(index)) {
      await expect(page.getByRole('dialog', { name: /^読み方を決める/ })).toHaveCount(0)
      if (CHAPTER3_GUIDE[index + 1]!.lines.includes('「段を足す」を押します。')) {
        const name = page.getByRole('textbox', { name: '足す段の名前' })
        const fold = page.getByRole('button', { name: /^調整する/ }).first()
        await spotlightAround(page, (await name.count()) > 0 ? name : fold)
      }
    }
    if (picks(index) && narrow) await snap(page, `after-pick-${index}`)
  }

  // 最後の手順は, 2 つの段を書き出してデータの分析の段階へ移った所で, 最後の文を出し, 「次へ」を出さずに止まる
  await expect(page).toHaveURL(/\/data[/?]/)
  await expect(bubble.getByRole('button', { name: '案内を閉じる' })).toBeVisible(STEP_DONE)
  await expect(bubble).toContainText(CHAPTER3_GUIDE[total - 1]!.lines.at(-1)!)
  await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)
  await snap(page, 'done')

  // 付録の答えが問題に入り, 2 つの段の学習のプロジェクトが書き出された
  const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(made)}`)
  expect(response.ok()).toBe(true)
  const problem = (await response.json()) as {
    name: string
    questions: { id: string; value: unknown }[]
    parts: { name: string; project: unknown }[]
  }
  expect(problem.name.startsWith(UMBRELLA_NAME)).toBe(true)
  for (const [key, value] of UMBRELLA_ANSWERS) {
    const question = problem.questions.find((item) => item.id === key)
    expect
      .soft(
        sameAnswer(question?.value, value),
        `問い ${key} の答え ${JSON.stringify(question?.value)}`,
      )
      .toBe(true)
  }
  expect(problem.parts).toHaveLength(2)
  for (const part of problem.parts)
    expect(part.project, `段 ${part.name} の学習のプロジェクト`).not.toBeNull()

  // 「案内を閉じる」で吹き出しを消しても, 欄は残る
  await bubble.getByRole('button', { name: '案内を閉じる' }).click()
  await expect(bubble).toHaveCount(0)
  await expect(page.getByTestId('tutorial-panel')).toBeAttached()
})

test('アプリが入れている途中で画面を触ると止まり, 続きを任せると止まった区切りから続けて, 前の区切りを語り直さない', async ({
  page,
}) => {
  // 本当の速さ (カーソルの移動と押す前後の間が 3 秒ずつ) で流すので, 長めに取る
  test.setTimeout(900_000)
  // 案内の動きの記録を残す (続けた後に出した文を見るため)
  await page.addInitScript(`window[${JSON.stringify(GUIDE_TRACE)}] = []`)
  await openStudio(page)
  const bubble = await startGuide(page)
  const total = CHAPTER3_GUIDE.length
  // 問題を作る手順を流す (本当の速さのまま)
  await waitReady(bubble, 0, total)
  // 案内が動かすカーソルを出している
  await expect(page.getByTestId('tutorial-cursor')).toBeAttached()
  const resume = bubble.getByRole('button', { name: '続きを任せる' })
  // 段階の画面の左の余白を押して止める. 押す先の要素を待たないよう, 位置で押す (画面は答えるたびに描き
  // 直されるため). 止めるのはアプリが操作している間 (カーソルを動かす, 入れる, 押す間) だけなので, 文を
  // 出して待つ間に当たったら押し直す
  const touch = async () => {
    await expect(async () => {
      await page.mouse.click(8, 400)
      await expect(resume).toBeVisible({ timeout: 300 })
    }).toPass({ timeout: 60_000 })
    await expect(bubble).toContainText(`2 / ${total}`)
  }
  const id = () => problemId(page)
  /** 問い keys の保存した答え */
  const answers = async (keys: string[]) => {
    const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id())}`)
    const problem = (await response.json()) as { questions: { id: string; value: unknown }[] }
    return keys.map((key) => problem.questions.find((item) => item.id === key)?.value ?? null)
  }
  const expected = (keys: string[]) =>
    keys.map((key) => BEFORE_DATA.find(([item]) => item === key)?.[1])

  // 1 の節 (1〜4 の節に答える手順の 1 つ目の区切り) の問いを入れている途中で止め, 続きを任せると,
  // 1 の節を最後まで入れる
  await bubble.getByRole('button', { name: '次へ' }).click()
  await expect(page.locator('[id="q-issue.pain"]')).not.toHaveValue('', STEP_DONE)
  await touch()
  await resume.click()
  const first = ['issue.owner', 'issue.pain', 'issue.current']
  await expect
    .poll(() => answers(first), { timeout: 300_000, intervals: [2_000] })
    .toEqual(expected(first))

  // 3 の節 (3 つ目の区切り) の途中で止めて続きを任せると, 3 の節の最初の文から出し, 1 の節と 2 の節へ
  // 戻らずに, 4 の節まで入れて止まる
  const [, , third] = CHAPTER3_PARTS[1]!
  await expect(bubble).toContainText(third!.lines[0]!, STEP_DONE)
  await touch()
  const mark = await page.evaluate(
    (key) => ((window as unknown as Record<string, unknown[]>)[key] ?? []).length,
    GUIDE_TRACE,
  )
  await resume.click()
  await expect(bubble).toContainText(third!.lines[0]!)
  await waitReady(bubble, 1, total)
  const after = await page.evaluate(
    ([key, from]) =>
      ((window as unknown as Record<string, { kind: string; text?: string }[]>)[key] ?? [])
        .slice(from)
        .filter((entry) => entry.kind === 'step' || entry.kind === 'line')
        .map((entry) => entry.text ?? ''),
    [GUIDE_TRACE, mark] as const,
  )
  const earlier = CHAPTER3_PARTS[1]!.slice(0, 2).flatMap((part) => part.lines)
  expect(after[0]).toBe(third!.lines[0])
  expect(after.filter((text) => earlier.includes(text))).toEqual([])
  const later = ['issue.kpi.unit', 'action.what', 'action.who', 'action.when']
  expect(await answers(later)).toEqual(expected(later))
  // 続けた区切りの答え (3 の節の要因と打ち手) も入っている
  const [decomposition] = await answers(['decomposition'])
  expect(sameAnswer(decomposition, expected(['decomposition'])[0])).toBe(true)
  await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
  await bubble.getByRole('button', { name: '案内をやめる' }).click()
  await expect(page.getByRole('region', { name: '画面の案内' })).toHaveCount(0)
})

test('自分の問題の画面で案内を始めても, 新しい問題を作り, 開いていた問題には答えを入れない', async ({
  page,
}) => {
  test.setTimeout(180_000)
  await instantGuide(page)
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

  // 問題を作る手順と, 1〜4 の節に答える手順を流す
  await waitReady(bubble, 0, total)
  await bubble.getByRole('button', { name: '次へ' }).click()
  await waitReady(bubble, 1, total)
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

/** 画面を操作しない章の, 欄の位置と台本 */
const READING_CHAPTERS: readonly (readonly [string, readonly GuideStep[]])[] = [
  ['0 / 7', CHAPTER0_GUIDE],
  ['1 / 7', CHAPTER1_GUIDE],
  ['2 / 7', CHAPTER2_GUIDE],
  ['7 / 7', CHAPTER7_GUIDE],
  ['付録', APPENDIX_GUIDE],
]

/** 欄の位置の並び (「前の章」「次の章」でどちらへ進むかを決めるため) */
const POSITIONS = ['0 / 7', '1 / 7', '2 / 7', '3 / 7', '4 / 7', '5 / 7', '6 / 7', '7 / 7', '付録']

/** 欄を開き (開いていなければ), 「前の章」「次の章」で位置 position の章へ移る */
async function openChapter(page: Page, position: string): Promise<Locator> {
  const panel = page.getByTestId('tutorial-panel')
  if ((await panel.count()) === 0)
    await page.getByRole('button', { name: 'チュートリアル', exact: true }).click()
  const want = POSITIONS.indexOf(position)
  for (;;) {
    const now = POSITIONS.indexOf(await panel.getByTestId('tutorial-position').innerText())
    if (now === want) return panel
    await panel.getByRole('button', { name: now < want ? '次の章' : '前の章' }).click()
  }
}

/**
 * 押して終えた手順の後に「次へ」を待つ間, 次の手順で最初に入れる問い (画面の「次に答える問い」) を光らせ,
 * 吹き出しがその欄を覆わずに近くにあるか
 */
async function expectAhead(page: Page, bubble: Locator): Promise<void> {
  const mark = page.locator('p[id^="n-"]', { hasText: /^\s*次に答える問い\s*$/ }).first()
  const id = (await mark.getAttribute('id'))!.slice(2)
  const field = page.locator(`[id="q-${id}"]`)
  await spotlightAround(page, field)
  const place = (await bubble.boundingBox())!
  const box = (await field.boundingBox())!
  expect(overlaps(place, box), `吹き出し ${JSON.stringify(place)} が次に入れる欄を覆う`).toBe(false)
  // 近く: 吹き出しの上の端が, 欄の上の端から 200px の内にある
  expect(Math.abs(place.y - box.y), `吹き出し ${JSON.stringify(place)} が欄から遠い`).toBeLessThan(
    200,
  )
}

/** 光らせる枠が locator の要素を囲んでいるか */
async function spotlightAround(page: Page, target: Locator): Promise<void> {
  const ring = page.getByTestId('tutorial-spotlight')
  await expect(ring, '光らせる枠が出ていません').toBeVisible()
  // 枠は毎フレーム位置を読み直すので, 少し置いてから測る
  await page.waitForTimeout(300)
  const outer = (await ring.boundingBox())!
  const inner = (await target.boundingBox())!
  const inside =
    outer.x <= inner.x + 1 &&
    outer.y <= inner.y + 1 &&
    outer.x + outer.width >= inner.x + inner.width - 1 &&
    outer.y + outer.height >= inner.y + inner.height - 1
  expect(
    inside,
    `光らせる枠 ${JSON.stringify(outer)} が ${JSON.stringify(inner)} を囲んでいません`,
  ).toBe(true)
}

/**
 * 位置 position の章の「画面で案内する」で始め (最初の手順が流れる), 「次へ」だけで最後の吹き出しまで進める. 手順ごとに shot で
 * 写真を撮る (写真の名前の頭). 最後の吹き出しに「次へ」が無く, 「案内を閉じる」で閉じられることを確かめる
 */
async function readChapter(
  page: Page,
  position: string,
  steps: readonly GuideStep[],
  shot: string,
  onStep?: (index: number) => Promise<void>,
): Promise<void> {
  const panel = await openChapter(page, position)
  // 案内の注意は, 「この章の説明を読む」で開いたときだけ出す (開いたかは章を替えても残る)
  const detail = panel.getByRole('button', { name: 'この章の説明を読む' })
  if ((await detail.getAttribute('aria-expanded')) !== 'true') await detail.click()
  await expect(panel.getByTestId('tutorial-detail')).toContainText('アプリは画面に何も入れず')
  await panel.getByRole('button', { name: '画面で案内する' }).click()
  await expect(panel.getByTestId('tutorial-detail')).toContainText(
    '見出しごとに止まるので、吹き出しの「次へ」で次の見出しへ進みます。',
  )
  const bubble = page.getByRole('region', { name: '画面の案内' })
  const total = steps.length
  for (let index = 0; index < total; index++) {
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    await expect(bubble).toContainText(steps[index]!.lines.at(-1)!)
    await expectPanelMark(page, steps[index]!.panelStep, steps === CHAPTER0_GUIDE)
    await onStep?.(index)
    await snap(page, `${shot}-${index + 1}`)
    if (index === total - 1) break
    await bubble.getByRole('button', { name: '次へ' }).click()
  }
  await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)
  await bubble.getByRole('button', { name: '案内を閉じる' }).click()
  await expect(bubble).toHaveCount(0)
}

test('画面を操作しない章 (0 章, 1 章, 2 章, 7 章, 付録) を「次へ」だけで最後の吹き出しまで進められる', async ({
  page,
}) => {
  test.setTimeout(180_000)
  await instantGuide(page)
  await openStudio(page)
  const bubble = page.getByRole('region', { name: '画面の案内' })
  for (const [position, steps] of READING_CHAPTERS) {
    const shot = position === '付録' ? 'appendix' : `ch${position.split(' ')[0]}-home`
    await readChapter(page, position, steps, shot, async (index) => {
      // 1 章は最後の手順の前まで光らせる所が無く, 吹き出しを画面の真ん中に出す
      if (position === '1 / 7' && index < steps.length - 1) {
        await expect(page.getByTestId('tutorial-spotlight')).toHaveCount(0)
        const box = (await bubble.boundingBox())!
        expect(Math.abs(box.y + box.height / 2 - 450)).toBeLessThan(60)
      }
      // 最後の手順は欄の「次の章」を光らせる (付録は次の章が無いので光らせない)
      if (index === steps.length - 1 && position !== '付録')
        await spotlightAround(
          page,
          page.getByTestId('tutorial-panel').getByRole('button', { name: '次の章' }),
        )
      // 付録の見出しの手順は, 開いた説明の中の, その見出しの答えを光らせて止まる
      if (position === '付録' && index < steps.length - 1)
        await spotlightAround(
          page,
          page.locator('#tutorial-detail ol[aria-label="手順の全文"] > li').nth(index),
        )
    })
  }
})

test('0 章の案内は問題の段階の画面で段階の並びと次にすることのバーを光らせる', async ({ page }) => {
  test.setTimeout(120_000)
  await instantGuide(page)
  await openStudio(page)
  const created = await page.request.post('/api/problem/problems', { data: { name: '0 章の画面' } })
  expect(created.status()).toBe(201)
  const { id } = (await created.json()) as { id: string }
  await page.goto(`/problem/problems/${encodeURIComponent(id)}?project=${encodeURIComponent(id)}`)
  await expect(page.locator('[id="q-issue.owner"]')).toBeVisible({ timeout: 20_000 })
  // 手順を終えて「次へ」を待つ間は, 手順の最後の文の所を光らせる (問題の設定の見出しは段階の並び, 次にすることの
  // バーの見出しはバーの文で終える)
  const panel = page.getByTestId('tutorial-panel')
  const places = new Map<(doc: Document) => Element | null, Locator>([
    [topBar, page.locator('header', { has: page.locator('#studio-project') })],
    [problemSelect, page.getByRole('combobox', { name: '問題', exact: true })],
    [stageList, page.getByRole('navigation', { name: '段階' })],
    [nextStepBar, page.getByRole('region', { name: '次にすること' })],
    [tutorialPanel, panel],
    [detailButton, panel.getByRole('button', { name: 'この章の説明を読む' })],
    [nextChapter, panel.getByRole('button', { name: '次の章' })],
  ])
  const lit = new Set<(doc: Document) => Element | null>()
  await readChapter(page, '0 / 7', CHAPTER0_GUIDE, 'ch0-stage', async (index) => {
    const last = CHAPTER0_GUIDE[index]!.lineTargets!.at(-1)!
    const target = places.get(last)
    if (target === undefined) return
    await spotlightAround(page, target)
    lit.add(last)
  })
  expect(lit.has(stageList) && lit.has(nextStepBar)).toBe(true)
})
