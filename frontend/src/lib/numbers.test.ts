import { FIRST, conclusionOf, firstOf, secondOf, tableOf, themeOf } from '../test/themes'
import {
  EMPTY_LINE,
  EMPTY_NUMBERS,
  isNumbersForm,
  isSameTables,
  isTableText,
  numbersBody,
  numbersErrors,
  numbersEvidence,
  numbersFormOf,
  premiseTables,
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
      unread: [],
    })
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
