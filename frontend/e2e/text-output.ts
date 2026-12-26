import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import path from 'node:path'

import { expect, type Page } from '@playwright/test'

import {
  exportAndGo,
  expectRecipeOpened,
  modelDecide,
  openLaunchDetails,
  openResultDetails,
  openStudio,
  placeTrainingPython,
  proceedToStage,
  reachBundle,
  RED_VERDICT_NAME,
  SAMPLE_DATA,
  showConclusion,
  STAGE_SHOWN,
  UNKNOWN_VERDICT,
  verdictCard,
} from './problems.ts'
import { questionTitle } from './quest.ts'
import { expectMarks } from './stage-marks.ts'

// 既製のモデルを微調整して文を出す課題を, 5 つの段階で画面から通す部品.
// 文字起こし (journey-speech.spec.ts), 翻訳 (journey-translate.spec.ts), 画像の説明文
// (journey-caption.spec.ts) が使う. 段階の進め方と確かめることは 3 つで同じにする.
// 入力の種類ごとに違うもの (データ, 既製のモデル, 前処理の手順, 雛形, 正解の番号) は TextJourney に書く

/** ホームの下の, 5 つの段階の保存場所と学習のプロジェクト */
export const HOME = `${process.cwd()}/e2e/.work/home`

/** e2e/serve.sh が既製のモデルを手元のキャッシュに置いたか (transformers が無い環境では置かない) */
export function modelPlaced(model: string): boolean {
  const repo = `${HOME}/.cache/huggingface/hub/models--${model.replace('/', '--')}`
  return existsSync(repo)
}

/**
 * 判定のカードの見出しから, 結論の画面のバッジの語 (ML-Quest の verdict.py の LEVEL_BADGES) を返す.
 * 見出しは終わり方で色が決まる (problems.ts の VERDICT_TITLE)
 */
export function verdictLevel(title: string): string {
  if (/を上回りました$/.test(title)) return '良い'
  if (/と差があるとは言えません$/.test(title)) return '注意'
  if (RED_VERDICT_NAME.test(title)) return '失敗'
  throw new Error(`判定の見出しの色が分かりません: ${title}`)
}

/** ディレクトリの下から, 名前の合うファイルを全て返す (学習の実験の推論パッケージを探すため) */
export function findFiles(root: string, name: string): string[] {
  if (!existsSync(root)) return []
  return readdirSync(root).flatMap((entry) => {
    const full = path.join(root, entry)
    if (statSync(full).isDirectory()) return findFiles(full, name)
    return entry === name ? [full] : []
  })
}

/**
 * YAML の文から, 一番上の階層の鍵の下の行だけを返す (レシピと定義の手順やノードごとに確かめるため.
 * 画面のパッケージに YAML を読むライブラリが無いので, 行の字下げで切り出す)
 */
export function topBlock(text: string, key: string): string {
  const lines = text.split('\n')
  const start = lines.indexOf(`${key}:`)
  expect(start, `${key} がありません`).toBeGreaterThanOrEqual(0)
  const rest = lines.slice(start + 1)
  const end = rest.findIndex((line) => line !== '' && !/^[\s-]/.test(line))
  return rest.slice(0, end === -1 ? undefined : end).join('\n')
}

/**
 * YAML の文の中の, 鍵の下に並べた数の並び (「prefix:」の下の「- 257」の行など) を返す. 空の並びは
 * 「prefix: []」と 1 行で書かれるので, 空の並びを返す
 */
export function numberList(block: string, key: string): number[] {
  const lines = block.split('\n')
  const start = lines.findIndex((line) => line.trim() === `${key}:` || line.trim() === `${key}: []`)
  expect(start, `${key} がありません`).toBeGreaterThanOrEqual(0)
  if (lines[start].trim() === `${key}: []`) return []
  const numbers: number[] = []
  for (const line of lines.slice(start + 1)) {
    const found = /^\s*- (\d+)$/.exec(line)
    if (!found) break
    numbers.push(Number(found[1]))
  }
  return numbers
}

/** YAML の文の中の, 鍵に書いた数 (「pad: 256」など) を返す */
export function numberOf(block: string, key: string): number {
  const found = new RegExp(`^\\s*${key}: (\\d+)$`, 'm').exec(block)
  expect(found, `${key} がありません`).toBeTruthy()
  return Number(found![1])
}

/** YAML の文の中の, 鍵に書いた数か null (「eos: null」など) を返す. null のときは null を返す */
export function numberOrNullOf(block: string, key: string): number | null {
  const found = new RegExp(`^\\s*${key}: (\\d+|null)$`, 'm').exec(block)
  expect(found, `${key} がありません`).toBeTruthy()
  return found![1] === 'null' ? null : Number(found![1])
}

/** YAML の文の中の, 鍵に書いた語 (「decoding: ctc」など) を返す */
export function wordOf(block: string, key: string): string {
  const found = new RegExp(`^\\s*${key}: (\\w+)$`, 'm').exec(block)
  expect(found, `${key} がありません`).toBeTruthy()
  return found![1]
}

/**
 * 64 bit の整数の .npy を読む (ML-EDA が書き出す正解の文の番号の並び). 形と, 平らにした値を返す
 */
export function readInt64Npy(file: string): { shape: number[]; values: number[] } {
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

/** 文を出す通しの, 入力の種類ごとに違うところ */
export interface TextJourney {
  /** 作る問題の名前 */
  name: string
  /** e2e/serve.sh が作るデータのフォルダか表のファイルの名前 (SAMPLE_DATA の下. 学習と推論で兼ねる) */
  folder: string
  /** 表のファイルを入れる通しの, 入力の文の列 (正解の文の列と合わせて, 画面の問いに答えて選ぶ) */
  textColumn?: string
  /** データの件数 */
  rows: number
  /** 正解の文の列 */
  targetColumn: string
  /** e2e/serve.sh が手元のキャッシュに置く既製のモデルの名前 */
  model: string
  /** レシピの下書きと勧める同梱の例が使う既製のモデルの名前 */
  draftModel: string
  /** 1 件ごとの前処理の, 既製のモデルを使う手順 (ML-EDA の op) と, 下書きの手順の数 */
  itemOp: string
  itemCount: number
  /**
   * 既製のモデルを替えた後に, 1 件ごとの前処理の画面で書き足す引数 (欄の名前, レシピの鍵, 値). 波形を
   * そのまま受けるモデルでは, 長さをそろえる秒数を書く. 無ければ書き足さない
   */
  itemParams?: { label: string; key: string; value: string }[]
  /** 勧める同梱の例 (ML-ModelControl) */
  example: string
  /** 同梱の例の, 文を出すノードの名前と部品 */
  node: string
  unit: string
  /**
   * 書き出した正解の番号の並びの決まり. 手元の小さなモデルの tokenizer で決まる値を書く (レシピの値だけと
   * 比べると, 始まりの番号や正解の列を取り違えても通るため). decoding は ML-EDA がモデルの設定から決める
   * 戻し方 (1 語ずつ生成するモデルは autoregressive, CTC のモデルは ctc). prefix は文の前に付く始まりの
   * 番号, eos は文の後ろの終わりの番号 (ctc では足さないので null), pad は詰め物の番号 (ctc では空白を
   * 兼ねる). encode は正解の文を tokenizer の番号にする関数で, texts はデータに出る正解の文の全て
   */
  target: {
    decoding: 'autoregressive' | 'ctc'
    prefix: number[]
    eos: number | null
    pad: number
    encode: (text: string) => number[]
    texts: string[]
  }
  /**
   * データの入力が同じ中身の件を繰り返し, 推論で選ぶ件が全て学習に使った件と同じ中身になるか. そのときは
   * 推論の段階が正解と比べず, 理由を出す (学習に使った件で測った数は良く出すぎるため)
   */
  allLearned?: boolean
}

/** 結論の判定を学習のときの評価で出すときに, 正解と比べた数か比べなかった理由に続ける断り */
const TRUTH_REFERENCE = '結論の判定は、学習のときの評価で出しています。'

/**
 * 推論の段階が渡したデータの正解と比べた数 (ML-Inference が結果のファイル result.yaml の truth_metric に
 * 書く) を, 結論が参考の数として出すことを確かめる. 学習に使った件は学習のときのデータセットの指紋で
 * 見分けて外し, 外した件の数を添える. 比べる相手が無いので判定には使わず, 結論の判定は学習のときの評価で
 * 出すと断る. 全ての件が学習に使った件なら, 比べずにその理由を出す. metric は文の中の指標の名前
 * (英字の名前は前後に空白を置いた形)
 */
export async function expectTruthPoint(
  page: Page,
  metric: string,
  allLearned = false,
): Promise<void> {
  const resultId = /\/infer\/results\/([^/?]+)/.exec(page.url())?.[1]
  expect(resultId, '推論の結果の画面ではありません').toBeTruthy()
  const result = readFileSync(`${HOME}/.ml-provide/results/${resultId}/result.yaml`, 'utf-8')
  const truth = topBlock(result, 'truth_metric')
  const rows = numberOf(truth, 'rows')
  const learned = numberOrNullOf(truth, 'learned') ?? 0
  expect(learned, '学習に使った件を見分けられませんでした').toBeGreaterThan(0)
  if (allLearned) {
    expect(rows).toBe(0)
    await expect(
      page
        .getByText(
          `正解のある件は全て学習に使った件なので、正解と比べていません。${TRUTH_REFERENCE}`,
          {
            exact: true,
          },
        )
        .first(),
    ).toBeVisible()
    return
  }
  expect(rows, '学習に使っていない件がありません').toBeGreaterThan(0)
  const measured = new RegExp(
    `^渡したデータの、学習に使っていない ${rows} 件で測った${metric}は .+ です。` +
      `学習に使った ${learned} 件(と、.+)?は外しました。${TRUTH_REFERENCE}$`,
  )
  await expect(page.getByText(measured).first()).toBeVisible()
}

/**
 * テスト用の問題「解約の引き止め」から, 文を出す問題を問題の設定の段階の API で作り, 問題の画面を
 * 開く. データのフォルダを入れ, 正解の種類と出力の形を文, 目的の列を正解の文の列, 作り方を全体の
 * 微調整, 指標を CER, 意思決定を「しない」にする. 流れで問う任意の問いは「答えない」を記録する.
 * 表のファイルを入れる通しでは, 正解の文の列と入力の文の列に答えずに開き, 画面の問いに答えて選ぶ
 */
async function openTextProblem(page: Page, journey: TextJourney): Promise<string> {
  const api = '/api/problem/problems'
  const created = await page.request.post(api, { data: { example: '解約の引き止め' } })
  expect(created.status()).toBe(201)
  const { id } = (await created.json()) as { id: string }
  const problem = `${api}/${encodeURIComponent(id)}`
  const attached = await page.request.post(`${problem}/data`, {
    data: { path: `${SAMPLE_DATA}/${journey.folder}` },
  })
  expect(attached.ok(), `${journey.folder} のフォルダを入れられませんでした`).toBe(true)
  // 入れたデータの列 (ML-EDA が読むフォルダの列) のうち, 正解の文の列でないものを学習に使ってよい列にする
  const { questions } = (await attached.json()) as {
    questions: { id: string; value: unknown }[]
  }
  const columns = questions.find((q) => q.id === 'information.columns')?.value as string[]
  expect(columns).toContain(journey.targetColumn)
  const answers: [string, unknown][] = [
    ['ml.parts.0.target.kind', 'text'],
    ['ml.parts.0.output', 'text'],
    ['ml.parts.0.target.column', journey.textColumn ? null : journey.targetColumn],
    ['information.known', columns.filter((name) => name !== journey.targetColumn)],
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
  const renamed = await page.request.put(`${problem}/name`, { data: { name: journey.name } })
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
  await expect(page.getByRole('heading', { name: journey.name })).toBeVisible(STAGE_SHOWN)
  if (journey.textColumn) {
    await chooseColumn(page, 'ml.parts.0.target.column', journey.targetColumn)
    await chooseColumn(page, 'information.text_column', journey.textColumn)
  }
  return id
}

/** 確認の欄が次に答えるよう案内する問いへ移り, データからの候補を押して列を答える */
async function chooseColumn(page: Page, question: string, column: string): Promise<void> {
  const title = questionTitle(question)
  await expect(page.getByText(`の節の「${title}」です。`).first()).toBeVisible(STAGE_SHOWN)
  await page.getByRole('button', { name: 'この問いへ移る' }).first().click()
  const field = page.getByRole('combobox', { name: title })
  await expect(field).toHaveValue('')
  await page.getByRole('button', { name: column, exact: true }).click()
  await expect(field).toHaveValue(column)
}

/**
 * 文を出す問題を 5 つの段階で画面から通す. 段階の間で値やファイルを手で写さない. 確かめるのは次のこと.
 * - データの分析の段階で選んだ既製のモデルの名前とリビジョンが, レシピの 1 件ごとの前処理と正解の文の
 *   手順, 定義の文を出すノード, 推論パッケージの定義とレシピの写しに同じに残る. 定義の名前だけを替えると
 *   保存の前に止まる
 * - 正解の文が tokenizer で番号になって書き出され, 始まりの番号, 文の番号, 終わりの番号, 詰め物の順に並ぶ.
 *   CTC のモデルでは始まりと終わりの番号が無く, 文の番号の後ろを空白を兼ねる詰め物で埋める
 * - モデルの作成・選定の段階で勧める同梱の例が開いて保存でき, 学習・評価の段階で学習が終わる. 判定は灰で
 *   なく, 件ごとの比べを誤った文字の数で言い, 比べる相手に微調整の前のモデルが入る
 * - 推論パッケージの戻し方がレシピの戻し方に合う (CTC のモデルでは生成の手順が無く, 出力に空白の番号がある)
 * - 推論の段階で全ての件を推論する. 渡したデータの正解と比べた CER は比べる相手が無いので参考の数にし,
 *   結論は学習のときの判定と同じ色で出して, 結論のカードの文に学習の判定の見出しを入れる. 比べた数は
 *   学習に使った件を外して数える
 */
export async function runTextJourney(page: Page, journey: TextJourney): Promise<void> {
  const { model } = journey

  // 1. 問題の設定
  await openStudio(page)
  const opened = await openTextProblem(page, journey)
  const projectDir = await exportAndGo(page, journey.name, 'データの分析')

  // 2. データの分析: 問題の設定が入れたレシピの下書き (既製のモデルの 1 件ごとの前処理と, 正解の文を
  // 同じモデルの tokenizer で番号にする手順) が入った状態で始まる. 1 件ごとの前処理の既製のモデルの
  // 名前を手元の小さなモデルに替え, 正解の文の手順は画面の「そろえる」で同じモデルにする
  await expectRecipeOpened(page)
  await expect(
    page.getByRole('heading', { name: `1 件ごとの前処理 (${journey.itemCount})`, exact: true }),
  ).toBeVisible()
  const targetCard = page.getByRole('region', { name: '正解の文の手順', exact: true })
  await expect(targetCard).toBeVisible()
  const targetModel = targetCard.getByLabel('既製のモデルの名前', { exact: true })
  await expect(targetModel).toHaveValue(journey.draftModel)
  const itemCard = page.getByRole('region', { name: '1 件ごとの前処理', exact: true })
  const itemModel = itemCard.getByLabel('既製のモデルの名前', { exact: true })
  await expect(itemModel).toHaveValue(journey.draftModel)
  await itemModel.fill(model)
  await itemModel.press('Tab')
  for (const param of journey.itemParams ?? []) {
    const field = itemCard.getByLabel(param.label, { exact: true })
    await field.fill(param.value)
    await field.press('Tab')
  }
  const align = targetCard.getByRole('button', { name: `${model} にそろえる`, exact: true })
  await align.click()
  await expect(targetModel).toHaveValue(model)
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
  await expect(pretrainedRow).toContainText(model)
  const revision = /リビジョン ([0-9a-f]{40})/.exec(await pretrainedRow.innerText())?.[1]
  expect(revision, '書き出したデータセットのリビジョンがハッシュではありません').toBeTruthy()

  // 書き出したレシピの, 1 件ごとの前処理と正解の文の手順の両方に, 同じ名前とリビジョンが残る
  const dataset = `${projectDir}/outputs/dataset`
  const recipe = readFileSync(`${dataset}/recipe.yaml`, 'utf-8')
  const itemSteps = topBlock(recipe, 'item_steps')
  expect(itemSteps).toContain(`- op: ${journey.itemOp}`)
  expect(itemSteps).toContain(`    model: ${model}`)
  expect(itemSteps).toContain(`    revision: ${revision}`)
  // 書き足した引数は手順の引数の字下げ (当てはめた値の state より浅い) に残る
  for (const param of journey.itemParams ?? []) {
    expect(itemSteps).toContain(`\n  ${param.key}: ${param.value}\n`)
  }
  const targetSteps = topBlock(recipe, 'target_steps')
  expect(targetSteps).toContain('- op: pretrained_tokenizer')
  expect(targetSteps).toContain(`    model: ${model}`)
  expect(targetSteps).toContain(`    revision: ${revision}`)

  // 正解の文は tokenizer で番号の並びになって書き出される. 1 件は番号の並びと, 番号のある所を 1 にした
  // 印の 2 行. 並びは始まりの番号, 文の番号, 終わりの番号の順で (tokenizer が付けなければ ML-EDA が
  // 足す), 残りを詰め物で埋める. 終わりの番号と詰め物が同じモデルもあるので, 印で見分ける. CTC の
  // モデルでは始まりと終わりの番号を足さず, 詰め物の番号を空白 (blank) にも書く
  const { target } = journey
  expect(wordOf(targetSteps, 'decoding'), '戻し方がモデルで決まる値ではありません').toBe(
    target.decoding,
  )
  const prefix = numberList(targetSteps, 'prefix')
  expect(prefix, '始まりの番号が tokenizer で決まる値ではありません').toEqual(target.prefix)
  const eos = numberOrNullOf(targetSteps, 'eos')
  const pad = numberOf(targetSteps, 'pad')
  expect([eos, pad]).toEqual([target.eos, target.pad])
  expect(numberOrNullOf(targetSteps, 'blank')).toBe(target.decoding === 'ctc' ? pad : null)
  const end = eos === null ? [] : [eos]
  const length = numberOf(targetSteps, 'length')
  expect(readFileSync(`${dataset}/dataset.yaml`, 'utf-8')).toContain(
    'target_items: train_target_items.npy',
  )
  const targets = readInt64Npy(`${dataset}/train_target_items.npy`)
  const [rows, two, width] = targets.shape
  expect([two, width]).toEqual([2, length])
  const seen = new Set<string>()
  for (let row = 0; row < rows; row++) {
    const ids = targets.values.slice(row * 2 * width, row * 2 * width + width)
    const mask = targets.values.slice(row * 2 * width + width, (row + 1) * 2 * width)
    const text = target.texts.find((candidate) => {
      const expected = [...prefix, ...target.encode(candidate), ...end]
      return JSON.stringify(ids.slice(0, expected.length)) === JSON.stringify(expected)
    })
    expect(text, `${row} 件目の正解の番号が, どの正解の文の番号でもありません: ${ids}`).toBeTruthy()
    const used = prefix.length + target.encode(text!).length + end.length
    expect(ids.slice(used).every((id) => id === pad)).toBe(true)
    expect(mask).toEqual(Array.from({ length: width }, (_, k) => (k < used ? 1 : 0)))
    seen.add(text!)
  }
  expect([...seen].sort()).toEqual([...target.texts].sort())
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 勧める同梱の例が開き, 入力と出力を作ると, 文を出すノードの名前とリビジョンが
  // データセットと同じになり, 保存できる. 文を出すノードの名前だけを替えて送り直すと, 保存の前に止まる
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project.getByText(new RegExp(`役割に合う雛形 ${journey.example} を開きました`)),
  ).toBeVisible({ timeout: 20_000 })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  const made = project.getByRole('region', { name: 'データセットから入力と出力を作る' })
  await expect(made.getByRole('status')).toContainText('データセットから入れました', {
    timeout: 20_000,
  })
  await expect(made).toContainText(
    `${journey.node} の model_name を、データセットの前処理と同じ ${model} にしました。`,
  )
  await expect(made).toContainText(
    `${journey.node} の revision を、データセットの前処理と同じ ${revision} にしました。`,
  )
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  const saved = page.waitForRequest(
    (request) => request.method() === 'PUT' && request.url().endsWith('/api/model/project/model'),
  )
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  // 定義の文を出すノード (出力 logits を出すノード) に, レシピの正解の文の手順と同じ名前とリビジョンが残る
  const spec = readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')
  expect(spec).toContain(`outputs: {logits: '${journey.node}:logits'}`)
  const nodes = topBlock(spec, 'nodes')
  expect(nodes).toContain(`  ${journey.node}:\n    unit: ${journey.unit}\n`)
  expect(nodes).toContain(`model_name: ${model}`)
  expect(nodes).toContain(`revision: ${revision}`)

  // 画面が送った保存の要求を, 文を出すノードの名前だけを替えて送り直すと, 保存の前に止まり (409), 定義は
  // 書き換わらない. 1 件ごとの前処理と正解の文の tokenizer は同じモデルなので, 止めた理由は文を出す
  // ノードの 1 件にまとまる
  const body = JSON.parse((await saved).postData() ?? '{}') as {
    spec: { nodes: Record<string, { params: Record<string, unknown> }> }
  }
  const changed = structuredClone(body)
  changed.spec.nodes[journey.node].params.model_name = journey.draftModel
  const renamed = await page.request.put('/api/model/project/model', {
    data: { ...changed, overwrite: true },
  })
  expect(renamed.status()).toBe(409)
  const stopped = (await renamed.json()) as {
    detail: { kind: string; findings: { id: string }[] }
  }
  expect(stopped.detail.kind).toBe('pretrained')
  expect(stopped.detail.findings.map((item) => item.id)).toEqual([
    `nodes.${journey.node}.model_name`,
  ])
  expect(readFileSync(`${projectDir}/models/model.yaml`, 'utf-8')).toBe(spec)
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価: 全体の微調整を 2 エポック学習する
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
  // 判定のカードが出て, 灰でない. 指標が CER なので, 件ごとの比べは誤った文字の数で言う
  const verdict = verdictCard(page)
  await expect(verdict).toBeVisible(STAGE_SHOWN)
  await expect(verdict.getByRole('heading', { name: UNKNOWN_VERDICT })).toHaveCount(0)
  const trainingTitle = await verdict.getByRole('heading').first().innerText()
  await expect(verdict).toContainText('誤った文字の数')
  // カードが比べた相手として微調整の前のモデルを挙げるのは, そのモデルと誤った文字の数が違う件が 1 件でも
  // あったときだけ. どちらになるかは学習の結果しだいなので, 学習のスクリプトが書いた判定の表
  // (trivial_test.json) の, 指標の無い微調整の前のモデルの行と照らす
  const tables = findFiles(`${projectDir}/outputs`, 'trivial_test.json')
  expect(tables, '学習の実験に判定の表がありません').toHaveLength(1)
  const { rows: rivalRows } = JSON.parse(readFileSync(tables[0], 'utf-8')) as {
    rows: {
      trivial_kind: string
      metric: string | null
      better_rows: number | null
      worse_rows: number | null
    }[]
  }
  const before = rivalRows.find((row) => row.trivial_kind === 'before' && row.metric === null)
  expect(before, '判定の表に微調整の前のモデルの行がありません').toBeTruthy()
  const beforeDiffers = (before!.better_rows ?? 0) + (before!.worse_rows ?? 0) > 0
  const comparedBefore = verdict.getByText(/この判定は、.*微調整の前のモデル.*とだけ比べています。/)
  await expect(comparedBefore).toHaveCount(beforeDiffers ? 1 : 0)
  // 比べる相手の表 (評価のタブの trivial_test) には, 差の有無によらず, 微調整の前の既製のモデルの行が
  // CER の行と並んで出る
  const details = page.getByRole('region', { name: '詳しく見る', exact: true })
  await details.getByRole('button', { name: '詳しく見る', exact: true }).click()
  await page.getByRole('tab', { name: /^評価/ }).click()
  const rivals = page.getByRole('row').filter({
    hasText: `微調整の前の既製のモデル (${journey.node}: ${model})`,
  })
  await expect(rivals.filter({ hasText: 'CER' })).toHaveCount(1)
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論: 学習の実験に作った推論パッケージの定義とレシピの写しに, データセットのレシピと定義と同じ
  // 名前とリビジョンが残る. データのフォルダを推論すると全ての件を推論する (出る文の中身は乱数に近い小さな
  // モデルで決まるので確かめない)
  await reachBundle(page, journey.name)
  const bundles = findFiles(`${projectDir}/outputs`, 'inference.yaml').map((file) =>
    path.dirname(file),
  )
  expect(bundles, '学習の実験に推論パッケージがありません').toHaveLength(1)
  // 推論パッケージの戻し方は, レシピの戻し方に合う. 1 語ずつ生成するモデルは生成の手順 (greedy) を持ち,
  // 出力に空白の番号を持たない. CTC のモデルは生成の手順を持たず, 出力の空白の番号で刻みごとの番号を
  // 縮めてから文にする
  const manifest = readFileSync(path.join(bundles[0], 'inference.yaml'), 'utf-8')
  const outputBlock = topBlock(manifest, 'output')
  if (target.decoding === 'ctc') {
    expect(numberOf(outputBlock, 'blank')).toBe(pad)
    expect(manifest).toContain('\nprocedure: null\n')
  } else {
    expect(outputBlock).not.toContain('blank:')
    expect(wordOf(topBlock(manifest, 'procedure'), 'name')).toBe('greedy')
  }
  const bundledSpec = readFileSync(path.join(bundles[0], 'model_spec.yaml'), 'utf-8')
  expect(bundledSpec).toContain(`model_name: ${model}`)
  expect(bundledSpec).toContain(`revision: ${revision}`)
  const bundledRecipe = readFileSync(path.join(bundles[0], 'dataset', 'recipe.yaml'), 'utf-8')
  for (const key of ['item_steps', 'target_steps']) {
    const steps = topBlock(bundledRecipe, key)
    expect(steps).toContain(`    model: ${model}`)
    expect(steps).toContain(`    revision: ${revision}`)
  }
  // 入力が文のパッケージでは, ファイルと書いた文を切り替える「推論するデータ」の欄も出るので, 入力欄に絞る
  const source = page.getByRole('textbox', { name: /^推論するデータ/ })
  await source.locator('xpath=..').getByRole('button', { name: '選ぶ', exact: true }).click()
  const chooser = page.getByRole('dialog', { name: /^推論するデータ/ })
  await chooser.getByLabel('パス', { exact: true }).fill(SAMPLE_DATA)
  await chooser.getByRole('button', { name: '移動' }).click()
  await chooser
    .getByRole('list', { name: 'フォルダの中身' })
    // ファイルのボタンの名前には大きさ (373 B など) が続く
    .getByRole('button', {
      name: new RegExp(`^${journey.folder.replace('.', '\\.')}( [\\d.,]+ [A-Z]?B)?$`),
    })
    .click()
  await chooser.getByRole('button', { name: '選ぶ', exact: true }).click()
  await expect(source).toHaveValue(`${SAMPLE_DATA}/${journey.folder}`)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 120_000 })
  await showConclusion(page)
  await openResultDetails(page)
  await expect(
    page.getByText(new RegExp(`^${journey.rows} 件のうち ${journey.rows} 件を推論。$`)),
  ).toBeVisible({ timeout: 20_000 })
  // 渡したデータの正解と比べた CER は比べる相手が無いので参考の数にし, 結論は推論パッケージの元の学習の
  // 判定で出す. 結論の判定は灰でなく, 学習・評価の判定のカードと同じ色になり, カードの文に学習の判定の
  // 見出しが入り, 理由に学習のときの評価の文と, 比べた数に続けた断りが並ぶ
  const level = verdictLevel(trainingTitle)
  const conclusion = page.getByRole('region', { name: '結論', exact: true })
  await expect(conclusion.getByText(`この結果: ${level}`, { exact: true })).toBeVisible()
  await expect(conclusion).toContainText(`学習の評価で${trainingTitle}。`)
  await expect(page.getByText(`学習の評価: ${level}`, { exact: true }).first()).toBeVisible()
  await expectTruthPoint(page, ' CER ', journey.allLearned)
  await expect(
    page.getByText(/^学習のときの評価 \(学習に使っていない件\): /).first(),
  ).toContainText('誤った文字の数')
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)
}
