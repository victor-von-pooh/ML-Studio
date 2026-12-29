import { rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Locator, type Page } from '@playwright/test'

import { instantGuide } from './guide.ts'
import { openStudio, placeTrainingPython, register } from './problems.ts'
import { writeWeather } from './weather.ts'
import { TRIAL_MISS_COST, umbrellaAnswer } from '../src/tutorial/answers.ts'
import {
  CHAPTER3_GUIDE,
  CHAPTER4_GUIDE,
  CHAPTER5_GUIDE,
  CHAPTER6_GUIDE,
  HELD_TEXTS,
  PROCEED_TEXTS,
  guideText,
  OVERWRITE_DATASET_TEXTS,
  OVERWRITE_MODEL_TEXTS,
  PICK_SOURCE_TEXTS,
  TRAINING_TEXTS,
} from '../src/tutorial/script.ts'

// チュートリアルの画面の案内で, 4 章 (分析から学習まで) と 5 章
// (推論と結論) を通す. 3 章の案内で傘の課題の問題を作って 2 つの段を書き出した後, 欄の「次の章」で 4 章へ進み,
// 「画面で案内する」(最初の手順が流れる) と, 手順を終えて止まるたびに押す吹き出しの「次へ」だけで 2 つの段の学習と判定を読む所まで進め, 2 つの段に学習の判定が
// 出たことを API で確認する. 続けて「次の章」で 5 章へ進み, 「次へ」と推論するデータを選ぶ所だけで結論と理由を
// 読む所まで進め, 推論の結果ができたことを API で確認する. 5 章は学習の済んだ問題が要るので, 4 章の続きとして
// 同じ通しに置く (別の通しにすると 3 章と 4 章をもう一度通すことになるため). 6 章 (前提と条件を変える) も 5 章の
// 結果の画面から始まるので, 同じ通しの続きで「次へ」と使う人が決める所だけで, 損の比を動かして戻し, 傘の決め方を
// 5 mm にして 2 段目を作り直し, 2 つの結果を比べの画面に並べる. 学習を含むので journey の project で
// 流す. 学習は journey.spec.ts と同じく, 学習の環境に ML-Studio の Python を使い, エポック数を 1 にする.
// 4 章は学習・評価の段階へ移ってから学習を開始するまでを 1 つの手順で流すので, 4 章を始める前に, 既定で使う
// 差分で 1 にする. 6 章も 2 段目を書き出し直してから学習を開始するまでを 1 つの手順で流すので, 書き出し直して
// データの分析の段階へ移ったら, 同じ差分で 1 にし直す. 案内の待ち (文を出しておく時間, カーソルの動き, 1 字ずつ
// 入れる間, 押す前後の間) は 0 にする

/** 案内の 1 つの手順を待つ上限 (1 つの節の問いを 1 字ずつ入れるので, 既定の 5 秒より長い) */
const STEP_DONE = { timeout: 180_000 }
/** 学習が終わるのを待つ上限 (環境は ML-Studio の Python を使うので作らない) */
const TRAINED = { timeout: 300_000 }

/**
 * 画面の写真を撮る (写真の置き場所 E2E_SHOTS を渡したときだけ. 画面を目で確認するため). 光らせる所へ
 * なめらかにスクロールしている途中を撮らないよう, 少し置いてから撮る
 */
async function snap(page: Page, name: string): Promise<void> {
  const dir = process.env.E2E_SHOTS
  if (!dir) return
  await page.waitForTimeout(1_000)
  await page.screenshot({ path: `${dir}/${name}.png` })
}

/**
 * 手順を終えて止まったことを表す吹き出しのボタン (押せる「次へ」か, 最後の手順を終えた後の「案内を閉じる」).
 * 手順を流している間の「次へ」は押せない
 */
function stepDone(bubble: Locator): Locator {
  return bubble
    .getByRole('button', { name: /^(次へ|案内を閉じる)$/ })
    .and(bubble.locator('button:enabled'))
}

/** 欄の「次の章」で位置 position の章まで進めて, 「画面で案内する」で案内を始める (最初の手順が流れる) */
async function startGuide(page: Page, position: string, total: number): Promise<Locator> {
  const panel = page.getByTestId('tutorial-panel')
  if ((await panel.count()) === 0)
    await page.getByRole('button', { name: 'チュートリアル', exact: true }).click()
  while ((await panel.getByTestId('tutorial-position').innerText()) !== position)
    await panel.getByRole('button', { name: '次の章' }).click()
  await panel.getByRole('button', { name: '画面で案内する' }).click()
  const bubble = page.getByRole('region', { name: '画面の案内' })
  await expect(bubble).toContainText(`1 / ${total}`)
  return bubble
}

/** 3 章の案内を, 「次へ」とファイルを選ぶ所だけで最後まで進める. 作った問題の識別子を返す */
async function runChapter3(page: Page, file: string): Promise<string> {
  const total = CHAPTER3_GUIDE.length
  const bubble = await startGuide(page, '3 / 7', total)
  let made = ''
  for (let index = 0; index < total; index++) {
    if (index > 0) await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    if (CHAPTER3_GUIDE[index]!.lines.includes('ファイルを選ぶダイアログが開きます。')) {
      const picker = page.getByRole('dialog', { name: /^手元のデータを選ぶ/ })
      await expect(picker).toBeVisible(STEP_DONE)
      await picker.getByLabel('パス').fill(file)
      await picker.getByRole('button', { name: '移動' }).click()
      await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
    }
    // 前の通し (同じ ML-Studio の他の e2e) が同じ名前の問題を書き出していると, 書き出す場所に前の
    // ファイルがあり, 案内は「上書きする」のチェックを使う人に任せて待つ. 使う人としてチェックを入れる
    const next = stepDone(bubble)
    const overwrite = bubble.getByText(/入れると、案内がもう一度書き出します。/)
    await expect(next.or(overwrite)).toBeVisible(STEP_DONE)
    if (await overwrite.isVisible())
      await page
        .getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
        .getByRole('checkbox', { name: /を上書きする$/ })
        .check()
    await expect(next).toBeVisible(STEP_DONE)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
    if (index === 0) made = new URL(page.url()).pathname.split('/').pop()!
  }
  await expect(page).toHaveURL(/\/data[/?]/)
  return decodeURIComponent(made)
}

/** 上書きするかを使う人に任せて待つ間の, 吹き出しの最後の文 (書き出す所とモデルの定義を保存する所) */
const OVERWRITE_DATASET = OVERWRITE_DATASET_TEXTS.at(-1)!
const OVERWRITE_MODEL = OVERWRITE_MODEL_TEXTS.at(-1)!

/** ある間は学習を始めないファイル */
const HOLD = path.resolve(import.meta.dirname, '.work', 'hold-training')

// 途中で落ちても, 待っている学習を残さない (残ると, 同時に動かせる数に入り, 後のテストの学習を始められない)
test.afterEach(() => rmSync(HOLD, { force: true }))

/**
 * 3 章で書き出した段ごとの学習のプロジェクトに, 学習の環境として ML-Studio の Python を置き, 既定で使う差分
 * (configs/experiment/train.yaml) でエポック数を 1 にする. 4 章の案内は学習・評価の段階へ移ってから学習を開始
 * するまでを 1 つの手順で流し, 使う人が欄を書き替える間が無いため. 学習を起動する画面は, 既定でこの差分を使う
 */
async function prepareTraining(page: Page, made: string): Promise<void> {
  const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(made)}/owned`)
  expect(response.ok()).toBe(true)
  const { projects } = (await response.json()) as { projects: { path: string }[] }
  expect(projects).toHaveLength(2)
  for (const project of projects) {
    placeTrainingPython(project.path, HOLD)
    writeFileSync(
      path.join(project.path, 'configs', 'experiment', 'train.yaml'),
      'trainer:\n  epochs: 1\n',
    )
  }
}

/** 案内が使う人に任せる所 1 つ. 任せて待つ間の吹き出しの最後の文と, 使う人としてすること */
interface Ask {
  text: string | RegExp
  answer: () => Promise<void>
}

/**
 * 案内が使う人に任せている所が asks の中にあれば, 使う人として済ませ, 吹き出しが次の文に替わるまで待つ (待つ
 * 上限は wait). 任せる文は, 押した後も保存や書き出しの返事が届いて案内が次の文を出すまで残るので, 替わる前に
 * 次を見ると, もう閉じたダイアログのボタンをもう一度押そうとする. ダイアログが閉じるときは吹き出しが一瞬消えて
 * 同じ文で出直すので, 文が見えなくなったことでなく, 出ている吹き出しにその文が無いことを見る. 済ませたら真を返す
 */
async function answerAsk(bubble: Locator, asks: Ask[], wait: { timeout: number }) {
  for (const { text, answer } of asks) {
    if (!(await bubble.getByText(text).isVisible())) continue
    await answer()
    await expect(bubble.filter({ hasNotText: text })).toBeVisible(wait)
    return true
  }
  return false
}

/** 前に書き出したデータセットと, 前に保存したモデルの定義を, 使う人として上書きする所 */
function overwriteAsks(page: Page): Ask[] {
  return [
    {
      text: OVERWRITE_DATASET,
      answer: () =>
        page
          .getByRole('dialog', { name: '学習のプロジェクトへ書き出す' })
          .getByRole('button', { name: '上書きして書き出す' })
          .click(),
    },
    {
      text: OVERWRITE_MODEL,
      answer: async () => {
        await snap(page, 'model-overwrite')
        await page
          .getByRole('dialog', { name: 'データセットと学習のプロジェクト', exact: true })
          .getByRole('button', { name: 'この場所に保存' })
          .click()
      },
    },
  ]
}

/** target か, 案内が使う人に任せる文のどれか */
function orAsks(target: Locator, bubble: Locator, asks: Ask[]): Locator {
  return asks.reduce((found, { text }) => found.or(bubble.getByText(text)), target)
}

/**
 * 4 章の手順の「次へ」を押した後, 前の通しが同じ場所に書き出した物があって案内が上書きするかを使う人に任せたら,
 * 使う人として上書きする. stop が出たら戻る (待つ上限は wait)
 */
async function overwriteUntil(
  page: Page,
  bubble: Locator,
  stop: Locator,
  wait = STEP_DONE,
): Promise<void> {
  const asks = overwriteAsks(page)
  for (let round = 0; round < 5; round++) {
    await expect(orAsks(stop, bubble, asks)).toBeVisible(wait)
    if (!(await answerAsk(bubble, asks, wait))) return
  }
  await expect(stop).toBeVisible(wait)
}

test('チュートリアルの画面の案内で 3 章の後に「次へ」だけで 4 章の学習と判定から 6 章の結果の比べまで通せる', async ({
  page,
}) => {
  test.setTimeout(2_700_000)
  const file = writeWeather()
  await instantGuide(page)
  await openStudio(page)
  const made = await runChapter3(page, file)

  // 4 章へ進み, 案内を始める. 案内は開いている問題 (3 章で作った問題) で進む. 学習の準備は先に済ませる
  await prepareTraining(page, made)
  const total = CHAPTER4_GUIDE.length
  const bubble = await startGuide(page, '4 / 7', total)
  const rows = page
    .getByTestId('tutorial-panel')
    .getByRole('list', { name: '手順', exact: true })
    .getByRole('listitem')
  for (let index = 0; index < total; index++) {
    const step = CHAPTER4_GUIDE[index]!
    const next = stepDone(bubble)
    // 1 エポックの学習は数秒で終わり, 遅い機械では案内が待ち始める前に終わる. 待つ間の吹き出しを確かめるまで
    // 学習を始めない
    const trains = step.lines.includes('「学習を開始」を押します。')
    if (trains) writeFileSync(HOLD, '')
    if (index > 0) await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    // 欄では, 流している手順の見出しの行に今の印が付く (1 つの手順が見出し 1 つに当たる)
    await expect(rows.nth(step.panelStep!)).toHaveAttribute('aria-current', 'step')
    if (trains) {
      // 学習を待つ間は, 吹き出しに待っていることと「案内をやめる」を出し, 「次へ」は出さない. 学習を起動する
      // 画面は, 環境の確認と設定の読み込みが済むまで「学習を開始」を押せないので, 長めに待つ
      await overwriteUntil(page, bubble, bubble.getByText(TRAINING_TEXTS.at(-1)!), TRAINED)
      await expect(bubble.getByRole('button', { name: '案内をやめる' })).toBeVisible()
      await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)
      await snap(page, `training-${index}`)
      rmSync(HOLD)
      await expect(next).toBeVisible(TRAINED)
    } else await overwriteUntil(page, bubble, next)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
    await expect(bubble).toContainText(step.lines.at(-1)!)
    // 判定のカードを読む手順は, カードを光らせたまま止まる
    if (step.lines.includes('判定のカードを読みます。')) {
      await expect(page.getByTestId('tutorial-spotlight')).toBeVisible()
      await snap(page, `verdict-${index}`)
    }
    if (step.lines.includes('ここが 2 段目のデータの画面です。')) await snap(page, 'second-part')
  }

  // 最後の手順を終えたら「次へ」を出さずに止まる
  await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)

  // 2 つの段に学習の判定が出た
  const response = await page.request.get(`/api/studio/problems/${encodeURIComponent(made)}`)
  expect(response.ok()).toBe(true)
  const body = (await response.json()) as {
    parts: string[]
    experiments: { part: string | null; items: { verdict: { level: string | null } | null }[] }[]
  }
  expect(body.parts).toHaveLength(2)
  for (const part of body.parts) {
    const group = body.experiments.find((item) => item.part === part)
    const levels = (group?.items ?? []).map((item) => item.verdict?.level ?? null)
    expect(levels, `段 ${part} の学習の判定`).toEqual(
      expect.arrayContaining([expect.stringMatching(/^(good|unclear|bad)$/)]),
    )
  }
  await runChapter5(page, file, made)
  await runChapter6(page, file, made)
})

/** 5 章の案内を, 「次へ」と推論するデータを選ぶ所だけで最後まで進め, 推論の結果ができたことを API で確認する */
/**
 * 判定が赤の実験は推論パッケージとして自動では登録されないので, 案内は段をつなぐ画面で登録の仕方を出して
 * 止まる (小さなデータの 1 エポックの学習は赤になることがある). そのときは使う人として「実験の一覧から
 * 登録」で承知の上で登録し, 「もう一度試す」を押す. 赤の段の数だけ繰り返す
 */
async function registerHeld(page: Page, bubble: Locator, next: Locator): Promise<void> {
  const retry = bubble.getByRole('button', { name: 'もう一度試す' })
  for (let round = 0; round < 3; round++) {
    await expect(next.or(retry)).toBeVisible(TRAINED)
    if (!(await retry.isVisible())) return
    await snap(page, `held-register-${round}`)
    await page
      .getByRole('navigation', { name: '段階' })
      .getByRole('link', { name: /^推論/ })
      .click()
    const toggle = page.getByRole('button', { name: '推論パッケージを足す', exact: true })
    await expect(toggle).toBeVisible(STEP_DONE)
    const fromRuns = page.getByRole('button', { name: '実験の一覧から登録', exact: true })
    if (!(await fromRuns.isVisible())) await toggle.click()
    await fromRuns.click()
    const dialog = page.getByRole('dialog', { name: '実験の一覧から登録' })
    await register(dialog, dialog.getByRole('button', { name: / を承知の上で登録する$/ }).first())
    await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/, STEP_DONE)
    await retry.click()
  }
}

/** 判定が赤のときに, 推論へ進むか結論を見るかを使う人に任せて待つ間の, 吹き出しの最後の文 */
function heldAsked(bubble: Locator): Locator {
  return bubble.getByText(PROCEED_TEXTS.at(-1)!).or(bubble.getByText(HELD_TEXTS.at(-1)!))
}

/** 光らせる枠が locator の要素を囲んでいるか (「次へ」を待つ間に光らせる所を確かめるため) */
async function expectSpotlight(page: Page, target: Locator, what: string): Promise<void> {
  const ring = page.getByTestId('tutorial-spotlight')
  await expect(ring, `${what}: 光らせる枠が出ていません`).toBeVisible()
  // 枠は毎フレーム位置を読み直す. 画面の中身が動く間 (次にすることのバーの文が替わって高さが変わるなど) は,
  // 枠と要素を測る時刻の差でずれて見えるので, 囲むまで測り直す
  await expect(async () => {
    const outer = (await ring.boundingBox())!
    const inner = (await target.boundingBox())!
    const inside =
      outer.x <= inner.x + 1 &&
      outer.y <= inner.y + 1 &&
      outer.x + outer.width >= inner.x + inner.width - 1 &&
      outer.y + outer.height >= inner.y + inner.height - 1
    expect(
      inside,
      `${what}: 光らせる枠 ${JSON.stringify(outer)} が ${JSON.stringify(inner)} を囲んでいません`,
    ).toBe(true)
  }).toPass({ timeout: 5_000 })
}

async function runChapter5(page: Page, file: string, made: string): Promise<void> {
  const total = CHAPTER5_GUIDE.length
  const bubble = await startGuide(page, '5 / 7', total)
  for (let index = 0; index < total; index++) {
    const text = guideText(CHAPTER5_GUIDE[index]!)
    const next = stepDone(bubble)
    if (index > 0) await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    if (text.includes('ファイルを選ぶダイアログが開きます。')) {
      // 推論するデータは使う人が選ぶ. 吹き出しに「次へ」は出ない
      const picker = page.getByRole('dialog', { name: /^推論するデータ/ })
      await expect(picker).toBeVisible(STEP_DONE)
      await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)
      await snap(page, 'pick-source')
      await picker.getByLabel('パス').fill(file)
      await picker.getByRole('button', { name: '移動' }).click()
      await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
      await expect(page.getByText(/^学習のときと同じ読み方で/)).toBeVisible(STEP_DONE)
    }
    // 判定が赤なら, 推論へ進むか, 結論を見るかを使う人に任せて待つ. 使う人として押す
    const asked = heldAsked(bubble)
    await expect(next.or(asked)).toBeVisible(TRAINED)
    if (await asked.isVisible()) {
      await snap(page, `held-${index}`)
      await page.getByRole('button', { name: /^(承知の上で進む|承知の上で結論を見る)$/ }).click()
    }
    if (index === 0) await registerHeld(page, bubble, next)
    await expect(next).toBeVisible(TRAINED)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
    await expect(bubble).toContainText(CHAPTER5_GUIDE[index]!.lines.at(-1)!)
    // 「次へ」を待つ間は, 次の手順で最初に指す所を光らせて止まる
    if (index === 0) {
      // 段をつなぐ画面へ移った. 次の手順で最初に読む 1 段目の推論パッケージの欄
      await expectSpotlight(
        page,
        page.getByRole('combobox', { name: '推論パッケージ', exact: true }).first(),
        '段をつなぐ画面',
      )
      await snap(page, 'chain')
    }
    if (index === 1)
      await expectSpotlight(
        page,
        page.getByRole('button', { name: '段をつないで推論する', exact: true }),
        '推論するデータを選んだ後',
      )
    if (index === 2)
      // 「最終の答え」の枠の頭の, 大きく出る答えの塊
      await expectSpotlight(
        page,
        page
          .getByRole('region', { name: '最終の答え', exact: true })
          .getByText('最も新しい答え', { exact: true })
          .locator('..'),
        '結果の画面が開いた後',
      )
    if (index === 3) {
      // 結論と理由を読む手順は, 読む所 (最後は理由の欄の頭の損の 1 行) を光らせたまま止まる
      await expect(page.getByTestId('tutorial-spotlight')).toBeVisible()
      await snap(page, `result-${index}`)
    }
  }

  // 最後の手順を終えたら「次へ」を出さずに止まる
  await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)

  // 推論の結果ができ, 問題の結果の一覧に今開いている結果がある
  const match = /\/infer\/results\/([^/?]+)/.exec(page.url())
  expect(match, `結果の画面が開いていません: ${page.url()}`).not.toBeNull()
  const response = await page.request.get(`/api/studio/problems/${encodeURIComponent(made)}`)
  expect(response.ok()).toBe(true)
  const body = (await response.json()) as { results: { items: { id: string }[] } | null }
  expect((body.results?.items ?? []).map((item) => item.id)).toContain(
    decodeURIComponent(match![1]!),
  )
  await bubble.getByRole('button', { name: '案内を閉じる' }).click()
  await expect(bubble).toHaveCount(0)
}

/**
 * 6 章の手順の「次へ」を押した後, 手順を終えて止まるまでに案内が使う人に任せる所 (上書きするか, 判定が赤のときに
 * 進むか, 推論するデータを選ぶか) を, 使う人として済ませる
 */
async function settle(page: Page, bubble: Locator, next: Locator, file: string): Promise<void> {
  const retry = bubble.getByRole('button', { name: 'もう一度試す' })
  // 判定が赤のときに任せる文は 2 つあり, 続けて出ることがあるので, 1 つずつ替わるのを待つ
  const proceed = () =>
    page.getByRole('button', { name: /^(承知の上で進む|承知の上で結論を見る)$/ }).click()
  const picker = page.getByRole('dialog', { name: /^推論するデータ/ })
  const asks: Ask[] = [
    {
      text: /入れると、案内がもう一度書き出します。/,
      answer: async () => {
        await snap(page, 'redo-overwrite')
        await page
          .getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
          .getByRole('checkbox', { name: /を上書きする$/ })
          .check()
      },
    },
    ...overwriteAsks(page),
    { text: PROCEED_TEXTS.at(-1)!, answer: proceed },
    { text: HELD_TEXTS.at(-1)!, answer: proceed },
    {
      text: PICK_SOURCE_TEXTS.at(-1)!,
      answer: async () => {
        await picker.getByLabel('パス').fill(file)
        await picker.getByRole('button', { name: '移動' }).click()
        await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
      },
    },
  ]
  for (let round = 0; round < 10; round++) {
    await expect(orAsks(next.or(retry), bubble, asks)).toBeVisible(TRAINED)
    if (await next.isVisible()) return
    if (await answerAsk(bubble, asks, TRAINED)) continue
    if (await retry.isVisible()) {
      await registerHeld(page, bubble, next)
      return
    }
  }
}

/**
 * 6 章の案内を, 「次へ」と使う人が決める所だけで最後まで進める. 比べの画面に 2 つの結果が並び, 「前提を変えて
 * 試す」で動かした見逃しの損が問題に書かれていない (「元に戻す」で戻し, 「この値を問題に反映する」は押さない)
 * ことを API で確認する
 */
async function runChapter6(page: Page, file: string, made: string): Promise<void> {
  const total = CHAPTER6_GUIDE.length
  const bubble = await startGuide(page, '6 / 7', total)
  const rows = page
    .getByTestId('tutorial-panel')
    .getByRole('list', { name: '手順', exact: true })
    .getByRole('listitem')
  for (let index = 0; index < total; index++) {
    const step = CHAPTER6_GUIDE[index]!
    const next = stepDone(bubble)
    // 2 段目を書き出し直すと, 既定で使う差分は書き出した既定に戻る. 学習までやり直す手順は書き出しから学習の
    // 開始までを 1 つの手順で流すので, データの分析の段階へ移ったら, 使う人として学習の準備をし直す
    const prepared = step.lines.includes('「学習を開始」を押します。')
      ? page.waitForURL(/\/data[/?]/, TRAINED).then(() => prepareTraining(page, made))
      : null
    if (index > 0) await bubble.getByRole('button', { name: '次へ' }).click()
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    // 欄では, 流している手順の見出しの行に今の印が付く (1 つの手順が見出し 1 つに当たる)
    await expect(rows.nth(step.panelStep!)).toHaveAttribute('aria-current', 'step')
    await settle(page, bubble, next, file)
    await prepared
    await expect(next).toBeVisible(TRAINED)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
    await expect(bubble).toContainText(step.lines.at(-1)!)
    // 「次へ」を待つ間は, 次の手順で最初に押す所を光らせて止まる. 判定のカードと比べの表を読む手順は, 読む所を
    // 光らせたまま止まる
    if (index === 0)
      await expectSpotlight(
        page,
        page.getByRole('navigation', { name: '段階' }).getByRole('link', { name: /問題の設定/ }),
        '損の比を元に戻した後',
      )
    if (index === 1)
      await expectSpotlight(
        page,
        page
          .getByRole('region', { name: '段', exact: true })
          .getByRole('listitem')
          .filter({ hasText: '2 段目' })
          .getByRole('button', { name: '書き出す', exact: true }),
        '2 段目を読み直した後',
      )
    if (index === 2)
      await expectSpotlight(
        page,
        page.locator('#stage section[aria-labelledby]:has(> h2)').first(),
        '作り直した 2 段目の判定を読んだ後',
      )
    if (index === 3)
      await expectSpotlight(
        page,
        page.getByRole('button', { name: /^調整する/ }),
        'もう一度推論した後',
      )
    if (index === 4)
      await expectSpotlight(
        page,
        page.getByRole('row').filter({
          has: page.getByRole('rowheader', { name: /^比べる相手との損の差/ }),
        }),
        '2 つの結果を比べた後',
      )
    await snap(page, `ch6-${index}`)
  }

  // 最後の手順を終えたら「次へ」を出さずに止まる
  await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)

  // 比べの画面に 2 つの結果が並び, 何が違うかが出た
  await expect(page).toHaveURL(/\/infer\/results\/compare\?/)
  await expect(page.getByRole('region', { name: '何が違うか' })).toBeVisible()
  const ids = new URL(page.url()).searchParams.get('ids')?.split(',') ?? []
  expect(ids).toHaveLength(2)
  const response = await page.request.get(`/api/studio/problems/${encodeURIComponent(made)}`)
  expect(response.ok()).toBe(true)
  const body = (await response.json()) as { results: { items: { id: string }[] } | null }
  const known = (body.results?.items ?? []).map((item) => item.id)
  for (const id of ids) expect(known).toContain(decodeURIComponent(id))

  // 試した見逃しの損は問題に書かれず, 付録の値のまま
  const problem = await page.request.get(`/api/problem/problems/${encodeURIComponent(made)}`)
  expect(problem.ok()).toBe(true)
  const { questions } = (await problem.json()) as { questions: { id: string; value: unknown }[] }
  const decision = questions.find((item) => item.id === 'action.decision')?.value as
    { miss_cost?: number } | undefined
  expect(decision?.miss_cost).toBe(
    (umbrellaAnswer('action.decision') as { miss_cost: number }).miss_cost,
  )
  expect(String(decision?.miss_cost)).not.toBe(TRIAL_MISS_COST)
  await bubble.getByRole('button', { name: '案内を閉じる' }).click()
  await expect(bubble).toHaveCount(0)
}
