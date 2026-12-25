import { expect, test } from '@playwright/test'

import { modelPlaced, runTextJourney, type TextJourney } from './text-output.ts'

// 既製のモデルを微調整して画像の説明文を出す課題 (docs/DESIGN.md の「既製のモデルと部品の組」) を, 5 つの段階で
// 画面から通す. 段階の進め方と確かめることは text-output.ts の runTextJourney に書いた. 画像は 1 件 1
// ファイルの画像のフォルダで, 説明文は同じフォルダの正解の文の表 metadata.csv の text の列
// (e2e/serve.sh が作る captions). 既製のモデルは e2e/serve.sh が手元のキャッシュに置く小さな ViT と
// GPT-2 の組 (画像の前処理器と 1 バイト 1 語の tokenizer を持つ. ネットワークに出ない)

const JOURNEY: TextJourney = {
  name: '丸の色の説明文 (既製の重み)',
  folder: 'captions',
  rows: 24,
  targetColumn: 'text',
  // backend/tests/sample_seq2seq_models.py の CAPTION_MODEL
  model: 'ml-studio-e2e/tiny-vit-gpt2',
  draftModel: 'nlpconnect/vit-gpt2-image-captioning',
  itemOp: 'pretrained_image_processor',
  itemCount: 1,
  example: 'pretrained_image_to_text',
  node: 'vit_gpt2',
  unit: 'hf.AutoModelForImageTextToText',
  // GPT-2 と同じく, 始まりと終わりは <|endoftext|> (0) で, tokenizer は終わりの番号を付けず詰め物の語も
  // 持たない (ML-EDA が終わりの番号を足し, 終わりの番号で詰める). 見える ASCII の文字は文字の番号から
  // 32 を引いた番号で, 空白は 221 (GPT-2 の bytes_to_unicode の並び)
  target: {
    decoding: 'autoregressive',
    prefix: [0],
    eos: 0,
    pad: 0,
    encode: (text) => [...text].map((char) => (char === ' ' ? 221 : char.charCodeAt(0) - 32)),
    texts: ['red ball', 'blue ball'],
  },
}

test('既製のモデルを微調整して画像の説明文を 5 つの段階で通す', async ({ page }) => {
  // 小さなモデルは transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !modelPlaced(JOURNEY.model),
    'transformers が無いので飛ばします (make extras EXTRAS="huggingface" で入れてから流す)',
  )
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })
  await runTextJourney(page, JOURNEY)
  expect(errors).toEqual([])
})
