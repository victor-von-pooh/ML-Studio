import type { NameTable } from './names'
import {
  latestOf,
  questionNameOf,
  sameValue,
  tablesOf,
  type NumberRow,
  type Numbers,
  type NumbersEvidence,
  type Question,
  type Theme,
} from './themes'

// 答えの根拠にする数の表の値. 書いたままの欄の値を持ち, 貼り付けた文を行にし, 足りない所を探し, 送る形にする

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

/** 何も書いていない行か (確定するときは, 無いものとする) */
export const isBlankLine = (line: NumberLine) => LINE_KEYS.every((key) => isBlank(line[key]))

/** 書いた物が 1 つも無い数の表か (消えても困らないもの) */
export const isBlankForm = (form: NumbersForm): boolean =>
  [form.what, form.how, form.unit, form.counted, form.measured_on, form.pasted].every(isBlank) &&
  form.rows.every(isBlankLine)

/** 残した数の表を, 直せるように欄の値へ戻す */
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
    // この画面で書くのは, 使う人が手で入れた数だけ
    origin: 'manual',
    unit: textOf(form.unit),
    counted: textOf(form.counted),
    measured_on: textOf(form.measured_on),
    rows,
  }
}

/** 数の表を, 送る根拠の形にする */
export const numbersEvidence = (forms: NumbersForm[]): NumbersEvidence[] =>
  forms.map((form) => ({
    kind: 'numbers',
    id: null,
    problem: null,
    text: null,
    numbers: numbersBody(form),
  }))

/** 欄の数の表が, 前に確定した答えの数の表と同じか */
export const isSameTables = (forms: NumbersForm[], tables: Numbers[]): boolean =>
  forms.every((form) => isBlank(form.pasted)) &&
  sameValue(
    forms.map(numbersBody),
    tables.map((table) => numbersBody(numbersFormOf(table))),
  )

/**
 * 数の表のある答えの限界に, 必ず残す文 (足すのは ML-Studio. 確定する前に見せるために, 同じ決まりで選ぶ)
 *
 * @param forms - 数の表の欄
 * @param texts - 名前の表の number_limits
 */
export function tableLimits(forms: NumbersForm[], texts: NameTable): string[] {
  const rows = forms.flatMap((form) => form.rows).filter((line) => !isBlankLine(line))
  const needed: Record<string, boolean> = {
    origin: rows.length > 0,
    range: rows.some((line) => isBlank(line.low) || isBlank(line.high)),
    count: rows.some((line) => isBlank(line.count)),
  }
  return Object.entries(texts).flatMap(([key, text]) => (needed[key] ? [text] : []))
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

/**
 * 見出しの行か. 値の欄が数でなく, 名前のほかの欄に, 数字の無い語がある
 *
 * 値の欄だけに数字の入った語がある行 (「駅前」と「12万」) は, 読めない数かもしれないので見出しとは見ない.
 * 「F1」「標準偏差」「件数」のように, 後ろの欄が語なら見出しと見る
 */
function isHeading({ cells }: PastedLine): boolean {
  const [, value = '', ...rest] = cells
  return (
    typeof readNumber(value) !== 'number' &&
    [value, ...rest].some((cell) => cell !== '' && !/\d/.test(cell.normalize('NFKC')))
  )
}

/** 3 列目から後の見出しに使われる語. ほかの語なら, 列の意味が違うおそれがある */
const HEADINGS = {
  low: /下|最小|low|min/i,
  high: /上|最大|upp|high|max/i,
  count: /数|^n$|count|size/i,
} as const

/**
 * 見出しから, 3 列目から後が下, 上, 件数の順でないと分かるときに, その理由を返す (合っているか, 見出しが空なら null)
 *
 * 「標準偏差」と「件数」の列を幅の下と上として読むと, 正しそうに見える偽の幅が残るため
 */
function headingReason({ cells }: PastedLine): string | null {
  const [, , ...rest] = LINE_KEYS
  const at = rest.findIndex((key, index) => {
    const cell = (cells[index + 2] ?? '').normalize('NFKC')
    return cell !== '' && !HEADINGS[key].test(cell)
  })
  return at < 0
    ? null
    : `見出しの ${at + 3} 列目が「${cells[at + 2]}」です。${at + 3} 列目には「${LINE_LABELS[rest[at]!]}」を入れてください。要らない列は消してください。`
}

/** 「,」区切りの行で, 3 桁ごとの「,」が列の区切りと混ざっているおそれがあるか */
function isGrouped({ cells }: PastedLine): boolean {
  const joined = cells.some(
    (cell, index) =>
      index > 0 && /^[+-]?[1-9]\d{0,2}$/.test(cell) && /^\d{3}$/.test(cells[index + 1] ?? ''),
  )
  const [value, low, high] = cells.slice(1, 4).map(readNumber)
  // 値が下と上の間にあれば, 列の区切りとして意味が通る (「500,400,600」)
  const fits =
    cells.length <= LINE_KEYS.length &&
    !cells.slice(2).some((cell) => /^0\d{2}$/.test(cell)) &&
    value != null &&
    low != null &&
    high != null &&
    low <= value &&
    value <= high
  return joined && !fits
}

/** 貼り付けた行を読めない理由 (読めれば null) */
function unreadReason(line: PastedLine, mark: string): string | null {
  const { cells } = line
  if (mark === ',' && isGrouped(line))
    return '「1,204」のような 3 桁ごとの「,」が、列の区切りと見分けられません。数の中の「,」を消してください。'
  if (cells.slice(LINE_KEYS.length).some((cell) => cell !== ''))
    return `列が ${cells.length} 個あります。${LINE_KEYS.length} 個までにしてください。`
  if (isBlank(cells[0] ?? '')) return '名前がありません。'
  if (isBlank(cells[1] ?? '')) return '値がありません。'
  const at = cells.findIndex((cell, index) => index > 0 && readNumber(cell) === undefined)
  return at < 0 ? null : `${LINE_LABELS[LINE_KEYS[at]!]}の${unreadNumber(cells[at]!)}`
}

/** 貼り付けた文を読んだ結果 */
export interface Pasted {
  rows: NumberLine[]
  /** 見出しとして飛ばした行 (無ければ null) */
  heading: string | null
  /** 見出しと列の意味が合わず, 1 行も読まなかった理由 (無ければ null) */
  refused: string | null
  /** 読めなかった行と, その理由 */
  unread: { raw: string; reason: string }[]
}

/**
 * 表計算ソフトから貼り付けた文を, 数の表の行にする. 列は名前, 値, 下, 上, 件数の順で, 後ろの列は無くてもよい
 *
 * 読めない行は捨てずに, 理由を付けて返す. 見出しから列の順が違うと分かれば, 誤った数にしないように 1 行も読まない
 *
 * @param text - 貼り付けた文 (タブか「,」区切り)
 */
export function readPasted(text: string): Pasted {
  const mark = text.includes('\t') ? '\t' : ','
  const lines = pastedLines(text, mark)
  const [first] = lines
  const heading = first !== undefined && isHeading(first) ? first : null
  const refused = heading === null ? null : headingReason(heading)
  const read: Pasted = { rows: [], heading: heading?.raw ?? null, refused, unread: [] }
  if (refused !== null) return read
  for (const line of lines) {
    if (line === heading) continue
    const reason = unreadReason(line, mark)
    if (reason !== null) read.unread.push({ raw: line.raw, reason })
    else {
      const [name = '', value = '', low = '', high = '', count = ''] = line.cells
      read.rows.push({ name, value, low, high, count })
    }
  }
  return read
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
