import { expect, test } from '@playwright/test'

import { modelPlaced, runTextJourney, type TextJourney } from './text-output.ts'

// 既製のモデルを微調整して文字起こしをする課題 (docs/DESIGN.md の「既製のモデルと部品の組」) を, 5 つの段階で
// 画面から通す. 段階の進め方と確かめることは text-output.ts の runTextJourney に書いた. 音声は
// e2e/serve.sh が作る speech (低い音に low, 高い音に high の文を付けた 8 kHz の音声と, 正解の文の表
// metadata.csv). 既製のモデルは e2e/serve.sh が手元のキャッシュに置く小さな Whisper (1 バイト 1 語の
// tokenizer を持つ. ネットワークに出ない)

const JOURNEY: TextJourney = {
  name: '音の高さの書き起こし (既製の重み)',
  folder: 'speech',
  rows: 24,
  targetColumn: 'text',
  // backend/tests/sample_audio_model.py の MODEL_NAME
  model: 'ml-studio-e2e/tiny-whisper',
  draftModel: 'openai/whisper-tiny',
  // 16 kHz にそろえる, 1 チャンネルにする, 既製のモデルの特徴の抽出
  itemOp: 'pretrained_feature_extractor',
  itemCount: 3,
  example: 'pretrained_speech_to_text',
  node: 'whisper',
  unit: 'hf.AutoModelForSpeechSeq2Seq',
  // 始まりは書き起こしの始まり, 英語, 書き起こし, 時刻なしの番号. 終わりと詰め物は <|endoftext|>.
  // 見える ASCII の文字は文字の番号から 33 を引いた番号 (GPT-2 の bytes_to_unicode の並び)
  target: {
    decoding: 'autoregressive',
    prefix: [257, 258, 261, 265],
    eos: 256,
    pad: 256,
    encode: (text) => [...text].map((char) => char.charCodeAt(0) - 33),
    texts: ['low', 'high'],
  },
}

test('既製のモデルを微調整して文字起こしを 5 つの段階で通す', async ({ page }) => {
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
