import {
  FIRST,
  baselineOf,
  conclusionOf,
  evidenceWith,
  firstOf,
  layerSourceOf,
  layersOf,
  secondOf,
  tableOf,
  themeOf,
} from '../test/themes'
import {
  EMPTY_LINE,
  EMPTY_NUMBERS,
  answerTableOf,
  hasTableErrors,
  isAnswerTable,
  isBlankForm,
  isNumbersForm,
  isSameTables,
  isTableText,
  joinPasted,
  measuredNotes,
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
  it('見出しから列の意味を決めて読み, 見出しは飛ばしたことを伝える', () => {
    const text = '店\t回数\t下\t上\t日数\r\n駅前\t12\t9\t15\t31\r\n郊外\t1,204\t\t\t30\r\n'
    expect(readPasted(text)).toEqual({
      rows: [line('駅前', '12', '9', '15', '31'), line('郊外', '1,204', '', '', '30')],
      headings: ['店\t回数\t下\t上\t日数'],
      assumed: [],
      refused: null,
      unread: [],
      left: '',
    })
  })

  it('見出しがあれば, 後ろの列はどの順でも, 足りなくても読む', () => {
    expect(readPasted('層\t正解率\t件数\t上限\t下限\nA\t3\t10\t4\t1').rows).toEqual([
      line('A', '3', '1', '4', '10'),
    ])
    expect(readPasted('層,正解率,件数\nA,0.74,100').rows).toEqual([
      line('A', '0.74', '', '', '100'),
    ])
  })

  it('見出しが無ければ下, 上, 件数の順とみなし, みなした列を伝える', () => {
    const { rows, assumed } = readPasted('A\t3\t1\t4\t10')
    expect(rows).toEqual([line('A', '3', '1', '4', '10')])
    expect(assumed).toEqual(['low', 'high', 'count'])
    expect(readPasted('A\t3\nB\t3\t\t\t10').assumed).toEqual(['count'])
    expect(readPasted('A\t3').assumed).toEqual([])
  })

  it.each([
    ['標準偏差', '層\t正解率\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', '層\tF1\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', '層ごとの結果\n層\t正解率\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', '層\t正解率\t\t\n\t平均\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', 'モデル\t2025\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', '郊外\t約30\n層\t正解率\t標準偏差\t件数\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', 'A\t0.7\t0.6\t0.8\n層\t正解率\t標準偏差\t件数\nB\t0.74\t0.02\t100', 3],
    ['acc@1', 'モデル\tF1\tacc@1\tacc@5\nA\t0.74\t0.6\t0.9', 3],
    ['パラメータ数', 'モデル\t正解率\t下限\t上限\tパラメータ数\nA\t0.74\t0.7\t0.78\t66', 5],
    ['batch size', 'モデル\t正解率\t下限\t上限\tbatch size\nA\t0.74\t0.7\t0.78\t32', 5],
    ['時間 (min)', 'モデル,正解率,時間 (min)\nA,0.74,12', 3],
    ['下がり幅', 'モデル,正解率,下がり幅,上がり幅\nA,0.74,0.1,0.9', 3],
    ['Size (MB)', 'model\tacc\tSize (MB)\nA\t0.74\t98', 3],
    ['size', 'model\tacc\tsize\nA\t0.74\t98', 3],
    ['数値', '層\t正解率\t数値\nA\t0.74\t98', 3],
    ['count/s', '層\t正解率\tcount/s\nA\t0.74\t98', 3],
    ['n=5', '層\t正解率\tn=5\nA\t0.74\t98', 3],
    ['2024', 'モデル\t正解率\t2024\t2025\nA\t0.74\t0.7\t0.9', 3],
    ['±', '層\t正解率\t±\tn\nA\t0.74\t0.02\t100', 3],
    ['±', 'モデル\tF1\t±\t#\nA\t0.74\t0.02\t100', 3],
    ['標準偏差', 'モデル\tF1\t標準偏差\t2025\nA\t0.74\t0.02\t100', 3],
    ['2.5%', '\tmean\t2.5%\t97.5%\nA\t0.74\t0.7\t0.78', 3],
    ['95%信頼区間', '層\t正解率\t95%信頼区間\t\t件数\nA\t0.74\t0.7\t0.78\t100', 3],
    ['人数 (%)', '群\t平均\t人数 (%)\nA\t0.74\t30', 3],
    ['n (SD)', '群\t平均\tn (SD)\nA\t0.74\t3', 3],
    ['上限（差）', '群\t平均\t下限\t上限（差）\nA\t0.74\t0.1\t0.1', 4],
    ['人数 (千人)', '県\t平均\t人数 (千人)\nA\t3\t31', 3],
    ['件数 (万件)', '県\t平均\t件数\n\t\t(万件)\nA\t3\t31', 3],
    ['件数 (%)', '群\t平均\t件数\n\t\t(%)\nA\t0.74\t30', 3],
  ])('「%s」の列は推測せず, 1 行も読まない', (word, text, at) => {
    const { refused, ...others } = readPasted(text)
    expect(refused).toContain(
      `を見出しと見ましたが、${at} 列目の「${word}」が、下、上、件数のどれか分かりません。どれかの列なら見出しを「下」「上」「件数」に書き替え、違うなら列ごと消してください。`,
    )
    expect(others).toEqual({ rows: [], headings: [], assumed: [], unread: [], left: text })
  })

  it('同じ欄の列が 2 つあるか, 値の列に幅があれば, 1 行も読まない', () => {
    const refused = (heading: string) => readPasted(`${heading}\nA\t3\t1\t4`).refused
    expect(refused('層\t平均\t最小\t下限')).toMatch(
      /^見出しの「層\t平均\t最小\t下限」に、「下」の列が 2 つあります。/,
    )
    expect(refused('層\t下限\t上限\t件数')).toBe(
      '見出しの「層\t下限\t上限\t件数」の 2 列目が「下限」です。2 列目には値を入れてください。',
    )
    // 後ろに列が無ければ, 最大や最小が値そのもの
    expect(readPasted('店\t最大\nA\t3').rows).toEqual([line('A', '3')])
  })

  it.each([
    ['下', '上', '件数'],
    ['下限', '上限', '日数'],
    ['95% CI 下限', '95% CI 上限', 'N (人)'],
    ['信頼区間の下限', '信頼区間の上限', '標本の大きさ'],
    ['最小値', '最大値', 'サンプルサイズ'],
    ['Low', 'High', 'count'],
    ['lower bound', 'upper bound', 'Sample size'],
    ['conf.low', 'conf.high', 'n_samples'],
    ['ci_lower', 'ci_upper', 'nobs'],
    ['lwr', 'upr', 'n'],
    ['LCL', 'UCL', 'ｎ'],
    ['min', 'max', 'データ数'],
  ])('よくある見出し「%s」「%s」「%s」を読む', (low, high, count) => {
    const text = `層\t正解率\t${low}\t${high}\t${count}\nA\t3\t1\t4\t10`
    expect(readPasted(text)).toMatchObject({
      rows: [line('A', '3', '1', '4', '10')],
      refused: null,
    })
  })

  it('2 段の見出しは, 上の段が幅の呼び名だけなら, 下の段で決める', () => {
    const text = '層\t正解率\t95%信頼区間\t\n\t\t下限\t上限\nA\t3\t1\t4'
    expect(readPasted(text)).toMatchObject({
      rows: [line('A', '3', '1', '4')],
      headings: ['層\t正解率\t95%信頼区間\t', '\t\t下限\t上限'],
    })
  })

  it('2 段の見出しの下の段が単位だけなら, 上の段で決める', () => {
    const text = '層\t時間\t下\t上\n\t(ms)\t(ms)\t（ms）\nA\t3\t1\t4'
    expect(readPasted(text).rows).toEqual([line('A', '3', '1', '4')])
    // 値の列にだけ単位があっても, その後の行を読む
    const only = '層\t時間\t下\t上\n\t(ms)\t\t\nA\t3\t1\t4'
    expect(readPasted(only).rows).toEqual([line('A', '3', '1', '4')])
    for (const unit of ['%', '円', 'USD'])
      expect(readPasted(`層\t費用\t下限 (${unit})\t上限 (${unit})\nA\t3\t1\t4`).rows).toHaveLength(
        1,
      )
  })

  it.each([
    ['見出しの付いた表', '店\t回数\t下\t上\nA\t12\t9\t15'],
    ['見出しの無い表', 'A\t12\t9\t15'],
  ])('%sの後に別の表の見出しがあるかもしれなければ, 後ろの列を読まない', (_, first) => {
    for (const heading of [
      '層\t正解率',
      '層\t正解率\t\t',
      '層\tF1',
      '層\t正解率@5',
      '層\t5年生存率',
      '層\t1位正解率',
      '層\t±',
      '層\t%',
      'モデル\t正解率\t2024\t2025',
    ]) {
      const rest = `${heading}\nB\t0.7\t0.02\t100\nC\t0.8`
      const { rows, unread, left } = readPasted(`${first}\n${rest}`)
      // 値までの行は, どちらの見出しでも同じに読める
      expect(rows).toEqual([line('A', '12', '9', '15'), line('C', '0.8')])
      expect(unread.map(({ raw }) => raw)).toEqual([heading, 'B\t0.7\t0.02\t100'])
      expect(unread[1]!.reason).toBe(
        `前の行「${heading}」が見出しなら、3 列目からの意味が変わります。見出しなら 3 列目からの「下」「上」「件数」も書き、違うなら値を数に直すか、その行を消してください。`,
      )
      // 直さずに読み直しても足さない
      expect(readPasted(left).rows).toEqual([])
    }
  })

  it('途中の行の値を直すか消せば, その後の行を初めの見出しで読む', () => {
    const heading = '店\t回数\t下\t上'
    const { rows, left } = readPasted(`${heading}\nA\t休み\nB\t7\t5\t9`)
    expect(rows).toEqual([])
    expect(readPasted(left.replace('A\t休み\n', '')).rows).toEqual([line('B', '7', '5', '9')])
    expect(readPasted(left.replace('休み', '3')).rows).toHaveLength(2)
    // 後ろの列の意味まで書いた見出しがあれば, その後の行はその見出しで読む
    const next = `${heading}\nA\t休み\n店\t回数\t上\t下\nB\t7\t9\t5`
    expect(readPasted(next).rows).toEqual([line('B', '7', '5', '9')])
    // 数の書き損じと, 値が無いことを表す語は, 見出しと迷わない
    for (const value of [
      '約12',
      'およそ 12',
      '12万',
      '¥12',
      '-12円',
      '12人',
      '3 回',
      '未測定',
      'N.D.',
      '対象外',
      '#N/A',
    ])
      expect(readPasted(`${heading}\nA\t${value}\nB\t7\t5\t9`).rows).toHaveLength(1)
  })

  it('見出しと見た行の後に行が無ければ, 飛ばさずに残す', () => {
    const reason =
      '見出しと見ましたが、後に読む行がありません。見出しでなければ値を数で書き、見出しなら消してください。'
    const { left } = readPasted('B\t12\nA\t休業')
    expect(left).toBe('A\t休業')
    expect(readPasted(left)).toMatchObject({
      rows: [],
      headings: [],
      unread: [{ raw: left, reason }],
      left,
    })
  })

  it('見出しの無い列に値がある行は, 読まずに理由を付けて返す', () => {
    const { rows, unread } = readPasted('層\t正解率\nA\t0.74\t0.02\t100\nB\t0.7')
    expect(rows).toEqual([line('B', '0.7')])
    expect(unread).toEqual([
      {
        raw: 'A\t0.74\t0.02\t100',
        reason:
          '3 列目に見出しがありません。見出しに「下」「上」「件数」のどれかを書くか、列ごと消してください。',
      },
    ])
  })

  it('値の欠けた行は, 初めの行でも途中の行でも見出しと見ず, ほかの行は読む', () => {
    const gone = ['-', 'N/A', '#DIV/0!', '#N/A', '未測定', '不明']
    const text = [
      '駅前\t-\t9\t15\t31',
      ...gone.map((cell) => `${cell}の店\t${cell}\t${cell}\t${cell}`),
      '郊外\t12\t9\t15\t31',
      ...gone.map((cell) => `${cell}の町\t7\t${cell}\t${cell}`),
    ]
    for (const heading of [[], ['店\t回数\t下\t上\t日数']]) {
      const { rows, headings, unread } = readPasted([...heading, ...text].join('\n'))
      expect(rows).toEqual([line('郊外', '12', '9', '15', '31')])
      expect(headings).toEqual(heading)
      expect(unread.map(({ raw }) => raw)).toEqual(text.filter((raw) => !raw.startsWith('郊外')))
    }
    expect(readPasted('店\t回数\nA\t休み\nB\t7')).toMatchObject({
      rows: [line('B', '7')],
      unread: [{ raw: 'A\t休み' }],
    })
  })

  it('読めない行は見出しごと残し, 直して読み直しても列の意味を変えない', () => {
    // 直さずに読み直しても, 同じ理由で断る
    const bare = '層\t正解率\nA\t0.74\t0.02\t100'
    expect(readPasted(bare).left).toBe(bare)
    const text = '店\t回数\t件数\t上限\t下限\nA\t500\t31\t600\t400\nB\t約500\t31\t600\t400'
    const { rows, left } = readPasted(text)
    expect(rows).toEqual([line('A', '500', '400', '600', '31')])
    expect(left).toBe('店\t回数\t件数\t上限\t下限\nB\t約500\t31\t600\t400')
    expect(readPasted(left.replace('約', ''))).toMatchObject({
      rows: [line('B', '500', '400', '600', '31')],
      left: '',
    })
    // 読めない行の無い見出しは残さない
    expect(readPasted('約\t約1\n店\t回数\t件数\nA\t3\t31').left).toBe('約\t約1')
  })

  it('残った文どうしは, 見出しの無い行がもう一方の見出しで読まれないようにつなぐ', () => {
    const headed = '店\t回数\t件数\nB\t約5\t31'
    const plain = 'C\t約3\t1\t4'
    const joined = `${plain}\n${headed}`
    expect(joinPasted(headed, plain)).toBe(joined)
    expect(joinPasted(plain, headed)).toBe(joined)
    expect(joinPasted('', headed)).toBe(headed)
    expect(joinPasted('', '')).toBe('')
    expect(readPasted(joined.replaceAll('約', '')).rows).toEqual([
      line('C', '3', '1', '4'),
      line('B', '5', '', '', '31'),
    ])
  })

  it('全角の数字が入った行も, 見出しとは見ない', () => {
    expect(readPasted('駅前\t１２万\n郊外\t３')).toMatchObject({
      rows: [line('郊外', '３')],
      headings: [],
      unread: [{ raw: '駅前\t１２万' }],
    })
  })

  it('「,」区切りの文で, 3 桁ごとの「,」と列の区切りを見分けられない行は読まない', () => {
    const lines = [
      '合計,1,000,1,500',
      '合計,1,204',
      '合計,1,204.5',
      '合計,1,２０４',
      '合計,12,9,15,1,200',
      '合計,1,234,567',
    ]
    const { rows, unread } = readPasted(lines.join('\n'))
    expect(rows).toEqual([])
    expect(unread.map(({ raw }) => raw)).toEqual(lines)
    for (const { reason } of unread) expect(reason).toMatch(/列の区切りと見分けられません。/)
    // 値が下と上の間にあれば, 列の区切りとして意味が通る
    expect(readPasted('A,500,400,600\nB,12,9,15,310').rows).toEqual([
      line('A', '500', '400', '600'),
      line('B', '12', '9', '15', '310'),
    ])
    // 見出しがあれば, 列の数で見分ける
    expect(readPasted('層,正解率,件数\nA,1,204').rows).toEqual([line('A', '1', '', '', '204')])
    expect(readPasted('層,件数\nA,1,204').unread).toHaveLength(1)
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
    const { rows, headings, unread } = readPasted(text)
    expect(rows).toEqual([line('駅前', '12')])
    expect(headings).toEqual([])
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
      headings: [],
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

describe('ML-Studio が測った数の表', () => {
  it('欄の値にせずに持ち, どこから来た数かと, 選んだ層まで, 残っているままの形で送る', () => {
    const tables = [layersOf(), tableOf(), baselineOf()].map(answerTableOf)
    expect(tables).toEqual([layersOf(), formOf(), baselineOf()])
    expect(numbersEvidence(tables)).toEqual([layersOf(), tableOf(), baselineOf()].map(evidenceWith))
  })

  it('選んだ層だけを替えても, 前の答えと同じ表とはしない', () => {
    const kept = [layersOf(), baselineOf()]
    expect(isSameTables(kept, kept)).toBe(true)
    const other = layersOf({ layer: { name: '層 12', node: null, layer: 12 } })
    expect(isSameTables([other, baselineOf()], kept)).toBe(false)
    expect(isSameTables([layersOf()], kept)).toBe(false)
  })

  it('直せないので足りない所は見ず, 書いた表の足りない所だけを見つける', () => {
    const long = Array.from({ length: 201 }, () => ({ ...layersOf().rows[0]! }))
    const measured = layersOf({}, { rows: long })
    expect(hasTableErrors([measured, formOf()])).toBe(false)
    expect(hasTableErrors([measured, EMPTY_NUMBERS])).toBe(true)
    expect(isBlankForm(measured)).toBe(false)
  })

  it('必ず残す限界は, 測った側の知らせを必ず入れ, 確かめていないことは書いた表だけに付ける', () => {
    const texts = {
      origin: '手で入れた',
      mixed: '一部は手で入れた',
      range: '幅が無い',
      count: '件数が無い',
    }
    const notes = layerSourceOf().notes
    const written = formOf({ rows: [line('駅前', '3', '1', '4', '31')] })
    expect(tableLimits([layersOf(), baselineOf()], texts)).toEqual(notes)
    expect(tableLimits([layersOf(), written], texts)).toEqual(['一部は手で入れた', ...notes])
    expect(tableLimits([written], texts)).toEqual(['手で入れた'])
    // 何も書いていない表を足しただけでは, 手で入れた数があるとは言わない
    expect(tableLimits([layersOf(), EMPTY_NUMBERS], texts)).toEqual(notes)
    const [row] = layersOf().rows
    const bare = (changed: object) => layersOf({}, { rows: [{ ...row!, ...changed }] })
    expect(tableLimits([bare({ low: null, high: null })], texts)).toEqual(['幅が無い', ...notes])
    expect(tableLimits([bare({ count: null })], texts)).toEqual(['件数が無い', ...notes])
    // 名前の表を読めなくても, 知らせは表に付いているので出せる
    expect(tableLimits([layersOf()], {})).toEqual(notes)
  })

  it('同じ知らせは 1 つにまとめる', () => {
    const [first, ...rest] = layerSourceOf().notes
    const other = layersOf({ id: 'b'.repeat(32), notes: [first!, '別の知らせ'] })
    expect(measuredNotes([layersOf(), other, formOf()])).toEqual([first, ...rest, '別の知らせ'])
  })

  it('残した書きかけのうち, 測った表の形でないものを見分ける', () => {
    expect([layersOf(), baselineOf(), formOf()].every(isAnswerTable)).toBe(true)
    const bundle = {
      kind: null,
      rate: null,
      name: null,
      revision: null,
      commit: null,
      bundle: 'b-1',
      title: '高さ',
    }
    expect(isAnswerTable(layersOf({ model: bundle }))).toBe(true)
    const broken = [
      null,
      tableOf(),
      { ...layersOf(), source: undefined },
      { ...layersOf(), what: 1 },
      { ...layersOf(), unit: undefined },
      { ...layersOf(), rows: [] },
      { ...layersOf(), rows: [{ name: '層 0', value: '1', low: null, high: null, count: null }] },
      { ...layersOf(), rows: [{ name: '層 0', value: 1 }] },
      ...[
        { id: 1 },
        { model: null },
        { data: {} },
        { even: null },
        { notes: [1] },
        { layer: 8 },
      ].map((changed) => ({ ...layersOf(), source: { ...layerSourceOf(), ...changed } })),
    ]
    for (const item of broken) expect([item, isAnswerTable(item)]).toEqual([item, false])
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
