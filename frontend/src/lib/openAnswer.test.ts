import screenNames from '../test/screen-names.json'
import themeNames from '../test/theme-names.json'
import {
  FIRST,
  NEXT_PROBLEM,
  OTHER,
  PROBLEM,
  RESULT,
  SECOND,
  THIRD,
  backChoiceOf,
  baselineOf,
  carriedOf,
  evaluationOf,
  evidenceWith,
  firstOf,
  layersOf,
  newChoiceOf,
  numbersOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  startLayerOf,
  tableOf,
  takenOf,
  themeOf,
} from '../test/themes'
import {
  isSameAnswer,
  makingText,
  openBody,
  openDraftAfter,
  openErrors,
  openForm,
  readOpenDraft,
  savedNext,
  wayOf,
  writeOpenDraft,
  writtenTexts,
  type OpenForm,
} from './openAnswer'
import { EMPTY_LINE, EMPTY_NUMBERS, numbersFormOf } from './numbers'
import {
  heldEvaluation,
  sourceEvaluation,
  takesRows,
  themeChanges,
  type Evaluation,
  type Question,
  type Theme,
} from './themes'

const texts = themeNames.number_limits
/** 手で入れた数の表だけの答えに必ず残る限界 */
const LIMITS = [texts.origin, texts.range, texts.count]
const formOf = (question: Question, changed: Partial<OpenForm> = {}): OpenForm => ({
  ...openForm(question, texts),
  ...changed,
})
const answered = (changed: Partial<Question> = {}) =>
  openOf({ conclusions: [openConclusionOf()], ...changed })
/** 1 つ目の答えを前提にした, 問題の無い 2 つ目の問い */
const following = (changed: Partial<Question> = {}) =>
  openOf({ id: SECOND, premises: [{ question: FIRST, conclusion: 1 }], ...changed })

afterEach(() => localStorage.clear())

describe('問題の無い問いに送る内容', () => {
  it('答えを変えていなければ次の問いだけを送り, 見直しが必要なら同じ文でも確定し直す', () => {
    const question = answered()
    const form = formOf(question, { nextText: ' なぜ多いか ' })
    expect(openBody(question, form, texts)).toMatchObject({
      conclusion: null,
      next_question: { text: 'なぜ多いか', kind: 'describe' },
    })
    const marked = answered({ marks: [{ target: 'question', id: FIRST }] })
    expect(isSameAnswer(marked, formOf(marked), texts)).toBe(false)
    expect(openBody(marked, formOf(marked), texts)).toMatchObject({
      conclusion: { answer: '駅前の店で 12 回あった。' },
      next_question: null,
    })
  })

  it('必ず残る限界は並ぶ場所が違っても同じとみなし, 数の表を外したら送らない', () => {
    const conclusions = [
      openConclusionOf({ evidence: [numbersOf()], limits: ['先月だけの数。', ...LIMITS] }),
    ]
    const question = openOf({ conclusions })
    const form = formOf(question)
    expect(form.limits).toEqual(['先月だけの数。'])
    expect(isSameAnswer(question, form, texts)).toBe(true)
    expect(openBody(question, { ...form, tables: [] }, texts).conclusion).toMatchObject({
      evidence: [],
      limits: ['先月だけの数。'],
    })
  })

  it('測った表は, 文を直して送り直しても残っているままの形で送り, 知らせは直せる限界に入れない', () => {
    const measured = [layersOf(), baselineOf()]
    const { notes } = layersOf().source
    const evidence = [evidenceWith(measured[0]!), numbersOf(), evidenceWith(measured[1]!)]
    const conclusions = [
      openConclusionOf({
        evidence,
        limits: [texts.mixed, texts.range, texts.count, ...notes, '先月だけの数。'],
      }),
    ]
    const question = openOf({ conclusions })
    // 名前の表を読めなくても, 知らせは見分けられる
    expect(openForm(question, {}).limits).not.toEqual(expect.arrayContaining(notes))
    const form = formOf(question)
    expect(form.limits).toEqual(['先月だけの数。'])
    expect(isSameAnswer(question, form, texts)).toBe(true)
    // 知らせの並ぶ場所だけが違っても, 答えを変えたとはみなさない
    const limits = conclusions[0]!.limits.toReversed()
    const turned = openOf({ conclusions: [openConclusionOf({ evidence, limits })] })
    expect(isSameAnswer(turned, formOf(turned), texts)).toBe(true)
    expect(openBody(question, { ...form, answer: '直した答え' }, texts).conclusion).toMatchObject({
      evidence,
      limits: conclusions[0]!.limits,
    })
    // 測った表を外すと, その知らせも送らない
    const [, written] = form.tables
    expect(openBody(question, { ...form, tables: [written!] }, texts).conclusion).toMatchObject({
      evidence: [numbersOf()],
      limits: [texts.origin, texts.range, texts.count, '先月だけの数。'],
    })
  })

  it('問題を外した問いでは, 前の問題の根拠と線を残す', () => {
    const question = firstOf({ problem: null })
    const body = openBody(question, formOf(question, { answer: '使うのをやめた。' }), texts)
    expect(body.question).toMatchObject({ kind: 'describe', line: 0.5 })
    expect(body.conclusion?.evidence).toEqual([
      expect.objectContaining({ kind: 'result', id: RESULT, problem: PROBLEM }),
    ])
  })

  it('次の問い方に合うものだけを送り, 選ばなければ「どうなっているか」だけ問いを足して進む', () => {
    const question = answered({ line: 3 })
    const next = (changed: Partial<OpenForm>) =>
      openBody(
        question,
        formOf(question, { nextText: '次', nextCompare: 'A\nB', ...changed }),
        texts,
      ).next_question
    expect(next({ nextKind: 'usable' })).toMatchObject({ line: 3, compare: [] })
    expect(next({ nextKind: 'choose' })).toMatchObject({ line: null, compare: ['A', 'B'] })
    expect(next({ nextKind: 'describe' })).toMatchObject({ line: null, compare: [] })
    expect(wayOf({ way: null, nextKind: 'describe' })).toBe('question')
    expect(wayOf({ way: null, nextKind: 'choose' })).toBe('problem')
    expect(wayOf({ way: 'problem', nextKind: 'describe' })).toBe('problem')
  })

  it('足りない欄ごとに, 何を書けばよいかを返す', () => {
    const errors = (question: Question, changed: Partial<OpenForm>) =>
      Object.keys(openErrors(question, formOf(question, changed), texts))
    expect(errors(openOf(), {})).toEqual(['answer'])
    expect(errors(answered(), {})).toEqual(['nextText'])
    expect(errors(answered(), { nextText: '次', nextKind: 'choose' })).toEqual(['nextCompare'])
    expect(errors(answered(), { answer: '直した答え' })).toEqual([])
  })
})

describe('次の問いで測るものを替えるとき', () => {
  /** モデルを作らずに答えた, 2 つ目の問い (1 つ目の問いの評価を引き継いでいる) */
  const question = answered({ id: SECOND, line: 3, next_choices: [newChoiceOf(), backChoiceOf()] })
  const next = (changed: Partial<OpenForm>) =>
    openBody(question, formOf(question, { nextText: '次', ...changed }), texts).next_question

  it('選んだものを送り, 線は引き継がない. 選ばなければ何も足さない', () => {
    expect(next({ nextKind: 'usable' })).toEqual({
      text: '次',
      kind: 'usable',
      line: 3,
      margin: null,
      compare: [],
    })
    expect(next({ nextKind: 'usable', nextMeasure: 'new' })).toMatchObject({
      line: null,
      evaluation_choice: 'new',
    })
  })

  it('書きかけに残し, もう選べないものは同じ測り方に戻し, 形の違う値は読まない', () => {
    const theme = openThemeOf({ questions: [question] })
    const back = backChoiceOf().choice
    writeOpenDraft(theme, question, { nextText: '次', nextMeasure: back })
    const read = readOpenDraft(theme, question)
    expect(read).toEqual({ nextText: '次', nextMeasure: back })
    expect(openBody(question, formOf(question, read), texts).next_question).toMatchObject({
      evaluation_choice: back,
    })
    const left = answered({ ...question, next_choices: [newChoiceOf()] })
    const sent = openBody(left, formOf(left, read), texts).next_question
    expect(sent).not.toHaveProperty('evaluation_choice')
    writeOpenDraft(theme, question, { nextMeasure: 3 } as unknown as Partial<OpenForm>)
    expect(readOpenDraft(theme, question)).toEqual({})
  })

  it('同じ文でも違うものを測る問いなら, 残ったとはみなさず, 書きかけも外さない', () => {
    const sent = openBody(question, formOf(question, { nextText: '次', nextMeasure: 'new' }), texts)
    const now = (choice: string | null) =>
      openThemeOf({
        questions: [
          question,
          openOf({
            id: THIRD,
            text: '次',
            evaluation_choice: choice,
            premises: [{ question: SECOND, conclusion: 1 }],
          }),
        ],
      })
    expect(savedNext(question, sent, true, now('new'))).toBe(THIRD)
    expect(savedNext(question, sent, true, now(null))).toBeUndefined()
    writeOpenDraft(now(null), question, { nextText: '次', nextMeasure: 'new' })
    expect(readOpenDraft(now(null), question)).toEqual({ nextText: '次', nextMeasure: 'new' })
    expect(readOpenDraft(now('new'), question)).toEqual({})
  })
})

describe('断られた後', () => {
  const sentOf = (question: Question, changed: Partial<OpenForm>) =>
    openBody(question, formOf(question, changed), texts)
  const mine = { answer: '駅前の店で 12 回あった。', limits: ['先月だけの数。'] }

  it('送った答えと次の問いがもう残っているかを見分ける', () => {
    const now = (first: Partial<Question> = {}, second: Partial<Question> = {}) =>
      openThemeOf({ questions: [answered(first), following({ text: 'なぜ多いか', ...second })] })
    expect(savedNext(openOf(), sentOf(openOf(), mine), true, now())).toBeNull()
    const asked = sentOf(openOf(), { ...mine, nextText: 'なぜ多いか' })
    expect(savedNext(openOf(), asked, true, now())).toBe(SECOND)
    // 1 つでも違えば, 残っているのはほかの画面の答え
    expect(savedNext(openOf(), asked, true, now({}, { text: '別の問い' }))).toBeUndefined()
    expect(savedNext(openOf(), asked, true, now({}, { kind: 'choose' }))).toBeUndefined()
    expect(
      savedNext(openOf(), sentOf(openOf(), { ...mine, limits: [] }), true, now()),
    ).toBeUndefined()
    expect(savedNext(openOf(), asked, true, now({ conclusions: [] }))).toBeUndefined()
    expect(savedNext(openOf(), asked, true, openThemeOf({ questions: [] }))).toBeUndefined()
    const marks = [{ target: 'question' as const, id: FIRST }]
    expect(savedNext(openOf(), asked, true, now({ marks }))).toBeUndefined()
  })

  it('次の問いだけを送ったときは, 前提にした答えが替わっていないかを見る', () => {
    const asked = sentOf(answered(), { nextText: 'なぜ多いか' })
    expect(asked.conclusion).toBeNull()
    const next = following({ text: 'なぜ多いか' })
    expect(savedNext(answered(), asked, true, openThemeOf({ questions: [answered(), next] }))).toBe(
      SECOND,
    )
    const conclusions = [openConclusionOf(), openConclusionOf({ version: 2 })]
    const renewed = openThemeOf({ questions: [answered({ conclusions }), next] })
    expect(savedNext(answered(), asked, true, renewed)).toBeUndefined()
  })

  it('名前の表を読めないまま確定しても, 必ず残る限界は足されたものとして見分ける', () => {
    const written = { ...mine, tables: [numbersFormOf(tableOf())] }
    const sent = openBody(openOf(), { ...openForm(openOf(), {}), ...written }, {})
    expect(sent.conclusion?.limits).toEqual(mine.limits)
    const now = (limits: string[]) => {
      const conclusions = [openConclusionOf({ evidence: [numbersOf()], limits })]
      return openThemeOf({ questions: [openOf({ conclusions })] })
    }
    expect(savedNext(openOf(), sent, false, now([...LIMITS, ...mine.limits]))).toBeNull()
    expect(savedNext(openOf(), sent, false, now([...LIMITS, 'ほかの限界']))).toBeUndefined()
    // 読めていたら, 送った限界がそのまま残る
    expect(savedNext(openOf(), sent, true, now([...LIMITS, ...mine.limits]))).toBeUndefined()
  })

  describe('読み直した問いへ重ねる書きかけ', () => {
    const touched = { answer: '自分の答え' }
    const after = (now: Theme, before = openOf(), own: Partial<OpenForm> = touched) =>
      openDraftAfter(before, sentOf(before, own), formOf(before, own), own, null, now)
    /** ほかの画面で, 数の表の付いた答えが確定されたテーマ */
    const other = openThemeOf({
      questions: [
        openOf({
          conclusions: [
            openConclusionOf(),
            openConclusionOf({ version: 2, answer: '相手の答え', evidence: [numbersOf()] }),
          ],
        }),
      ],
    })

    it('ほかの画面で答えが確定されたときだけ, 触っていない欄も残し, 相手の限界と表を付けない', () => {
      // 残さなかった欄があるので, 書き始めたときの番号は進めない
      expect(after(openThemeOf({ goal: '別' }))).toEqual({ touched, seen: null })
      expect(after(other)).toEqual({
        touched: { answer: '自分の答え', tables: [], limits: [] },
        seen: 2,
      })
    })

    it('次の問いだけを送ったときは, 前の答えを自分の書きかけにしない', () => {
      const asked = { nextText: 'なぜ多いか' }
      expect(after(other, answered(), asked)).toEqual({ touched: asked, seen: 2 })
      // 直してから元の文に戻した答えも, 相手の表を付けて残さない
      const back = { ...asked, answer: openConclusionOf().answer }
      expect(after(other, answered(), back)).toEqual({ touched: asked, seen: 2 })
    })

    it('ほかの画面でもう足された次の問いは外す', () => {
      const now = openThemeOf({ questions: [answered(), following({ text: 'なぜ多いか' })] })
      expect(
        after(now, openOf(), { ...touched, nextText: 'なぜ多いか' }).touched,
      ).not.toHaveProperty('nextText')
    })
  })
})

describe('問題の無い問いの書きかけ', () => {
  it('問いごとに残し, 形の違う値と, もう足した次の問いを除いて読む', () => {
    const theme = openThemeOf({ questions: [answered(), following({ text: 'なぜ多いか' })] })
    const [first] = theme.questions
    writeOpenDraft(theme, first!, {
      answer: '途中',
      nextText: ' なぜ多いか',
      nextKind: 'usable',
      way: 'problem',
      begin: 'none',
    })
    expect(readOpenDraft(theme, first!)).toEqual({ answer: '途中' })
    expect(readOpenDraft(theme, theme.questions[1]!)).toEqual({})
    const key = `studio-open-answer:${theme.id}:${FIRST}`
    const broken = {
      answer: 1,
      limits: ['限界', 2],
      way: 'other',
      begin: 1,
      layers: { opened: true },
    }
    localStorage.setItem(key, JSON.stringify(broken))
    expect(readOpenDraft(theme, first!)).toEqual({})
    // モデルを使わない答えなので, 選んだモデルをそのまま使う進み方は無い
    localStorage.setItem(key, JSON.stringify({ way: 'borrow' }))
    expect(readOpenDraft(theme, first!)).toEqual({})
    localStorage.setItem(key, '{')
    expect(readOpenDraft(theme, first!)).toEqual({})
    writeOpenDraft(theme, first!, {})
    expect(localStorage.getItem(key)).toBeNull()
  })
})

describe('これから付ける問題', () => {
  const theme = (evaluation = evaluationOf()) =>
    themeOf({ evaluations: [evaluation], questions: [firstOf(), following()] })
  const making = (question: Question, evaluation = evaluationOf()) =>
    makingText(theme(evaluation), question, '次の問い')

  it('始まり方に合わせて, 新しい問題の名前か, 引き継ぐものを伝える', () => {
    expect(making(following())).toBe(
      '次の問いの文を名前にした、新しい問題を作ります。データは、作った後の画面で選びます。',
    )
    expect(making(following(carriedOf()))).toMatch(
      /^前の問題「需要」の設定、データ、.+を引き継いだ問題を作ります。/,
    )
    const policies = evaluationOf({
      method: 'environment',
      data: { source: '/work/walk', loader: null, options: { episodes: 100 } },
    })
    expect(making(following(carriedOf()), policies)).toMatch(/^前の問題「需要」の設定と環境を/)
    // 問題の一覧を読めないと, 名前は書けない
    expect(making(following({ ...carriedOf(), source: null }))).toMatch(/^前の問題の設定、データ、/)
    expect(making(following({ start: null }))).toBeNull()
  })

  it('選んだ層から始めるときは, 入れておくものと, 引き継がないものを伝える', () => {
    const none = themeOf({ evaluations: [], questions: [firstOf(), following()] })
    const from = (question: Question, found = none, layer = startLayerOf()) =>
      makingText(found, question, '次の問い', layer)
    expect(from(following())).toBe(
      '次の問いの文を名前にした、新しい問題を作ります。層を測ったデータ (voices) と、使うモデルと層 (someone/speech の層 8) を、初めから入れておきます。',
    )
    expect(from(following(carriedOf()))).toBe(
      '前の問題「需要」の答えとデータを引き継ぎ、使うモデルと層 (someone/speech の層 8) を入れた問題を作ります。層を測ったデータ (voices) は入れません。分析の手順、モデルの定義、学習の設定は、前のモデルに合わせたものなので引き継ぎません。',
    )
    // 前の問題のデータで測っていれば, 引き継ぐデータと同じ
    const { data } = startLayerOf()
    const made = takenOf().set_aside!
    const same = theme(evaluationOf({ set_aside: { ...made, original: data } }))
    expect(from(following(carriedOf()), same)).toMatch(
      /を入れた問題を作ります。分析の手順、モデルの定義、/,
    )
    expect(from(following({ start: null }))).toBeNull()
  })

  it('層を測ったデータに評価に使う分が入っているかは, 作る前には言い切らない', () => {
    const from = (evaluation: Evaluation, data = startLayerOf().data) =>
      makingText(theme(evaluation), following(), '次の問い', startLayerOf({ data }))
    const told =
      '次の問いの文を名前にした、新しい問題を作ります。使うモデルと層 (someone/speech の層 8) を、初めから入れておきます。層を測ったデータ (voices) は、評価に使う分が入っていれば除いてから入れます。入れられなければ、作った後の画面に理由を出します。'
    // 同じ場所のデータでも, 別の場所のデータでも, 中身を比べるまでは分からない
    const { data } = startLayerOf()
    expect(from(evaluationOf({ data }))).toBe(told)
    expect(from(evaluationOf())).toBe(told)
    // 方策を動かす環境と, データの無い評価には, 除く分が無い
    const walk = { source: '/work/walk', loader: null, options: { episodes: 100 } }
    for (const changed of [{ method: 'environment', data: walk }, { data: null }])
      expect(from(evaluationOf(changed))).toMatch(/層を測ったデータ \(voices\) と、使うモデルと層/)
  })

  it('測る評価は問いのものを先に見て, 無ければこれから付ける問題のものにする', () => {
    const held = (changed: Partial<Question>) => heldEvaluation(theme(), following(changed))?.id
    const { id } = evaluationOf()
    expect(held(carriedOf())).toBe(id)
    expect(held({ evaluation: id, start: null })).toBe(id)
    expect(held({})).toBeUndefined()
    expect(held({ start: null })).toBeUndefined()
  })

  it('引き継ぐ元の問題の評価は, 元の問いのものを先に見て, 外れていればこれから付ける問題のものにする', () => {
    const { id } = evaluationOf()
    const held = (changed: Partial<Question>) => sourceEvaluation(theme(), following(changed))?.id
    expect(held(carriedOf())).toBe(id)
    // 別のものを測る問いでも, 引き継ぐデータと取り分ける行は, 元の問題のもの
    expect(held({ ...carriedOf(), start: { kind: 'carried', evaluation: null } })).toBe(id)
    expect(held({ ...carriedOf(), source: null })).toBe(id)
    expect(held({})).toBeUndefined()
    expect(held({ start: null })).toBeUndefined()
    // 元の問いの評価と, 戻る先の評価が違うとき
    const both = theme()
    both.evaluations.push(evaluationOf({ id: OTHER }))
    const back = { ...carriedOf(), start: { kind: 'carried', evaluation: OTHER } } as const
    expect(sourceEvaluation(both, back)?.id).toBe(id)
    expect(sourceEvaluation(both, { ...back, source: null })?.id).toBe(OTHER)
  })

  it('問いに評価が無くても, 引き継ぐ評価で行を取り分けることが分かる', () => {
    expect(takesRows(theme(), following(carriedOf()))).toBe(true)
    expect(takesRows(theme(), following())).toBe(false)
  })
})

describe('問題が付いた問いに残る書きかけの数の表', () => {
  it('書いた欄を全て, 読んで写せる文にする', () => {
    const [line] = numbersFormOf(tableOf()).rows
    const form = { ...EMPTY_NUMBERS, what: '回数', unit: '回', rows: [line!, EMPTY_LINE] }
    expect(writtenTexts({ ...form, pasted: '郊外\t5' })).toEqual([
      '回数',
      '駅前: 12回（下 9、上 15、件数 31）',
      '郊外\t5',
    ])
    expect(writtenTexts(EMPTY_NUMBERS)).toEqual([])
    expect(writtenTexts(baselineOf())).toEqual([
      '比べる相手の値',
      'どの層も同じ分け方で測った',
      '中身を見ない答え: 52（下 48、上 56、件数 200）',
      '人',
      '2026-09-01',
    ])
  })
})

describe('見ている間に変わった所の文', () => {
  it('問題が付いたことと, 何で測るかが決まったことを伝える', () => {
    const names = { ...screenNames, ...themeNames }
    const problem = { id: NEXT_PROBLEM, name: '需要', missing: false }
    const changes = (question: Question) =>
      themeChanges(openThemeOf(), themeOf({ questions: [question] }), FIRST, names)
    expect(changes(openOf({ problem }))).toEqual(['この問いに、問題が付きました。'])
    expect(changes(openOf({ problem, evaluation: evaluationOf().id }))).toEqual([
      'この問いに、問題が付きました。',
      '何で測るかが決まりました。',
    ])
  })
})
