import { expect, test, type Locator, type Page } from '@playwright/test'

import { openLaunchDetails, openStudio, placeTrainingPython, register } from './problems.ts'
import { writeWeather } from './weather.ts'
import { CHAPTER3_GUIDE, CHAPTER4_GUIDE, CHAPTER5_GUIDE } from '../src/tutorial/script.ts'

// チュートリアルの画面の案内 (docs/DESIGN.md の 12 の節の「画面の案内」) で, 4 章 (分析から学習まで) と 5 章
// (推論と結論) を通す. 3 章の案内で傘の課題の問題を作って 2 つの段を書き出した後, 欄の「次の章」で 4 章へ進み,
// 「画面で案内する」と吹き出しの「次へ」だけで 2 つの段の学習と判定を読む所まで進め, 2 つの段に学習の判定が
// 出たことを API で確認する. 続けて「次の章」で 5 章へ進み, 「次へ」と推論するデータを選ぶ所だけで結論と理由を
// 読む所まで進め, 推論の結果ができたことを API で確認する. 5 章は学習の済んだ問題が要るので, 4 章の続きとして
// 同じ通しに置く (別の通しにすると 3 章と 4 章をもう一度通すことになるため). 学習を含むので journey の project で
// 流す. 学習は journey.spec.ts と同じく, 学習の環境に ML-Studio の Python を使い, エポック数を 1 にする
// (使う人として, 学習を開始する前に欄を書き替える)

/** 案内の 1 つの手順を待つ上限 (1 つの節の問いを 1 字ずつ入れるので, 既定の 5 秒より長い) */
const STEP_DONE = { timeout: 90_000 }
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

/** 欄の「次の章」で位置 position の章まで進めて, 「画面で案内する」で案内を始める */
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
  for (let index = 0; index < total - 1; index++) {
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    await bubble.getByRole('button', { name: '次へ' }).click()
    if (CHAPTER3_GUIDE[index]!.text.includes('ファイルを選ぶダイアログを開きます')) {
      const picker = page.getByRole('dialog', { name: /^手元のデータを選ぶ/ })
      await expect(picker).toBeVisible(STEP_DONE)
      await picker.getByLabel('パス').fill(file)
      await picker.getByRole('button', { name: '移動' }).click()
      await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
    }
    // 前の通し (同じ ML-Studio の他の e2e) が同じ名前の問題を書き出していると, 書き出す場所に前の
    // ファイルがあり, 案内は「上書きする」のチェックを使う人に任せて待つ. 使う人としてチェックを入れる
    const next = bubble.getByText(`${index + 2} / ${total}`)
    const overwrite = bubble.getByText(/「上書きする」にチェックを入れてください。/)
    await expect(next.or(overwrite)).toBeVisible(STEP_DONE)
    if (await overwrite.isVisible())
      await page
        .getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
        .getByRole('checkbox', { name: /を上書きする$/ })
        .check()
    await expect(bubble).toContainText(`${index + 2} / ${total}`, STEP_DONE)
    if (index === 1) made = new URL(page.url()).pathname.split('/').pop()!
  }
  await expect(page).toHaveURL(/\/data[/?]/)
  return decodeURIComponent(made)
}

/**
 * 学習のプロジェクトのダイアログの保存先の場所を読み, 学習の環境に ML-Studio の Python を置く (環境を
 * 作らずに学習を始めるため. journey.spec.ts と同じ)
 */
async function placePython(page: Page): Promise<void> {
  const dialog = page.getByRole('dialog', { name: 'データセットと学習のプロジェクト', exact: true })
  const target = dialog
    .getByRole('region', { name: '学習のプロジェクトに保存' })
    .getByRole('group', { name: '保存先' })
  await target.getByText('場所', { exact: true }).click()
  const place = await target.getByText(/\/models\/model\.yaml$/).innerText()
  placeTrainingPython(place.replace(/\/models\/model\.yaml$/, ''))
}

/** 学習を起動する画面で, エポック数を 1 にする (使う人として書き替える) */
async function oneEpoch(page: Page): Promise<void> {
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  // 学習の設定は, 学習のプロジェクトの Python で読んでからフォームに出す (初めは時間がかかる)
  await expect(epochs).toBeVisible({ timeout: 180_000 })
  await epochs.fill('1')
  await epochs.press('Enter')
}

test('チュートリアルの画面の案内で 3 章の後に「次へ」だけで 4 章の学習と判定から 5 章の結論まで通せる', async ({
  page,
}) => {
  test.setTimeout(1_800_000)
  const file = writeWeather()
  await openStudio(page)
  const made = await runChapter3(page, file)

  // 4 章へ進み, 案内を始める. 案内は開いている問題 (3 章で作った問題) で進む
  const total = CHAPTER4_GUIDE.length
  const bubble = await startGuide(page, '4 / 7', total)
  for (let index = 0; index < total - 1; index++) {
    const text = CHAPTER4_GUIDE[index]!.text
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    await expect(bubble).toContainText(text)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
    if (text.includes('「学習・評価の段階へ」を押します')) await placePython(page)
    if (text.includes('「学習を開始」を押します')) await oneEpoch(page)
    if (text.startsWith('判定のカードを読みます')) {
      await expect(page.getByTestId('tutorial-spotlight')).toBeVisible()
      await snap(page, `verdict-${index}`)
    }
    await bubble.getByRole('button', { name: '次へ' }).click()
    if (text.includes('「学習を開始」を押します')) {
      // 学習を待つ間は, 吹き出しに待っていることと「案内をやめる」を出し, 「次へ」は出さない
      await expect(bubble).toContainText('学習が終わるのを待っています。', STEP_DONE)
      await expect(bubble.getByRole('button', { name: '案内をやめる' })).toBeVisible()
      await expect(bubble.getByRole('button', { name: '次へ' })).toHaveCount(0)
      await snap(page, `training-${index}`)
      await expect(bubble).toContainText(`${index + 2} / ${total}`, TRAINED)
    } else if (text.includes('「学習のプロジェクトへ書き出す」を押します')) {
      // 前の通しが同じ場所にデータセットを書き出していると, 上書きするかを使う人に任せて待つ
      const next = bubble.getByText(`${index + 2} / ${total}`)
      const overwrite = bubble.getByText(/「上書きして書き出す」を押してください。/)
      await expect(next.or(overwrite)).toBeVisible(STEP_DONE)
      if (await overwrite.isVisible())
        await page
          .getByRole('dialog', { name: '学習のプロジェクトへ書き出す' })
          .getByRole('button', { name: '上書きして書き出す' })
          .click()
      await expect(bubble).toContainText(`${index + 2} / ${total}`, STEP_DONE)
    } else if (text.includes('「この場所に保存」を押して')) {
      // 前の通しが同じ場所にモデルの定義を保存していると, 上書きするかを使う人に任せて待つ
      const next = bubble.getByText(`${index + 2} / ${total}`)
      const overwrite = bubble.getByText(/前に保存したモデルの定義があります。/)
      await expect(next.or(overwrite)).toBeVisible(STEP_DONE)
      if (await overwrite.isVisible()) {
        await snap(page, `model-overwrite-${index}`)
        await page
          .getByRole('dialog', { name: 'データセットと学習のプロジェクト', exact: true })
          .getByRole('button', { name: 'この場所に保存' })
          .click()
      }
      await expect(bubble).toContainText(`${index + 2} / ${total}`, STEP_DONE)
    } else await expect(bubble).toContainText(`${index + 2} / ${total}`, STEP_DONE)
    if (text.includes('「この問題から始める」')) await snap(page, 'second-part')
  }

  // 最後の手順は「次へ」を出さずに止まる
  await expect(bubble).toContainText(CHAPTER4_GUIDE[total - 1]!.text)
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

async function runChapter5(page: Page, file: string, made: string): Promise<void> {
  const total = CHAPTER5_GUIDE.length
  const bubble = await startGuide(page, '5 / 7', total)
  for (let index = 0; index < total - 1; index++) {
    const text = CHAPTER5_GUIDE[index]!.text
    await expect(bubble).toContainText(`${index + 1} / ${total}`)
    await expect(bubble).toContainText(text)
    await expect(bubble.getByRole('button', { name: 'もう一度試す' })).toHaveCount(0)
    if (index >= 3) {
      // 結果の画面で読む所 (最終の答え, 結論, 損の 1 行) を光らせて止まる
      await expect(page.getByTestId('tutorial-spotlight')).toBeVisible()
      await snap(page, `result-${index}`)
    }
    await bubble.getByRole('button', { name: '次へ' }).click()
    const next = bubble.getByText(`${index + 2} / ${total}`)
    if (text.includes('ファイルを選ぶダイアログを開きます')) {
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
    const asked = bubble.getByText(/「(承知の上で進む|承知の上で結論を見る)」を押してください。/)
    await expect(next.or(asked)).toBeVisible(TRAINED)
    if (await asked.isVisible()) {
      await snap(page, `held-${index}`)
      await page.getByRole('button', { name: /^(承知の上で進む|承知の上で結論を見る)$/ }).click()
    }
    if (index === 0) await registerHeld(page, bubble, next)
    await expect(bubble).toContainText(`${index + 2} / ${total}`, TRAINED)
    if (index === 0) {
      // 段をつなぐ画面で, 推論するデータの「選ぶ」を光らせる
      await expect(page.getByTestId('tutorial-spotlight')).toBeVisible(STEP_DONE)
      await snap(page, 'chain')
    }
  }

  // 最後の手順は「次へ」を出さずに止まる
  await expect(bubble).toContainText(CHAPTER5_GUIDE[total - 1]!.text)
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
