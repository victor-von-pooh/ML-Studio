import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import { verdictCard } from './problems.ts'

// 画面に残る英字のキーの検査 (journey の 3 つの spec で使う). 各段階の画面の見出し, 表の見出し,
// 次にすることのバー, ボタン, タブの文字から, snake_case の語, 「(unknown)」のような英字の併記,
// 小文字だけの英単語を探す. 探したいのは画面に漏れた英字のキー (expected_gain など) で, データの値は
// 対象でない. 今は残っている語が多いので, 画面ごとに見つけた語を english-baseline.json に記録し,
// 記録と違えば落とす (増えたときも, 減ったときも). 全ての画面の差を集めてから, テストの最後に 1 回だけ
// 落とす. 記録を書き直すときは E2E_ENGLISH_UPDATE=1 と --workers=1 を付けて journey を流し, 同じ PR に入れる

/** 記録のファイル */
const BASELINE = join(process.cwd(), 'e2e', 'english-baseline.json')

/** 文字を取る要素 (見出し, 次にすることのバー, ボタン, タブ). 表の見出しは別に取る */
const TARGETS = [
  'h1',
  'h2',
  'h3',
  'h4',
  'button',
  '[role="button"]',
  '[role="tab"]',
  'section[aria-labelledby="next-step-name"]',
  '[data-testid="overview-next"]',
].join(', ')

/** 表の見出し */
const HEADERS = 'th, [role="columnheader"]'

/** 英字のままでよい語 (全ての画面. 固有名詞, 単位, ファイルの形式) */
const ALLOWED = new Set([
  'csv',
  'png',
  'yaml',
  'json',
  'python',
  'pytorch',
  'px',
  'ms',
  'mb',
  'kb',
  'gb',
])

/**
 * 表の見出しでだけ許す語. e2e/serve.sh が作るテストのデータの列の名前と値で, ユーザーが入れたデータの中身なので,
 * データの表の見出し (列の名前, 「plan=basic」のような値ごとの列, 「p:yes」のような予測のクラスごとの列) に
 * 出てよい. 予測のクラスは学習の結果で変わるので, 数えると実行ごとに揺れる. 見出しの外に出たら数える
 */
const DATA_WORDS = new Set([
  // 解約の引き止め (churn.csv) の列の名前と値
  'member_id',
  'plan',
  'months',
  'inquiries',
  'monthly_fee',
  'churned',
  'basic',
  'standard',
  'premium',
  'yes',
  'no',
  // 図形の写真の仕分け (shapes) のクラス
  'circle',
  'square',
  // クーポンを配る相手 (coupons.csv, coupons_trial.csv) の列の名前と値
  'customer_id',
  'age',
  'visits',
  'region',
  'coupon',
  'used',
  'purchased',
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

/** 括弧の併記から括弧を外す */
const unwrap = (word: string) => word.replace(/^[(（]\s*|\s*[)）]$/g, '')

/**
 * 文から英字のキーを探す. 許可した語と, 数字を含む語 (時刻や識別子で, 実行ごとに変わる) は除く
 *
 * @param text - 画面の文
 * @param allowed - 許可する語 (小文字で比べる)
 * @returns 見つけた語 (重複を除いて並べたもの)
 */
export function englishKeys(text: string, allowed: ReadonlySet<string> = ALLOWED): string[] {
  const found = new Set<string>()
  for (const pattern of PATTERNS)
    for (const match of text.matchAll(pattern)) {
      const word = match[0]
      const inner = unwrap(word)
      if (/\d/.test(inner) || allowed.has(inner.toLowerCase())) continue
      found.add(word)
    }
  // 括弧の併記で見つけた語は, 括弧の中だけの語として 2 回数えない
  for (const word of [...found]) if (/^[(（]/.test(word)) found.delete(unwrap(word))
  return [...found].sort()
}

/** 記録を直す手順 (失敗の文に入れる) */
const UPDATE = 'E2E_ENGLISH_UPDATE=1 pnpm e2e --project=journey --workers=1'

/** 記録 (画面の名前から, 見つけた語へ) */
type Baseline = Record<string, string[]>

function readBaseline(): Baseline {
  return existsSync(BASELINE) ? (JSON.parse(readFileSync(BASELINE, 'utf8')) as Baseline) : {}
}

/**
 * 判定の色で中身が替わる所 (学習・評価の段階の判定のカード, 推論の結果の結論と, 当てにできるかの理由) に
 * 付ける目印. 小さなデータでは色が実行ごとに変わるので, この中は数えない
 */
const SKIP = 'data-e2e-english-skip'

/** 要素の文字を取る (見えているものだけ. 判定の色で替わる所の中は除く) */
async function textsOf(page: Page, selector: string): Promise<string[]> {
  const verdictParts = verdictCard(page).or(
    page.getByRole('region', { name: /^(結論|なぜ当てにできないか|当てにできる理由)$/ }),
  )
  await verdictParts.evaluateAll((cards, mark) => {
    for (const card of cards as unknown as {
      setAttribute: (name: string, value: string) => void
    }[])
      card.setAttribute(mark, '')
  }, SKIP)
  return page.locator(selector).evaluateAll(
    (elements, mark) =>
      // e2e の型には DOM が無いので, 使うものだけを形で書く
      (
        elements as unknown as {
          checkVisibility?: () => boolean
          innerText: string
          closest: (selector: string) => unknown
        }[]
      )
        .filter((element) => element.checkVisibility?.() ?? true)
        .filter((element) => element.closest(`[${mark}], [data-verdict]`) === null)
        .map((element) => element.innerText),
    SKIP,
  )
}

/** 今の画面の英字のキー. ignore の文字 (実行ごとに変わる名前) は除いてから探す */
async function readKeys(page: Page, ignore: readonly string[]): Promise<string[]> {
  const strip = (text: string) => ignore.reduce((rest, name) => rest.split(name).join(' '), text)
  const others = englishKeys(strip((await textsOf(page, TARGETS)).join('\n')))
  const headers = englishKeys(
    strip((await textsOf(page, HEADERS)).join('\n')),
    new Set([...ALLOWED, ...DATA_WORDS]),
  )
  return [...new Set([...others, ...headers])].sort()
}

/**
 * 今の画面の英字のキーを探し, 記録の語と比べる. 記録に無い語があったときも, 記録の語が消えていたときも,
 * テストの最後に落とす (記録を実際と合わせたまま残すため). E2E_ENGLISH_UPDATE=1 のときは記録を書き直す.
 * 描画の途中で読まないよう, 続けて 2 回読んで同じ語になるまで待つ
 *
 * @param page - ページ
 * @param screen - 画面の名前 (記録の鍵. 例「表の通し: 学習・評価の実験の画面」)
 * @param ignore - 実行ごとに変わる名前 (問題の名前, 学習のプロジェクトの名前, 推論パッケージの名前など)
 */
export async function checkEnglish(
  page: Page,
  screen: string,
  ignore: readonly string[] = [],
): Promise<void> {
  let last: string | null = null
  let words: string[] = []
  await expect
    .poll(
      async () => {
        words = await readKeys(page, ignore)
        const now = words.join(' ')
        const same = now === last
        last = now
        return same
      },
      { message: `${screen} の文字が落ち着きませんでした`, intervals: [500], timeout: 20_000 },
    )
    .toBe(true)
  test.info().annotations.push({
    type: '英字',
    description: `${screen}: ${words.length} 語 ${words.join(' ')}`,
  })
  if (process.env.E2E_ENGLISH_UPDATE === '1') {
    const baseline = readBaseline()
    baseline[screen] = words
    const sorted = Object.fromEntries(
      Object.keys(baseline)
        .sort()
        .map((key) => [key, baseline[key]]),
    )
    writeFileSync(BASELINE, `${JSON.stringify(sorted, null, 2)}\n`)
    return
  }
  const recorded = readBaseline()[screen]
  expect(recorded, `${screen} の英字の記録がありません. ${UPDATE} で記録してください`).toBeDefined()
  // 全ての画面の差を 1 回の流しで見られるよう, ここでは止めずに最後にまとめて落とす (expect.soft)
  const added = words.filter((word) => !recorded!.includes(word))
  const removed = recorded!.filter((word) => !words.includes(word))
  expect
    .soft(
      added,
      `${screen} に記録に無い英字が出ました. 画面の文を直してください. 意図した変更なら, ${UPDATE} で記録を直してください`,
    )
    .toEqual([])
  expect
    .soft(
      removed,
      `${screen} から記録の英字が消えました. ${UPDATE} で記録を同じ PR で直してください`,
    )
    .toEqual([])
}
