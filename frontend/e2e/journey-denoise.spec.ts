import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Locator, type Page } from '@playwright/test'

import {
  exportAndGo,
  expectRecipeOpened,
  modelDecide,
  openFold,
  openLaunchDetails,
  openResultDetails,
  openStudio,
  placeTrainingPython,
  proceedToStage,
  reachBundle,
  SAMPLE_DATA,
  showConclusion,
  STAGE_SHOWN,
  UNKNOWN_VERDICT,
  verdictCard,
} from './problems.ts'
import { expectMarks } from './stage-marks.ts'
import { expectTruthPoint, findFiles, HOME, topBlock, verdictLevel, wordOf } from './text-output.ts'

// 雑音の入った音声から雑音を除いた音声を出す課題 (docs/DESIGN.md の「既製のモデルと部品の組」) を, 一から
// 学習する作り方で 5 つの段階で画面から通す. journey.spec.ts と同じ決まりで, 段階の間で値やファイルを
// 手で写さない. 音声は e2e/serve.sh が作る noisy (1 秒の 8 kHz の正弦波に白色雑音を足した音声をフォルダの
// 直下に置き, 雑音の無い正解の音声を clean/ に置いて, 正解の表 metadata.csv の clean の列で指したもの.
// 学習に入れるデータと推論で選ぶデータを兼ねる). 既製のモデルを使わないので, transformers が無い環境でも
// 飛ばさない

/** 作る問題の名前 */
const NAME = '音声の雑音の除去'

/** e2e/serve.sh が作る音声のフォルダの名前, 件数, 正解の音声の列 (backend/tests/sample_data.py) */
const FOLDER = 'noisy'
const ROWS = 24
const CLEAN = 'clean'

/** そろえる周波数 (問題の設定の段階のレシピの下書きの値) と, 音声の長さに合わせて直す秒数 */
const RATE = 16000
const SECONDS = 1

/**
 * 画面の選択肢の, 出力の形と正解の種類の「音声」. 名前は ML-Quest の問いの表が決め, 推論の段階の出力の形の
 * 名前と同じ呼び方になる
 */
const AUDIO_CHOICE = /^音声 \(/

/**
 * テスト用の問題「解約の引き止め」から, 雑音の除去の問題を作り, 問題の画面を開く. データのフォルダは
 * 問題の設定の段階の API で入れ, 出力の形と正解の種類は画面の選択肢で「音声」にする. 残りの答え (目的の列を
 * 正解の音声の列 clean, 作り方を一から学習, 指標を SI-SDR, 意思決定を「しない」) は API で入れる. 流れで
 * 問う任意の問いは「答えない」を記録する
 */
async function openDenoiseProblem(page: Page): Promise<string> {
  const api = '/api/problem/problems'
  const created = await page.request.post(api, { data: { example: '解約の引き止め' } })
  expect(created.status()).toBe(201)
  const { id } = (await created.json()) as { id: string }
  const problem = `${api}/${encodeURIComponent(id)}`
  const attached = await page.request.post(`${problem}/data`, {
    data: { path: `${SAMPLE_DATA}/${FOLDER}` },
  })
  expect(attached.ok(), `${FOLDER} のフォルダを入れられませんでした`).toBe(true)
  // 正解の表を置いた音声のフォルダは, 読み込みが正解の表の列 (正解の音声の列 clean) を作る
  const { questions } = (await attached.json()) as {
    questions: { id: string; value: unknown }[]
  }
  const columns = questions.find((q) => q.id === 'information.columns')?.value as string[]
  expect(columns).toContain(CLEAN)

  // 機械学習の役割の節の型の答えを開き, 正解の種類と出力の形の選択肢から「音声」を選ぶ. 音声の
  // フォルダを入れたので, 選択肢に出る
  const url = `/problem/problems/${encodeURIComponent(id)}?project=${encodeURIComponent(id)}`
  await page.goto(url)
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  await page
    .getByRole('region', { name: '型', exact: true })
    .getByRole('button', { name: '答えを直す', exact: true })
    .click()
  for (const [group, key] of [
    ['正解 (出力) の種類は何ですか', 'ml.parts.0.target.kind'],
    ['出力の形は何ですか', 'ml.parts.0.output'],
  ]) {
    const choice = page
      .getByRole('radiogroup', { name: group, exact: true })
      .getByRole('radio', { name: AUDIO_CHOICE })
    await choice.check()
    await expect(choice).toBeChecked()
    // 選んだ答えは問題の設定に残る
    await expect
      .poll(async () => {
        const view = await page.request.get(problem)
        const { questions: now } = (await view.json()) as {
          questions: { id: string; value: unknown }[]
        }
        return now.find((q) => q.id === key)?.value
      })
      .toBe('audio')
  }

  const answers: [string, unknown][] = [
    ['ml.parts.0.target.column', CLEAN],
    ['information.known', columns.filter((name) => name !== CLEAN)],
    ['information.forbidden', []],
    ['ml.parts.0.method', 'scratch'],
    ['ml.parts.0.evaluation.metric', 'si_sdr'],
    ['action.decision', { type: 'none' }],
  ]
  for (const [question, value] of answers) {
    const answered = await page.request.put(`${problem}/answers`, {
      data: { id: question, value },
    })
    expect(answered.ok(), `${question} に答えられませんでした`).toBe(true)
  }
  const renamed = await page.request.put(`${problem}/name`, { data: { name: NAME } })
  expect(renamed.ok()).toBe(true)
  const view = await page.request.get(problem)
  const { questions: asked } = (await view.json()) as {
    questions: { id: string; ask: boolean; applies: boolean; answered: boolean }[]
  }
  for (const question of asked.filter((q) => q.ask && q.applies && !q.answered)) {
    const declined = await page.request.post(`${problem}/declined`, {
      data: { id: question.id },
    })
    expect(declined.ok()).toBe(true)
  }
  await page.goto(url)
  await expect(page.getByRole('heading', { name: NAME })).toBeVisible(STAGE_SHOWN)
  return id
}

/** 音声の要素が, 長さを読めるところまで音声を読み込んだか (ML-Studio のトークンの Cookie で取れたか) */
async function expectPlayable(player: Locator): Promise<void> {
  await expect(player).toBeVisible()
  await expect
    .poll(() => player.evaluate((element: HTMLAudioElement) => element.duration), {
      timeout: 20_000,
    })
    .toBeGreaterThan(0)
}

test('一から学習して音声の雑音を除く課題を 5 つの段階で通す', async ({ page }) => {
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  // 1. 問題の設定
  await openStudio(page)
  const opened = await openDenoiseProblem(page)
  const projectDir = await exportAndGo(page, NAME, 'データの分析')

  // 2. データの分析: 問題の設定が入れたレシピの下書き (16 kHz にそろえる, 1 チャンネルにする, 4 秒に
  // そろえる 1 件ごとの前処理と, 正解の音声を入力にそろえる正解の手順) が入った状態で始まる. 問題のカードは,
  // 正解の音声の列と, 正解として読んで入力の件から外した音声の数を言う
  await expectRecipeOpened(page)
  await expect(
    page.getByRole('heading', { name: '1 件ごとの前処理 (3)', exact: true }),
  ).toBeVisible()
  const problemCard = page.getByRole('region', { name: '問題', exact: true })
  await expect(problemCard).toContainText(
    `正解の音声の列は ${CLEAN} です。この列が指す ${ROWS} 件の音声を正解として読み、入力の件にしていません。`,
  )
  const rate = RATE.toLocaleString()
  await expect(problemCard).toContainText(
    `書き出すと、正解の音声を入力と同じく ${rate} Hz、1 チャンネル、4 秒にそろえた波形にします。`,
  )
  // そろえる秒数を音声の長さの 1 秒に直すと, 正解の音声の手順の欄と問題のカードもそれに合わせて変わる
  const itemCard = page.getByRole('region', { name: '1 件ごとの前処理', exact: true })
  const seconds = itemCard.getByLabel('長さの秒数', { exact: true })
  await expect(seconds).toHaveValue('4')
  await seconds.fill(String(SECONDS))
  await seconds.press('Tab')
  const targetCard = page.getByRole('region', { name: '正解の音声の手順', exact: true })
  await expect(targetCard).toContainText(
    `入力と同じく、正解の音声を ${rate} Hz、1 チャンネル、${SECONDS} 秒にそろえます。`,
  )
  await expect(problemCard).toContainText(
    `書き出すと、正解の音声を入力と同じく ${rate} Hz、1 チャンネル、${SECONDS} 秒にそろえた波形にします。1 件の正解は入力と同じ形です。`,
  )
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 60_000 },
  )
  // 問題のカードは, 書き出したデータセットの音声の正解 (正解の音声の列, チャンネル数, 1 件の正解の形) を出す
  const samples = RATE * SECONDS
  const audioRows = problemCard.getByRole('table', { name: '音声の正解', exact: true })
  await expect(
    audioRows.getByRole('row', { name: new RegExp(`^正解の音声の列 ${CLEAN} `) }),
  ).toBeVisible()
  await expect(audioRows.getByRole('row', { name: /^チャンネル数 1 / })).toBeVisible()
  await expect(
    audioRows.getByRole('row', { name: new RegExp(`^1 件の正解 \\[1, ${samples}\\] `) }),
  ).toBeVisible()

  // 書き出したレシピの 1 件ごとの前処理に直した秒数が残り, 正解の手順は正解の音声を入力にそろえる手順になる
  const dataset = `${projectDir}/outputs/dataset`
  const recipe = readFileSync(`${dataset}/recipe.yaml`, 'utf-8')
  const itemSteps = topBlock(recipe, 'item_steps')
  expect(itemSteps).toContain('- op: resample')
  expect(itemSteps).toContain('- op: mix_channels')
  expect(itemSteps).toContain('- op: fix_length')
  expect(itemSteps).toMatch(new RegExp(`- op: fix_length\\n {2}seconds: ${SECONDS}$`, 'm'))
  expect(topBlock(recipe, 'target_steps')).toContain('- op: align_audio')
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 役割に合う雛形 (間を空けた 1 次元の畳み込みで差分を推定して入力に足す) が開き,
  // 入力と出力を作ると, 入力の形がデータセットの 1 件の形 (1 チャンネル, 1 秒の 16 kHz) になる
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByText(/役割に合う雛形 denoise_audio を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  const made = project.getByRole('region', { name: 'データセットから入力と出力を作る' })
  await expect(made.getByRole('status')).toContainText('データセットから入れました', {
    timeout: 20_000,
  })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  const spec = readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')
  expect(topBlock(spec, 'inputs')).toMatch(new RegExp(`shape: \\[\\d+, 1, ${samples}\\]`))
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価: 一から学習する
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('2')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 300_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await expectMarks(page, ['done', 'done', 'done', 'done', 'none'], '推論')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//, { timeout: 30_000 })
  // 判定のカードが出て, 灰でない. 学習しない相手は入力をそのまま返すモデルで, 件ごとの比べは SI-SDR で言う
  const verdict = verdictCard(page)
  await expect(verdict).toBeVisible(STAGE_SHOWN)
  await expect(verdict.getByRole('heading', { name: UNKNOWN_VERDICT })).toHaveCount(0)
  const trainingTitle = await verdict.getByRole('heading').first().innerText()
  await expect(verdict).toContainText('SI-SDR')
  await expect(verdict).toContainText('入力をそのまま返すモデル')
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論: 学習の実験に作った推論パッケージは出力の形が音声で, 問題につながる. 音声のフォルダを推論
  // すると, 正解の音声を除いた全ての件を推論し, 書き出した音声の数と秒の合計を結論で言う
  await reachBundle(page, NAME)
  await expect(
    page.getByText(`選んだ問題「${NAME}」につなぎました。`, { exact: false }),
  ).toBeVisible()
  await openFold(page, /^調整する/)
  await expect(page.getByRole('region', { name: '問題', exact: true })).toContainText(
    'この問題の出力は音声です。意思決定は付けず、結論は出力の形ごとの決め方で出します。',
  )
  const bundles = findFiles(`${projectDir}/outputs`, 'inference.yaml').map((file) =>
    path.dirname(file),
  )
  expect(bundles, '学習の実験に推論パッケージがありません').toHaveLength(1)
  const manifest = readFileSync(path.join(bundles[0], 'inference.yaml'), 'utf-8')
  expect(wordOf(topBlock(manifest, 'output'), 'form')).toBe('audio')
  const source = page.getByLabel(/^推論するデータ/)
  await source.locator('xpath=..').getByRole('button', { name: '選ぶ', exact: true }).click()
  const chooser = page.getByRole('dialog', { name: /^推論するデータ/ })
  await chooser.getByLabel('パス', { exact: true }).fill(SAMPLE_DATA)
  await chooser.getByRole('button', { name: '移動' }).click()
  await chooser
    .getByRole('list', { name: 'フォルダの中身' })
    .getByRole('button', { name: FOLDER, exact: true })
    .click()
  await chooser.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(source).toHaveValue(`${SAMPLE_DATA}/${FOLDER}`)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 120_000 })
  await showConclusion(page)
  await openResultDetails(page)
  await expect(page.getByText(new RegExp(`^${ROWS} 件のうち ${ROWS} 件を推論。$`))).toBeVisible({
    timeout: 20_000,
  })
  // 結論は書き出した音声の数で言い, 補足に出力の音声の秒の合計を出す. 秒の合計は推論の段階が書いた
  // 結果のファイル (result.yaml) の数と照らす
  const resultId = /\/infer\/results\/([^/?]+)/.exec(page.url())?.[1]
  const result = readFileSync(`${HOME}/.ml-provide/results/${resultId}/result.yaml`, 'utf-8')
  const written = /^\s*seconds: ([\d.]+)$/m.exec(topBlock(result, 'summary'))?.[1]
  expect(written, '結果のファイルに出力の音声の秒の合計がありません').toBeTruthy()
  const total = Number(written)
  expect(total).toBeCloseTo(ROWS * SECONDS, 3)
  // 結論の色は学習・評価の判定のカードと同じで, 結論のカードの文に学習の判定の見出しが入る
  const conclusion = page.getByRole('region', { name: '結論', exact: true })
  await expect(
    conclusion.getByText(`この結果: ${verdictLevel(trainingTitle)}`, { exact: true }),
  ).toBeVisible()
  await expect(conclusion).toContainText(`学習の評価で${trainingTitle}。`)
  await expect(conclusion).toContainText(`${ROWS} 件を推論し、出力の音声を ${ROWS} 件書き出した`)
  await expect(conclusion).toContainText(
    `出力の音声は合計 ${total.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} 秒。`,
  )
  // 渡したデータの正解の音声と比べた SI-SDR は, 学習に使った件を外した参考の数として出す
  await expectTruthPoint(page, ' SI-SDR ')
  // 1 件の入力と出力の音声を並べて聞き比べられる. 入力は推論したデータの元のファイル, 出力は推論が
  // 書き出した wav で, どちらも ML-Studio の画面から読み込める
  const players = page.getByRole('figure')
  await expectPlayable(page.getByLabel('入力の音声', { exact: true }))
  await expectPlayable(page.getByLabel('出力の音声', { exact: true }))
  await expect(players.filter({ hasText: '入力の音声' })).toContainText('.wav')
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)

  expect(errors).toEqual([])
})
