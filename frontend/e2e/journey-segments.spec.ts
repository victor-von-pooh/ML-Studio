import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import {
  exportAndGo,
  expectRecipeOpened,
  HEAD_RIVAL,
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
import {
  expectTruthPoint,
  findFiles,
  HOME,
  modelPlaced,
  numberOf,
  topBlock,
  verdictLevel,
  wordOf,
} from './text-output.ts'

// 既製の音声モデルを微調整して, 音声の中の時間の区間 (いつからいつまで何が鳴ったか) を出す課題
// (docs/DESIGN.md の「既製のモデルと部品の組」) を, 5 つの段階で画面から通す. journey.spec.ts と同じ決まりで,
// 段階の間で値やファイルを手で写さない. 音声は e2e/serve.sh が作る beeps (1 秒の 8 kHz の音声に低い音と
// 高い音を鳴らし, 鳴った区間を区間の表 segments.csv に書いたもの. 学習に入れるデータと推論で選ぶデータを
// 兼ねる). 既製のモデルは e2e/serve.sh が手元のキャッシュに置く頭の無い小さな wav2vec2 (ネットワークに
// 出ない). 勧める同梱の例の本体 facebook/wav2vec2-base と同じく波形をそのまま受けるので, データの分析の
// 段階で長さをそろえる秒数を音声の長さ (1 秒) に直す

/** e2e/serve.sh が置く頭の無い小さな wav2vec2 の名前 (backend/tests/sample_audio_model.py の BASE_MODEL_NAME) */
const MODEL = 'ml-studio-e2e/tiny-wav2vec2'

/** 問題の設定の段階のレシピの下書きと, 勧める同梱の例が使う既製のモデルの名前 */
const DRAFT_MODEL = 'facebook/wav2vec2-base'

/** 作る問題の名前 */
const NAME = '音の高さの区間 (既製の重み)'

/** e2e/serve.sh が作る音声のフォルダの名前と件数 */
const FOLDER = 'beeps'
const ROWS = 24

/** 区間の種類 (区間の表の label. ML-EDA が名前の順に並べたものがクラスの並びになる) */
const CLASSES = ['high', 'low']

/**
 * 画面の選択肢の, 出力の形と正解の種類の「時間の区間」. 名前は ML-Quest の問いの表が決め, 推論の段階の
 * 出力の形の名前 (ML-Inference の FORM_NAMES) と同じ呼び方になる
 */
const SEGMENTS_CHOICE = /^時間の区間 \(/

/**
 * テスト用の問題「解約の引き止め」から, 音声の区間の問題を作り, 問題の画面を開く. データのフォルダは
 * 問題の設定の段階の API で入れ, 出力の形と正解の種類は画面の選択肢で「時間の区間」にする. 残りの答え
 * (目的の列を区間の列 segments, 作り方を一部の微調整, 指標を区間の誤り率, 意思決定を「しない」) は API で
 * 入れる (答えの中身は ML-Quest のテストの区間の課題と同じ). 流れで問う任意の問いは「答えない」を記録する
 */
async function openSegmentsProblem(page: Page): Promise<string> {
  const api = '/api/problem/problems'
  const created = await page.request.post(api, { data: { example: '解約の引き止め' } })
  expect(created.status()).toBe(201)
  const { id } = (await created.json()) as { id: string }
  const problem = `${api}/${encodeURIComponent(id)}`
  const attached = await page.request.post(`${problem}/data`, {
    data: { path: `${SAMPLE_DATA}/${FOLDER}` },
  })
  expect(attached.ok(), `${FOLDER} のフォルダを入れられませんでした`).toBe(true)
  // 区間の表を置いた音声のフォルダは, 読み込みが区間の列 segments を作る
  const { questions } = (await attached.json()) as {
    questions: { id: string; value: unknown }[]
  }
  const columns = questions.find((q) => q.id === 'information.columns')?.value as string[]
  expect(columns).toContain('segments')

  // 機械学習の役割の節の型の答えを開き, 正解の種類と出力の形の選択肢から「時間の区間」を選ぶ. 音声の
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
      .getByRole('radio', { name: SEGMENTS_CHOICE })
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
      .toBe('segments')
  }

  const answers: [string, unknown][] = [
    ['ml.parts.0.target.column', 'segments'],
    ['information.known', columns.filter((name) => name !== 'segments')],
    ['information.forbidden', []],
    ['ml.parts.0.method', 'partial'],
    ['ml.parts.0.evaluation.metric', 'segment_error'],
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

test('既製の音声モデルを微調整して時間の区間を 5 つの段階で通す', async ({ page }) => {
  // 小さな wav2vec2 は transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !modelPlaced(MODEL),
    'transformers が無いので飛ばします (make extras EXTRAS="huggingface" で入れてから流す)',
  )
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  // 1. 問題の設定
  await openStudio(page)
  const opened = await openSegmentsProblem(page)
  const projectDir = await exportAndGo(page, NAME, 'データの分析')

  // 2. データの分析: 問題の設定が入れたレシピの下書き (16 kHz にそろえる, 1 チャンネルにする, 既製の
  // モデルの特徴の抽出で 10 秒にそろえる 1 件ごとの前処理と, 区間を刻みごとのクラスにする正解の手順) が
  // 入った状態で始まる. 問題のカードは, 書き出すと区間の列がどんな正解になるかを言う
  await expectRecipeOpened(page)
  await expect(
    page.getByRole('heading', { name: '1 件ごとの前処理 (3)', exact: true }),
  ).toBeVisible()
  const problemCard = page.getByRole('region', { name: '問題', exact: true })
  await expect(problemCard).toContainText(
    '書き出すと、音声を 10 秒にそろえ、区間の列 segments を 0.02 秒の刻みごとのクラスにします。1 件の正解は 500 個の刻みです。',
  )
  // 既製のモデルの名前を手元の小さな wav2vec2 に替え, そろえる秒数を音声の長さの 1 秒に直す. 区間の
  // 正解の手順と問題のカードの刻みの数も 1 秒に合わせて変わる
  const itemCard = page.getByRole('region', { name: '1 件ごとの前処理', exact: true })
  const itemModel = itemCard.getByLabel('既製のモデルの名前', { exact: true })
  await expect(itemModel).toHaveValue(DRAFT_MODEL)
  await itemModel.fill(MODEL)
  await itemModel.press('Tab')
  const seconds = itemCard.getByLabel('長さの秒数', { exact: true })
  await expect(seconds).toHaveValue('10')
  await seconds.fill('1')
  await seconds.press('Tab')
  const targetCard = page.getByRole('region', { name: '区間の正解の手順', exact: true })
  await expect(targetCard).toContainText(
    '1 件ごとの前処理で音声を 1 秒にそろえるので、1 件の正解は 50 個の刻みになります。',
  )
  await expect(problemCard).toContainText(
    '書き出すと、音声を 1 秒にそろえ、区間の列 segments を 0.02 秒の刻みごとのクラスにします。1 件の正解は 50 個の刻みです。',
  )
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 60_000 },
  )
  // 書き出した後の「モデルを組むときの数」に, 名前とハッシュに固定したリビジョンが出る
  const pretrainedRow = exportDataset.getByRole('row', { name: /^既製のモデル/ })
  await expect(pretrainedRow).toContainText(MODEL)
  const revision = /リビジョン ([0-9a-f]{40})/.exec(await pretrainedRow.innerText())?.[1]
  expect(revision, '書き出したデータセットのリビジョンがハッシュではありません').toBeTruthy()
  // 問題のカードは, 書き出したデータセットの区間の正解 (区間の列, クラス, 刻みの秒, 1 件の正解の形) を出す
  const segmentRows = problemCard.getByRole('table', { name: '区間の正解', exact: true })
  await expect(segmentRows.getByRole('row', { name: /^区間の列 segments / })).toBeVisible()
  await expect(
    segmentRows.getByRole('row', { name: new RegExp(`^区間のクラス ${CLASSES.join(', ')} `) }),
  ).toBeVisible()
  await expect(segmentRows.getByRole('row', { name: /^刻みの秒 0\.02 / })).toContainText(
    '1 秒にそろえた音声を 50 個の刻みに分けた。',
  )
  await expect(
    segmentRows.getByRole('row', {
      name: new RegExp(`^1 件の正解 \\[50, ${CLASSES.length}\\] `),
    }),
  ).toBeVisible()

  // 書き出したレシピの 1 件ごとの前処理に, 名前, リビジョン, そろえた秒数が残り, 正解の手順は区間を
  // 刻みごとのクラスにする手順になる
  const dataset = `${projectDir}/outputs/dataset`
  const recipe = readFileSync(`${dataset}/recipe.yaml`, 'utf-8')
  const itemSteps = topBlock(recipe, 'item_steps')
  expect(itemSteps).toContain('- op: pretrained_feature_extractor')
  expect(itemSteps).toContain(`    model: ${MODEL}`)
  expect(itemSteps).toContain(`    revision: ${revision}`)
  expect(itemSteps).toContain('\n  seconds: 1\n')
  expect(topBlock(recipe, 'target_steps')).toContain('- op: segment_frames')
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 勧める同梱の例 (wav2vec2 の本体の後ろに刻みごとの正規化と頭) が開き, 入力と
  // 出力を作ると, 本体の名前とリビジョンがデータセットと同じになり, 頭の出力の数がクラスの数になる
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project.getByText(/役割に合う雛形 pretrained_audio_segments を開きました/),
  ).toBeVisible({ timeout: 20_000 })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  const made = project.getByRole('region', { name: 'データセットから入力と出力を作る' })
  await expect(made.getByRole('status')).toContainText('データセットから入れました', {
    timeout: 20_000,
  })
  await expect(made).toContainText(
    `backbone の model_name を、データセットの前処理と同じ ${MODEL} にしました。`,
  )
  await expect(made).toContainText(
    `backbone の revision を、データセットの前処理と同じ ${revision} にしました。`,
  )
  await expect(made).toContainText(`head の out_features を ${CLASSES.length} にしました。`)
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  const saved = page.waitForRequest(
    (request) => request.method() === 'PUT' && request.url().endsWith('/api/model/project/model'),
  )
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  const spec = readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')
  // 入力の長さは, データの分析の段階でそろえた 1 秒の 16 kHz の波形の 16000 になる
  expect(topBlock(spec, 'inputs')).toMatch(/\n {4}shape: \[\d+, 16000\]\n/)
  const nodes = topBlock(spec, 'nodes')
  expect(nodes).toContain(`model_name: ${MODEL}`)
  expect(nodes).toContain(`revision: ${revision}`)
  expect(nodes).toMatch(
    new RegExp(
      `\\n  head:\\n(    .*\\n)*?    params: \\{in_features: 768, out_features: ${CLASSES.length}\\}`,
    ),
  )

  // 画面が送った保存の要求を, 本体の名前だけを替えて送り直すと, 保存の前に止まり (409), 定義は書き換わらない
  const body = JSON.parse((await saved).postData() ?? '{}') as {
    spec: { nodes: Record<string, { params: Record<string, unknown> }> }
  }
  const changed = structuredClone(body)
  changed.spec.nodes.backbone.params.model_name = DRAFT_MODEL
  const renamed = await page.request.put('/api/model/project/model', {
    data: { ...changed, overwrite: true },
  })
  expect(renamed.status()).toBe(409)
  const stopped = (await renamed.json()) as { detail: { kind: string } }
  expect(stopped.detail.kind).toBe('pretrained')
  expect(readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')).toBe(spec)
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価: 一部の微調整を学習する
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
  // 判定のカードが出て, 灰でない. 指標が区間の誤り率なので, 件ごとの比べは誤った秒で言う
  const verdict = verdictCard(page)
  await expect(verdict).toBeVisible(STAGE_SHOWN)
  await expect(verdict.getByRole('heading', { name: UNKNOWN_VERDICT })).toHaveCount(0)
  const trainingTitle = await verdict.getByRole('heading').first().innerText()
  await expect(verdict).toContainText('誤った秒')
  // 一部の微調整なので, 既製の特徴の上に頭だけ学習したモデルも比べる相手になる. 赤と黄の見出しは色を
  // 決めた相手しか言わないので, 比べた相手を全て並べる本文で確かめる
  await expect(verdict.getByText(/とだけ比べています。/)).toContainText(HEAD_RIVAL)
  // 評価のタブに, クラスごとの区間の秒の表が日本語の見出しと列の名前で出て, 行はクラスごとに 1 つ.
  // 見出しは評価の名前の後ろに日本語の名前を置き, 列は日本語の名前の後ろに元の名前を小さく添える
  const details = page.getByRole('region', { name: '詳しく見る', exact: true })
  await details.getByRole('button', { name: '詳しく見る', exact: true }).click()
  await page.getByRole('tab', { name: /^評価/ }).click()
  await expect(
    page.getByRole('heading', { level: 2, name: /^segment_errors_test クラスごとの区間の秒/ }),
  ).toBeVisible()
  const perClass = page
    .getByRole('table')
    .filter({ has: page.getByRole('columnheader', { name: /^正解の区間の秒 / }) })
  await expect(perClass).toHaveCount(1)
  for (const column of [
    'クラス',
    '正解の区間の秒',
    'モデルが出した区間の秒',
    '見逃した秒',
    '余分に出した秒',
    '区間の誤り率',
  ]) {
    await expect(
      perClass.getByRole('columnheader', { name: new RegExp(`^${column} `) }),
    ).toHaveCount(1)
  }
  for (const label of CLASSES) {
    await expect(perClass.getByRole('row', { name: new RegExp(`^${label} `) })).toHaveCount(1)
  }
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論: 学習の実験に作った推論パッケージは出力の形が時間の区間で, 定義とレシピの写しにデータセットの
  // レシピと定義と同じ名前とリビジョンが残る. 音声のフォルダを推論すると, 全ての件を推論し, 見つけた
  // 区間の数を結論で言う
  await reachBundle(page, NAME)
  // 推論パッケージは出力の形が問題と同じなので問題につながる. 問題のカードは, 意思決定を付けず出力の形
  // ごとの決め方で結論を出すと言う (カードは ② 調整する欄の中)
  await expect(
    page.getByText(`選んだ問題「${NAME}」につなぎました。`, { exact: false }),
  ).toBeVisible()
  await openFold(page, /^調整する/)
  await expect(page.getByRole('region', { name: '問題', exact: true })).toContainText(
    'この問題の出力は時間の区間です。意思決定は付けず、結論は出力の形ごとの決め方で出します。',
  )
  const bundles = findFiles(`${projectDir}/outputs`, 'inference.yaml').map((file) =>
    path.dirname(file),
  )
  expect(bundles, '学習の実験に推論パッケージがありません').toHaveLength(1)
  const manifest = readFileSync(path.join(bundles[0], 'inference.yaml'), 'utf-8')
  // 推論パッケージの出力の設定は, 出力の形が時間の区間で, クラスはデータセットのクラスの並びになる
  const outputBlock = topBlock(manifest, 'output')
  expect(wordOf(outputBlock, 'form')).toBe('segments')
  expect(outputBlock).toContain(`\n  classes:\n${CLASSES.map((name) => `  - ${name}\n`).join('')}`)
  const bundledSpec = readFileSync(path.join(bundles[0], 'model_spec.yaml'), 'utf-8')
  expect(bundledSpec).toContain(`model_name: ${MODEL}`)
  expect(bundledSpec).toContain(`revision: ${revision}`)
  const bundledRecipe = readFileSync(path.join(bundles[0], 'dataset', 'recipe.yaml'), 'utf-8')
  const bundledItems = topBlock(bundledRecipe, 'item_steps')
  expect(bundledItems).toContain(`    model: ${MODEL}`)
  expect(bundledItems).toContain(`    revision: ${revision}`)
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
  // 結論は見つけた区間の数で言い, 補足にクラスごとの秒の合計と, 音声のどこまでを見たかを出す. 区間の
  // 数と秒は小さなモデルで決まるので, 推論の段階が書いた結果のファイル (result.yaml) の数と照らす
  const resultId = /\/infer\/results\/([^/?]+)/.exec(page.url())?.[1]
  const result = readFileSync(`${HOME}/.ml-provide/results/${resultId}/result.yaml`, 'utf-8')
  const summary = topBlock(result, 'summary')
  const found = numberOf(summary, 'segments')
  expect(found, '小さなモデルが区間を 1 つも出しませんでした').toBeGreaterThan(0)
  const totals = CLASSES.map((name) => {
    const value = new RegExp(`^ {4}${name}: ([\\d.]+)$`, 'm').exec(summary)?.[1]
    expect(value, `結果のファイルに ${name} の秒の合計がありません`).toBeTruthy()
    return `${name} ${Number(value).toFixed(2)} 秒`
  })
  // 結論の色は学習・評価の判定のカードと同じで, 結論のカードの文に学習の判定の見出しが入る
  const conclusion = page.getByRole('region', { name: '結論', exact: true })
  await expect(
    conclusion.getByText(`この結果: ${verdictLevel(trainingTitle)}`, { exact: true }),
  ).toBeVisible()
  await expect(conclusion).toContainText(`学習の評価で${trainingTitle}。`)
  await expect(conclusion).toContainText(`${ROWS} 件を推論し、区間を ${found} 個見つけた`)
  await expect(conclusion).toContainText(`クラスごとの秒の合計は ${totals.join('、')}。`)
  await expect(conclusion).toContainText(
    '音声は先頭から 1 秒までしか見ていないので、それより後ろの区間は出ない。',
  )
  // 渡したデータの区間の表と比べた区間の誤り率は, 学習に使った件を外した参考の数として出す
  await expectTruthPoint(page, '区間の誤り率')
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)

  expect(errors).toEqual([])
})
