import screenNames from '../test/screen-names.json'
import themeNames from '../test/theme-names.json'
import {
  FIRST,
  NEXT_PROBLEM,
  NO_OTHERS,
  OTHER,
  PROBLEM,
  SECOND,
  THIRD,
  backChoiceOf,
  conclusionOf,
  evaluationOf,
  evidenceWith,
  firstOf,
  grownOf,
  layerSourceOf,
  layersOf,
  newChoiceOf,
  openConclusionOf,
  openOf,
  returnedOf,
  secondOf,
  startLayerOf,
  switchedOf,
  switchedThemeOf,
  takenOf,
  themeOf,
} from '../test/themes'
import {
  callStudio,
  dataNameOf,
  dayOf,
  evaluationChanges,
  againOf,
  evaluationRowsNotes,
  followingWith,
  isAddedPair,
  linesOf,
  lineText,
  measureText,
  metricText,
  numberOf,
  orderOf,
  passedText,
  questionNameOf,
  reviewTexts,
  sameValue,
  switchedText,
  takingText,
  takesRows,
  themeChanges,
  type Evaluation,
  type PassedRows,
  type Question,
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
    // 取り分けた後の評価は, 取り分ける前の場所で比べる
    const taken = themeOf({ evaluations: [takenOf(), at('other', '/new/sales.csv')] })
    expect(dataNameOf(taken, '/data/sales.csv')).toBe('sales.csv')
    const same = themeOf({ evaluations: [takenOf(), at('other', copy(PROBLEM, 'sales.csv'))] })
    expect(dataNameOf(same, copy(PROBLEM, 'sales.csv'))).toBe('「需要」のデータ (sales.csv)')
  })

  it('線は, 良い向きを「以下」か「以上」にした文にする', () => {
    expect(lineText({ name: '誤差', better: 'lower' }, 0.5, names)).toBe(
      '誤差 が 0.5 以下なら使ってよい',
    )
    expect(lineText({ name: '正解率', better: 'higher' }, 0.9, null)).toBe(
      '正解率 が 0.9 以上なら使ってよい',
    )
    // 比較の表と同じ名前にする
    expect(lineText({ name: 'mae', better: 'lower' }, 200, names)).toBe(
      'MAE が 200 以下なら使ってよい',
    )
  })

  it('クラスを決めて測る項目は, クラスの名前を付けて呼ぶ', () => {
    const metric = (value: string, name: string) => ({
      name: 'iou',
      better: 'higher' as const,
      positive: { value, name },
    })
    expect(lineText(metric('1', 'きず'), 0.5, names)).toBe(
      '「きず」の IoU が 0.5 以上なら使ってよい',
    )
    expect(metricText(metric('2', '2'), names)).toBe('「領域の値 2」の IoU')
    expect(metricText(metric('きず', 'きず'), names)).toBe('「きず」の IoU')
    const [before, now] = [metric('1', 'きず'), metric('2', '汚れ')].map((item) =>
      evaluationOf({ metric: item }),
    )
    expect(evaluationChanges(before!, now!, names)).toEqual([
      '測るクラスが「きず」から「汚れ」に変わりました。',
    ])
    const none = evaluationOf({ metric: { name: 'iou', better: 'higher' } })
    expect(evaluationChanges(none, now!, names)).toEqual(['測るクラスが変わりました。'])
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
      return reviewTexts(themeOf({ questions: [question] }), question, names)
    }
    expect(texts(null, 0.4)).toEqual(['線を 0.4 に決めました。'])
    expect(texts(0.5, 0.4)).toEqual(['線が 0.5 から 0.4 に変わりました。'])
    expect(texts(0.5, null)).toEqual(['線を消しました。'])
  })

  it('評価は変わった所だけを出し, 名前だけの直しは変わったと数えない', () => {
    const before = evaluationOf()
    expect(evaluationChanges(before, evaluationOf({ name: '別の名前' }), names)).toEqual([])
    expect(
      evaluationChanges(
        before,
        evaluationOf({
          metric: { name: '売り切れの数', better: 'lower' },
          data: { source: '/data/new.csv', loader: null, options: null },
          guards: [{ name: '時間', better: 'lower', line: 1 }],
        }),
        names,
      ),
    ).toEqual([
      '測る項目が「誤差」から「売り切れの数」に変わりました。',
      '評価のデータが変わりました。',
      'しきい値が変わりました。',
    ])
    const metric = (name: string, better: 'lower' | 'higher') =>
      evaluationOf({ metric: { name, better } })
    expect(evaluationChanges(metric('accuracy', 'higher'), metric('mae', 'lower'), names)).toEqual([
      '測る項目が「accuracy」から「MAE」に変わりました。',
    ])
    expect(evaluationChanges(metric('mae', 'higher'), metric('mae', 'lower'), names)).toEqual([
      '「MAE」の良い向きが変わりました。',
    ])
  })

  it('同じデータから評価に使う行を取り分けたことは, 変わったと数えない', () => {
    expect(evaluationChanges(evaluationOf(), takenOf(), names)).toEqual([])
    const metric = { name: '売り切れの数', better: 'lower' as const }
    expect(evaluationChanges(evaluationOf(), takenOf({ metric }), names)).toEqual([
      '測る項目が「誤差」から「売り切れの数」に変わりました。',
    ])
    // 別のデータから取り分けたか, 取り分けた後にデータを替えたなら変わっている
    const other = evaluationOf({ data: { source: '/data/new.csv', loader: null, options: null } })
    for (const [before, now] of [
      [other, takenOf()],
      [takenOf(), other],
      [takenOf(), evaluationOf()],
    ] as const)
      expect(evaluationChanges(before, now, names)).toEqual(['評価のデータが変わりました。'])
  })

  it('同じデータから別の行を取り分け直したら, 評価に使う行が変わったと書く', () => {
    const data = { source: '/store/again/sales_evaluation.csv', loader: 'csv', options: {} }
    expect(evaluationChanges(takenOf(), takenOf({ data }), names)).toEqual([
      '評価に使う行が変わりました。',
    ])
    const { set_aside } = takenOf()
    const original = { source: '/data/new.csv', loader: null, options: null }
    const moved = takenOf({ data, set_aside: { ...set_aside!, original } })
    expect(evaluationChanges(takenOf(), moved, names)).toEqual(['評価のデータが変わりました。'])
  })

  it('後から集めた行を足した評価に替わったら, 足した行の数を書く', () => {
    const [once, other] = [grownOf(), grownOf(takenOf(), 'b')]
    const twice = grownOf(once, 'c')
    const text = (before: Evaluation, now: Evaluation) => evaluationChanges(before, now, names)
    expect(text(takenOf(), once)).toEqual(['評価に、後から集めた 40 行が足されました。'])
    expect(text(takenOf(), twice)).toEqual(['評価に、後から集めた 80 行が足されました。'])
    expect(text(once, twice)).toEqual(['評価に、後から集めた 40 行が足されました。'])
    expect(evaluationChanges(takenOf(), once, names, '件')).toEqual([
      '評価に、後から集めた 40 件が足されました。',
    ])
    expect(text(once, once)).toEqual([])
    // 足す前に戻ったか, 別々に足したものか, 取り分け直した行に足したものに替わった
    const remade = { ...takenOf().set_aside!, evaluation_digest: '9'.repeat(64) }
    for (const [before, now] of [
      [takenOf({ set_aside: remade }), once],
      [once, takenOf()],
      [once, other],
      [other, twice],
    ] as const)
      expect(text(before, now)).toEqual(['評価に使う行が変わりました。'])
    // 足した後の評価でも, 測る項目の違いは今までどおりに書く
    const metric = { name: '売り切れの数', better: 'lower' as const }
    expect(text(takenOf(), { ...once, metric })).toEqual([
      '測る項目が「誤差」から「売り切れの数」に変わりました。',
      '評価に、後から集めた 40 行が足されました。',
    ])
  })

  it('後から行を足していない評価どうしは, 行を足した組とみなさない', () => {
    const human = takenOf({ id: OTHER, method: 'human' })
    expect(isAddedPair(takenOf(), human)).toBe(false)
    expect(isAddedPair(takenOf(), takenOf())).toBe(false)
    expect(isAddedPair(evaluationOf(), grownOf())).toBe(false)
    for (const before of [takenOf(), human, grownOf(takenOf(), 'b')]) {
      expect(isAddedPair(before, grownOf())).toBe(true)
      expect(isAddedPair(grownOf(), before)).toBe(true)
    }
  })

  it('問いの評価に行を足したことを, 別の評価で測ることになったとは書かない', () => {
    const grown = grownOf()
    const { basis } = conclusionOf()
    const reviewed = (evaluation: Evaluation, now: Evaluation) => {
      const marks = [{ target: 'evaluation' as const, id: now.id }]
      const conclusions = [conclusionOf({ basis: { ...basis, evaluation } })]
      const question = firstOf({ evaluation: now.id, marks, conclusions })
      return reviewTexts(themeOf({ evaluations: [evaluation, now] }), question, names)
    }
    const added = ['評価に、後から集めた 40 行が足されました。']
    expect(reviewed(takenOf(), grown)).toEqual(added)
    expect(reviewed(grown, grownOf(grown, 'c'))).toEqual(added)
    // 人の目で見る評価も, 同じ行を使う
    const human = takenOf({ id: OTHER, method: 'human' })
    expect(reviewed(human, grown)).toEqual([...added, '測り方が変わりました。'])
    const others = [
      takenOf({ id: OTHER }),
      evaluationOf(),
      grownOf(takenOf({ id: OTHER }), 'c'),
      takenOf({ set_aside: { ...takenOf().set_aside!, evaluation_digest: '9'.repeat(64) } }),
    ]
    for (const before of others)
      expect(reviewed(before, grown)).toEqual(['別の評価で測ることになりました。'])
  })

  it('前提の答えが変わった問いは, どの問いの答えかを出す', () => {
    const question = secondOf({ marks: [{ target: 'premise', id: FIRST }] })
    expect(reviewTexts(themeOf(), question, names)).toEqual([
      '前提にした 1 つ目の問いの答えが変わりました。',
    ])
  })

  it('間に問いを挟んで比べた相手の答えが変わった問いは, どの問いの答えかを出す', () => {
    const question = secondOf({ marks: [{ target: 'compared', id: FIRST }] })
    expect(reviewTexts(themeOf(), question, names)).toEqual([
      '比べる相手にした 1 つ目の問いの答えが変わりました。',
    ])
  })

  it('問題を始めた層が選び直された問いは, どの層から始め, どの問いの答えと違うかを出す', () => {
    const { target: _, ...layer } = startLayerOf()
    const use = { used: true, drafted: true, unused: null }
    const begun = { ...layer, conclusion: 1, placed: true, left: null, unset: null, ...use }
    const question = secondOf({ marks: [{ target: 'begun', id: FIRST }], begun })
    expect(reviewTexts(themeOf(), question, names)).toEqual([
      'この問いの問題は someone/speech の層 8 から始めましたが、1 つ目の問いの今の答えでは選んでいません。',
    ])
    // 比べる相手の表には選んだ層が無く, 別の層かモデルなら選んでいないとする
    const other = { ...layerSourceOf().model, name: 'someone/other' }
    const picks = [{ layer: null }, { layer: { name: '層 12', node: null, layer: 12 } }]
    for (const source of [...picks, { model: other }]) {
      const latest = conclusionOf({ evidence: [evidenceWith(layersOf(source))] })
      const theme = themeOf({ questions: [firstOf({ conclusions: [latest] }), question] })
      expect(reviewTexts(theme, question, names)[0]).toContain('では選んでいません。')
    }
    // 名前と層が同じなら, 選んでいないとは言わない
    const model = { ...layerSourceOf().model, commit: 'beef1234567' }
    const renewed = conclusionOf({ evidence: [evidenceWith(layersOf({ model }))] })
    const theme = themeOf({ questions: [firstOf({ conclusions: [renewed] }), question] })
    expect(reviewTexts(theme, question, names)).toEqual([
      'この問いの問題は someone/speech の層 8 から始めましたが、1 つ目の問いの今の答えの層は、モデルの重みの版が違います。',
    ])
  })

  it('「このままでよい」を選んだ後は, 選んだときの中身と比べる', () => {
    const { basis } = conclusionOf()
    const question = firstOf({
      line: 0.3,
      marks: [questionMark],
      kept: {
        kept_at: '2026-12-02T10:00:00+09:00',
        unmeasured: null,
        basis: { ...basis, question: { ...basis.question, line: 0.4 } },
      },
    })
    expect(reviewTexts(themeOf(), question, names)).toEqual(['線が 0.4 から 0.3 に変わりました。'])
  })

  it('評価を直した問いは, 変わった所を比較の表と同じ名前で出す', () => {
    const evaluations = [evaluationOf({ metric: { name: 'mae', better: 'lower' } })]
    const question = firstOf({ marks: [evaluationMark] })
    expect(reviewTexts(themeOf({ evaluations }), question, names)).toEqual([
      '測る項目が「誤差」から「MAE」に変わりました。',
    ])
  })

  it('変わった所を言い表せなくても, 見直しが必要なことは伝え, 必要が無ければ空にする', () => {
    expect(reviewTexts(themeOf(), firstOf({ marks: [evaluationMark] }), names)).toEqual([
      '答えの元にしたものが変わりました。',
    ])
    expect(reviewTexts(themeOf(), firstOf(), names)).toEqual([])
  })
})

describe('評価に使う行の文', () => {
  const rows = { evaluation_rows: 598, rest_rows: 2402, excluded_rows: 0, ...NO_OTHERS }
  const { evaluation_digest } = takenOf().set_aside!
  const passed = { evaluation_digest, ...rows, reason: null, again: null }
  const given: PassedRows = { ...rows, unit: '行' }
  const failed = (reason: string, again: string | null = null) => ({
    evaluation_digest: null,
    evaluation_rows: null,
    rest_rows: null,
    excluded_rows: null,
    reason,
    again,
    ...NO_OTHERS,
  })
  const alone = (text: string) => ({ text, again: null })

  it('取り分けた行の数を出し, まだ問題を作れていなければ, これから渡すと書く', () => {
    const notesOf = (question: Partial<Question>) =>
      evaluationRowsNotes(
        themeOf({ evaluations: [takenOf()], questions: [firstOf(), secondOf(question)] }),
        takenOf(),
      )
    expect(notesOf({ passed })).toEqual([
      alone('598 行。次の問題には残りの 2,402 行を渡しました。'),
    ])
    expect(notesOf({ problem: null })).toEqual([
      alone('598 行。次の問題には残りの 2,402 行を渡します。'),
    ])
    expect(evaluationRowsNotes(themeOf(), evaluationOf())).toEqual([])
  })

  it('ほかの評価に使う行も除くと, 渡した行は残りの行より少ないので, 数を書かない', () => {
    const set_aside = { ...takenOf().set_aside!, evaluation_digest: 'c'.repeat(64) }
    const other = takenOf({ id: OTHER, set_aside })
    const textOf = (questions: Question[], second = other) =>
      evaluationRowsNotes(
        themeOf({ evaluations: [takenOf(), second], questions: [firstOf(), ...questions] }),
        takenOf(),
      )[0]!.text
    const all = secondOf({ passed })
    const less = secondOf({ id: 'q3', passed: { ...passed, rest_rows: 1802, dropped_rows: 600 } })
    expect(textOf([all])).toBe('598 行。次の問題には残りの 2,402 行を渡しました。')
    expect(textOf([all, less])).toBe('598 行。次の問題には、この行を除いて渡しました。')
    // 比べる前のモデルが無い問いにも, 行は渡している
    expect(textOf([{ ...less, compares_with: null }])).toBe(
      '598 行。次の問題には、この行を除いて渡しました。',
    )
    // まだ渡していなければ, ほかに行を取り分けた評価があると, いくつになるかが分からない
    const waiting = secondOf({ problem: null })
    expect(textOf([waiting])).toBe('598 行。次の問題には、この行を除いて渡します。')
    // 比べる方法を替えた組の評価は, 同じ行を使う
    expect(textOf([waiting], takenOf({ id: OTHER, method: 'human' }))).toBe(
      '598 行。次の問題には残りの 2,402 行を渡します。',
    )
    const units = { [takenOf().id]: '件' as const }
    const folder = themeOf({ evaluations: [takenOf()], questions: [firstOf(), less], units })
    expect(evaluationRowsNotes(folder, takenOf())[0]!.text).toBe(
      '598 件。次の問題には、このデータを除いて渡しました。',
    )
  })

  it('後から行を足した評価では, 足す前の行を除いて渡した問いを, 比べられる行が減るとしない', () => {
    const [grown, twice] = [grownOf(), grownOf(grownOf(), 'c')]
    const notesOf = (evaluation: Evaluation, question: Partial<Question>) =>
      evaluationRowsNotes(
        themeOf({
          evaluations: [takenOf(), evaluation],
          questions: [firstOf(), secondOf({ evaluation: evaluation.id, ...question })],
        }),
        evaluation,
      )
    const given = alone('638 行。次の問題には残りの 2,402 行を渡しました。')
    expect(notesOf(grown, { passed })).toEqual([given])
    expect(notesOf(twice, { passed })).toEqual([
      alone('678 行。次の問題には残りの 2,402 行を渡しました。'),
    ])
    const own = { ...passed, evaluation_digest: grown.set_aside!.evaluation_digest }
    expect(notesOf(grown, { passed: own })).toEqual([given])
    // 残りの行は元の評価と同じなので, まだ渡していなくても数が分かる
    const waiting = alone('638 行。次の問題には残りの 2,402 行を渡します。')
    expect(notesOf(grown, { problem: null })).toEqual([waiting])
    // 取り分け直す前の行を除いて渡した問いには, 今までどおり知らせて, 足し直す道を勧める
    const old = { ...passed, evaluation_digest: '9'.repeat(64) }
    const [first, told] = notesOf(grown, { passed: old })
    expect(first).toEqual(waiting)
    expect(told!.text).toContain('比べられる行が減ります。')
    expect(told!.again?.project).toBe(PROBLEM)
  })

  describe('問題を作った後に別の行を取り分け直したら, 比べられる行が減ることを書く', () => {
    const old = { ...passed, evaluation_digest: 'b'.repeat(64) }
    const third = (changed: Partial<Question>) =>
      secondOf({
        id: 'q3',
        premises: [{ question: SECOND, conclusion: 1 }],
        source: { question: SECOND, problem: { id: NEXT_PROBLEM, name: '天気', missing: false } },
        ...changed,
      })
    const fourth = secondOf({ id: 'q4', passed })
    const notesOf = (questions: Question[], evaluation = takenOf(), first = firstOf()) =>
      evaluationRowsNotes(
        themeOf({ evaluations: [evaluation], questions: [first, ...questions] }),
        evaluation,
      )
    const given = alone('598 行。次の問題には残りの 2,402 行を渡しました。')
    const less = (names: string) =>
      `${names}の問題に渡したデータには、今の評価に使う行が入っていることがあります。入っている行は比べるときに除くので、前のモデルと同じ行で比べられる行が減ります。`
    const again = {
      text: '1 つ目の問いから、今と違う文で次の問いを足し直すと、評価に使う行を除いたデータを渡します。今の問いとモデルは、そのまま残ります。',
      name: '1 つ目の問い',
      project: PROBLEM,
    }

    it('今の行を取り分けた問題から進んだ問いにだけ, 足し直す道を勧める', () => {
      // 1 つ目のモデルを作り直して, 1 つ目の問題から取り分け直し, まだ問題を作れていない
      const made = { ...fourth, passed: null, problem: null }
      expect(notesOf([secondOf({ passed: old }), third({ passed: old }), made])).toEqual([
        alone('598 行。次の問題には残りの 2,402 行を渡します。'),
        { text: less('2 つ目の問い'), again },
        alone(less('3 つ目の問い')),
      ])
      const others = [secondOf({ passed: old }), secondOf({ id: 'q3', passed: old })]
      expect(notesOf(others)[1]).toEqual({ text: less('2 つ目の問い、3 つ目の問い'), again })
    })

    it('足し直した問いで取り分けられていれば, 同じことをもう勧めない', () => {
      expect(notesOf([secondOf({ passed: old }), fourth])).toEqual([
        given,
        alone(less('2 つ目の問い')),
      ])
    })

    it('列を足した 2 つ目の問題から取り分け直したら, 足し直しても除けないので勧めない', () => {
      const set_aside = { ...takenOf().set_aside!, problem: NEXT_PROBLEM }
      const questions = [secondOf({ passed: old }), third({ passed })]
      expect(notesOf(questions, takenOf({ set_aside }))).toEqual([
        given,
        alone(less('2 つ目の問い')),
      ])
    })

    it('足し直せる問いが残っていないか, 別の測り方なら勧めない', () => {
      const problem = { id: PROBLEM, name: '需要', missing: true }
      for (const first of [
        firstOf({ problem }),
        firstOf({ problem: null }),
        firstOf({ evaluation: 'other' }),
      ])
        expect(notesOf([secondOf({ passed: old })], takenOf(), first)[1]).toEqual(
          alone(less('2 つ目の問い')),
        )
    })

    it('場所を替えて, まだ取り分け直していない間は, 今の評価に使う行が決まっていない', () => {
      expect(notesOf([secondOf({ passed: old })], evaluationOf())).toEqual([])
    })
  })

  it('同じ行で比べられない問いは, 理由ごとにまとめて出す', () => {
    const [human, lost] = ['人の目で測っています。', 'ファイルが消えています。']
    const theme = themeOf({
      questions: [
        firstOf(),
        secondOf({ id: 'q2', passed: failed(human) }),
        secondOf({ id: 'q3', passed: failed(lost) }),
        secondOf({ id: 'q4', passed: failed(human) }),
        secondOf({ id: 'q5', passed: failed('別の評価の理由'), evaluation: 'other' }),
      ],
    })
    expect(evaluationRowsNotes(theme, evaluationOf())).toEqual([
      alone(`2 つ目の問い、4 つ目の問いは、前のモデルと同じ行では比べられません。${human}`),
      alone(`3 つ目の問いは、前のモデルと同じ行では比べられません。${lost}`),
    ])
  })

  describe('同じ行で比べられなくても, 足し直せば比べられるときは, 次にすることを添える', () => {
    const TAKE = '前の問いから、今と違う文で次の問いを足し直すと、もう一度取り分けます。'
    const again = { text: TAKE, name: '1 つ目の問い', project: PROBLEM }
    const second = secondOf({ passed: failed('取り分けられませんでした。', TAKE) })
    const againIn = (questions: Question[], evaluation = takenOf()) =>
      againOf(themeOf({ evaluations: [evaluation], questions }), second)

    it('まだ足し直していないか, 足し直しても取り分けられていなければ勧める', () => {
      const [first, later] = [firstOf(), { id: 'q3' }]
      expect(againIn([first, second])).toEqual(again)
      expect(againIn([first, second], evaluationOf())).toEqual(again)
      expect(againIn([first, second, secondOf({ ...later, passed: second.passed })])).toEqual(again)
      expect(againIn([first, second, secondOf({ ...later, problem: null })])).toEqual(again)
      // 取り分けた後に行が替わっていれば, 足し直した問いも同じ行では比べられない
      const old = { ...passed, evaluation_digest: 'b'.repeat(64) }
      expect(againIn([first, second, secondOf({ ...later, passed: old })])).toEqual(again)
      // 先に足した問いは, 足し直したものではない
      expect(againIn([first, secondOf({ ...later, passed }), second])).toEqual(again)
      // 別の問いから足した問いも, 足し直したものではない
      const problem = { id: NEXT_PROBLEM, name: '天気', missing: false }
      const source = { question: SECOND, problem }
      expect(againIn([first, second, secondOf({ ...later, passed, source })])).toEqual(again)
    })

    it('足し直した問いで取り分けられていれば, もう勧めない', () => {
      expect(againIn([firstOf(), second, secondOf({ id: 'q3', passed })])).toBeNull()
    })

    it('間に問いを挟んでいても, 元の問題が付いている問いから足し直すように勧める', () => {
      const between = secondOf({ kind: 'describe', conclusions: [conclusionOf({ evidence: [] })] })
      const third = secondOf({
        id: 'q3',
        premises: [{ question: SECOND, conclusion: 1 }],
        passed: second.passed,
      })
      const theme = themeOf({ questions: [firstOf(), between, third] })
      expect(againOf(theme, third)).toEqual(again)
    })

    it('元の問題が残っていないか分からなければ, 足し直せないので勧めない', () => {
      const lost = { ...second, source: null }
      expect(againOf(themeOf({ questions: [firstOf(), lost] }), lost)).toBeNull()
    })
  })

  it('次の問題には, 評価に使う行を除いて, 問題のデータにした行の数を出す', () => {
    // 後で入れ直したデータから除いたときも同じ値で届くので, 前の問題から引き継いだとは書かない
    expect(passedText(given)).toBe('評価に使う 598 行を除いた 2,402 行を、この問題に渡しました。')
  })

  it('ほかの評価に使う行も一緒に除いたときは, その行の数も出す', () => {
    expect(passedText({ ...given, rest_rows: 1802, dropped_rows: 600 })).toBe(
      '評価に使う 598 行と、テーマのほかの評価に使う 600 行を除いた 1,802 行を、この問題に渡しました。',
    )
    // 別のものを測る問いには, 自分の評価に使う行がまだ無い. 残りの行の表が消えていた問いでは, 自分の評価に
    // 使う行も数に入るので, 「ほかの」とは書かない
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, left: null }
    expect(passedText({ ...rows, dropped_rows: 600, unit: '件' })).toBe(
      'テーマの評価に使う 600 件を除いた残りを、この問題に渡しました。',
    )
    // 除けなかったものがあれば, その理由も続ける. 何も除いていなければ, 理由だけを出す
    const left =
      '評価「客数」に使う行を取り分けられなかったので、この問題のデータから除けませんでした。評価に使う行が入ったまま学習したモデルは、その評価では正しく比べられません。'
    expect(passedText({ ...given, left })).toBe(`${passedText(given)}${left}`)
    expect(passedText({ ...rows, dropped_rows: null, left, unit: '行' })).toBe(left)
  })

  it('どちらにも入れなかった行があるときだけ, 足しても元の行の数にならない理由を添える', () => {
    const left = '重複として使わない 12 行は、どちらにも入れていません。'
    const taken = takenOf({ set_aside: { ...takenOf().set_aside!, excluded_rows: 12 } })
    const theme = themeOf({ evaluations: [taken], questions: [firstOf(), secondOf({ passed })] })
    expect(evaluationRowsNotes(theme, taken)).toEqual([
      alone(`598 行。次の問題には残りの 2,402 行を渡しました。${left}`),
    ])
    expect(passedText({ ...given, excluded_rows: 12 })).toBe(
      `評価に使う 598 行を除いた 2,402 行を、この問題に渡しました。${left}`,
    )
  })

  it('画像や音声のフォルダでは「件」で数え, 「行」とは書かない', () => {
    const units = { [takenOf().id]: '件' as const }
    const old = { ...passed, evaluation_digest: 'b'.repeat(64) }
    const lost = secondOf({ id: 'q3', passed: failed('人の目で測っています。') })
    const questions = [firstOf(), secondOf({ passed: old }), lost]
    const theme = themeOf({ evaluations: [takenOf()], questions, units })
    const notes = evaluationRowsNotes(theme, takenOf())
    expect(notes[0]).toEqual(alone('598 件。次の問題には残りの 2,402 件を渡します。'))
    expect(notes[2]).toEqual(
      alone('3 つ目の問いは、前のモデルと同じデータでは比べられません。人の目で測っています。'),
    )
    const left = passedText({ ...rows, excluded_rows: 12, unit: '件' })
    expect(left).toBe(
      '評価に使う 598 件を除いた 2,402 件を、この問題に渡しました。重複として使わない 12 件は、どちらにも入れていません。',
    )
    const moved = takenOf({ data: { ...takenOf().data!, source: '/別の場所' } })
    const changes = evaluationChanges(takenOf(), moved, names, '件')
    expect(changes).toEqual(['評価に使うデータが変わりました。'])
    const texts = [...notes.flatMap(({ text, again }) => [text, again?.text]), takingText('件')]
    expect(texts.join('')).not.toContain('行')
  })

  it('取り分けるのは, 固定のデータで測り, 前の答えの根拠に推論の結果があるときだけ', () => {
    const second = secondOf({ problem: null })
    const takes = (evaluation: Evaluation, evidence = conclusionOf().evidence) =>
      takesRows(
        themeOf({
          evaluations: [evaluation],
          questions: [firstOf({ conclusions: [conclusionOf({ evidence })] }), second],
        }),
        second,
      )
    expect(takes(evaluationOf())).toBe(true)
    expect(takes(takenOf())).toBe(false)
    expect(takes(evaluationOf({ method: 'human' }))).toBe(false)
    expect(takes(evaluationOf({ data: null }))).toBe(false)
    expect(takes(evaluationOf(), [])).toBe(false)
  })

  it('モデルを作らずに答えた問いを間に挟んでも, 元の問題の問いの推論の結果から取り分ける', () => {
    const between = secondOf({
      kind: 'describe',
      problem: null,
      conclusions: [conclusionOf({ verdict: null, evidence: [] })],
    })
    const third = secondOf({
      id: 'q3',
      problem: null,
      premises: [{ question: SECOND, conclusion: 1 }],
    })
    const takes = (first: Question, question = third) =>
      takesRows(themeOf({ questions: [first, between, question] }), question)
    expect(takes(firstOf())).toBe(true)
    expect(takes(firstOf({ conclusions: [conclusionOf({ evidence: [] })] }))).toBe(false)
    // 元の問題が無いか, 段階を読めず分からない
    expect(takes(firstOf(), { ...third, source: null })).toBe(false)
  })
})

describe('問いごとに違うものを測るとき', () => {
  /** 1 つ目と 2 つ目の問いが, 方策を動かして測る評価を使うテーマ */
  const policies = () => {
    const theme = switchedThemeOf()
    const environment = {
      method: 'environment',
      data: { source: '/work/walk', loader: null, options: { episodes: 100 } },
    }
    return { ...theme, evaluations: theme.evaluations.map((item) => ({ ...item, ...environment })) }
  }

  it('測るものが替わった問いにだけ, 前の問いの値とは比べられないことを出す', () => {
    const theme = switchedThemeOf()
    const text = (changed: Partial<Question>) => switchedText(theme, secondOf(changed))
    expect(switchedText(theme, firstOf())).toBeNull()
    expect(text({})).toBeNull()
    expect(switchedText(theme, switchedOf())).toBe(
      '1 つ目の問いとは測るものが違うので、1 つ目の問いの値とは比べられません。',
    )
    // 同じ評価で, 比べる相手だけが一番近い問いと違っても, 測るものは替わっていない
    expect(switchedText(theme, returnedOf({ switched_from: null }))).toBeNull()
  })

  it('前に使った評価に戻った問いには, どの問いのモデルか方策と比べるかを出す', () => {
    const changed = '2 つ目の問いとは測るものが違うので、2 つ目の問いの値とは比べられません。'
    const back = '1 つ目の問いと同じ測り方に戻したので、1 つ目の問いの'
    expect(switchedText(switchedThemeOf(), returnedOf())).toBe(
      `${changed}${back}モデルと比べます。`,
    )
    expect(switchedText(policies(), returnedOf())).toBe(`${changed}${back}方策と比べます。`)
  })

  it('モデルを作らずに答えた問いは測るものが無いので, 答える前だけ出す', () => {
    const asked = { evaluation_choice: 'new', switched_from: FIRST }
    const open = openOf({ id: SECOND, ...asked })
    expect(switchedText(switchedThemeOf(), open)).toMatch(/^1 つ目の問いとは測るものが違う/)
    const answered = openOf({ id: SECOND, ...asked, conclusions: [openConclusionOf()] })
    expect(switchedText(switchedThemeOf(), answered)).toBeNull()
  })

  it('次の問いの測り方ごとに, 何と比べるかを出す', () => {
    const theme = switchedThemeOf()
    const text = (choice: string | null, question = switchedOf()) =>
      measureText(theme, question, choice)
    expect(text(null)).toBe('測る項目と、評価に使うデータを替えません。')
    expect(text('new')).toBe(
      '前のモデルとは比べません。何で測るかは、次の問いの答えを決めるときに決めます。',
    )
    expect(text(backChoiceOf().choice)).toBe(
      '「需要」の評価で測り、1 つ目の問いのモデルと比べます。',
    )
    expect(measureText(policies(), switchedOf(), backChoiceOf().choice)).toBe(
      '「需要」の評価で測り、1 つ目の問いの方策と比べます。',
    )
    // 枝分かれした別の問いの評価には, 比べる前のモデルが無い
    const apart = switchedOf({ next_choices: [backChoiceOf({ compares_with: null })] })
    expect(text(backChoiceOf().choice, apart)).toBe(
      '「需要」の評価で測ります。この問いまでに同じ評価で測ったモデルが無いので、前のモデルとは比べません。',
    )
    // 同じ文の問いから作った評価は, 名前も同じになる
    const twins = theme.evaluations.map((item) => ({ ...item, name: '「需要」の評価' }))
    expect(measureText({ ...theme, evaluations: twins }, switchedOf(), backChoiceOf().choice)).toBe(
      '「需要」の評価（1 つ目の問い）で測り、1 つ目の問いのモデルと比べます。',
    )
    // 別のものを測ると決めて, モデルを作らずに答えた問いからは, まだ決まっていないものを引き継ぐ
    const undecided = openOf({ evaluation_choice: 'new', next_choices: [backChoiceOf()] })
    expect(text(null, undecided)).toMatch(/^何で測るかは、まだ決まっていません。/)
  })

  it('比べる相手の問題が消えていれば比べられないと出し, 引き継いだ前のモデルが残っていれば比べる', () => {
    const gone = { id: PROBLEM, name: null, missing: true }
    const text = (first: Partial<Question>) =>
      measureText(
        switchedThemeOf({ questions: [firstOf({ problem: gone, ...first }), switchedOf()] }),
        switchedOf(),
        backChoiceOf().choice,
      )
    const lost =
      '「需要」の評価で測ります。1 つ目の問いのモデルを作った問題が消されているので、もう比べられません。'
    const compared = '「需要」の評価で測り、1 つ目の問いのモデルと比べます。'
    expect(text({})).toBe(lost)
    // 問題の一覧を読めなければ, 消えたとは言わない
    expect(text({ problem: { ...gone, missing: null } })).toBe(compared)
    const carrying = (pick: 'new' | 'previous', missing: boolean) => ({
      conclusions: [
        conclusionOf({
          carried: { pick, result: 'r0', problem: { id: 'p0', name: '前の需要', missing } },
        }),
      ],
    })
    expect(text(carrying('previous', false))).toBe(compared)
    expect(text(carrying('previous', true))).toBe(lost)
    expect(text(carrying('new', false))).toBe(lost)
  })

  it('同じ文の次の問いは, 同じものを測るときだけ同じ問いとみなす', () => {
    const found = (choice: string | null, added: Partial<Question>) => {
      const theme = switchedThemeOf({ questions: [firstOf(), secondOf({ text: '次', ...added })] })
      return followingWith(theme, firstOf(), ' 次 ', choice)?.id
    }
    expect(found(null, {})).toBe(SECOND)
    // 問題をまだ作っていない問いは, 同じものを測るなら評価も選んだものも持たない
    expect(found(null, { evaluation: null })).toBe(SECOND)
    expect(found(null, { evaluation: null, evaluation_choice: 'new' })).toBeUndefined()
    expect(found('new', { evaluation: null, evaluation_choice: 'new' })).toBe(SECOND)
    expect(found('new', {})).toBeUndefined()
    expect(found(OTHER, { evaluation: OTHER })).toBe(SECOND)
    expect(found(OTHER, { evaluation: null, evaluation_choice: OTHER })).toBe(SECOND)
    expect(found(OTHER, {})).toBeUndefined()
  })

  it('問題か答えで評価が付いた後も, 送ったものと同じ問いを見分ける', () => {
    const found = (
      question: Question,
      choice: string | null,
      added: Partial<Question>,
      before: Question[] = [],
    ) => {
      const second = secondOf({ text: '次', ...added })
      const theme = switchedThemeOf({ questions: [question, ...before, second] })
      return followingWith(theme, question, '次', choice)?.id
    }
    const own = evaluationOf().id
    // モデルを作らずに答えた問いは, 引き継いだものを自分の評価として持たない
    const open = openOf({ next_choices: [newChoiceOf(), backChoiceOf({ choice: OTHER })] })
    expect(found(open, null, { evaluation: own })).toBe(SECOND)
    expect(found(open, null, { evaluation: OTHER })).toBeUndefined()
    // 何で測るかが決まっていない問いからは, 答えて初めて評価ができる
    const undecided = openOf({ next_choices: [backChoiceOf({ choice: OTHER })] })
    expect(found(undecided, null, { evaluation: OTHER })).toBe(SECOND)
    // 別のものを測る問いも, 答えを確定すると, 初めて使う評価を持つ
    const first = firstOf({ next_choices: [newChoiceOf(), backChoiceOf({ choice: OTHER })] })
    expect(found(first, 'new', { evaluation: OTHER })).toBe(SECOND)
    expect(found(first, null, { evaluation: OTHER })).toBeUndefined()
    // ほかの問いが先に使った評価は, 戻ったもの
    expect(found(first, 'new', { evaluation: OTHER }, [switchedOf({ id: THIRD })])).toBeUndefined()
    // 戻る先を選んだときは, その評価が付いた問いだけ
    expect(found(first, OTHER, { evaluation: OTHER })).toBe(SECOND)
    expect(found(first, '999999999999', { evaluation: OTHER })).toBeUndefined()
    expect(found(first, OTHER, { evaluation: null, evaluation_choice: null })).toBeUndefined()
  })

  it('送った後に評価へ行が足されても同じ問いとみなし, 足す前の評価の問いとは分ける', () => {
    const [base, other] = [takenOf(), takenOf({ id: OTHER })]
    const [grown, twice, apart] = [grownOf(), grownOf(grownOf(), 'c'), grownOf(takenOf(), 'b')]
    other.set_aside = { ...other.set_aside!, evaluation_digest: '9'.repeat(64) }
    const renewed = grownOf(other, '8')
    const evaluations = [base, other, grown, twice, apart, renewed]
    const found = (
      from: string,
      offered: string[],
      choice: string | null,
      evaluation: string,
      before: Question[] = [],
    ) => {
      const question = firstOf({
        evaluation: from,
        next_choices: offered.map((item) => backChoiceOf({ choice: item })),
      })
      const second = secondOf({ text: '次', evaluation })
      const theme = switchedThemeOf({ evaluations, questions: [question, ...before, second] })
      return followingWith(theme, question, '次', choice)?.id
    }
    // 前の問いと同じものを測ると送った問い
    expect(found(base.id, ['new', twice.id, apart.id], null, twice.id)).toBe(SECOND)
    expect(found(grown.id, ['new', twice.id, apart.id], null, twice.id)).toBe(SECOND)
    expect(found(grown.id, ['new', twice.id, apart.id], null, base.id)).toBeUndefined()
    expect(found(grown.id, ['new', twice.id, apart.id], null, apart.id)).toBeUndefined()
    // 評価を選んで送った問い
    expect(found(other.id, ['new', twice.id], base.id, twice.id)).toBe(SECOND)
    expect(found(other.id, ['new', twice.id], twice.id, base.id)).toBeUndefined()
    // 別のものを測ると送った問い. 答えを確定してできた評価に, 後から行を足した
    expect(found(base.id, ['new', renewed.id], 'new', renewed.id)).toBe(SECOND)
    expect(found(base.id, ['new', renewed.id], 'new', other.id)).toBe(SECOND)
    const third = secondOf({ id: THIRD, evaluation: other.id })
    expect(found(base.id, ['new', renewed.id], 'new', renewed.id, [third])).toBeUndefined()
    // 前の問いの評価に行を足しただけのものは, 別のものではない
    expect(found(base.id, ['new', twice.id], 'new', twice.id)).toBeUndefined()
  })

  it('比べる相手の無い問いには, 前のモデルと同じ行で比べられるかを出さない', () => {
    const reason = '前の問題が消されています。'
    const passed = {
      evaluation_digest: null,
      evaluation_rows: null,
      rest_rows: null,
      excluded_rows: null,
      reason,
      again: null,
      ...NO_OTHERS,
    }
    const notes = (changed: Partial<Question>) =>
      evaluationRowsNotes(
        switchedThemeOf({ questions: [firstOf(), switchedOf({ passed, ...changed })] }),
        evaluationOf({ id: OTHER }),
      )
    expect(notes({})).toEqual([])
    expect(notes({ compares_with: FIRST })).toEqual([
      {
        text: expect.stringContaining(
          `2 つ目の問いは、前のモデルと同じ行では比べられません。${reason}`,
        ),
        again: null,
      },
    ])
  })

  it('別のものを測る問題を作るときも, 元の問題の評価に使う行を先に取り分ける', () => {
    expect(takesRows(themeOf(), newChoiceOf())).toBe(true)
    expect(takesRows(themeOf({ evaluations: [takenOf()] }), newChoiceOf())).toBe(false)
    // 元の問いの評価を見るので, 戻る先の評価がもう取り分けてあれば待たない
    const theme = switchedThemeOf({ evaluations: [takenOf(), evaluationOf({ id: OTHER })] })
    expect(takesRows(theme, backChoiceOf())).toBe(false)
    expect(questionNameOf(theme, THIRD)).toBe('3 つ目の問い')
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
      evaluations: [evaluationOf({ metric: { name: 'mae', better: 'lower' }, method: 'human' })],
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
      '測る項目が「誤差」から「MAE」に変わりました。',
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
