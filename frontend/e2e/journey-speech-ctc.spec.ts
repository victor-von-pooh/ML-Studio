import { expect, test } from '@playwright/test'

import { modelPlaced, runTextJourney, type TextJourney } from './text-output.ts'

// 学習済みの CTC のモデル (wav2vec2 など) を微調整して文字起こしをする課題を, 5 つの段階で画面から通す.
// journey-speech.spec.ts と同じ音声のフォルダ speech と同じ段階の進め方 (text-output.ts の runTextJourney)
// で, 学習済みのモデルだけを替える. ML-EDA はモデルの設定の architectures から戻し方を ctc に決めるので,
// 正解の番号の並びには始まりと終わりの番号が付かず, 文の番号の後ろを空白を兼ねる詰め物で埋める.
// 学習済みのモデルは e2e/serve.sh が手元のキャッシュに置く小さな Wav2Vec2ForCTC (1 文字 1 語の tokenizer を
// 持つ. ネットワークに出ない). 波形をそのまま受けるモデルなので, 特徴の抽出に長さをそろえる秒数を書く

const JOURNEY: TextJourney = {
  name: '音の高さの書き起こし (CTC の学習済みの重み)',
  folder: 'speech',
  rows: 24,
  targetColumn: 'text',
  // backend/tests/sample_audio_model.py の CTC_MODEL_NAME
  model: 'ml-studio-e2e/tiny-wav2vec2-ctc',
  // 問題の設定の段階はまだモデルを知らないので, 下書きは Whisper のまま
  draftModel: 'openai/whisper-tiny',
  // 16 kHz にそろえる, 1 チャンネルにする, 学習済みのモデルの特徴の抽出
  itemOp: 'pretrained_feature_extractor',
  itemCount: 3,
  // speech の音声は 0.6 秒から 1 秒. 3 秒にそろえ, 出力の刻み (16 kHz の 3 秒で 149) を正解の並びの長さ
  // (レシピの下書きの 128) より多くする (詰めた無音は空白として学ぶ)
  itemParams: [{ label: '長さの秒数', key: 'seconds', value: '3' }],
  example: 'pretrained_speech_to_text_ctc',
  node: 'wav2vec',
  unit: 'hf.AutoModelForCTC',
  // 詰め物 (空白) は 0. 文字は語の区切りの印 | (4) の後ろに英小文字が a から並ぶ
  // (backend/tests/sample_audio_model.py の CTC_VOCAB の並び)
  target: {
    decoding: 'ctc',
    prefix: [],
    eos: null,
    pad: 0,
    encode: (text) =>
      [...text].map((char) => (char === ' ' ? 4 : char.charCodeAt(0) - 'a'.charCodeAt(0) + 5)),
    texts: ['low', 'high'],
  },
}

test('学習済みの CTC のモデルを微調整して文字起こしを 5 つの段階で通す', async ({ page }) => {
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
