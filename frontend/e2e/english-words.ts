// 画面に残る英字のキーを文から探す部品 (e2e/english.ts が使う). ブラウザに依らないので, 単体テスト
// (src/test/englishKeys.test.ts) からも読む

/**
 * 英字のままでよい語 (全ての画面). 固有名詞, 単位, ファイルの形式と, 機械学習で普通に使う言葉 (loss, accuracy など).
 * 機械学習の言葉は, 使う人が普段から英字で呼ぶので訳さずに出す (docs/DESIGN.md の「段階をまたぐ言葉」)
 */
export const ALLOWED = new Set([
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
  // 機械学習の言葉. F1 は数字を含むので元から数えない
  'loss',
  'accuracy',
  'precision',
  'recall',
  // cross-entropy は - でつながるので元から数えない
  'auc',
  'mae',
  'rmse',
  'pinball',
])

/**
 * 英字のままでよい句. 句の中の語だけを許すと, 同じ語が別の所に出たときも見逃すので, 句ごと許す
 * (例: average precision の average だけを許すと「平均 (average)」も見逃す)
 */
export const ALLOWED_PHRASES = ['average precision']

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
  // 許した句は, 語を探す前に空白に置き換える
  const rest = ALLOWED_PHRASES.reduce(
    (current, phrase) =>
      current.replace(new RegExp(`(?<![\\w./-])${phrase}(?![\\w./-])`, 'gi'), ' '),
    text,
  )
  for (const pattern of PATTERNS)
    for (const match of rest.matchAll(pattern)) {
      const word = match[0]
      const inner = unwrap(word)
      if (/\d/.test(inner) || allowed.has(inner.toLowerCase())) continue
      found.add(word)
    }
  // 括弧の併記で見つけた語は, 括弧の中だけの語として 2 回数えない
  for (const word of [...found]) if (/^[(（]/.test(word)) found.delete(unwrap(word))
  return [...found].sort()
}
