import { test } from '@playwright/test'

import { modelPlaced, runTextJourney, type TextJourney } from './text-output.ts'

// 既製の翻訳のモデルを微調整する翻訳 (ML-Studio の docs/DESIGN.md の R36 の 3 つ目の組) を, 5 つの段階で
// 画面から通す. 確かめることは text-output.ts の runTextJourney に書いた. 元の文は 1 件 1 ファイルの文の
// フォルダで, 訳は同じフォルダの正解の文の表 metadata.csv の translation の列 (e2e/serve.sh が作る
// sentences). 既製のモデルは e2e/serve.sh が手元のキャッシュに置く小さな Marian (1 文字 1 語の
// tokenizer を持つ. ネットワークに出ない)

const JOURNEY: TextJourney = {
  name: '短い英語の和訳 (既製の重み)',
  folder: 'sentences',
  rows: 24,
  targetColumn: 'translation',
  // backend/tests/sample_seq2seq_models.py の TRANSLATE_MODEL
  model: 'ml-studio-e2e/tiny-marian',
  draftModel: 'Helsinki-NLP/opus-mt-ja-en',
  itemOp: 'pretrained_tokenizer',
  example: 'pretrained_text_to_text',
  node: 'marian',
  unit: 'hf.AutoModelForSeq2SeqLM',
}

test('既製の翻訳のモデルを微調整する翻訳を 5 つの段階で通す', async ({ page }) => {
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
