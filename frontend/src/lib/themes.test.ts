import screenNames from '../test/screen-names.json'
import themeNames from '../test/theme-names.json'
import {
  FIRST,
  NEXT_PROBLEM,
  PROBLEM,
  conclusionOf,
  evaluationOf,
  firstOf,
  secondOf,
  themeOf,
} from '../test/themes'
import {
  callStudio,
  dataNameOf,
  dayOf,
  evaluationChanges,
  linesOf,
  lineText,
  numberOf,
  orderOf,
  questionNameOf,
  reviewTexts,
  sameValue,
  themeChanges,
} from './themes'

const names = { ...screenNames, ...themeNames }
const evaluationMark = { target: 'evaluation' as const, id: evaluationOf().id }
const questionMark = { target: 'question' as const, id: FIRST }

describe('テーマの値の読み方', () => {
  it('問いは何番目かで呼び, テーマに無い問いは前の問いと呼ぶ', () => {
    expect(orderOf(9)).toBe('9 つ目')
    expect(orderOf(10)).toBe('10 個目')
    expect(questionNameOf(themeOf(), FIRST)).toBe('1 つ目の問い')
    expect(questionNameOf(themeOf(), 'ffffffffffff')).toBe('前の問い')
  })

  it('データはファイルかフォルダの名前で呼び, 名前で分からないときだけ問題の名前を添える', () => {
    const copy = (problem: string, name: string) => `/store/problems/${problem}/data/0f1e2d/${name}`
    const at = (id: string, source: string) =>
      evaluationOf({ id, data: { source, loader: null, options: null } })
    const named = (source: string, others: string[] = [], questions = themeOf().questions) =>
      dataNameOf(
        themeOf({
          evaluations: [source, ...others].map((item, index) => at(String(index), item)),
          questions,
        }),
        source,
      )
    expect(named(copy(PROBLEM, 'churn.csv'))).toBe('churn.csv')
    expect(named(`${copy(PROBLEM, 'shapes')}/`)).toBe('shapes')
    expect(named('/data/sales.csv')).toBe('sales.csv')
    // ありふれた名前
    expect(named(copy(PROBLEM, 'data.csv'))).toBe('「需要」のデータ (data.csv)')
    expect(named(copy(PROBLEM, 'train'))).toBe('「需要」のデータ (train)')
    // 同じ名前の別のデータ. 同じデータを使う評価が 2 つあるだけなら, 名前だけでよい
    const both = [copy(PROBLEM, 'churn.csv'), copy(NEXT_PROBLEM, 'churn.csv')] as const
    expect(named(both[0], [both[1]])).toBe('「需要」のデータ (churn.csv)')
    expect(named(both[1], [both[0]])).toBe('「天気を足すと誤差が下がるか」のデータ (churn.csv)')
    expect(named(both[0], [both[0]])).toBe('churn.csv')
    // 問いから問題を外した後も, 答えに残る問題の名前を使う. 分からなければ名前だけ
    const loose = firstOf({ problem: null })
    expect(named(copy(PROBLEM, 'data.csv'), [], [loose])).toBe('「需要」のデータ (data.csv)')
    expect(named(copy('999999999999', 'data.csv'))).toBe('data.csv')
    expect(named('/data/data.csv', [], [loose])).toBe('data.csv')
  })

  it('線は, 良い向きを「以下」か「以上」にした文にする', () => {
    expect(lineText({ name: '誤差', better: 'lower' }, 0.5)).toBe('誤差 が 0.5 以下なら使ってよい')
    expect(lineText({ name: '正解率', better: 'higher' }, 0.9)).toBe(
      '正解率 が 0.9 以上なら使ってよい',
    )
  })

  it('数は全角と 3 桁ごとの「,」も読み, 空と数でない文を分ける', () => {
    expect(numberOf(' ０．５ ')).toBe(0.5)
    expect(numberOf('1,200')).toBe(1200)
    expect(numberOf('  ')).toBeNull()
    expect(numberOf('半分')).toBeUndefined()
  })

  it('1 行に 1 つ書いた欄は, 空の行を除く', () => {
    expect(linesOf('A\n\n B \n')).toEqual(['A', 'B'])
  })

  it('値はキーの順を見ずに比べ, 日付の読めない文は空にする', () => {
    expect(sameValue({ a: 1, b: [2] }, { b: [2], a: 1 })).toBe(true)
    expect(sameValue([1, 2], [2, 1])).toBe(false)
    expect(dayOf('2026-12-01T10:00:00')).toBe('2026-12-01')
    expect(dayOf(null)).toBe('')
  })
})

describe('見直しが必要な問いの, 変わった所の文', () => {
  it('線は, 決めたのか変えたのか消したのかを書き分ける', () => {
    const texts = (before: number | null, now: number | null) => {
      const basis = conclusionOf().basis
      const question = firstOf({
        line: now,
        marks: [questionMark],
        conclusions: [
          conclusionOf({ basis: { ...basis, question: { ...basis.question, line: before } } }),
        ],
      })
      return reviewTexts(themeOf({ questions: [question] }), question)
    }
    expect(texts(null, 0.4)).toEqual(['線を 0.4 に決めました。'])
    expect(texts(0.5, 0.4)).toEqual(['線が 0.5 から 0.4 に変わりました。'])
    expect(texts(0.5, null)).toEqual(['線を消しました。'])
  })

  it('評価は変わった所だけを出し, 名前だけの直しは変わったと数えない', () => {
    const before = evaluationOf()
    expect(evaluationChanges(before, evaluationOf({ name: '別の名前' }))).toEqual([])
    expect(
      evaluationChanges(
        before,
        evaluationOf({
          metric: { name: '売り切れの数', better: 'lower' },
          data: { source: '/data/new.csv', loader: null, options: null },
          guards: [{ name: '時間', better: 'lower', line: 1 }],
        }),
      ),
    ).toEqual([
      '測る項目が「誤差」から「売り切れの数」に変わりました。',
      '評価のデータが変わりました。',
      '守る線が変わりました。',
    ])
  })

  it('前提の答えが変わった問いは, どの問いの答えかを出す', () => {
    const question = secondOf({ marks: [{ target: 'premise', id: FIRST }] })
    expect(reviewTexts(themeOf(), question)).toEqual([
      '前提にした 1 つ目の問いの答えが変わりました。',
    ])
  })

  it('「このままでよい」を選んだ後は, 選んだときの中身と比べる', () => {
    const { basis } = conclusionOf()
    const question = firstOf({
      line: 0.3,
      marks: [questionMark],
      kept: {
        kept_at: '2026-12-02T10:00:00+09:00',
        basis: { ...basis, question: { ...basis.question, line: 0.4 } },
      },
    })
    expect(reviewTexts(themeOf(), question)).toEqual(['線が 0.4 から 0.3 に変わりました。'])
  })

  it('変わった所を言い表せなくても, 見直しが必要なことは伝え, 必要が無ければ空にする', () => {
    expect(reviewTexts(themeOf(), firstOf({ marks: [evaluationMark] }))).toEqual([
      '答えの元にしたものが変わりました。',
    ])
    expect(reviewTexts(themeOf(), firstOf())).toEqual([])
  })
})

describe('答えを書いている間に変わった所の文', () => {
  it('テーマが消されたときと, 新しく付いたときを伝える', () => {
    expect(themeChanges(themeOf(), null, FIRST, names)).toEqual([
      'このテーマは消されました。もう一度確定すると、新しいテーマとして残ります。',
    ])
    expect(themeChanges(null, themeOf(), FIRST, names)).toEqual([
      'この問題は、テーマ「売り切れを減らす」の問いになりました。',
      'この問いの答えは、「条件付き」で確定されました。分かったことは「平日の発注には使える。」です。',
    ])
  })

  it('目指すこと, 問い, 評価, 新しい答えの変わった所を並べる', () => {
    const after = themeOf({
      goal: '欠品を減らす',
      evaluations: [evaluationOf({ method: 'human' })],
      questions: [
        firstOf({
          text: '休日の発注にも使ってよいか',
          line: 0.4,
          kind: 'describe',
          conclusions: [
            conclusionOf(),
            conclusionOf({ version: 2, answer: '使えない。', verdict: null }),
          ],
        }),
        secondOf(),
      ],
    })
    expect(themeChanges(themeOf(), after, FIRST, names)).toEqual([
      '目指すことが「欠品を減らす」に変わりました。',
      'この問いの文が「休日の発注にも使ってよいか」に変わりました。',
      '問い方が「どうなっているか」に変わりました。',
      '線が 0.5 から 0.4 に変わりました。',
      '測り方が変わりました。',
      'この問いの答えは、「使えない。」で確定されました。',
    ])
  })

  it('ほかの問いだけが変わったときも, 空にはしない', () => {
    const after = themeOf({ questions: [firstOf()] })
    expect(themeChanges(themeOf(), after, FIRST, names)).toEqual([
      '同じテーマのほかの問いが変わりました。',
    ])
    expect(themeChanges(themeOf(), themeOf({ scope: '全店' }), FIRST, names)).toEqual([
      'このテーマの記録が変わりました。',
    ])
  })
})

describe('ML-Studio の API の呼び出し', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('断られたときは ML-Studio の文を返し, 文が無いかつながらなければ確かめることを返す', async () => {
    const reply = (body: string, status: number) =>
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => new Response(body, { status })),
      )
    reply('{"detail":"線は数で書いてください。"}', 400)
    expect(await callStudio('PUT', '/themes/a', {})).toEqual({
      ok: false,
      status: 400,
      message: '線は数で書いてください。',
    })
    reply('Internal Server Error', 500)
    expect(await callStudio('GET', '/themes/a')).toMatchObject({
      ok: false,
      status: 500,
      message: expect.stringContaining('ML-Studio から返事がありません。'),
    })
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    expect(await callStudio('GET', '/themes/a')).toMatchObject({ ok: false, status: null })
  })
})
