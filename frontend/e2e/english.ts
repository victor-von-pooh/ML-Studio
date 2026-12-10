import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test, type Page } from '@playwright/test'

// 画面に残る英字のキーの検査 (journey の 3 つの spec で使う). 各段階の画面の見出し, 表の見出し,
// 次にすることのバー, ボタンの文字から, snake_case の語, 「(unknown)」のような英字の併記,
// 小文字だけの英単語を探す. 今は数が多いので, 画面ごとに見つけた数を english-baseline.json に
// 記録し, 記録より増えたら落とす (減ったときは記録を下げるよう出す).
// 記録を書き直すときは E2E_ENGLISH_UPDATE=1 を付けて journey を流す

/** 記録のファイル */
const BASELINE = join(process.cwd(), 'e2e', 'english-baseline.json')

/** 文字を取る要素 (見出し, 表の見出し, 次にすることのバー, ボタン, タブ) */
const TARGETS = [
  'h1',
  'h2',
  'h3',
  'h4',
  'th',
  '[role="columnheader"]',
  'button',
  '[role="button"]',
  '[role="tab"]',
  'section[aria-labelledby="next-step-name"]',
  '[data-testid="overview-next"]',
].join(', ')

/**
 * 英字のままでよい語. 固有名詞, 単位, ファイルの形式と, e2e/serve.sh が作るテスト用のデータの
 * 列の名前と値 (ユーザーが入れたデータの中身なので, 画面に出てよい)
 */
export const ENGLISH_ALLOWED = new Set([
  // 固有名詞と形式
  'csv',
  'png',
  'yaml',
  'json',
  'python',
  'pytorch',
  // 単位
  'px',
  'ms',
  'mb',
  'kb',
  'gb',
  // 解約の引き止め (churn.csv)
  'member_id',
  'plan',
  'months',
  'inquiries',
  'monthly_fee',
  'churned',
  'yes',
  'no',
  'basic',
  'standard',
  'premium',
  'churn',
  // 図形の写真の仕分け (shapes)
  'shapes',
  'circle',
  'square',
  // クーポンを配る相手 (coupons.csv, coupons_trial.csv)
  'customer_id',
  'age',
  'visits',
  'region',
  'coupon',
  'used',
  'purchased',
  'coupons',
  'coupons_trial',
  'north',
  'south',
  'west',
])

/** 英字のキーの形 (snake_case の語, 括弧の中の英字の併記, 小文字だけの英単語) */
const PATTERNS = [
  /(?<![\w./-])[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+(?![\w-])/g,
  /[(（]\s*[A-Za-z][A-Za-z ]*[A-Za-z]\s*[)）]/g,
  /(?<![\w./-])[a-z]{2,}(?![\w./-])/g,
]

/**
 * 文から英字のキーを探す (許可した語を除く). 括弧の併記は括弧の中の語で許可を見る
 *
 * @param text - 画面の文
 * @returns 見つけた語 (重複を除いた物)
 */
export function englishKeys(text: string): string[] {
  const found = new Set<string>()
  for (const pattern of PATTERNS)
    for (const match of text.matchAll(pattern)) {
      const word = match[0]
      const inner = word.replace(/^[(（]\s*|\s*[)）]$/g, '')
      if (ENGLISH_ALLOWED.has(inner.toLowerCase())) continue
      found.add(word)
    }
  // 括弧の併記で見つけた語は, 括弧の中だけの語として 2 回数えない
  for (const word of [...found])
    if (/^[(（]/.test(word)) found.delete(word.replace(/^[(（]\s*|\s*[)）]$/g, ''))
  return [...found].sort()
}

/** 記録 (画面の名前から, 見つけた数と語へ) */
type Baseline = Record<string, { count: number; words: string[] }>

function readBaseline(): Baseline {
  return existsSync(BASELINE) ? (JSON.parse(readFileSync(BASELINE, 'utf8')) as Baseline) : {}
}

/**
 * 今の画面の英字のキーを数え, 記録と比べる. 記録より多ければ落とし, 少なければ記録を下げるよう
 * 注記を出す. E2E_ENGLISH_UPDATE=1 のときは記録を書き直す
 *
 * @param page - ページ
 * @param screen - 画面の名前 (記録の鍵. 例「学習・評価の段階の実験の画面」)
 */
export async function checkEnglish(page: Page, screen: string): Promise<void> {
  const texts = await page.locator(TARGETS).evaluateAll((elements) =>
    // e2e の型には DOM が無いので, 使う 2 つだけを形で書く
    (elements as unknown as { checkVisibility?: () => boolean; innerText: string }[])
      .filter((element) => element.checkVisibility?.() ?? true)
      .map((element) => element.innerText),
  )
  const words = englishKeys(texts.join('\n'))
  const info = test.info()
  info.annotations.push({
    type: '英字',
    description: `${screen}: ${words.length} 件 ${words.join(' ')}`,
  })
  if (process.env.E2E_ENGLISH_UPDATE === '1') {
    const baseline = readBaseline()
    baseline[screen] = { count: words.length, words }
    const sorted = Object.fromEntries(
      Object.entries(baseline).sort(([a], [b]) => a.localeCompare(b)),
    )
    writeFileSync(BASELINE, `${JSON.stringify(sorted, null, 2)}\n`)
    return
  }
  const recorded = readBaseline()[screen]
  expect(
    recorded,
    `${screen} の英字の記録がありません. E2E_ENGLISH_UPDATE=1 で journey を流して記録してください`,
  ).toBeDefined()
  const added = words.filter((word) => !recorded!.words.includes(word))
  expect(
    words.length,
    `${screen} の英字が記録の ${recorded!.count} 件から増えました. 増えた語: ${added.join(', ')}`,
  ).toBeLessThanOrEqual(recorded!.count)
  if (words.length < recorded!.count)
    info.annotations.push({
      type: '英字が減った',
      description: `${screen}: ${recorded!.count} 件から ${words.length} 件に減りました. E2E_ENGLISH_UPDATE=1 で記録を下げてください`,
    })
}
