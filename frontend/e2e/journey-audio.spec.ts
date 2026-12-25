import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import {
  escapeRegExp,
  exportAndGo,
  expectRecipeOpened,
  HEAD_RIVAL,
  modelDecide,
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

// 既製の音声モデルを微調整する音声の分類 (ML-Studio の docs/DESIGN.md の「既製のモデルと部品の組」) を, 5 つの段階で
// 画面から通す. journey.spec.ts と同じ決まりで, 段階の間で値やファイルを手で写さない. 確かめるのは,
// データの分析の段階で選んだ既製のモデルの名前とリビジョンが, レシピ, 定義, 推論パッケージに同じに残る
// ことと, 定義の名前だけを書き換えると保存の前に止まり, リビジョンを枝の名前にすると警告が出ること. 学習・評価の
// 判定は既製の特徴の上に頭だけ学習したモデルとも比べ, 推論の結論はその相手を数え直せない相手として挙げて,
// 学習のときの判定で結論を出すことも確かめる (docs/DESIGN.md の「判定」).
// 既製のモデルは e2e/serve.sh が手元のキャッシュに置く小さな Whisper (ネットワークに出ない). 音声は
// e2e/serve.sh が作る tones (低い音と高い音の 8 kHz の音声. 学習に入れるデータと推論で選ぶデータを兼ねる)

/** e2e/serve.sh が置く小さな Whisper の名前 (backend/tests/sample_audio_model.py の MODEL_NAME) */
const MODEL = 'ml-studio-e2e/tiny-whisper'

/** 作る問題の名前 */
const NAME = '音の高さの仕分け (既製の重み)'

/** ホームの下の, 5 つの段階の保存場所と学習のプロジェクト */
const HOME = `${process.cwd()}/e2e/.work/home`

/** e2e/serve.sh が小さな Whisper を置いたか (transformers が無い環境では置かない) */
function modelPlaced(): boolean {
  const repo = `${HOME}/.cache/huggingface/hub/models--${MODEL.replace('/', '--')}`
  return existsSync(repo)
}

/** ディレクトリの下から, 名前の合うファイルを全て返す (学習の実験の推論パッケージを探すため) */
function findFiles(root: string, name: string): string[] {
  if (!existsSync(root)) return []
  return readdirSync(root).flatMap((entry) => {
    const full = path.join(root, entry)
    if (statSync(full).isDirectory()) return findFiles(full, name)
    return entry === name ? [full] : []
  })
}

/**
 * テスト用の問題「解約の引き止め」から, 音声の分類の問題を問題の設定の段階の API で作り, 問題の画面を
 * 開く. 音声のフォルダを入れ, 目的の列を label, 作り方を一部の微調整, 意思決定を「しない」にする
 * (答えの中身は ML-Quest のテストの音声の分類と同じ). 流れで問う任意の問いは「答えない」を記録する
 */
async function openAudioProblem(page: Page): Promise<string> {
  const api = '/api/problem/problems'
  const created = await page.request.post(api, { data: { example: '解約の引き止め' } })
  expect(created.status()).toBe(201)
  const { id } = (await created.json()) as { id: string }
  const problem = `${api}/${encodeURIComponent(id)}`
  const attached = await page.request.post(`${problem}/data`, {
    data: { path: `${SAMPLE_DATA}/tones` },
  })
  expect(attached.ok(), '音声のフォルダを入れられませんでした').toBe(true)
  // 入れたデータの列 (ML-EDA が読む音声のフォルダの列) を, 学習に使ってよい列にする
  const { questions } = (await attached.json()) as {
    questions: { id: string; value: unknown }[]
  }
  const columns = questions.find((q) => q.id === 'information.columns')?.value as string[]
  expect(columns).toContain('label')
  const answers: [string, unknown][] = [
    ['ml.parts.0.target.column', 'label'],
    ['ml.parts.0.positive', 'low'],
    ['information.known', columns.filter((name) => name !== 'label')],
    ['information.forbidden', []],
    ['ml.parts.0.evaluation.metric', 'accuracy'],
    ['ml.parts.0.method', 'partial'],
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
  await page.goto(`/problem/problems/${encodeURIComponent(id)}?project=${encodeURIComponent(id)}`)
  await expect(page.getByRole('heading', { name: NAME })).toBeVisible(STAGE_SHOWN)
  return id
}

test('既製の音声モデルを微調整する音声の分類を 5 つの段階で通す', async ({ page }) => {
  // 小さな Whisper は transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !modelPlaced(),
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
  const opened = await openAudioProblem(page)
  const projectDir = await exportAndGo(page, NAME, 'データの分析')

  // 2. データの分析: 問題の設定が入れたレシピの下書き (16 kHz にそろえる, 1 チャンネルにする, 既製の
  // モデルの特徴の抽出) が入った状態で始まる. 既製のモデルの名前を手元の小さな Whisper に替えて書き出す
  await expectRecipeOpened(page)
  await expect(
    page.getByRole('heading', { name: '1 件ごとの前処理 (3)', exact: true }),
  ).toBeVisible()
  const modelName = page.getByLabel('既製のモデルの名前', { exact: true })
  await expect(modelName).toHaveValue('openai/whisper-tiny')
  await modelName.fill(MODEL)
  await modelName.press('Tab')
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
  const recipe = readFileSync(`${projectDir}/outputs/dataset/recipe.yaml`, 'utf-8')
  expect(recipe).toContain(`model: ${MODEL}`)
  expect(recipe).toContain(`revision: ${revision}`)
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 勧める同梱の例 (Whisper の tiny のエンコーダーと全結合の頭) が開き, 入力と
  // 出力を作ると, 既製の重みを読む部品の名前とリビジョンがデータセットと同じになる
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project.getByText(/役割に合う雛形 pretrained_audio_classifier を開きました/),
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
  await expect(made).toContainText('head の out_features を 2 にしました。')
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  const saved = page.waitForRequest(
    (request) => request.method() === 'PUT' && request.url().endsWith('/api/model/project/model'),
  )
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  const spec = readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')
  expect(spec).toContain(`model_name: ${MODEL}`)
  expect(spec).toContain(`revision: ${revision}`)

  // 画面が送った保存の要求を, 部品の名前かリビジョンだけを替えて送り直す. 名前を替えると保存の前に
  // 止まり (409), リビジョンを枝の名前にすると保存して警告を返す. 最後に元の定義で保存し直す
  const body = JSON.parse((await saved).postData() ?? '{}') as {
    spec: { nodes: Record<string, { params: Record<string, unknown> }> }
  }
  const resave = async (params: Record<string, unknown>) => {
    const changed = structuredClone(body)
    Object.assign(changed.spec.nodes.backbone.params, params)
    return page.request.put('/api/model/project/model', {
      data: { ...changed, overwrite: true },
    })
  }
  const renamed = await resave({ model_name: 'openai/whisper-base' })
  expect(renamed.status()).toBe(409)
  const stopped = (await renamed.json()) as { detail: { kind: string; message: string } }
  expect(stopped.detail.kind).toBe('pretrained')
  expect(readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')).toBe(spec)
  const branch = await resave({ revision: 'main' })
  expect(branch.status()).toBe(200)
  const warned = (await branch.json()) as { warnings: string[] }
  expect(warned.warnings.join('\n')).toContain('コミットのハッシュでない')
  const restored = await resave({})
  expect(restored.status()).toBe(200)
  expect(((await restored.json()) as { warnings: string[] }).warnings).toEqual([])
  expect(readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')).toContain(
    `revision: ${revision}`,
  )

  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価: 一部の微調整を 2 エポック学習する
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
  // 判定のカードが出て, 灰でない. 一部の微調整の分類なので, 既製の特徴の上に頭だけ学習したモデルも
  // 比べる相手になる. 赤と黄の見出しは色を決めた相手しか言わないので, 比べた相手を全て並べる本文
  // (「この判定は、…とだけ比べています。」) で確かめる
  const verdict = verdictCard(page)
  await expect(verdict).toBeVisible(STAGE_SHOWN)
  await expect(verdict.getByRole('heading', { name: UNKNOWN_VERDICT })).toHaveCount(0)
  await expect(verdict.getByText(/とだけ比べています。/)).toContainText(HEAD_RIVAL)
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論: 学習の実験に作った推論パッケージ (inference) の定義とレシピの写しに, データセットのレシピと
  // 定義と同じ名前とリビジョンが残る
  await reachBundle(page, NAME)
  const bundles = findFiles(`${projectDir}/outputs`, 'inference.yaml').map((file) =>
    path.dirname(file),
  )
  expect(bundles, '学習の実験に推論パッケージがありません').toHaveLength(1)
  const bundledSpec = readFileSync(path.join(bundles[0], 'model_spec.yaml'), 'utf-8')
  expect(bundledSpec).toContain(`model_name: ${MODEL}`)
  expect(bundledSpec).toContain(`revision: ${revision}`)
  const bundledRecipe = readFileSync(path.join(bundles[0], 'dataset', 'recipe.yaml'), 'utf-8')
  expect(bundledRecipe).toContain(`model: ${MODEL}`)
  expect(bundledRecipe).toContain(`revision: ${revision}`)
  const source = page.getByLabel(/^推論するデータ/)
  await source.locator('xpath=..').getByRole('button', { name: '選ぶ', exact: true }).click()
  const chooser = page.getByRole('dialog', { name: /^推論するデータ/ })
  await chooser.getByLabel('パス', { exact: true }).fill(SAMPLE_DATA)
  await chooser.getByRole('button', { name: '移動' }).click()
  await chooser
    .getByRole('list', { name: 'フォルダの中身' })
    .getByRole('button', { name: 'tones', exact: true })
    .click()
  await chooser.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(source).toHaveValue(`${SAMPLE_DATA}/tones`)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 120_000 })
  await showConclusion(page)
  await openResultDetails(page)
  // 頭だけ学習したモデルは渡したデータで数え直せないので, 結論の理由はそう言い, 学習のときの判定で結論を出す
  await expect(
    page
      .getByText(
        new RegExp(
          `「${escapeRegExp(HEAD_RIVAL)}[^」]*」は渡した表で数え直せないので比べていません。`,
        ),
      )
      .first(),
  ).toBeVisible()
  await expect(
    page
      .getByRole('listitem')
      .filter({ hasText: /^学習のときの評価 \(学習に使っていない行\): / })
      .first(),
  ).toContainText(HEAD_RIVAL)
  // フォルダの 24 件が全て予測される (予測の中身は乱数の重みの小さなモデルで決まるので確かめない)
  await expect(page.getByText(/^24 件のうち 24 件を予測。$/)).toBeVisible({ timeout: 20_000 })
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)

  expect(errors).toEqual([])
})
