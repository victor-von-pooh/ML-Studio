import { test } from '@playwright/test'

import { modelPlaced, runTextJourney, type TextJourney } from './text-output.ts'

// 既製の画像の説明文のモデルを微調整する画像の説明文 (ML-Studio の docs/DESIGN.md の R36 の 3 つ目の組) を, 5 つの段階で
// 画面から通す. 確かめることは text-output.ts の runTextJourney に書いた. 画像は 1 件 1 ファイルの画像の
// フォルダで, 説明文は同じフォルダの正解の文の表 metadata.csv の text の列 (e2e/serve.sh が作る
// captions). 既製のモデルは e2e/serve.sh が手元のキャッシュに置く小さな ViT と GPT-2 の組 (画像の
// 前処理器と 1 バイト 1 語の tokenizer を持つ. ネットワークに出ない)

const JOURNEY: TextJourney = {
  name: '丸の色の説明文 (既製の重み)',
  folder: 'captions',
  rows: 24,
  targetColumn: 'text',
  // backend/tests/sample_seq2seq_models.py の CAPTION_MODEL
  model: 'ml-studio-e2e/tiny-vit-gpt2',
  draftModel: 'nlpconnect/vit-gpt2-image-captioning',
  itemOp: 'pretrained_image_processor',
  example: 'pretrained_image_to_text',
  node: 'vit_gpt2',
  unit: 'hf.AutoModelForImageTextToText',
}

test('既製の画像の説明文のモデルを微調整する画像の説明文を 5 つの段階で通す', async ({ page }) => {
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
  test.expect(errors).toEqual([])
})
