import type { NameTable } from './names'
import {
  latestOf,
  questionNameOf,
  sameValue,
  tablesOf,
  type MeasuredTable,
  type NumberRow,
  type Numbers,
  type NumbersEvidence,
  type Question,
  type Theme,
} from './themes'

// 答えの根拠にする数の表の値. 書いたままの欄の値を持ち, 貼り付けた文を行にし, 足りない所を探し, 送る形にする.
// ML-Studio が測った表は直せないので, 欄の値にせず, 残っている形のまま持って送る

/** 数の表の 1 行の欄 (書いたままの文) */
export interface NumberLine {
  name: string
  value: string
  low: string
  high: string
  count: string
}

/** 1 行の欄の並び (貼り付ける表の列の並びも同じ) */
export const LINE_KEYS = ['name', 'value', 'low', 'high', 'count'] as const

/** 1 行の欄の名前 */
export const LINE_LABELS: Readonly<Record<keyof NumberLine, string>> = {
  name: '名前',
  value: '値',
  low: '下',
  high: '上',
  count: '件数',
}

/** 数の表の欄 */
export interface NumbersForm {
  what: string
  how: string
  unit: string
  counted: string
  measured_on: string
  rows: NumberLine[]
  /** 貼り付けたまま, まだ行に足していない文 (気付かずに確定して失わないように, 欄の値として持つ) */
  pasted: string
}

/** 答えに添える数の表. 使う人が書く表は欄の値で, 測った表は残っている形のまま持つ */
export type AnswerTable = NumbersForm | MeasuredTable

/** 測った表か (欄の値にすると, どこから来た数かが失われる) */
export const isMeasured = (table: AnswerTable | Numbers): table is MeasuredTable =>
  'source' in table && table.source !== null

/** まだ何も書いていない行 */
export const EMPTY_LINE: NumberLine = { name: '', value: '', low: '', high: '', count: '' }

/** まだ何も書いていない数の表 */
export const EMPTY_NUMBERS: NumbersForm = {
  what: '',
  how: '',
  unit: '',
  counted: '',
  measured_on: '',
  rows: [EMPTY_LINE],
  pasted: '',
}

/** 1 つの表に書ける行の数 */
const MOST_ROWS = 200

const isBlank = (value: string) => value.trim() === ''

/** 数の書き方. 「,」は, 3 桁ごとの区切りとして正しい位置にあるときだけ許す */
const NUMBER = /^[+-]?((\d+|[1-9]\d{0,2}(,\d{3})+)(\.\d*)?|\.\d+)(e[+-]?\d+)?$/i

/**
 * 欄の文を数にする (空は null, 数でなければ undefined)
 *
 * 誤った数を残すほうが断るより悪いので, 決まった書き方だけを読む. ほかの欄で使う `numberOf` は, 小数点に「,」を
 * 使う「0,74」を 74 と, 注の番号が付いた「0.74¹」を 0.741 と読む
 */
export function readNumber(value: string): number | null | undefined {
  const text = value
    .trim()
    .replaceAll(/[！-～]/g, (char) => String.fromCharCode(char.charCodeAt(0) - 0xfee0))
    .replaceAll('\u2212', '-')
  if (text === '') return null
  const found = NUMBER.test(text) ? Number(text.replaceAll(',', '')) : Number.NaN
  return Number.isFinite(found) ? found : undefined
}

/** 数を, 書いたとおりの桁まで 3 桁ごとに区切って出す (とても小さい数は, 0 に見えないように 1e-25 の形で出す) */
export const writtenNumber = (value: number) =>
  value !== 0 && Math.abs(value) < 1e-6
    ? String(value)
    : (value || 0).toLocaleString('ja-JP', { maximumFractionDigits: 20 })

/** 桁をそろえても 0 や同じ数に見えるときに, 足す桁の上限 */
const EXTRA_DIGITS = 6

/**
 * 測った表の数の出し方を決める. 測った数は 16 桁あり, そのままでは行どうしを見比べられないので, 表の全ての値と
 * 幅を同じ桁に丸める. 有効数字は, 最も大きい数で 3 桁 (1 までの数だけの表では, 割合と同じく小数 3 桁から). 整数の
 * 桁は丸めない. 0 でない数が 0 に見えるか, 幅の両端が同じ数に見える間は, 桁を足す. 大きい数に桁を合わせると,
 * 小さい値どうしの違いが消えるので, 有効数字が 3 桁に届かない値が, ほかの行の違う値と同じ数に見える間も足す.
 * 送る数と残す数は丸めない
 */
export function measuredNumber(rows: readonly NumberRow[]): (value: number) => string {
  const pairs = rows.map(({ value, low, high }) => [value, low ?? value, high ?? value] as const)
  const largest = Math.max(...pairs.flat().map(Math.abs))
  if (!(largest >= 1e-6)) return (value) => (value || 0).toPrecision(3).replace(/^0\.00$/, '0')
  const wanted = Math.max(2 - Math.floor(Math.log10(largest)), largest <= 1 ? 3 : 0)
  const shownWith = (digits: number) => (value: number) =>
    (Number(value.toFixed(digits)) || 0).toLocaleString('ja-JP', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    })
  const hides = (digits: number) => {
    const shown = shownWith(digits)
    return pairs.some(
      ([value, low, high]) =>
        [value, low, high].some((item) => item !== 0 && shown(item) === shown(0)) ||
        (low !== high && shown(low) === shown(high)),
    )
  }
  const blurs = (digits: number) => {
    const short = pairs
      .map(([value]) => value)
      .filter((value) => Math.round(Math.abs(value) * 10 ** digits) < 100)
    return new Set(short.map(shownWith(digits))).size < new Set(short).size
  }
  const extra = Array.from({ length: EXTRA_DIGITS }, (_, more) => wanted + more)
  const digits = extra.find((item) => !hides(item) && !blurs(item)) ?? wanted + EXTRA_DIGITS
  return shownWith(digits)
}

/** 何も書いていない行か (確定するときは, 無いものとする) */
export const isBlankLine = (line: NumberLine) => LINE_KEYS.every((key) => isBlank(line[key]))

/** 書いた物が 1 つも無い数の表か (消えても困らないもの) */
export const isBlankForm = (form: AnswerTable): boolean =>
  !isMeasured(form) &&
  [form.what, form.how, form.unit, form.counted, form.measured_on, form.pasted].every(isBlank) &&
  form.rows.every(isBlankLine)

/** 残した数の表を, 画面で持つ形にする (書いた表は直せるように欄の値へ戻し, 測った表はそのまま持つ) */
export const answerTableOf = (numbers: Numbers): AnswerTable =>
  isMeasured(numbers) ? numbers : numbersFormOf(numbers)

/** 残した数の表の値を, 欄に書く文にする */
export const numbersFormOf = (numbers: Numbers): NumbersForm => {
  const textOf = (value: string | number | null | undefined) => (value == null ? '' : String(value))
  return {
    what: numbers.what,
    how: numbers.how,
    unit: textOf(numbers.unit),
    counted: textOf(numbers.counted),
    measured_on: textOf(numbers.measured_on),
    rows: numbers.rows.map((row) => ({
      name: row.name,
      value: textOf(row.value),
      low: textOf(row.low),
      high: textOf(row.high),
      count: textOf(row.count),
    })),
    pasted: '',
  }
}

/** 欄の値を送る形にする (数になっていない欄は `numbersErrors` が先に止める) */
export function numbersBody(form: NumbersForm): Numbers {
  const textOf = (value: string) => (isBlank(value) ? null : value.trim())
  const rows = form.rows
    .filter((line) => !isBlankLine(line))
    .map((line): NumberRow => ({
      name: line.name.trim(),
      value: readNumber(line.value) ?? Number.NaN,
      low: readNumber(line.low) ?? null,
      high: readNumber(line.high) ?? null,
      count: readNumber(line.count) ?? null,
    }))
  return {
    what: form.what.trim(),
    how: form.how.trim(),
    // 欄に書くのは, 使う人が手で入れた数だけ
    origin: 'manual',
    source: null,
    unit: textOf(form.unit),
    counted: textOf(form.counted),
    measured_on: textOf(form.measured_on),
    rows,
  }
}

/** 答えに添える数の表を送る形にする */
const tableBody = (table: AnswerTable): Numbers => (isMeasured(table) ? table : numbersBody(table))

/** 残した数の表を, 比べられるように, 書いていない項目の有る無しをそろえた形にする */
export const settledTable = (numbers: Numbers): Numbers => tableBody(answerTableOf(numbers))

/** 数の表を, 送る根拠の形にする */
export const numbersEvidence = (tables: AnswerTable[]): NumbersEvidence[] =>
  tables.map((table) => ({
    kind: 'numbers',
    id: null,
    problem: null,
    text: null,
    numbers: tableBody(table),
  }))

/** 答えに添える数の表が, 前に確定した答えの数の表と同じか */
export const isSameTables = (tables: AnswerTable[], kept: Numbers[]): boolean =>
  tables.every((table) => isMeasured(table) || isBlank(table.pasted)) &&
  sameValue(tables.map(tableBody), kept.map(settledTable))

/** 測った表に付いている, 測った側の知らせ (同じ文は 1 つにまとめる) */
export const measuredNotes = (tables: (AnswerTable | Numbers)[]): string[] => [
  ...new Set(tables.flatMap((table) => (isMeasured(table) ? table.source.notes : []))),
]

/**
 * 数の表のある答えの限界に, 必ず残す文 (足すのは ML-Studio. 確定する前に見せるために, 同じ決まりで選ぶ. 決まりを
 * 変えるときは, backend/src/ml_studio/theme_outside.py の number_limits も直す)
 *
 * @param tables - 答えに添える数の表
 * @param texts - 名前の表の number_limits
 */
export function tableLimits(tables: AnswerTable[], texts: NameTable): string[] {
  const measured = tables.filter(isMeasured).flatMap((table) => table.rows)
  const written = tables
    .flatMap((table) => (isMeasured(table) ? [] : table.rows))
    .filter((line) => !isBlankLine(line))
  const needed: Record<string, boolean> = {
    origin: written.length > 0 && measured.length === 0,
    mixed: written.length > 0 && measured.length > 0,
    range:
      written.some((line) => isBlank(line.low) || isBlank(line.high)) ||
      measured.some((row) => row.low === null || row.high === null),
    count:
      written.some((line) => isBlank(line.count)) || measured.some((row) => row.count === null),
  }
  return [
    ...Object.entries(texts).flatMap(([key, text]) => (needed[key] ? [text] : [])),
    ...measuredNotes(tables),
  ]
}

/** 1 行の, 直してほしい欄とその文 */
export interface LineError {
  key: keyof NumberLine
  text: string
}

/** 数の表の, 直してほしい所 */
export interface NumbersErrors {
  what?: string
  how?: string
  /** 行の数について */
  rows?: string
  pasted?: string
  /** 直してほしい行 (キーは行の位置) */
  lines: Readonly<Record<number, LineError>>
}

/** 1 行の足りない所 (1 つずつ直せるように, 初めの 1 つだけを返す. 無ければ null) */
function lineError(line: NumberLine, others: readonly string[]): LineError | null {
  const [value, low, high, count] = [line.value, line.low, line.high, line.count].map(readNumber)
  const name = line.name.trim()
  if (name === '') return { key: 'name', text: '何の値かが分かる名前を書いてください。' }
  if (others.includes(name))
    return { key: 'name', text: `「${name}」がほかの行にもあります。名前を変えてください。` }
  if (value === null) return { key: 'value', text: '値を書いてください。' }
  if (value === undefined) return { key: 'value', text: `値の${unreadNumber(line.value)}` }
  if (low === undefined) return { key: 'low', text: `下の${unreadNumber(line.low)}` }
  if (high === undefined) return { key: 'high', text: `上の${unreadNumber(line.high)}` }
  if (low === null && high !== null)
    return { key: 'low', text: '下も書くか、上を空にしてください。' }
  if (high === null && low !== null)
    return { key: 'high', text: '上も書くか、下を空にしてください。' }
  if (low != null && low > value!) return { key: 'low', text: '下は、値以下の数にしてください。' }
  if (high != null && high < value!)
    return { key: 'high', text: '上は、値以上の数にしてください。' }
  if (count === undefined) return { key: 'count', text: `件数の${unreadNumber(line.count)}` }
  if (count != null && (!Number.isInteger(count) || count < 1))
    return { key: 'count', text: '件数は 1 以上の整数で書いてください。' }
  return null
}

/** 数として読めないことの文 (欄の名前と「の」に続ける) */
const unreadNumber = (text: string) =>
  `「${text.trim()}」を数として読めません。${/[%％]/.test(text) ? '% は外して、単位の欄に書いてください。' : '数だけを書いてください。'}`

/**
 * 数の表の足りない所を探す
 *
 * @param form - 欄の値
 * @returns 直してほしい所 (足りていれば null)
 */
export function numbersErrors(form: NumbersForm): NumbersErrors | null {
  const written = form.rows.filter((line) => !isBlankLine(line)).length
  const lines = Object.fromEntries(
    form.rows.flatMap((line, at) => {
      if (isBlankLine(line)) return []
      const others = form.rows.slice(0, at).map((item) => item.name.trim())
      const error = lineError(line, others)
      return error === null ? [] : [[at, error] as const]
    }),
  )
  const errors: NumbersErrors = {
    ...(isBlank(form.what) ? { what: '何の数かを書いてください。' } : {}),
    ...(isBlank(form.how) ? { how: 'どうやって測ったかを書いてください。' } : {}),
    ...(isBlank(form.pasted)
      ? {}
      : {
          pasted:
            'この欄の行は、まだ表に入っていません。「貼り付けた行を足す」を押すか、要らなければ欄を空にしてください。',
        }),
    ...(written === 0
      ? { rows: '数を 1 行以上書いてください。数の表が要らなければ、表を消してください。' }
      : written > MOST_ROWS
        ? { rows: `1 つの表に書けるのは ${MOST_ROWS} 行までです。今は ${written} 行あります。` }
        : {}),
    lines,
  }
  return Object.keys(errors).length === 1 && Object.keys(lines).length === 0 ? null : errors
}

/** 答えに添える数の表に, 直してほしい所があるか (測った表は直せないので見ない) */
export const hasTableErrors = (tables: AnswerTable[]): boolean =>
  tables.some((table) => !isMeasured(table) && numbersErrors(table) !== null)

/** 貼り付けた文の 1 行 */
interface PastedLine {
  /** 貼り付けたままの文 */
  raw: string
  cells: string[]
}

/**
 * 貼り付けた文を, 渡した文字 (タブか「,」) で行と欄に分ける. 表計算ソフトは, 改行か区切りの入った
 * 欄を「"」で囲むので, その中の改行と区切りは欄の中身とする
 */
function pastedLines(text: string, mark: string): PastedLine[] {
  const lines: PastedLine[] = []
  let line: PastedLine = { raw: '', cells: [''] }
  let quoted = false
  const write = (char: string) => {
    line.cells[line.cells.length - 1] += char
  }
  const source = `${text.replaceAll(/\r\n?/g, '\n')}\n`
  for (let at = 0; at < source.length; at += 1) {
    const char = source[at]!
    if (char === '\n' && !quoted) {
      lines.push(line)
      line = { raw: '', cells: [''] }
      continue
    }
    line.raw += char
    if (quoted && char === '"' && source[at + 1] === '"') {
      line.raw += '"'
      write('"')
      at += 1
    } else if (quoted && char === '"') quoted = false
    else if (quoted) write(char === '\n' ? ' ' : char)
    else if (char === '"' && line.cells.at(-1) === '') quoted = true
    else if (char === mark) line.cells.push('')
    else write(char)
  }
  // 「"」が閉じていなければ, 残りを 1 つの行として返す (読めない行として, 使う人に見せるため)
  if (quoted) lines.push({ ...line, raw: line.raw.replace(/\n$/, '') })
  return lines
    .map(({ raw, cells }) => ({ raw, cells: cells.map((cell) => cell.trim()) }))
    .filter(({ cells }) => cells.some((cell) => cell !== ''))
}

/** 値の後ろの列に入れる欄 (見出しが無いときの列の並び) */
const SIDES = ['low', 'high', 'count'] as const

type Side = (typeof SIDES)[number]

/** 見出しに書ける列の呼び方. 語と完全に同じときだけ, その列と見る */
const HEADINGS: Readonly<Record<Side, readonly string[]>> = {
  low: ['下', '下限', '下端', '最小', 'low', 'lower', 'lwr', 'lcl', 'lo', 'min', 'minimum'],
  high: ['上', '上限', '上端', '最大', 'high', 'upper', 'upr', 'ucl', 'hi', 'max', 'maximum'],
  count: [
    ...[
      '件',
      '件数',
      '人数',
      '個数',
      '回数',
      '日数',
      '例数',
      '枚数',
      '台数',
      '本数',
      '行数',
      '文数',
    ],
    ...['事例数', '標本数', '標本サイズ', '標本の大きさ', 'データ数', '観測数', '試行数'],
    ...['サンプル', 'サンプル数', 'サンプルサイズ', 'n', 'nobs', 'count', 'counts', 'samples'],
    ...['nsamples', 'samplesize', 'numsamples', 'numberofsamples'],
  ],
}

/** 数が無いことを表す書き方と, 表計算ソフトのエラー (見出しの語と取り違えないため) */
const MISSING =
  /^(nan|na|n\/a|n\.a\.?|nd|n\.d\.?|null|none|不明|なし|無し|該当なし|該当無し|対象外|未測定|未計測|欠測|欠損|#(n\/a|div\/0!|value!|ref!|name\?|num!|null!|spill!|calc!))$/i

/** 見出しの語がどの欄を指すか (分からなければ null) */
function sideOf(cell: string): Side | null {
  const text = cell.normalize('NFKC').toLowerCase()
  const noted = (text.match(/\([^)]*\)/g) ?? []).join('')
  // 「上限 (差)」「n (SD)」のように, 単位でなく別の数だと分かる添え書きがあれば決めない
  if (/差|率|割合|比|\b(sd|se)\b|diff|ratio/.test(noted)) return null
  // 「N (人)」のような単位と, 「n_samples」のような区切りの違いは比べない
  const word = text.replaceAll(/\([^)]*\)/g, '').replaceAll(/[\s_.#-]/g, '')
  // 「人数 (%)」は件数でなく割合かもしれず, 「件数 (万件)」は桁が違う. 幅ではどちらも値の単位なので, 件数だけを断る
  if (HEADINGS.count.includes(word)) return /[%百千万億]/.test(noted) ? null : 'count'
  // 「95% 信頼区間の下限」のような, 幅の添え書きを除く
  const bound = word
    .replaceAll(/幅の|信頼|区間|の|値|側|confidence|conf|interval|bound|limit|value|[\d%]/g, '')
    .replace(/^ci|ci$/, '')
  return (['low', 'high'] as const).find((key) => HEADINGS[key].includes(bound)) ?? null
}

/** 幅の添え書きだけの見出しか (2 段の見出しの上の段に書く「95% 信頼区間」など) */
const isSpanning = (cell: string) =>
  /^(\d+(\.\d+)?%)?(信頼区間|区間|ci|confidenceinterval)$/.test(
    cell.normalize('NFKC').toLowerCase().replaceAll(/\s/g, ''),
  )

/** 単位だけの見出しか (2 段の見出しの下の段に書く「(ms)」など) */
const isUnit = (cell: string) => /^\([^)]*\)$/.test(cell.normalize('NFKC'))

/**
 * 見出しの行か. 数の行を見出しと見ても 1 行も読まないだけで済むが, 見出しを数の行と見ると列の意味を誤るので,
 * 迷う行は見出しと見る
 *
 * @param line - 貼り付けた行
 * @param started - 見出しか数の行をもう読んだか. 読んだ後の行は, 後ろの欄にも語があるときだけ見出しと見る
 */
function isHeading({ cells }: PastedLine, started: boolean): boolean {
  const [, value = '', ...rest] = cells
  const isWord = (cell: string) =>
    (/\p{L}/u.test(cell) && !MISSING.test(cell.normalize('NFKC'))) ||
    // 「(%)」のような, 字の無い単位
    (isUnit(cell) && !/\d/.test(cell.normalize('NFKC')))
  const isNumber = (cell: string) => typeof readNumber(cell) === 'number'
  const worded = rest.some((cell) => isWord(cell) && !isNumber(cell))
  const counted = rest.some(isNumber)
  // 「2025」のような数の見出しもあるが, 数の行を読んだ後なら, 後ろの欄の読めない数の行と見る
  if (isNumber(value)) return !started && worded && !counted
  if (started || worded) return worded
  // 後ろの欄に語が無い行は, 値の欄が語なら見出しと見る. 「12万」のような読めない数とは, 数字の有る無しで見分ける
  const named = isWord(value) && !/\d/.test(value.normalize('NFKC'))
  return named || (isWord(value) && !counted && rest.some((cell) => cell !== ''))
}

/** 数の書き損じか (「約12」「12万」「3 回」など). 「5年生存率」のように, 数の後に長い語が続くものは除く */
const isMiswritten = (cell: string) =>
  /^(約|およそ|ほぼ|about|approx\.?)?\s*[^\p{L}\d]*\d[^\p{L}]*(\p{L}{1,2}[^\p{L}]+)*\p{L}{0,2}$/iu.test(
    cell,
  )

/**
 * 読めなかった行が, 別の表の見出しかもしれないか. 「層, 正解率」と「A, 休み」は形では見分けられないので, 数の書き
 * 損じでも, 値が無いことを表す語でもない語があれば, 見出しかもしれないと見る
 */
const isDoubtful = ({ cells }: PastedLine): boolean =>
  cells
    .slice(1)
    .map((cell) => cell.normalize('NFKC'))
    .some(
      (cell) =>
        /[\p{L}%±#]/u.test(cell) && !MISSING.test(cell) && !isUnit(cell) && !isMiswritten(cell),
    )

/** 貼り付けた列の意味. 見出しがあれば見出しから, 無ければ列の順で決める */
interface Columns {
  /** 値の後ろの列に入れる欄 (見出しの無い列は null) */
  sides: (Side | null)[]
  /** 見出しから決めたか */
  named: boolean
}

/** 見出しが無いときの列の並び */
const IN_ORDER: Columns = { sides: [...SIDES], named: false }

/**
 * 見出しの行から, 列の意味を決める. 1 つでも分からなければ, 決められない理由を返す
 *
 * 「標準偏差」の列を幅の下と読むような, 正しそうに見える誤りを残さないため, 当てはめて推測はしない
 *
 * @param headings - 続いている見出しの行 (2 段の見出しなら 2 行)
 */
function columnsOf(headings: readonly PastedLine[]): Columns | string {
  const width = Math.max(...headings.map(({ cells }) => cells.length))
  const seen = headings.map(({ raw }) => `「${raw}」`).join('と')
  const cellsAt = (at: number) =>
    headings.map(({ cells }) => cells[at] ?? '').filter((cell) => cell !== '')
  const sides: (Side | null)[] = []
  for (let at = 2; at < width; at += 1) {
    const words = cellsAt(at)
    // 2 段の見出しでは, 幅の添え書きのほかの, どの段の語も同じ欄を指すときだけ決まる. 単位だけの段は, 語の添え
    // 書きとして見る
    const units = words.filter(isUnit).join('')
    const found = new Set(
      words
        .filter((cell) => !isSpanning(cell) && !isUnit(cell))
        .map((cell) => sideOf(`${cell}${units}`)),
    )
    const [side = null] = found
    if (words.length > 0 && (found.size > 1 || side === null))
      return `${seen}を見出しと見ましたが、${at + 1} 列目の「${words.join(' ')}」が、下、上、件数のどれか分かりません。どれかの列なら見出しを「下」「上」「件数」に書き替え、違うなら列ごと消してください。`
    if (side !== null && sides.includes(side))
      return `見出しの${seen}に、「${LINE_LABELS[side]}」の列が 2 つあります。どちらかの列を消してください。`
    sides.push(side)
  }
  // 値の列が無く, 名前のすぐ後に幅の列が来ている
  const second = cellsAt(1).find((cell) => ['low', 'high'].includes(sideOf(cell) ?? ''))
  if (second !== undefined && sides.some((side) => side !== null))
    return `見出しの${seen}の 2 列目が「${second}」です。2 列目には値を入れてください。`
  return { sides, named: true }
}

/** 「,」区切りの行で, 3 桁ごとの「,」が列の区切りと混ざっているおそれがあるか */
function isGrouped(cells: readonly string[], { sides, named }: Columns): boolean {
  const half = cells.map((cell) => cell.normalize('NFKC'))
  const joined = half.some(
    (cell, index) =>
      index > 0 &&
      /^[+-]?[1-9]\d{0,2}$/.test(cell) &&
      /^\d{3}(\.\d*)?$/.test(half[index + 1] ?? ''),
  )
  if (!joined) return false
  // 見出しがあれば, 列の数が合うかで見分ける
  if (named) return half.length > sides.length + 2
  if (half.length > LINE_KEYS.length || half.slice(2).some((cell) => /^0\d{2}$/.test(cell)))
    return true
  const [value, low, high] = half.slice(1, 4).map(readNumber)
  // 値が下と上の間にあれば, 列の区切りとして意味が通る (「500,400,600」)
  return !(value != null && low != null && high != null && low <= value && value <= high)
}

/** 貼り付けた行を読む (読めなければ, その理由を返す) */
function lineOf(cells: readonly string[], columns: Columns, mark: string): NumberLine | string {
  if (mark === ',' && isGrouped(cells, columns))
    return '「1,204」のような 3 桁ごとの「,」が、列の区切りと見分けられません。数の中の「,」を消してください。'
  const [name = '', value = '', ...rest] = cells
  const extra = rest.findIndex((cell, at) => cell !== '' && (columns.sides[at] ?? null) === null)
  if (extra >= 0)
    return columns.named
      ? `${extra + 3} 列目に見出しがありません。見出しに「下」「上」「件数」のどれかを書くか、列ごと消してください。`
      : `列が ${cells.length} 個あります。${LINE_KEYS.length} 個までにしてください。`
  if (name === '') return '名前がありません。'
  if (value === '') return '値がありません。'
  const line = { ...EMPTY_LINE, name, value }
  for (const [at, cell] of rest.entries()) {
    const side = columns.sides[at]
    if (side) line[side] = cell
  }
  const wrong = LINE_KEYS.find((key) => key !== 'name' && readNumber(line[key]) === undefined)
  return wrong === undefined ? line : `${LINE_LABELS[wrong]}の${unreadNumber(line[wrong])}`
}

/** 貼り付けた文を読んだ結果 */
export interface Pasted {
  rows: NumberLine[]
  /** 見出しとして飛ばした行 */
  headings: string[]
  /** 見出しが無く, 列の順で決めた欄 (3 列目から. 見出しがあるか, 値の列までなら空) */
  assumed: Side[]
  /** 列の意味が見出しから分からず, 1 行も読まなかった理由 (無ければ null) */
  refused: string | null
  /** 読めなかった行と, その理由 */
  unread: { raw: string; reason: string }[]
  /** 直して読み直すために, 欄に残す文. 読めなかった行と, その行の列の意味を決めた見出し */
  left: string
}

/**
 * 表計算ソフトから貼り付けた文を, 数の表の行にする. 名前, 値の順に並び, 後ろに下, 上, 件数の列があってもよい
 *
 * 後ろの列の意味は見出しから決める. 分からない列があれば, 誤った数にしないように 1 行も読まない. 見出しが無ければ,
 * 下, 上, 件数の順とみなす. 読めない行は捨てずに, 理由を付けて返す
 *
 * @param text - 貼り付けた文 (タブか「,」区切り)
 */
export function readPasted(text: string): Pasted {
  const mark = text.includes('\t') ? '\t' : ','
  const read: Omit<Pasted, 'left'> = {
    rows: [],
    headings: [],
    assumed: [],
    refused: null,
    unread: [],
  }
  const left: string[] = []
  let columns = IN_ORDER
  // 続いている見出しの行. 題や読めない行の後にも見出しはあるので, 初めの行だけでなく, どの行でも見る
  let headings: PastedLine[] = []
  // 今の見出しのうち, 欄に残す文にまだ入れていないもの
  let above: string[] = []
  // 見出しかもしれない, 読めなかった行. この後の行は, 後ろの列の意味を決められない
  let doubtful: string | null = null
  for (const line of [...pastedLines(text, mark), null]) {
    const started = read.rows.length > 0 || columns.named || headings.length > 0
    if (line !== null && isHeading(line, started)) {
      headings.push(line)
      continue
    }
    if (headings.length > 0) {
      const found = columnsOf(headings)
      if (typeof found === 'string')
        return { rows: [], headings: [], assumed: [], unread: [], refused: found, left: text }
      above = headings.map(({ raw }) => raw)
      if (line === null) {
        // 後に行が無ければ, 見出しでなく読めない行かもしれないので, 飛ばさずに残す
        const reason =
          '見出しと見ましたが、後に読む行がありません。見出しでなければ値を数で書き、見出しなら消してください。'
        read.unread.push(...above.map((raw) => ({ raw, reason })))
        left.push(...above)
        break
      }
      columns = found
      read.headings.push(...above)
      headings = []
      doubtful = null
    }
    if (line === null) break
    const made =
      doubtful !== null && line.cells.slice(2).some((cell) => cell !== '')
        ? `前の行「${doubtful}」が見出しなら、3 列目からの意味が変わります。見出しなら 3 列目からの「下」「上」「件数」も書き、違うなら値を数に直すか、その行を消してください。`
        : lineOf(line.cells, columns, mark)
    if (typeof made === 'string') {
      read.unread.push({ raw: line.raw, reason: made })
      // 見出しを残さないと, 読み直したときに列の意味が変わる
      left.push(...above, line.raw)
      above = []
      if (isDoubtful(line)) doubtful = line.raw
    } else {
      read.rows.push(made)
      if (!columns.named)
        read.assumed = SIDES.filter((key) => read.assumed.includes(key) || !isBlank(made[key]))
    }
  }
  return { ...read, left: left.join('\n') }
}

/**
 * 欄に残っている文に, 別の貼り付けで残った文をつなぐ. 見出しの無い行を先に置き, もう一方の見出しで読まれないようにする
 */
export function joinPasted(...texts: string[]): string {
  const parts = texts.map((text) => {
    const lines = pastedLines(text, text.includes('\t') ? '\t' : ',')
    const at = lines.findIndex((line) => isHeading(line, false))
    const raws = lines.map(({ raw }) => raw)
    return at < 0 ? [raws, []] : [raws.slice(0, at), raws.slice(at)]
  })
  return [0, 1].flatMap((side) => parts.flatMap((part) => part[side]!)).join('\n')
}

/** いくつかの欄か行をまとめて貼り付けた文か (1 つの欄の中身なら, その欄にそのまま入れる) */
export const isTableText = (text: string): boolean => /\t|\n/.test(text.trim())

/** 残しておいた値が, 数の表の欄の形か */
export function isNumbersForm(value: unknown): value is NumbersForm {
  const hasTexts = (item: unknown, keys: readonly string[]) =>
    typeof item === 'object' &&
    item !== null &&
    keys.every((key) => typeof (item as Record<string, unknown>)[key] === 'string')
  const { rows: _, ...texts } = EMPTY_NUMBERS
  if (!hasTexts(value, Object.keys(texts))) return false
  const { rows } = value as { rows?: unknown }
  return Array.isArray(rows) && rows.every((row) => hasTexts(row, LINE_KEYS))
}

/** 残しておいた値が, 測った表の形か (元の中身は, 確定するときに ML-Studio が確かめる) */
function isMeasuredTable(value: unknown): value is MeasuredTable {
  const itemsOf = (item: unknown) =>
    (typeof item === 'object' ? (item ?? {}) : {}) as Record<string, unknown>
  const text = (item: unknown) => typeof item === 'string'
  const texts = (item: unknown) => Array.isArray(item) && item.every(text)
  const number = (item: unknown) => typeof item === 'number'
  const orNull = (check: (item: unknown) => boolean) => (item: unknown) =>
    item === null || check(item)
  const table = itemsOf(value)
  const source = itemsOf(table.source)
  const model = itemsOf(source.model)
  const isRow = (item: unknown) => {
    const row = itemsOf(item)
    return (
      text(row.name) && number(row.value) && [row.low, row.high, row.count].every(orNull(number))
    )
  }
  return (
    [table.what, table.how, table.origin, source.id, source.target].every(text) &&
    [table.unit, table.counted, table.measured_on, source.best].every(orNull(text)) &&
    [model.kind, model.name, model.revision, model.commit, model.bundle, model.title].every(
      orNull(text),
    ) &&
    text(itemsOf(source.data).source) &&
    [source.even, source.notes].every(texts) &&
    (source.layer === null || text(itemsOf(source.layer).name)) &&
    Array.isArray(table.rows) &&
    table.rows.length > 0 &&
    table.rows.every(isRow)
  )
}

/** 残しておいた値が, 答えに添える数の表の形か */
export const isAnswerTable = (value: unknown): value is AnswerTable =>
  isNumbersForm(value) || isMeasuredTable(value)

/** 前提の問いの, 今の答えと数の表 */
export interface PremiseTables {
  id: string
  /** 問いの呼び方 (「1 つ目の問い」) */
  name: string
  answer: string
  tables: Numbers[]
}

/** 問いの前提にした答えのうち, 数の表があるもの (今の答えを見せる. 答えが替わったことは, 見直しの知らせで伝える) */
export function premiseTables(theme: Theme, question: Question): PremiseTables[] {
  return question.premises.flatMap(({ question: id }) => {
    const from = theme.questions.find((item) => item.id === id)
    const latest = from === undefined ? null : latestOf(from)
    const tables = tablesOf(latest?.evidence ?? [])
    return latest === null || tables.length === 0
      ? []
      : [{ id, name: questionNameOf(theme, id), answer: latest.answer, tables }]
  })
}
