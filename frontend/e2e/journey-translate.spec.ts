import { expect, test, type Page } from '@playwright/test'

import { modelPlaced, runTextJourney, type TextJourney } from './text-output.ts'

// 学習済みのモデルを微調整して翻訳する課題を, 5 つの段階で画面から
// 通す. 段階の進め方と確かめることは text-output.ts の runTextJourney に書いた. 元の文 (かな) は 1 件
// 1 ファイルの文のフォルダで, 訳 (英語) は同じフォルダの正解の文の表 metadata.csv の translation の列
// (e2e/serve.sh が作る sentences). 同じ中身を 1 行に 1 組ずつ並べた表 (pairs.csv) でも, ファイルを分けずに
// 通す. 学習済みのモデルは e2e/serve.sh が手元のキャッシュに置く小さな Marian
// (1 文字 1 語の tokenizer を持つ. ネットワークに出ない)

/** 小さな Marian の詰め物の番号 (backend/tests/sample_seq2seq_models.py の語彙の最後. 語彙の数は元の文のかなで決まる) */
const MARIAN_PAD = 38

const JOURNEY: TextJourney = {
  name: '短い日本語の英訳 (学習済みの重み)',
  folder: 'sentences',
  rows: 24,
  targetColumn: 'translation',
  // 元の文は backend/tests/sample_data.py の SENTENCE_PAIRS の 4 つを繰り返すので, 推論で選ぶ件は全て学習に使った件と同じ中身になる
  allLearned: true,
  // backend/tests/sample_seq2seq_models.py の TRANSLATE_MODEL
  model: 'ml-studio-e2e/tiny-marian',
  draftModel: 'Helsinki-NLP/opus-mt-ja-en',
  itemOp: 'pretrained_tokenizer',
  itemCount: 1,
  example: 'pretrained_text_to_text',
  node: 'marian',
  unit: 'hf.AutoModelForSeq2SeqLM',
  // Marian と同じく, 始まりは詰め物の番号 (tokenizer に無いのでモデルの設定の decoder_start_token_id から
  // 取る), 終わりは 0. 文は語の区切りの印 (2) で始め, 空白も区切りの印にし, 英小文字は a を 3 とする
  target: {
    decoding: 'autoregressive',
    prefix: [MARIAN_PAD],
    eos: 0,
    pad: MARIAN_PAD,
    encode: (text) => [
      2,
      ...[...text].map((char) => (char === ' ' ? 2 : char.charCodeAt(0) - 'a'.charCodeAt(0) + 3)),
    ],
    texts: ['dog', 'cat', 'water', 'good night'],
  },
}

/** 元の文と訳を 1 行に並べた表で通すところ (番号やテンプレートは文のフォルダと同じ) */
const TABLE_JOURNEY: TextJourney = {
  ...JOURNEY,
  name: '対訳の表の英訳 (学習済みの重み)',
  folder: 'pairs.csv',
  textColumn: 'source',
}

/** 翻訳の課題を 5 つの段階で通し, 画面のエラーと想定しない確認が出ないことを見る */
async function runTranslate(page: Page, journey: TextJourney): Promise<void> {
  // 小さなモデルは transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ置く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(
    !process.env.CI && !modelPlaced(journey.model),
    'transformers が無いので飛ばします (make extras EXTRAS="huggingface" で入れてから流す)',
  )
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })
  await runTextJourney(page, journey)
  expect(errors).toEqual([])
}

test('学習済みのモデルを微調整して翻訳を 5 つの段階で通す', async ({ page }) => {
  await runTranslate(page, JOURNEY)
})

test('元の文と訳を並べた表 1 つで翻訳を 5 つの段階で通す', async ({ page }) => {
  await runTranslate(page, TABLE_JOURNEY)
})
