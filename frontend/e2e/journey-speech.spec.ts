import { existsSync, readFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  exportAndGo,
  expectRecipeOpened,
  modelDecide,
  openStudio,
  SAMPLE_DATA,
  STAGE_SHOWN,
} from './problems.ts'
import { expectMarks } from './stage-marks.ts'

// 既製の文字起こしのモデルを微調整する文字起こし (ML-Studio の docs/DESIGN.md の R36 の 2 つ目の組) を,
// 問題の設定, データの分析, モデルの作成・選定の 3 つの段階で画面から通す. journey-audio.spec.ts と同じ
// 決まりで, 段階の間で値やファイルを手で写さない. 確かめるのは, データの分析の段階で選んだ既製のモデルの
// 名前とリビジョンが, レシピの正解の文の手順と定義の文を出すノードに同じに残ることと, 正解の文が tokenizer
// で番号になって書き出されることと, モデルの作成・選定の段階で勧める同梱の例が開いて保存できること.
// 学習・評価と推論はまだ画面の通しで確かめていないので, 定義を保存したところで止める.
// 既製のモデルは e2e/serve.sh が手元のキャッシュに置く小さな Whisper (1 バイト 1 語の tokenizer を持つ.
// ネットワークに出ない). 音声は e2e/serve.sh が作る speech (低い音に low, 高い音に high の文を付けた
// 8 kHz の音声と, 正解の文の表 metadata.csv)

/** e2e/serve.sh が置く小さな Whisper の名前 (backend/tests/sample_audio_model.py の MODEL_NAME) */
const MODEL = 'ml-studio-e2e/tiny-whisper'

/** 作る問題の名前 */
const NAME = '音の高さの書き起こし (既製の重み)'

/** ホームの下の, 5 つの段階の保存場所と学習のプロジェクト */
const HOME = `${process.cwd()}/e2e/.work/home`

/** e2e/serve.sh が小さな Whisper を置いたか (transformers が無い環境では置かない) */
function modelPlaced(): boolean {
  const repo = `${HOME}/.cache/huggingface/hub/models--${MODEL.replace('/', '--')}`
  return existsSync(repo)
}

/**
 * YAML の文から, 一番上の階層の鍵の下の行だけを返す (レシピと定義の手順やノードごとに確かめるため.
 * 画面のパッケージに YAML を読むライブラリが無いので, 行の字下げで切り出す)
 */
function topBlock(text: string, key: string): string {
  const lines = text.split('\n')
  const start = lines.indexOf(`${key}:`)
  expect(start, `${key} がありません`).toBeGreaterThanOrEqual(0)
  const rest = lines.slice(start + 1)
  const end = rest.findIndex((line) => line !== '' && !/^[\s-]/.test(line))
  return rest.slice(0, end === -1 ? undefined : end).join('\n')
}

/** YAML の文の中の, 鍵の下に並べた数の並び (「prefix:」の下の「- 257」の行など) を返す */
function numberList(block: string, key: string): number[] {
  const lines = block.split('\n')
  const start = lines.findIndex((line) => line.trim() === `${key}:`)
  expect(start, `${key} がありません`).toBeGreaterThanOrEqual(0)
  const numbers: number[] = []
  for (const line of lines.slice(start + 1)) {
    const found = /^\s*- (\d+)$/.exec(line)
    if (!found) break
    numbers.push(Number(found[1]))
  }
  return numbers
}

/** YAML の文の中の, 鍵に書いた数 (「pad: 256」など) を返す */
function numberOf(block: string, key: string): number {
  const found = new RegExp(`^\\s*${key}: (\\d+)$`, 'm').exec(block)
  expect(found, `${key} がありません`).toBeTruthy()
  return Number(found![1])
}

/**
 * 64 bit の整数の .npy を読む (ML-EDA が書き出す正解の文の番号の並び). 形と, 平らにした値を返す
 */
function readInt64Npy(file: string): { shape: number[]; values: number[] } {
  const bytes = readFileSync(file)
  const headerLength = bytes.readUInt16LE(8)
  const header = bytes.subarray(10, 10 + headerLength).toString('latin1')
  expect(header).toContain("'descr': '<i8'")
  expect(header).toContain("'fortran_order': False")
  const shape = (/'shape': \(([^)]*)\)/.exec(header)?.[1] ?? '')
    .split(',')
    .filter((part) => part.trim() !== '')
    .map(Number)
  const body = bytes.subarray(10 + headerLength)
  const values = Array.from({ length: body.length / 8 }, (_, k) =>
    Number(body.readBigInt64LE(k * 8)),
  )
  return { shape, values }
}

/**
 * テスト用の問題「解約の引き止め」から, 文字起こしの問題を問題の設定の段階の API で作り, 問題の画面を
 * 開く. 音声と正解の文のフォルダを入れ, 正解の種類と出力の形を文, 目的の列を text, 作り方を全体の微調整,
 * 指標を CER, 意思決定を「しない」にする (答えの中身は ML-Quest のテストの文字起こしと同じ). 流れで問う
 * 任意の問いは「答えない」を記録する
 */
async function openSpeechProblem(page: Page): Promise<string> {
  const api = '/api/problem/problems'
  const created = await page.request.post(api, { data: { example: '解約の引き止め' } })
  expect(created.status()).toBe(201)
  const { id } = (await created.json()) as { id: string }
  const problem = `${api}/${encodeURIComponent(id)}`
  const attached = await page.request.post(`${problem}/data`, {
    data: { path: `${SAMPLE_DATA}/speech` },
  })
  expect(attached.ok(), '音声のフォルダを入れられませんでした').toBe(true)
  // 入れたデータの列 (ML-EDA が読む音声のフォルダの列) のうち, 正解の文の列でないものを学習に使ってよい列にする
  const { questions } = (await attached.json()) as {
    questions: { id: string; value: unknown }[]
  }
  const columns = questions.find((q) => q.id === 'information.columns')?.value as string[]
  expect(columns).toContain('text')
  const answers: [string, unknown][] = [
    ['ml.parts.0.target.kind', 'text'],
    ['ml.parts.0.output', 'text'],
    ['ml.parts.0.target.column', 'text'],
    ['information.known', columns.filter((name) => name !== 'text')],
    ['information.forbidden', []],
    ['ml.parts.0.method', 'finetune'],
    ['ml.parts.0.evaluation.metric', 'cer'],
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

test('既製の文字起こしのモデルを微調整する文字起こしを, モデルの作成・選定の段階まで通す', async ({
  page,
}) => {
  // 小さな Whisper は transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !modelPlaced(),
    'transformers が無いので飛ばします (make extras EXTRAS="huggingface" で入れてから流す)',
  )
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  // 1. 問題の設定
  await openStudio(page)
  const opened = await openSpeechProblem(page)
  const projectDir = await exportAndGo(page, NAME, 'データの分析')

  // 2. データの分析: 問題の設定が入れたレシピの下書き (16 kHz にそろえる, 1 チャンネルにする, 既製の
  // モデルの特徴の抽出と, 正解の文を同じ既製のモデルの tokenizer で番号にする手順) が入った状態で始まる.
  // 1 件ごとの前処理の既製のモデルの名前を手元の小さな Whisper に替え, 正解の文の手順は画面の
  // 「そろえる」で同じモデルにする (名前を 2 か所に書き写さない)
  await expectRecipeOpened(page)
  await expect(
    page.getByRole('heading', { name: '1 件ごとの前処理 (3)', exact: true }),
  ).toBeVisible()
  const targetCard = page.getByRole('region', { name: '正解の文の手順', exact: true })
  await expect(targetCard).toBeVisible()
  const targetModel = targetCard.getByLabel('既製のモデルの名前', { exact: true })
  await expect(targetModel).toHaveValue('openai/whisper-tiny')
  const itemModel = page
    .getByRole('region', { name: '1 件ごとの前処理', exact: true })
    .getByLabel('既製のモデルの名前', { exact: true })
  await expect(itemModel).toHaveValue('openai/whisper-tiny')
  await itemModel.fill(MODEL)
  await itemModel.press('Tab')
  const align = targetCard.getByRole('button', { name: `${MODEL} にそろえる`, exact: true })
  await align.click()
  await expect(targetModel).toHaveValue(MODEL)
  await expect(align).toHaveCount(0)
  await expect(targetCard.getByText('1 件ごとの前処理と同じモデルです。')).toBeVisible()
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

  // 書き出したレシピの, 1 件ごとの前処理 (特徴の抽出) と正解の文の手順の両方に, 同じ名前とリビジョンが残る
  const dataset = `${projectDir}/outputs/dataset`
  const recipe = readFileSync(`${dataset}/recipe.yaml`, 'utf-8')
  const itemSteps = topBlock(recipe, 'item_steps')
  expect(itemSteps).toContain('- op: pretrained_feature_extractor')
  expect(itemSteps).toContain(`    model: ${MODEL}`)
  expect(itemSteps).toContain(`    revision: ${revision}`)
  const targetSteps = topBlock(recipe, 'target_steps')
  expect(targetSteps).toContain('- op: pretrained_tokenizer')
  expect(targetSteps).toContain(`    model: ${MODEL}`)
  expect(targetSteps).toContain(`    revision: ${revision}`)

  // 正解の文は tokenizer で番号の並びになって書き出される. 1 件は番号の並びと, 番号のある所を 1 にした印の
  // 2 行. 並びは始まりの番号 (書き起こしの始まり, 言語, 課題, 時刻なし) の後に文の番号, 終わりの番号が続き,
  // 残りを詰め物で埋める. 小さな Whisper の tokenizer は 1 バイト 1 語で, 見える ASCII の文字は文字の
  // 番号から 33 を引いた番号になる (GPT-2 の bytes_to_unicode の並び). 始まりの番号と終わりの番号は
  // backend/tests/sample_audio_model.py の tokenizer で決まる値と比べる (レシピの値だけで比べると, 言語や
  // 課題を取り違えても通るため). 終わりの番号と詰め物は同じ番号で, 印で見分ける
  const prefix = numberList(targetSteps, 'prefix')
  expect(prefix, '始まりの番号が, 英語の書き起こしで時刻なしの番号ではありません').toEqual([
    257, 258, 261, 265,
  ])
  const eos = numberOf(targetSteps, 'eos')
  const pad = numberOf(targetSteps, 'pad')
  expect([eos, pad]).toEqual([256, 256])
  const length = numberOf(targetSteps, 'length')
  expect(readFileSync(`${dataset}/dataset.yaml`, 'utf-8')).toContain(
    'target_items: train_target_items.npy',
  )
  const targets = readInt64Npy(`${dataset}/train_target_items.npy`)
  const [rows, two, width] = targets.shape
  expect([two, width]).toEqual([2, length])
  const encode = (text: string) => [...text].map((char) => char.charCodeAt(0) - 33)
  const texts = new Set<string>()
  for (let row = 0; row < rows; row++) {
    const ids = targets.values.slice(row * 2 * width, row * 2 * width + width)
    const mask = targets.values.slice(row * 2 * width + width, (row + 1) * 2 * width)
    const text = ['low', 'high'].find(
      (word) =>
        JSON.stringify(ids.slice(0, prefix.length + word.length + 1)) ===
        JSON.stringify([...prefix, ...encode(word), eos]),
    )
    expect(
      text,
      `${row} 件目の正解の番号が low か high の文の番号ではありません: ${ids}`,
    ).toBeTruthy()
    const used = prefix.length + text!.length + 1
    expect(ids.slice(used).every((id) => id === pad)).toBe(true)
    expect(mask).toEqual(Array.from({ length: width }, (_, k) => (k < used ? 1 : 0)))
    texts.add(text!)
  }
  expect([...texts].sort()).toEqual(['high', 'low'])
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 勧める同梱の例 (Whisper の tiny をそのまま使う文字起こし) が開き, 入力と出力を
  // 作ると, 文を出すノードの名前とリビジョンがデータセットと同じになり, 保存できる. 文を出すノードの名前だけを
  // 替えて送り直すと, 保存の前に止まる
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project.getByText(/役割に合う雛形 pretrained_speech_to_text を開きました/),
  ).toBeVisible({ timeout: 20_000 })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  const made = project.getByRole('region', { name: 'データセットから入力と出力を作る' })
  await expect(made.getByRole('status')).toContainText('データセットから入れました', {
    timeout: 20_000,
  })
  await expect(made).toContainText(
    `whisper の model_name を、データセットの前処理と同じ ${MODEL} にしました。`,
  )
  await expect(made).toContainText(
    `whisper の revision を、データセットの前処理と同じ ${revision} にしました。`,
  )
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  const saved = page.waitForRequest(
    (request) => request.method() === 'PUT' && request.url().endsWith('/api/model/project/model'),
  )
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  // 定義の文を出すノード (出力 logits を出す whisper) に, レシピの正解の文の手順と同じ名前とリビジョンが残る
  const spec = readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')
  expect(spec).toContain("outputs: {logits: 'whisper:logits'}")
  const whisper = topBlock(spec, 'nodes')
  expect(whisper).toContain('  whisper:\n    unit: hf.AutoModelForSpeechSeq2Seq\n')
  expect(whisper).toContain(`model_name: ${MODEL}`)
  expect(whisper).toContain(`revision: ${revision}`)

  // 画面が送った保存の要求を, 文を出すノードの名前だけを替えて送り直すと, 保存の前に止まり (409), 定義は
  // 書き換わらない. 入力の前処理と正解の文の tokenizer は同じモデルなので, 止めた理由は文を出すノードの
  // 1 件にまとまる (ML-CreateArchitecture は同じ食い違いを 2 度出さない)
  const body = JSON.parse((await saved).postData() ?? '{}') as {
    spec: { nodes: Record<string, { params: Record<string, unknown> }> }
  }
  const changed = structuredClone(body)
  changed.spec.nodes.whisper.params.model_name = 'openai/whisper-base'
  const renamed = await page.request.put('/api/model/project/model', {
    data: { ...changed, overwrite: true },
  })
  expect(renamed.status()).toBe(409)
  const stopped = (await renamed.json()) as {
    detail: { kind: string; findings: { id: string }[] }
  }
  expect(stopped.detail.kind).toBe('pretrained')
  expect(stopped.detail.findings.map((item) => item.id)).toEqual(['nodes.whisper.model_name'])
  expect(readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')).toBe(spec)
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')

  expect(errors).toEqual([])
})
