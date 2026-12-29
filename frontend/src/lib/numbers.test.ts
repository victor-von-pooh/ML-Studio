import { FIRST, conclusionOf, firstOf, secondOf, tableOf, themeOf } from '../test/themes'
import {
  EMPTY_LINE,
  EMPTY_NUMBERS,
  isBlankForm,
  isNumbersForm,
  isSameTables,
  isTableText,
  numbersBody,
  numbersErrors,
  numbersEvidence,
  numbersFormOf,
  premiseTables,
  readNumber,
  readPasted,
  tableLimits,
  type NumbersForm,
} from './numbers'

/** 足りない所の無い欄 */
const formOf = (changed: Partial<NumbersForm> = {}): NumbersForm => ({
  ...numbersFormOf(tableOf()),
  ...changed,
})
const line = (name: string, value: string, low = '', high = '', count = '') => ({
  name,
  value,
  low,
  high,
  count,
})

describe('表計算ソフトから貼り付けた文', () => {
  it('タブ区切りを名前, 値, 下, 上, 件数の順に読み, 見出しは飛ばしたことを伝える', () => {
    const text = '店\t回数\t下\t上\t日数\r\n駅前\t12\t9\t15\t31\r\n郊外\t1,204\t\t\t30\r\n'
    expect(readPasted(text)).toEqual({
      rows: [line('駅前', '12', '9', '15', '31'), line('郊外', '1,204', '', '', '30')],
      heading: '店\t回数\t下\t上\t日数',
      refused: null,
      unread: [],
    })
  })

  it.each([
    ['幅ではない', '層\t正解率\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3, '標準偏差', '下'],
    ['値の見出しに数字がある', '層\tF1\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3, '標準偏差', '下'],
    ['件数がすぐ後にある', '層,正解率,件数\nA,0.74,100', 3, '件数', '下'],
    ['上と下が逆', '層\t正解率\t上限\t下限\nA\t0.74\t0.8\t0.7', 3, '上限', '下'],
    ['件数の列が違う', '層\t値\tlower\tupper\tp 値\nA\t1\t0\t2\t3', 5, 'p 値', '件数'],
  ])('見出しから列の意味が違うと分かれば, 1 行も読まない (%s)', (_, text, at, word, label) => {
    expect(readPasted(text)).toMatchObject({
      rows: [],
      unread: [],
      refused: `見出しの ${at} 列目が「${word}」です。${at} 列目には「${label}」を入れてください。要らない列は消してください。`,
    })
  })

  it('よくある呼び方の見出しと, 空の見出しは通す', () => {
    const headings = ['CI 下限\tCI 上限\tn', '最小値\t最大値\t人数', 'Low\tHigh\tcount', '\t\t件数']
    for (const heading of headings) {
      const { rows, refused } = readPasted(`層\t正解率\t${heading}\nA\t3\t1\t4\t10`)
      expect([heading, refused, rows]).toEqual([heading, null, [line('A', '3', '1', '4', '10')]])
    }
  })

  it('全角の数字が入った行も, 見出しとは見ない', () => {
    expect(readPasted('駅前\t１２万\n郊外\t３')).toMatchObject({
      rows: [line('郊外', '３')],
      heading: null,
      unread: [{ raw: '駅前\t１２万' }],
    })
  })

  it('「,」区切りの文で, 3 桁ごとの「,」と列の区切りを見分けられない行は読まない', () => {
    const lines = ['合計,1,000,1,500', '合計,1,204', '合計,12,9,15,1,200', '合計,1,234,567']
    const { rows, unread } = readPasted(lines.join('\n'))
    expect(rows).toEqual([])
    expect(unread.map(({ raw }) => raw)).toEqual(lines)
    for (const { reason } of unread) expect(reason).toMatch(/列の区切りと見分けられません。/)
    // 値が下と上の間にあれば, 列の区切りとして意味が通る
    expect(readPasted('A,500,400,600\nB,12,9,15,310').rows).toEqual([
      line('A', '500', '400', '600'),
      line('B', '12', '9', '15', '310'),
    ])
  })

  it('タブが無ければ「,」で分け, 後ろの列は無くても読む', () => {
    expect(readPasted('駅前,12\n郊外,３').rows).toEqual([line('駅前', '12'), line('郊外', '３')])
  })

  it('「"」で囲んだ欄の中の区切りと改行は, 欄の中身とする', () => {
    expect(readPasted('"駅前, 1 階",12\n"郊外\n北口","1,204"\n"「""仮""」",3').rows).toEqual([
      line('駅前, 1 階', '12'),
      line('郊外 北口', '1,204'),
      line('「"仮"」', '3'),
    ])
  })

  it('読めない行は捨てずに, 貼り付けた文のまま理由を付けて返す', () => {
    const text = '駅前\t12\n郊外\t約30\n\t5\n北口\n南口\t8%\n東口\t1\t0\t2\t3\t4\n西口\t7\t5\t多い'
    const { rows, heading, unread } = readPasted(text)
    expect(rows).toEqual([line('駅前', '12')])
    expect(heading).toBeNull()
    expect(unread).toEqual([
      { raw: '郊外\t約30', reason: '値の「約30」を数として読めません。数だけを書いてください。' },
      { raw: '\t5', reason: '名前がありません。' },
      { raw: '北口', reason: '値がありません。' },
      {
        raw: '南口\t8%',
        reason: '値の「8%」を数として読めません。% は外して、単位の欄に書いてください。',
      },
      { raw: '東口\t1\t0\t2\t3\t4', reason: '列が 6 個あります。5 個までにしてください。' },
      {
        raw: '西口\t7\t5\t多い',
        reason: '上の「多い」を数として読めません。数だけを書いてください。',
      },
    ])
  })

  it('1 行目の値に数字が入っていれば, 読めなくても見出しとは見ない', () => {
    expect(readPasted('駅前\t12万\n郊外\t3')).toMatchObject({
      heading: null,
      unread: [{ raw: '駅前\t12万' }],
    })
  })

  it('閉じていない「"」の後も, 読めない行として返す', () => {
    const { rows, unread } = readPasted('駅前,12\n"郊外,3\n北口,4')
    expect(rows).toEqual([line('駅前', '12')])
    expect(unread).toEqual([{ raw: '"郊外,3\n北口,4', reason: '値がありません。' }])
  })

  it('1 つの欄の中身は, 表とは見ない', () => {
    expect(isTableText('1,204')).toBe(false)
    expect(isTableText('駅前\n')).toBe(false)
    expect(isTableText('駅前\t12')).toBe(true)
    expect(isTableText('駅前\n郊外')).toBe(true)
  })
})

describe('数の読み方', () => {
  it.each([
    ['', null],
    ['  ', null],
    ['0.74', 0.74],
    ['-3', -3],
    ['−3', -3],
    ['+1.5', 1.5],
    ['.5', 0.5],
    ['1,204', 1204],
    ['1,204,000.5', 1_204_000.5],
    ['１，２０４．５', 1204.5],
    ['1e-5', 0.000_01],
    ['1E−5', 0.000_01],
    ['007', 7],
  ])('「%s」を読む', (text, value) => {
    expect(readNumber(text)).toBe(value)
  })

  it.each([
    '0,74',
    '0.74¹',
    '1,,2',
    '1,20',
    '12,3456',
    '1204,000',
    '0x10',
    '1 204',
    '1/2',
    '8%',
    '約30',
    'Infinity',
    'NaN',
    '1e999',
    '-',
    '.',
  ])('「%s」は, 別の数として読まずに断る', (text) => {
    expect(readNumber(text)).toBeUndefined()
  })
})

describe('数の表の欄', () => {
  it('残した表を欄に戻して送ると, 同じ中身になる. 何も書いていない行は送らない', () => {
    const form = formOf()
    expect(numbersBody(form)).toEqual(tableOf())
    expect(numbersEvidence([{ ...form, rows: [...form.rows, EMPTY_LINE] }])).toEqual([
      { kind: 'numbers', id: null, problem: null, text: null, numbers: tableOf() },
    ])
    expect(isSameTables([form], [tableOf()])).toBe(true)
  })

  it('数を 1 つ直すか, 貼り付けたままの文があれば, 同じ表とはしない', () => {
    const form = formOf()
    const [first, ...rest] = form.rows
    expect(
      isSameTables([{ ...form, rows: [{ ...first!, value: '13' }, ...rest] }], [tableOf()]),
    ).toBe(false)
    expect(isSameTables([{ ...form, pasted: '北口\t5' }], [tableOf()])).toBe(false)
    expect(isSameTables([], [tableOf()])).toBe(false)
  })

  it('足りていれば何も返さず, 空の表では書くことを全て返す', () => {
    expect(numbersErrors(formOf())).toBeNull()
    expect(numbersErrors(EMPTY_NUMBERS)).toEqual({
      what: '何の数かを書いてください。',
      how: 'どうやって測ったかを書いてください。',
      rows: '数を 1 行以上書いてください。数の表が要らなければ、表を消してください。',
      lines: {},
    })
    expect(numbersErrors(formOf({ pasted: '北口\t5' }))?.pasted).toMatch(
      /^この欄の行は、まだ表に入っていません。/,
    )
  })

  it.each([
    ['名前が無い', line('', '1'), 'name'],
    ['値が無い', line('駅前', ''), 'value'],
    ['値が数でない', line('駅前', '多い'), 'value'],
    ['下だけを書いた', line('駅前', '3', '1'), 'high'],
    ['上だけを書いた', line('駅前', '3', '', '4'), 'low'],
    ['下が値より大きい', line('駅前', '3', '3.5', '4'), 'low'],
    ['上が値より小さい', line('駅前', '3', '1', '2'), 'high'],
    ['件数が 0', line('駅前', '3', '', '', '0'), 'count'],
    ['件数が整数でない', line('駅前', '3', '', '', '1.5'), 'count'],
  ])('%s行は, 直す欄を 1 つ返す', (_, row, key) => {
    // 空の行を間に挟んでも, 直す行の位置はずれない
    const errors = numbersErrors(formOf({ rows: [line('郊外', '1'), EMPTY_LINE, row] }))
    expect(errors?.lines).toEqual({ 2: { key, text: expect.any(String) } })
  })

  it('同じ名前の行と, 200 行を超える表は止める', () => {
    const same = numbersErrors(formOf({ rows: [line('駅前', '1'), line(' 駅前 ', '2')] }))
    expect(same?.lines[1]).toMatchObject({ key: 'name' })
    const rows = Array.from({ length: 201 }, (_, at) => line(`店 ${at}`, '1'))
    expect(numbersErrors(formOf({ rows: rows.slice(1) }))).toBeNull()
    expect(numbersErrors(formOf({ rows }))?.rows).toBe(
      '1 つの表に書けるのは 200 行までです。今は 201 行あります。',
    )
  })

  it('必ず残す限界は, 書いた行に当てはまるものだけを選ぶ', () => {
    const texts = { origin: '手で入れた', range: '幅が無い', count: '件数が無い' }
    const limits = (...rows: NumbersForm['rows']) => tableLimits([formOf({ rows })], texts)
    expect(limits(EMPTY_LINE)).toEqual([])
    expect(limits(line('駅前', '3', '1', '4', '31'), EMPTY_LINE)).toEqual(['手で入れた'])
    expect(limits(line('駅前', '3', '1', '4'), line('郊外', '3', '1', '4', '2'))).toEqual([
      '手で入れた',
      '件数が無い',
    ])
    expect(limits(line('駅前', '3'))).toEqual(['手で入れた', '幅が無い', '件数が無い'])
    expect(tableLimits([], texts)).toEqual([])
  })

  it('何か 1 つでも書いた表を, 空の表と見分ける', () => {
    expect(isBlankForm(EMPTY_NUMBERS)).toBe(true)
    expect(isBlankForm({ ...EMPTY_NUMBERS, how: '数えた' })).toBe(false)
    expect(isBlankForm({ ...EMPTY_NUMBERS, pasted: '駅前\t3' })).toBe(false)
    expect(isBlankForm({ ...EMPTY_NUMBERS, rows: [EMPTY_LINE, line('', '3')] })).toBe(false)
  })

  it('残した書きかけのうち, 欄の形でないものを見分ける', () => {
    expect(isNumbersForm(formOf())).toBe(true)
    expect(isNumbersForm(null)).toBe(false)
    expect(isNumbersForm({ ...formOf(), rows: null })).toBe(false)
    expect(isNumbersForm({ ...formOf(), rows: [{ name: '駅前', value: 3 }] })).toBe(false)
  })
})

describe('前提の問いの数の表', () => {
  it('前提の問いの今の答えに付いた表だけを, 問いの呼び方と一緒に返す', () => {
    const numbers = (value: number) =>
      numbersEvidence([numbersFormOf(tableOf({ rows: [{ ...tableOf().rows[0]!, value }] }))])
    const conclusions = [
      conclusionOf({ evidence: numbers(1) }),
      conclusionOf({ version: 2, answer: '測り直した。', evidence: numbers(2) }),
    ]
    const theme = themeOf({ questions: [firstOf({ conclusions }), secondOf()] })
    expect(premiseTables(theme, theme.questions[1]!)).toMatchObject([
      {
        id: FIRST,
        name: '1 つ目の問い',
        answer: '測り直した。',
        tables: [{ rows: [{ value: 2 }] }],
      },
    ])
    expect(premiseTables(theme, theme.questions[0]!)).toEqual([])
    // 表の無い答えは出さない
    expect(premiseTables(themeOf(), secondOf())).toEqual([])
  })
})
