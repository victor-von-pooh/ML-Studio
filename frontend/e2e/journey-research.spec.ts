import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Locator, type Page } from '@playwright/test'

import {
  confirmText,
  defaultProjectDir,
  exportAndGo,
  modelDecide,
  openFold,
  openStudio,
  placeTrainingPython,
  pressExport,
  reachBundle,
  SAMPLE_DATA,
  showConclusion,
  STAGE_SHOWN,
} from './problems.ts'

// 研究の 5 つの問いを, 1 つのテーマで続けて通す: 公開の音声のモデルのどの層に声の高さが残るか → その層から組むと
// 話し方 (質問か平叙か) を当てられるか → 新しいモデルは途中で高さを失っていないか → 高さの数を足すと良くなるか →
// 使ってよいか. 確かめるのは, 選んだ層が次の問題に入ること, 評価用に取り分けた件が問い 2, 4, 5 で同じこと, 間に問い 3 を
// 挟んでも問い 2 のモデルが比べる相手に出ること, 問い 5 は問い 4 で選んだモデルをそのまま測り, 学習し直さずに答えられること,
// 言い切れないときに後から集めた件を足せること, 前の答えを変えると次の問いに見直しの知らせが出ること. どの問いも画面だけで進める
//
// モデルは e2e/serve.sh が手元のキャッシュに置く, 重みが乱数の小さな wav2vec2 (ネットワークに出ない). 声は高さが
// 決まった音で, 終わりが上がれば質問, 下がれば平叙. 高い声ほど質問が多いので, 高さの数も手がかりになる.
// 値の良し悪しは決まらないので, どの層やどのモデルが良いかは確かめない

/** e2e/serve.sh が置く小さな wav2vec2 の名前 (backend/tests/sample_audio_model.py の BASE_MODEL_NAME) */
const MODEL = 'ml-studio-e2e/tiny-wav2vec2'

/** e2e/serve.sh が小さな wav2vec2 を置く場所 (transformers が無い環境では置かない) */
const PLACED = path.join(
  process.cwd(),
  'e2e/.work/home/.cache/huggingface/hub',
  `models--${MODEL.replace('/', '--')}`,
)

/** 層ごとに測り終えるまで待つ時間. 初めて読むモデルとライブラリの読み込みを含む */
const MEASURED = { timeout: 480_000 }

/** 学習が終わるまで待つ時間 */
const LEARNED = { timeout: 600_000 }

/** 音声の 1 秒あたりの標本の数 (wav2vec2 が読む形) */
const RATE = 16_000

/** 種を決めた乱数 (流すたびに同じ声にするため) */
function seeded(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let mixed = Math.imul(state ^ (state >>> 15), state | 1)
    mixed ^= mixed + Math.imul(mixed ^ (mixed >>> 7), mixed | 61)
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296
  }
}

/** 終わりの 4 割で高さが変わる声を, 16 ビット, 1 チャンネルの WAV にする. rise が正なら上がり, 負なら下がる */
function voiceWav(pitch: number, rise: number, seconds: number, random: () => number): Buffer {
  const count = Math.round(RATE * seconds)
  const wav = Buffer.alloc(44 + count * 2)
  wav.write('RIFF', 0)
  wav.writeUInt32LE(36 + count * 2, 4)
  wav.write('WAVEfmt ', 8)
  wav.writeUInt32LE(16, 16)
  wav.writeUInt16LE(1, 20)
  wav.writeUInt16LE(1, 22)
  wav.writeUInt32LE(RATE, 24)
  wav.writeUInt32LE(RATE * 2, 28)
  wav.writeUInt16LE(2, 32)
  wav.writeUInt16LE(16, 34)
  wav.write('data', 36)
  wav.writeUInt32LE(count * 2, 40)
  let phase = 0
  for (let at = 0; at < count; at += 1) {
    const late = Math.max(0, at / count - 0.6)
    phase += (2 * Math.PI * pitch * (1 + rise * late)) / RATE
    wav.writeInt16LE(Math.round(11_000 * Math.sin(phase) + 1500 * (random() - 0.5)), 44 + at * 2)
  }
  return wav
}

/** 声のフォルダと, 1 件ずつの声の高さと話し方を書いた表 (metadata.csv) を作り, 場所を返す */
function makeVoices(name: string, count: number, seed: number, prefix: string): string {
  const folder = path.join(SAMPLE_DATA, name)
  mkdirSync(folder, { recursive: true })
  const random = seeded(seed)
  const rows = Array.from({ length: count }, (_, index) => {
    const file = `${prefix}${String(index).padStart(4, '0')}.wav`
    const pitch = Math.round(110 + random() * 290)
    const asks = random() < 1 / (1 + Math.exp(-(pitch - 250) / 25))
    const seconds = 0.5 + random() * 0.3
    writeFileSync(path.join(folder, file), voiceWav(pitch, asks ? 0.6 : -0.4, seconds, random))
    return `${file},${pitch},${asks ? '質問' : '平叙'}`
  })
  writeFileSync(
    path.join(folder, 'metadata.csv'),
    ['file_name,声の高さ,話し方', ...rows, ''].join('\n'),
  )
  return folder
}

/** 今の画面の問題の識別子 (画面の場所の project) */
function problemId(page: Page): string {
  return new URL(page.url()).searchParams.get('project')!
}

/** 測る欄で測り始め, 測り終わったら, 初めに選ばれている層を答えに入れて, その層の名前を返す */
async function measureLayers(question: Locator): Promise<string> {
  const form = question.getByRole('group', { name: '測る内容' })
  await form.getByRole('combobox', { name: '当てたい答えの列' }).fill('声の高さ')
  // 列の中身を読み終えると, 答えの形 (種類か数か) を選んでくれる. 選ぶ前に押すと, 測らずに欄へ移る
  await expect(form.getByRole('radio', { name: /^数/ })).toBeChecked(STAGE_SHOWN)
  await form.getByRole('button', { name: '測り始める' }).click()
  const item = question.getByTestId('layers-item').first()
  await expect(item).toHaveAttribute('data-state', 'done', MEASURED)
  const picked = await item
    .getByTestId('layers-picked')
    .getByText(/^選んでいる層: /)
    .innerText()
  await item.getByRole('button', { name: 'この層を答えに入れる' }).click()
  return picked.replace('選んでいる層: ', '')
}

/** データの分析の画面から, データセットを書き出して, モデルの作成・選定の段階のダイアログを開く */
async function exportDataset(page: Page): Promise<Locator> {
  await pressExport(page)
  await expect(
    page.getByRole('region', { name: '学習のプロジェクトへ書き出す' }).getByRole('status'),
  ).toContainText('学習のプロジェクトへ書き出しました', { timeout: 60_000 })
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(/\/model\?project=/, { timeout: 30_000 })
  const project = page.getByRole('dialog', { name: 'データセットと学習のプロジェクト' })
  await expect(project).toBeVisible(STAGE_SHOWN)
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', STAGE_SHOWN)
  return project
}

/** モデルの定義を保存し, 既定の設定で学習して, 元の声のフォルダで推論し, 結論の画面まで進める */
async function learnAndInfer(page: Page, project: Locator, name: string, voices: string) {
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', STAGE_SHOWN)
  placeTrainingPython(defaultProjectDir(name))
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  const settled = page.getByRole('main').getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible(LEARNED)
  expect(await settled.getAttribute('aria-label')).toBe('状態: 完了')
  await page.getByRole('button', { name: '推論の段階へ', exact: true }).click()
  await reachBundle(page, name)
  // 音声の問題では, 元のデータセットのテスト用の分割を選べないので, 同じ声の場所をもう一度書く
  await page.getByLabel(/^推論するデータ/).fill(voices)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 120_000 })
  await showConclusion(page)
}

/** 推論の結果の画面から, 答えを決める画面へ移る */
async function openAnswer(page: Page) {
  await page
    .getByRole('region', { name: '次にすること' })
    .getByRole('link', { name: '結論を確定して、次の問いへ進む' })
    .click()
  await expect(page).toHaveURL(/\/themes\/next\?project=/, { timeout: 30_000 })
}

/** 書き出した学習のコードが, 入力データを 2 つ以上読むか */
function readsMaterials(name: string): boolean {
  const code = path.join(defaultProjectDir(name), 'train.py')
  return existsSync(code) && readFileSync(code, 'utf8').includes('INPUT_PLACES')
}

test('層を選び, その層から組み, 高さの数を足して, 使ってよいかまで答える', async ({
  page,
}, testInfo) => {
  // 小さな wav2vec2 は transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !existsSync(PLACED),
    'transformers が無いので飛ばします (make extras EXTRAS="huggingface" で入れてから流す)',
  )
  test.setTimeout(1_500_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const tag = `${testInfo.repeatEachIndex}-${testInfo.retry}`
  const names = {
    build: `その層から組むと、話し方をよく当てられるか ${tag}`,
    pitch: `高さの数を足すと、もっと当てられるか ${tag}`,
    use: `このモデルを、話し方の仕分けに使ってよいか ${tag}`,
  }
  const voices = makeVoices(`research-${tag}`, 300, 1, 'v')
  const later = makeVoices(`research-later-${tag}`, 400, 7, 'w')
  await openStudio(page)

  // 1. 問い 1: 公開のモデルの層ごとに声の高さを測り, 選んだ層を答えに入れて, 次の問いの問題を作る
  await page.getByRole('link', { name: '問いから始める' }).click()
  await page
    .getByRole('textbox', { name: '目指すこと' })
    .fill(`話し方を聞き分けるモデルを作る ${tag}`)
  await page.getByRole('textbox', { name: '最初の問い' }).fill('声の高さはどの層に残るか')
  await page.getByRole('button', { name: 'この問いで始める' }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]+(\?.*)?$/)
  const theme = page.url()
  const questions = page.getByTestId('theme-question')
  const first = questions.first()
  await first.getByRole('button', { name: '答えを書く' }).click()
  await first.getByRole('button', { name: '測る内容を決める' }).click()
  await first.getByRole('textbox', { name: 'モデルの名前' }).fill(MODEL)
  await first.getByRole('textbox', { name: 'データの場所' }).fill(voices)
  const layer = await measureLayers(first)
  const answer = first.getByRole('form', { name: 'この問いの答え' })
  await answer
    .getByRole('textbox', { name: '分かったこと' })
    .fill('声の高さは、途中の層に残っている。')
  await answer.getByRole('textbox', { name: '次の問い' }).fill(names.build)
  await answer.getByRole('radio', { name: 'どれにするか' }).check()
  await answer
    .getByRole('textbox', { name: '比べるもの' })
    .fill('選んだ層から組んだモデル\n多いほうをいつも答える')
  await answer.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await expect(page).toHaveURL(/\/problem/, { timeout: 60_000 })
  const built = problemId(page)

  // 2. 問い 2 の問題の設定. データと, 元にする公開のモデルと層は, 問い 1 の答えから入っている
  const main = page.getByRole('main')
  await page.getByRole('radio', { name: /^モデルや仕組みを作る/ }).check()
  await confirmText(
    page.getByRole('textbox', { name: /何を作りたいですか/ }),
    '音声を聞いて、質問か平叙かを当てるモデル',
  )
  await page.getByRole('button', { name: '先へ進む', exact: true }).click()
  await main.getByText('はい', { exact: true }).click()
  await page.getByRole('button', { name: /^クラス分類/ }).click()
  await confirmText(page.getByRole('textbox', { name: /何を出させますか/ }), '質問か平叙か')
  await page.getByRole('button', { name: '話し方', exact: true }).click()
  await page.getByRole('button', { name: '質問', exact: true }).click()
  await confirmText(
    page.getByRole('textbox', { name: /比べる相手は何ですか/ }),
    'いつも多いほうを答える',
  )
  // 型のカード「クラス分類」を押しても, 選んだ層を使う作り方のまま
  await expect(page.getByRole('region', { name: '元にする公開のモデル' })).toContainText(
    `(${layer})`,
  )
  const answers = await page.request.get(`/api/problem/problems/${built}`)
  expect(JSON.stringify(await answers.json())).toContain('"method":"head"')
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /学習で見る指標/ })
    .click()
  await main.getByText('accuracy (大きいほど良い)', { exact: true }).click()
  await page.getByRole('button', { name: '先へ進む', exact: true }).click()
  await confirmText(
    page.getByRole('textbox', { name: /どうなれば成功ですか/ }),
    '10 件のうち 7 件より多く当てる',
  )
  await exportAndGo(page, names.build, 'データの分析')
  await expect(page).toHaveURL(/\/data\//, { timeout: 60_000 })

  // 3. 問い 2 のモデルを学習し, 評価用の件を取り分けて測り, 答えを確定する. 次の問いは, 問題を作らずに足す
  await learnAndInfer(page, await exportDataset(page), names.build, voices)
  await openAnswer(page)
  await expect(main).toContainText('モデルが学習に使っていない 45 件で測りました。', MEASURED)
  await page.getByRole('textbox', { name: '次の問い' }).fill('新しいモデルは途中で高さを失うか')
  await page.getByRole('radio', { name: 'どうなっているか' }).last().check()
  await page.getByRole('radio', { name: '問いだけを足す' }).check()
  await page.getByRole('button', { name: '確定して次の問いを足す' }).click()
  await expect(page).toHaveURL(theme, { timeout: 60_000 })

  // 4. 問い 3: 作ったモデルの層ごとに, 学習に使った件を除いて高さを測る
  const third = questions.nth(2)
  await third.getByRole('button', { name: '答えを書く' }).click()
  await third.getByRole('button', { name: '測る内容を決める' }).click()
  await third.getByRole('radio', { name: 'ML-Studio で作ったモデル' }).check()
  await third.getByRole('combobox', { name: '作ったモデル' }).selectOption({ index: 1 })
  await measureLayers(third)
  await expect(third.getByTestId('layers-item').first()).toContainText(
    'モデルが学習に使った 255 件は、除きました。',
  )
  const next = third.getByRole('form', { name: 'この問いの答え' })
  await next
    .getByRole('textbox', { name: '分かったこと' })
    .fill('頭の手前までは、高さを保っている。')
  await next.getByRole('textbox', { name: '次の問い' }).fill(names.pitch)
  await next.getByRole('radio', { name: 'どれにするか' }).check()
  await expect(next.getByRole('radio', { name: '前のモデルから続ける' })).toBeChecked()
  await next
    .getByRole('textbox', { name: '比べるもの' })
    .fill('音声だけのモデル\n音声と声の高さの列のモデル')
  await next.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await expect(page).toHaveURL(/\/problem/, { timeout: 120_000 })
  const pitched = problemId(page)

  // 5. 問い 4 の問題の設定. 評価用の件を除いた残りが渡っている
  await page.goto(`/overview?project=${pitched}`)
  await expect(main).toContainText(
    '評価に使う 45 件を除いた 255 件を、この問題に渡しました。',
    STAGE_SHOWN,
  )
  await page.goto(`/problem/problems/${pitched}?project=${pitched}&section=9`)
  await confirmText(
    page.getByRole('textbox', { name: /どうなれば成功ですか/ }),
    '音声だけのモデルより多く当てる',
  )
  await exportAndGo(page, names.pitch, 'データの分析')
  await expect(page).toHaveURL(/\/data\/sources\/[^/]+/, { timeout: 60_000 })
  expect(readsMaterials(names.pitch)).toBe(false)

  // 6. 声の高さの列を, 音声の横の入力データとして足す. 前に書き出した学習のコードは, 足した入力データを使わないと知らせる
  await openFold(page, /^調整する/)
  const materials = page.getByRole('region', { name: '書き出す入力データ' })
  await materials.getByRole('checkbox', { name: /^声の高さ/ }).check()
  await materials
    .getByRole('textbox', { name: '数と種類の列をまとめた入力データの名前' })
    .fill('pitch')
  await expect(main).toContainText(
    '「問題の設定に反映する」を押してから、学習のコードを書き出し直して',
  )
  await page.getByRole('button', { name: '問題の設定に反映する' }).click()
  await expect(main).toContainText(
    'このまま学習すると、足した入力データは使われません。問題の設定の段階で「書き出し直す」を押し、',
    STAGE_SHOWN,
  )

  // 7. 案内のとおり, 問題の設定の段階で学習のコードを書き出し直す. 入力データが変わったことが理由だと分かる
  await main.getByRole('button', { name: '問題の設定の段階へ' }).first().click()
  await expect(main).toContainText('一緒に使う入力データを足したか外しました。', STAGE_SHOWN)
  await main.getByRole('button', { name: '書き出し直す', exact: true }).first().click()
  const writing = page.getByRole('dialog')
  await writing.getByRole('checkbox', { name: /上書きする/ }).check()
  await writing.getByRole('button', { name: '書き出して次の段階へ', exact: true }).click()
  // 前に始めたデータがあると, 次の段階は一覧で止まるので, 反映した問題から始め直す
  await page
    .getByRole('link', { name: 'この問題から始める' })
    .or(page.getByRole('button', { name: 'この問題から始める' }))
    .first()
    .click()
  await expect(page).toHaveURL(/\/data\/sources\/[^/]+/, { timeout: 60_000 })
  expect(readsMaterials(names.pitch)).toBe(true)

  // 8. 高さの入力は足されるが, どこにもつながっていない. 学習へ進むボタンの近くで知らせるので, そこから
  // キャンバスへ移り, 音声の特徴と並べて, 頭につなぐ
  const project = await exportDataset(page)
  await expect(modelDecide(page)).toContainText('エラー 0 件')
  const unused = page.getByRole('note', { name: '使われていない入力' })
  await expect(unused).toContainText('入力 pitch は使われていません。')
  await unused.getByRole('button', { name: 'pitch をキャンバスで選ぶ' }).click()
  await expect(project).toBeHidden()
  await page.getByRole('button', { name: '部品の一覧を開く' }).click()
  await page.getByPlaceholder('部品を探す').fill('op.Concat')
  await page
    .getByRole('button', { name: /^op\.Concat/ })
    .first()
    .click()
  // 選んでいた pitch は, 部品を置いたときにつながる
  await page.getByLabel('xs に入力元を足す').selectOption({ label: 'norm (nn.BatchNorm1d)' })
  await page.locator('[data-id="head"]').click()
  const detail = page.getByRole('complementary', { name: '詳細' })
  await detail.getByLabel(/^input/).selectOption({ label: 'concat1 (op.Concat)' })
  const width = detail.getByLabel(/^in_features/)
  await width.fill('769')
  await width.press('Enter')
  await expect(modelDecide(page)).toContainText('エラー 0 件')
  await expect(unused).toHaveCount(0)
  await page.getByRole('button', { name: 'データセットと学習のプロジェクト' }).first().click()

  // 9. 学習して, 間に問い 3 を挟んだ問い 2 のモデルと, 同じ評価用の件で比べる
  await learnAndInfer(page, project, names.pitch, voices)
  await openAnswer(page)
  const same = 'どのモデルも学習に使っていない、評価用の同じ 45 件で測りました。'
  await expect(main).toContainText(same, MEASURED)
  await page.getByRole('textbox', { name: '気にしない差の範囲' }).fill('0.5')
  await expect(page.getByText('まだ答えを確定できません。', { exact: true })).toHaveCount(0)
  await page.getByRole('radio', { name: '新しいモデル' }).check()
  await page.getByRole('textbox', { name: '次の問い' }).fill(names.use)
  await page.getByRole('radio', { name: '使ってよいか' }).last().check()
  await expect(page.getByRole('radio', { name: '選んだモデルをそのまま使う' })).toBeChecked()
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname === '/themes/next' && ![null, pitched].includes(url.searchParams.get('project')),
    { timeout: 120_000 },
  )

  // 10. 問い 5. 学習も推論もせずに, 問い 4 で選んだモデルを, 同じ評価用の件で測った結果が出る
  await expect(page.getByRole('region', { name: '答えの元にするモデル' })).toContainText(
    `問題「${names.pitch}」で作ったモデルです。`,
    STAGE_SHOWN,
  )
  const measured = page.getByRole('region', { name: '測った結果' })
  await expect(measured).toContainText('モデルが学習に使っていない 45 件で測りました。', MEASURED)
  await expect(measured).toContainText('前の問いで選んだモデルを、作り直さずに測りました。')

  // 11. 線を値の幅の中に引くと言い切れず, 後から集めた声を足すよう案内する
  const row = page.getByRole('row', { name: /^前の問いで選んだモデル/ })
  const [low] = (await row.innerText()).match(/\d\.\d+(?=〜)/)!
  const line = page.getByRole('textbox', { name: '線', exact: true })
  await line.fill((Number(low) + 0.02).toFixed(3))
  await expect(page.getByText('まだ答えを確定できません。', { exact: true })).toBeVisible()
  const card = page.getByRole('region', { name: 'データを足して測り直す' })
  await card.getByRole('textbox', { name: '足すデータの場所' }).fill(later)
  await card.getByRole('button', { name: 'データを足して測り直す' }).click()
  const outcome = card.getByTestId('add-items-outcome')
  await expect(outcome).toContainText('評価に 400 件を足しました。', { timeout: 240_000 })
  await expect(outcome).toContainText('足したデータも入れて、測り直しました。', MEASURED)
  await expect(measured).toContainText('モデルが学習に使っていない 445 件で測りました。')

  // 12. 測り直した幅の下より低い線なら言い切れるので, 答えを確定する
  const [lower] = (await row.innerText()).match(/\d\.\d+(?=〜)/)!
  await line.fill((Number(lower) - 0.02).toFixed(3))
  // 新しい線で確かめ終わるまでは確定できない
  const decide = page.getByRole('button', { name: '確定する', exact: true })
  await expect(decide).toBeEnabled()
  await expect(page.getByRole('radio', { name: '使ってよい', exact: true })).toBeChecked()
  await page.getByRole('textbox', { name: '分かったこと' }).fill('線に届いたので、使ってよい。')
  await decide.click()
  await expect(page).toHaveURL(theme, { timeout: 60_000 })
  await expect(questions).toHaveCount(5)
  // 件を足した評価は, 足す前の評価とは別に残る
  const evaluation = (count: number) =>
    page.getByRole('listitem').filter({
      has: page.getByText(`${count} 件。次の問題には残りの 255 件を渡しました。`, { exact: true }),
    })
  await expect(evaluation(45)).toContainText('2 つ目の問い、4 つ目の問い')
  await expect(evaluation(445)).toContainText('5 つ目の問い')

  // 13. 問い 1 の層を選び直すと, その層から組んだ問い 2 に見直しの知らせが出る. 後の問いには, 問い 2 を答え直すまで出ない
  await first.getByRole('button', { name: '答えを見直す' }).click()
  const other = first.getByRole('group', { name: '答えに使う層' }).getByRole('radio')
  await other.and(page.locator(':not(:checked)')).first().press('Space')
  await expect(first.getByTestId('layers-picked')).not.toContainText(`選んでいる層: ${layer}`)
  await first.getByRole('button', { name: '確定する', exact: true }).click()
  const second = questions.nth(1)
  await expect(second).toContainText('見直しが必要です', STAGE_SHOWN)
  await expect(second).toContainText(`${layer} から始めましたが、1 つ目の問いの今の答えでは`)
  await expect(questions.nth(3)).not.toContainText('見直しが必要です')
  await page.goto(`/themes/next?project=${built}`)
  await expect(main).toContainText('モデルが学習に使っていない 45 件で測りました。', MEASURED)
  await page
    .getByRole('textbox', { name: '分かったこと' })
    .fill('組んだモデルは、多いほうをいつも答えるより当たる。')
  await page.getByRole('button', { name: '確定する', exact: true }).click()
  await expect(page).toHaveURL(theme, { timeout: 60_000 })
  await expect(third).toContainText('前提にした 2 つ目の問いの答えが変わりました。', STAGE_SHOWN)
  await expect(questions.nth(3)).toContainText(
    '比べる相手にした 2 つ目の問いの答えが変わりました。',
  )
  expect(errors).toEqual([])
})
