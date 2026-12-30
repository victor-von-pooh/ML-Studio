import { cpSync, existsSync, mkdirSync, readdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import { openStudio, SAMPLE_DATA, STAGE_SHOWN } from './problems.ts'

// 「どうなっているか」の問いで, 公開の音声のモデルの層ごとに, 声の高さをどれだけ当てられるかを測り, 使う層を選んで
// 答えを確定する通し. 問題は作らず, 学習もしない. 測るのは推論の段階なので, 待つ間に画面を離れて戻っても続くこと,
// 答えに入れた後に元の測定が消えたら確定できず, 同じ内容で測り直せば確定できることも確かめる. 途中で, 種類の列に替えて,
// 前に空白の付いた種類を見つけられた割合で測り, その項目では手がかりがあるかを言わないことも確かめる.
// モデルは e2e/serve.sh が手元のキャッシュに置く, 重みが乱数の小さな wav2vec2 を写し, フォルダの場所で渡す
// (ネットワークに出ない). 値の良し悪しは決まらないので, どの層が一番良いかは確かめない

/** e2e/serve.sh が置く小さな wav2vec2 の場所 (backend/tests/sample_audio_model.py の BASE_MODEL_NAME) */
const SNAPSHOTS = path.join(
  process.cwd(),
  'e2e/.work/home/.cache/huggingface/hub/models--ml-studio-e2e--tiny-wav2vec2/snapshots',
)

/** 測り終えるまで待つ時間. 初めて読むモデルとライブラリの読み込みを含む */
const MEASURED = { timeout: 240_000 }

/** 音声の 1 秒あたりの標本の数 (wav2vec2 が読む形) */
const RATE = 16_000

/** 高さの決まった 1 秒足らずの音を, 16 ビット, 1 チャンネルの WAV にする */
function toneWav(pitch: number, seconds: number): Buffer {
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
  for (let at = 0; at < count; at += 1)
    wav.writeInt16LE(Math.round(12_000 * Math.sin((2 * Math.PI * pitch * at) / RATE)), 44 + at * 2)
  return wav
}

/** 音声のフォルダと, 1 件ずつの声の高さと高低を書いた表 (metadata.csv) を作り, 場所を返す. 高低の前には空白を付ける */
function makeVoices(name: string): string {
  const folder = path.join(SAMPLE_DATA, name)
  mkdirSync(folder, { recursive: true })
  const rows = Array.from({ length: 40 }, (_, index) => {
    const file = `${String(index).padStart(2, '0')}.wav`
    const pitch = 110 + ((index * 37) % 40) * 8
    writeFileSync(path.join(folder, file), toneWav(pitch, 0.5 + (index % 5) * 0.05))
    return `${file},${pitch}, ${pitch > 260 ? '高い' : '低い'}`
  })
  const table = ['file_name,声の高さ, 高低', ...rows, ''].join('\n')
  writeFileSync(path.join(folder, 'metadata.csv'), table)
  return folder
}

/** 小さな wav2vec2 を, 使う人が保存したモデルのように, 名前の付いたフォルダに写し, 場所を返す */
function placeModel(name: string): string {
  const folder = path.join(SAMPLE_DATA, name)
  // キャッシュの中は symlink のことがあるので, 中身を写す
  cpSync(path.join(SNAPSHOTS, readdirSync(SNAPSHOTS)[0]!), folder, {
    recursive: true,
    dereference: true,
  })
  return folder
}

/** 推論の段階が, 層ごとの測定を頼めるか (中身の無い頼みは, 頼めれば 422 で断られる) */
async function canMeasure(page: Page): Promise<boolean> {
  const reply = await page.request.post('/api/infer/layer-measurements', { data: {} })
  return reply.status() === 422
}

test('モデルの層ごとに声の高さを測り, 使う層を選んで, 答えを確定する', async ({
  page,
}, testInfo) => {
  // 小さな wav2vec2 は transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !existsSync(SNAPSHOTS),
    'transformers が無いので飛ばします (make extras EXTRAS="huggingface" で入れてから流す)',
  )
  test.setTimeout(900_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const tag = `${testInfo.repeatEachIndex}-${testInfo.retry}`
  const goal = `声の高さを変えられるようにする ${tag}`
  const model = placeModel(`small-wav2vec2-${tag}`)
  const voices = makeVoices(`voices-${tag}`)
  await openStudio(page)
  expect(await canMeasure(page), '推論の段階に, 層ごとの測定がありません').toBe(true)

  // 1. 問いから始め, 答えの欄を開く. 測る欄は「どうなっているか」の問いに出る
  await page.getByRole('link', { name: '問いから始める' }).click()
  await page.getByRole('textbox', { name: '目指すこと' }).fill(goal)
  await page
    .getByRole('textbox', { name: '最初の問い' })
    .fill('声の高さは、公開の音声のモデルのどの層に残っているか')
  await page.getByRole('button', { name: 'この問いで始める' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(goal)
  const theme = page.url()
  const question = page.getByTestId('theme-question').first()
  await question.getByRole('button', { name: '答えを書く' }).click()
  const card = question.getByRole('region', { name: 'モデルの層ごとに測る' })
  await card.getByRole('button', { name: '測る内容を決める' }).click()

  // 2. 書き足りないまま測ろうとすると, 足りない欄へ移る
  const form = card.getByRole('group', { name: '測る内容' })
  const name = form.getByRole('textbox', { name: 'モデルの名前' })
  await form.getByRole('button', { name: '測り始める' }).click()
  await expect(name).toBeFocused()
  await expect(name).toHaveAttribute('aria-invalid', 'true')

  // 3. モデル, データ, 当てたい答えの列だけを決めて測り始める (ほかは初めの値のまま)
  await name.fill(model)
  await form.getByRole('textbox', { name: 'データの場所' }).fill(voices)
  await form.getByRole('combobox', { name: '当てたい答えの列' }).fill('声の高さ')
  await form.getByRole('radio', { name: /^数/ }).check()
  await form.getByRole('button', { name: '測り始める' }).click()
  const items = card.getByRole('list', { name: '頼んだ測定' }).getByTestId('layers-item')
  await expect(items).toHaveCount(1, MEASURED)
  await expect(items.first()).toContainText(`small-wav2vec2-${tag} の層から「声の高さ」を当てる`)

  // 4. 測っている間に画面を離れて戻っても, 続きが出て, 測り終わる
  await openStudio(page)
  await page.goto(theme)
  await expect(items).toHaveCount(1, STAGE_SHOWN)
  await expect(items.first()).toHaveAttribute('data-state', 'done', MEASURED)
  await expect(items.first()).toContainText('40 件')

  // 5. 設定を直して, 種類の列の, 見つけられた割合でも測る. 列を替えると, 項目は決め直しになる
  await items.first().getByRole('button', { name: '設定を直して測る' }).click()
  const metric = form.getByRole('combobox', { name: '測り方の項目' })
  await expect(form).toContainText('見つかった列: 声の高さ、高低')
  await expect(metric).toHaveValue('mae')
  await form.getByRole('combobox', { name: '当てたい答えの列' }).fill('高低')
  await expect(form.getByRole('radio', { name: /^種類/ })).toBeChecked()
  await expect(metric).toHaveValue('accuracy')
  await metric.selectOption('recall')
  await expect(form).toContainText('この項目だけでは、層に手がかりがあるかは分かりません。')
  const positive = form.getByRole('combobox', { name: '見つけたい種類' })
  await positive.fill('高い')
  await expect(form).toContainText(
    '「高い」は、データに書いてある名前と、前か後ろの空白だけが違います。',
  )
  await positive.fill(' 高い')
  await form.getByRole('button', { name: '測り始める' }).click()
  await expect(items).toHaveCount(2, MEASURED)
  await expect(items.first()).toHaveAttribute('data-state', 'done', MEASURED)
  await expect(items.first().getByTestId('layers-headline')).toContainText(
    'この項目だけでは、層に「高低」の手がかりがあるかは分かりません。',
  )
  await expect(items.first().getByTestId('layers-picked')).not.toContainText('中身を見ない答え')
  // 新しい結果が出たら, 前の結果は閉じる. 答えに入れていないので, 確かめるとすぐに消せる
  await expect(items.last().getByTestId('layers-picked')).toBeHidden()
  await items.first().getByRole('button', { name: 'この測定を消す' }).click()
  await page.getByRole('dialog').getByRole('button', { name: '消す', exact: true }).click()
  await expect(items).toHaveCount(1)
  await expect(items.first()).toContainText('40 件')

  // 6. 初めは一番良い層を選んである. 矢印のキーで選び直し, 答えに入れる
  const layers = items.first().getByRole('group', { name: '答えに使う層' }).getByRole('radio')
  const count = await layers.count()
  expect(count).toBeGreaterThan(1)
  const best = layers.and(card.getByRole('radio', { name: /一番良い/ }))
  await expect(best).toHaveCount(1)
  await expect(best).toBeChecked()
  await best.press('ArrowDown')
  await expect(best).not.toBeChecked()
  const picked = await items
    .first()
    .getByTestId('layers-picked')
    .getByText(/^選んでいる層: /)
    .textContent()
  const layer = picked!.replace('選んでいる層: ', '')
  await items.first().getByRole('button', { name: 'この層を答えに入れる' }).click()
  await expect(items.first().getByText(`${layer} を選んだ表が、答えに入っています。`)).toBeFocused()

  // 7. 選んだ層と書いた文は, 画面を読み直しても残る
  const known = page.getByRole('textbox', { name: '分かったこと' })
  await known.fill('声の高さは、途中の層に残っていた。')
  await page.reload()
  await expect(known).toHaveValue('声の高さは、途中の層に残っていた。', STAGE_SHOWN)
  await expect(items.first()).toContainText(`${layer} を選んだ表が、答えに入っています。`)

  // 8. ほかの画面で測定が消されていると確定できず, 測った所へ戻れる
  const themeApi = `/api/studio/themes/${new URL(theme).pathname.split('/').at(-1)}`
  const { questions } = (await (await page.request.get(themeApi)).json()) as {
    questions: { id: string }[]
  }
  const measured = `${themeApi}/questions/${questions[0]!.id}/layers`
  const { items: asked } = (await (await page.request.get(measured)).json()) as {
    items: { id: string }[]
  }
  expect((await page.request.delete(`${measured}/${asked[0]!.id}`)).ok()).toBe(true)
  const confirm = page.getByRole('button', { name: '確定する', exact: true })
  await confirm.click()
  const refused = page.getByRole('alert').filter({ hasText: '確定できませんでした。' })
  await refused.getByRole('button', { name: '層ごとに測った結果を見直す' }).click()
  await expect(card).toContainText('答えに入れた表の元の測定が、この問いにありません。')
  await expect(items).toHaveCount(0)

  // 9. 測る内容は残っているので, 列を戻すだけで測り直せる. 同じ結果なので, 答えに入れた表はそのまま使える
  await card.getByRole('button', { name: '測る内容を決める' }).click()
  await expect(name).toHaveValue(model)
  await form.getByRole('combobox', { name: '当てたい答えの列' }).fill('声の高さ')
  await expect(metric).toHaveValue('mae')
  await form.getByRole('button', { name: '測り始める' }).click()
  await expect(items.first()).toHaveAttribute('data-state', 'done', MEASURED)
  await expect(items.first()).toContainText(`${layer} を選んだ表が、答えに入っています。`)
  await expect(card).not.toContainText('答えに入れた表の元の測定が、この問いにありません。')
  await confirm.click()

  // 10. 確定した答えに, 層ごとの値と, 選んだ層が残る
  await expect(page.getByRole('form', { name: 'この問いの答え' })).toHaveCount(0)
  await expect(question).toContainText('声の高さは、途中の層に残っていた。')
  const table = question.getByRole('table', { name: /層ごとに「声の高さ」を読み取ったとき/ })
  for (let at = 0; at < count; at += 1)
    await expect(table.getByRole('rowheader', { name: `層 ${at}`, exact: true })).toHaveCount(1)
  await question.getByText('限界と根拠を見る').click()
  await expect(question).toContainText(`選んだ層: ${layer}`)
  expect(errors).toEqual([])
})
