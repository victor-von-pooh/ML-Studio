import {
  BUNDLE,
  FIRST,
  JOB,
  NEXT_PROBLEM,
  PREVIOUS,
  PROBLEM,
  RESULT,
  SECOND,
  aloneOf,
  backChoiceOf,
  conclusionOf,
  countedOf,
  evidenceWith,
  firstOf,
  layersOf,
  measuredOf,
  measuringOf,
  newChoiceOf,
  numbersOf,
  openOf,
  openThemeOf,
  secondOf,
  sidingOf,
  sourceOf,
  startingOf,
  themeOf,
} from '../test/themes'
import screenNames from '../test/screen-names.json'
import themeNames from '../test/theme-names.json'
import type { ScreenNames } from './names'
import { numbersFormOf } from './numbers'
import { madeOf, type Carried, type Conclusion, type Question, type Theme } from './themes'
import {
  LATE_LINE,
  answerBody,
  backStartOf,
  editDraft,
  evidenceOf,
  farStartOf,
  formErrors,
  formOf as formFrom,
  hasUnsentTables,
  initialForm,
  isHeld,
  isSaved,
  isReplaced,
  isStuck,
  isUnchanged,
  keptAnswer,
  measureBody,
  missingFrom,
  nextMeasureOf,
  nextWayOf,
  outdatedOf,
  ownLimits,
  pickOf,
  readDraft,
  replacedAnswer,
  settleNext,
  sourceChanges,
  startOf,
  unsentOf,
  verdictOf,
  withLineNotes,
  withMeasured,
  withSeen,
  withTableLimits,
  withoutAnswer,
  withoutNext,
  writeDraft,
  type AnswerDraft,
  type AnswerForm,
  type AnswerSource,
  type Measured,
} from './answer'

/** 名前の表 */
const NAMES = { ...screenNames, ...themeNames }

/** 言い切れない推論の結果 */
const stuck = {
  verdicts: [],
  undecided: { reason: '正解が足りません。', next: '行を足してください。', path: null },
}

/** 1 つ目の問いの答えを見直すときの元の値 */
const again = (question = firstOf()) =>
  sourceOf({ theme: themeOf({ questions: [question] }), question: FIRST, keeps: true })

/** 何も書いていない書きかけに, 今の画面を見て欄を 1 つずつ書く */
const draftOf = (touched: Partial<AnswerForm>, source: AnswerSource = sourceOf()): AnswerDraft =>
  Object.entries(touched).reduce<AnswerDraft>(
    (draft, [key, value]) => editDraft(source, draft, key as keyof AnswerForm, value),
    { touched: {}, seen: {} },
  )

/** 下書きのままの欄に, 今の結果を見て触った欄を重ねる */
const formOf = (source = sourceOf(), touched: Partial<AnswerForm> = {}) =>
  formFrom(source, draftOf(touched, source))

describe('答えと次の問いの下書き', () => {
  it('初めての答えは, 推論の結果の下書きを入れる', () => {
    expect(initialForm(sourceOf())).toMatchObject({
      goal: '売り切れを減らす',
      text: '発注に使ってよいか',
      metric: '誤差',
      line: '',
      answer: '12 店のうち 3 店で発注を増やす。',
      verdict: 'unclear',
      limits: ['休日は確かめていない。'],
      nextText: '',
    })
  })

  it('答えた後は前の答えを入れ, 新しい推論の結果が出ていれば下書きを作り直す', () => {
    const source = again()
    expect(initialForm(source)).toMatchObject({ line: '0.5', answer: '平日の発注には使える。' })
    expect(evidenceOf(source).map((item) => item.id)).toEqual([RESULT])
    // 根拠の名前と, 中身を開くパスは下書きから足す
    expect(evidenceOf(source)[0]).toMatchObject({ name: '需要の推論', problem: PROBLEM })

    const evidence = madeOf(conclusionOf().evidence).map((item) => ({
      ...item,
      id: 'dddddddddddd',
    }))
    const old = { ...again(firstOf({ conclusions: [conclusionOf({ evidence })] })), keeps: false }
    expect(keptAnswer(old)).toBeNull()
    expect(replacedAnswer(old)?.version).toBe(1)
    expect(initialForm(old).answer).toBe('12 店のうち 3 店で発注を増やす。')
    expect(evidenceOf(old).map((item) => item.id)).toEqual([RESULT, JOB])
    // そのまま使えるなら, 前の答えの根拠が今の結果に無くても前の答えを出す
    expect(keptAnswer({ ...old, keeps: true })?.version).toBe(1)
    expect(replacedAnswer({ ...old, keeps: true })).toBeNull()
  })

  it('問い方を替えると, 書き直していない問いの文だけがその問い方の下書きに替わる', () => {
    expect(formOf(sourceOf(), { kind: 'describe' }).text).toBe('発注にどこまで役に立つか')
    expect(formOf(sourceOf(), { kind: 'choose' }).text).toBe('発注にどれを使うか')
    expect(formOf(sourceOf(), { kind: 'describe', text: '自分の問い' }).text).toBe('自分の問い')
    // テーマにある問いの文は, 使う人が書いたもの
    const second = sourceOf({ theme: themeOf(), question: SECOND })
    expect(formOf(second, { kind: 'describe' }).text).toBe('天気を足すと誤差が下がるか')
  })
})

describe('答えを確定できるか', () => {
  it('線が無いか判定に合わない答えは, 選んでいたものも選んでいないとみなす', () => {
    const chosen = (changed: Partial<AnswerForm>, source = sourceOf()) =>
      verdictOf(source, formOf(source, changed))
    expect(chosen({ verdict: 'good' })).toBeNull()
    expect(chosen({ verdict: 'good', line: '0.5' })).toBe('good')
    expect(chosen({ verdict: 'bad' })).toBe('bad')
    expect(chosen({ kind: 'describe' })).toBeNull()
    // 線を書いただけでは「使ってよい」に替わらない
    expect(chosen({ line: '0.5' })).toBe('unclear')
    const red = sourceOf({
      result: { id: RESULT, level: 'bad', bundle: BUNDLE },
      verdicts: ['bad'],
    })
    expect(chosen({ verdict: 'good', line: '0.5' }, red)).toBeNull()
    expect(chosen({ verdict: 'bad' }, red)).toBe('bad')
  })

  it('言い切れない結果では「どうなっているか」だけを確定でき, 答えた後なら次の問いを足せる', () => {
    const source = sourceOf(stuck)
    expect(isStuck(source, formOf(source))).toBe(true)
    expect(isStuck(source, formOf(source, { kind: 'choose' }))).toBe(true)
    expect(isStuck(source, formOf(source, { kind: 'describe' }))).toBe(false)
    expect(isStuck(sourceOf(), formOf())).toBe(false)
    expect(isHeld(source, formOf(source))).toBe(false)

    const answered = { ...again(), ...stuck, renewed: true, keeps: false }
    const form = formOf(answered, { answer: '', nextText: '' })
    expect(isHeld(answered, form)).toBe(true)
    expect(formErrors(answered, form)).toEqual({ nextText: '次の問いを書いてください。' })
    expect(answerBody(answered, { ...form, nextText: '休日も同じか' })).toMatchObject({
      conclusion: null,
      next_question: { text: '休日も同じか' },
    })
  })

  it('足りない欄ごとに, 何を書けばよいかを返す', () => {
    expect(formErrors(sourceOf(), formOf())).toEqual({})
    expect(
      formErrors(
        sourceOf(),
        formOf(sourceOf(), {
          goal: ' ',
          text: '',
          metric: '',
          line: '半分',
          verdict: null,
          answer: '',
          nextText: '次',
          nextKind: 'choose',
        }),
      ),
    ).toEqual({
      goal: '目指すことを書いてください。',
      text: '問いを書いてください。',
      metric: '測る項目の名前を書いてください。',
      line: '線は数で書いてください。',
      verdict: '答えを選んでください。',
      answer: '答えを書いてください。',
      nextCompare: '比べるものを 1 行に 1 つ書いてください。',
    })
  })

  it('答えを変えていなければ次の問いを求め, 見直しが必要なら同じ文でも確定し直せる', () => {
    const source = again()
    expect(isUnchanged(source, formOf(source))).toBe(true)
    expect(formErrors(source, formOf(source))).toEqual({
      nextText: '次の問いを書いてください。',
    })
    expect(isUnchanged(source, formOf(source, { line: '0.4' }))).toBe(false)
    expect(isUnchanged(source, formOf(source, { limits: [] }))).toBe(false)
    const marked = again(firstOf({ marks: [{ target: 'question', id: FIRST }] }))
    expect(isUnchanged(marked, formOf(marked))).toBe(false)
    expect(isUnchanged(sourceOf(), formOf())).toBe(false)
  })
})

describe('前のモデルと同じ行で測った結果', () => {
  it('測り終えると, 下書きと選べる答えだけが入れ替わる', () => {
    const source = measuringOf()
    expect(withMeasured(source, null)).toBe(source)
    expect(initialForm(source)).toMatchObject({ answer: '', verdict: null, limits: [] })
    const measured = measuredOf({ verdicts: ['unclear', 'bad'] })
    const after = withMeasured(source, measured)
    expect(after.verdicts).toEqual(['unclear', 'bad'])
    expect(after.draft).toEqual({ ...source.draft, ...measured.draft })
    expect(initialForm(after)).toMatchObject({
      text: '天気を足すと誤差が下がるか',
      answer: '使ってよい線に届いています。',
      limits: measured.draft.limits,
    })
    // 使う人が書いた欄は, 測り終えても替えない
    expect(formOf(after, { answer: '自分で書いた答え' }).answer).toBe('自分で書いた答え')
  })

  it('測った結果で「使ってよい」と分かれば, 線が無くても選べる', () => {
    const after = withMeasured(measuringOf(), measuredOf())
    expect(verdictOf(after, formOf(after, { line: '' }))).toBe('good')
    const lined = withMeasured(measuringOf(), measuredOf({ needs_line: true }))
    expect(verdictOf(lined, formOf(lined, { line: '' }))).toBeNull()
    expect(verdictOf(lined, formOf(lined, { line: '0.5' }))).toBe('good')
  })

  it('答えを求めるときは, 問い方に合う数だけを送り, 数でないものは送らない', () => {
    const source = measuringOf()
    const body = (touched: Partial<AnswerForm>) => measureBody(source, formOf(source, touched))
    const typed = { line: '0.3', margin: '0.01' }
    expect(body({ ...typed, kind: 'usable' })).toEqual({ kind: 'usable', line: 0.3, margin: null })
    expect(body({ ...typed, kind: 'choose' })).toEqual({ kind: 'choose', line: null, margin: 0.01 })
    expect(body({ ...typed, kind: 'describe' })).toMatchObject({ line: null, margin: null })
    expect(body({ kind: 'usable', line: '0.x' })).toMatchObject({ line: null })
    for (const margin of ['', '-1', '少し'])
      expect(body({ kind: 'choose', margin })).toMatchObject({ margin: null })
  })

  it('まだテーマが無ければ, 何で測るかも送る', () => {
    const source = startingOf()
    const { evaluation } = source.draft
    expect(measureBody(source, formOf(source, { metric: ' 当たった割合 ' }))).toEqual({
      kind: 'usable',
      line: null,
      margin: null,
      evaluation: { ...evaluation, metric: { name: '当たった割合', better: 'lower' } },
    })
    // 比べる前のモデルが無いので, 比べるものは先に入れない
    expect(formOf(source, { kind: 'choose' }).compare).toBe('')
  })

  it('限界の欄に入っていない文だけを返す', () => {
    const [note] = measuredOf().cautions
    expect(missingFrom([], [])).toEqual([])
    expect(missingFrom([note!], ['ほかの限界'])).toEqual([note])
    expect(missingFrom([note!], [` ${note} `])).toEqual([])
  })

  it('前の答えは, 測り終えてそのまま使えると分かったときだけ欄に入れ, 測った結果の根拠は今のものにする', () => {
    const past = measuredOf().draft.evidence[0]!
    const answered = conclusionOf({
      evidence: [
        { ...past, id: 'm0', problem: { id: PROBLEM, name: '需要', missing: false } },
        ...conclusionOf().evidence,
      ],
    })
    const theme = themeOf({ questions: [firstOf(), secondOf({ conclusions: [answered] })] })
    const source = measuringOf({ theme })
    expect(initialForm(source).answer).toBe('')

    const kept = withMeasured(source, measuredOf({ keeps: true }))
    expect(initialForm(kept).answer).toBe(answered.answer)
    expect(evidenceOf(kept).map((item) => item.id)).toEqual(['m1', RESULT])

    const changed = withMeasured(source, measuredOf())
    expect(initialForm(changed)).toMatchObject({
      answer: '使ってよい線に届いています。',
      verdict: 'good',
    })
    expect(evidenceOf(changed).map((item) => item.id)).toEqual(['m1', RESULT, JOB])
    expect(replacedAnswer(changed)).toBe(answered)
  })

  it('見た結果の番号と気にしない差の範囲を送り, 測っていなければ番号を送らない', () => {
    const after = withMeasured(measuringOf(), measuredOf())
    const touched = { kind: 'choose', compare: '前\n後', margin: '0.01' } as const
    const next = { nextText: '次はどれか', nextKind: 'choose', nextCompare: '後\n次' } as const
    const body = answerBody(after, formOf(after, { ...touched, ...next }))
    expect(body.measurement).toBe('m1')
    expect(body.question).toMatchObject({ kind: 'choose', margin: 0.01 })
    expect(body.next_question).toMatchObject({ kind: 'choose', margin: 0.01 })
    expect(answerBody(sourceOf(), formOf()).measurement).toBeNull()
  })
})

describe('次の問いに引き継ぐモデル', () => {
  /** 2 つ目の問いを測り終えた画面 */
  const source = (changed: Partial<Measured> = {}, extra: Partial<AnswerSource> = {}) =>
    withMeasured(measuringOf(extra), measuredOf(changed))
  const picked = (from: AnswerSource, touched: Partial<AnswerForm> = {}) =>
    pickOf(from, formOf(from, touched))
  const OTHER_PROBLEM = '333333333333'
  /** 引き継ぐモデルを選んで確定した答えを, そのまま使える画面 */
  const kept = (pick: 'new' | 'previous' | null, missing = false) => {
    const carried: Record<'new' | 'previous', Carried> = {
      new: { pick: 'new', problem: { id: PROBLEM, name: '需要', missing }, result: RESULT },
      previous: {
        pick: 'previous',
        problem: { id: NEXT_PROBLEM, name: '前の需要', missing },
        result: PREVIOUS,
      },
    }
    const answered = conclusionOf({ verdict: 'good', carried: pick && carried[pick] })
    const second = secondOf({ conclusions: [answered] })
    return source({ keeps: true }, { theme: themeOf({ questions: [firstOf(), second] }) })
  }

  it('答えに合うほうを先に選んでおく', () => {
    // 「使ってよいか」は, 選んでいる答えで決める
    expect(picked(source({ improved: false }))).toBe('new')
    expect(picked(source(), { verdict: 'unclear' })).toBe('new')
    expect(picked(source(), { verdict: 'bad' })).toBe('previous')
    // 測った結果が「使えない」でも, 前よりはっきり良ければ, 悪いほうから次の問いを始めない
    const missed = (improved: boolean) =>
      source({ improved, draft: { ...measuredOf().draft, verdict: 'bad' }, verdicts: ['bad'] })
    expect(picked(missed(true))).toBe('new')
    expect(picked(missed(false))).toBe('previous')
    // ほかの問い方は, 新しいモデルへ替える結果かで決める
    for (const kind of ['choose', 'describe'] as const) {
      expect(picked(source({ improved: true }), { kind })).toBe('new')
      expect(picked(source({ improved: false }), { kind })).toBe('previous')
    }
    // 線に届いていても, 前より悪くなったなら, 新しいモデルを先に選ばない
    const lost = source({ improved: false, worsened: true })
    expect(picked(lost)).toBe('previous')
    expect(picked(lost, { kind: 'choose' })).toBe('previous')
    // 測っていなければ, はっきり良いとは言えない
    const unmeasured = measuringOf({ measures: false })
    expect(picked(unmeasured, { kind: 'describe' })).toBe('previous')
    // 選べる前のモデルが無ければ, 何も選ばない
    expect(picked(source({}, { previous: null }), { pick: 'previous' })).toBeNull()
  })

  it('使う人が選んだら, 答えを替えても残し, 新しいモデルが替わったら外す', () => {
    const from = source()
    const draft = draftOf({ pick: 'previous' }, from)
    expect(pickOf(from, formFrom(from, draft))).toBe('previous')
    expect(answerBody(from, formFrom(from, draft)).conclusion?.carries).toBe('previous')
    // 線を直しただけなら, 選んだまま
    const lined = source({ draft: { ...measuredOf().draft, answer: '線に届いていません。' } })
    expect(pickOf(lined, formFrom(lined, draft))).toBe('previous')
    expect(outdatedOf(lined, draft)).toBeNull()
    const renewed = source({}, { result: { id: 'r2', level: 'good', bundle: 'b2' } })
    expect(pickOf(renewed, formFrom(renewed, draft))).toBe('new')
    // 新しい下書きに替えると, 先に選んでおくほうへ戻る
    expect(withoutAnswer(from, draft).touched.pick).toBeUndefined()
    writeDraft(PROBLEM, draft)
    expect(readDraft(PROBLEM)).toEqual(draft)
    writeDraft(PROBLEM, { touched: {}, seen: {} })
  })

  it('答えた後は選んだものを出し, 選び替えると確定し直す', () => {
    const before = kept('previous')
    expect(picked(before)).toBe('previous')
    expect(isUnchanged(before, formOf(before))).toBe(true)
    expect(isUnchanged(before, formOf(before, { pick: 'new' }))).toBe(false)
    // 選べるようになる前の答えは, 新しいモデルを引き継いでいる
    expect(picked(kept(null))).toBe('new')
    expect(isUnchanged(kept(null), formOf(kept(null)))).toBe(true)
    // 答えを「使えない」に替えたら, 答えに合うほうにする
    expect(picked(kept('new'), { verdict: 'bad' })).toBe('previous')
    // 前のモデルの問題が消えて選べなくなっても, 答えは変わっていない
    const lost = { ...before, previous: null }
    expect(isUnchanged(lost, formOf(lost))).toBe(true)
  })

  it('選べるようになる前の答えでは, 今の答えに合うほうを先に選ぶ', () => {
    const answered = conclusionOf({ verdict: null })
    const second = secondOf({ kind: 'describe', conclusions: [answered] })
    const theme = themeOf({ questions: [firstOf(), second] })
    const same = source({ keeps: true, improved: false }, { theme })
    expect(picked(same)).toBe('previous')
    // 引き継ぐモデルが替わるので, 確定し直す
    expect(isUnchanged(same, formOf(same))).toBe(false)
    const better = source({ keeps: true, improved: true }, { theme })
    expect(picked(better)).toBe('new')
    expect(isUnchanged(better, formOf(better))).toBe(true)
  })

  it('確定した後に前のモデルが替わっていれば, 確定し直して, 今の前のモデルから始める', () => {
    const now = { id: OTHER_PROBLEM, name: '2 つ目', result: 'r2' }
    for (const previous of [now, { ...now, id: NEXT_PROBLEM }, { ...now, result: PREVIOUS }]) {
      const from = { ...kept('previous'), previous }
      expect(isReplaced(from)).toBe(true)
      const form = formOf(from, { nextText: '次は' })
      expect(isUnchanged(from, form)).toBe(false)
      expect(startOf(from, form)).toBe(previous)
      expect(answerBody(from, form)).toMatchObject({
        previous: previous.result,
        conclusion: { carries: 'previous' },
      })
    }
    // 新しいモデルを引き継いでいたなら, 前のモデルが替わっても, 始まる問題は同じ
    const renewed = { ...kept('new'), previous: now }
    expect(isReplaced(renewed)).toBe(false)
    expect(isUnchanged(renewed, formOf(renewed))).toBe(true)
    expect(startOf(renewed, formOf(renewed))).toBeNull()
    expect(answerBody(renewed, formOf(renewed)).previous).toBeNull()
  })

  it('選んだ前のモデルの問題が消えていれば, 確定し直して, 代わりの前のモデルから始める', () => {
    const now = { id: OTHER_PROBLEM, name: '2 つ目', result: 'r2' }
    const from = { ...kept('previous', true), previous: now }
    expect(isReplaced(from)).toBe(true)
    expect(isUnchanged(from, formOf(from))).toBe(false)
    expect(startOf(from, formOf(from))).toBe(now)
  })

  it('確定し直さずに次の問いへ進むときは, 前に選んだモデルから始める', () => {
    const now = { id: OTHER_PROBLEM, name: '2 つ目', result: 'r2' }
    const left = { id: NEXT_PROBLEM, name: '前の需要', result: PREVIOUS }
    const held = { ...kept('previous'), ...stuck, previous: now }
    const form = formOf(held, { nextText: '次は' })
    expect(isHeld(held, form)).toBe(true)
    expect(startOf(held, form)).toEqual(left)
    expect(answerBody(held, form)).toMatchObject({ previous: PREVIOUS, conclusion: null })
    // 選べる前のモデルが無くなっても, 前の答えで選んだモデルは残っている
    const alone = { ...kept('previous'), previous: null }
    expect(startOf(alone, formOf(alone))).toEqual(left)
    // 答えを直すと, 選べないので新しいモデルを引き継ぐ
    expect(startOf(alone, formOf(alone, { answer: '使える。' }))).toBeNull()
    // 選んだモデルの問題が消えていれば, 今の問題から始まる
    const gone = { ...kept('previous', true), ...stuck, previous: now }
    expect(startOf(gone, formOf(gone))).toBeNull()
    expect(answerBody(gone, formOf(gone)).previous).toBeNull()
  })

  it('断られたときに, 見ていた前のモデルが替わったか使えなくなったかを伝える', () => {
    const from = source()
    const sent = answerBody(from, formOf(from))
    const told = (now: AnswerSource, body = sent, before = from) =>
      sourceChanges(before, body, now, null)
    expect(told(from)).toEqual([])
    const now = { id: OTHER_PROBLEM, name: '2 つ目', result: 'r2' }
    expect(told({ ...from, previous: now })).toEqual([
      '前のモデルが、問題「2 つ目」で作ったモデルに替わりました。',
    ])
    expect(told({ ...from, previous: null })).toEqual([
      '前のモデルを作った問題が消されたので、次の問いには新しいモデルを引き継ぎます。',
    ])
    // 前の答えのまま次の問いだけを足したときは, 前に選んだモデルだけを見る
    const held = { ...kept('previous'), ...stuck }
    const added = answerBody(held, formOf(held, { nextText: '次は' }))
    expect(told({ ...held, previous: now }, added, held)).toEqual([])
    expect(told({ ...kept('previous', true), ...stuck }, added, held)).toEqual([
      '引き継ぐと選んでいたモデルは、作った問題が消されたので使えません。',
    ])
  })

  it('返事が届かなかったときは, 選んだモデルまで残っているかを見る', () => {
    const from = source()
    const sent = answerBody(from, formOf(from, { pick: 'previous' }))
    const { carries, ...conclusion } = sent.conclusion!
    const problem = { id: PROBLEM, name: '需要', missing: false }
    const saved = (pick: 'new' | 'previous', result: string) => {
      const answered = conclusionOf({
        ...conclusion,
        evidence: madeOf(conclusion.evidence).map((item) => ({ ...item, problem })),
        carried: { pick, problem, result },
      })
      const second = secondOf({ ...sent.question, conclusions: [answered], problem })
      return measuringOf({ theme: themeOf({ questions: [firstOf(), second] }) })
    }
    expect(carries).toBe('previous')
    expect(isSaved(from, sent, saved('previous', PREVIOUS))).toBe(true)
    expect(isSaved(from, sent, saved('new', RESULT))).toBe(false)
    // ほかの画面で, 替わった後の前のモデルを選んで確定していた
    expect(isSaved(from, sent, saved('previous', 'r2'))).toBe(false)
  })
})

describe('送る内容', () => {
  it('テーマが無ければ目指すことと評価を送り, 次の問いには同じ線を引き継ぐ', () => {
    const form = formOf(sourceOf(), {
      metric: '売り切れの数',
      line: '３',
      limits: ['休日は確かめていない。', '  '],
      nextText: ' 天気を足すと減るか ',
    })
    const body = answerBody(sourceOf(), form)
    expect(body).toMatchObject({
      goal: '売り切れを減らす',
      evaluation: { metric: { name: '売り切れの数', better: 'lower' }, method: 'fixed' },
      question: { text: '発注に使ってよいか', kind: 'usable', line: 3 },
      conclusion: { verdict: 'unclear', limits: ['休日は確かめていない。'] },
      next_question: { text: '天気を足すと減るか', kind: 'usable', line: 3, compare: [] },
    })
    expect(body).not.toHaveProperty('revision')
    expect(body.result).toBe(RESULT)
    // 画面に出すための名前とパスは送らない
    expect(body.conclusion?.evidence[0]).toEqual({
      kind: 'result',
      id: RESULT,
      problem: PROBLEM,
      text: '需要の推論、2026-12-01 09:00: 誤差は 0.4',
    })
  })

  it('テーマがあれば見ていたバージョンを送り, 変えていない答えは送らない', () => {
    const source = again()
    const body = answerBody(
      source,
      formOf(source, { nextText: 'どの棚から始めるか', nextKind: 'choose', nextCompare: 'A\nB' }),
    )
    expect(body).toMatchObject({
      revision: 'r1',
      conclusion: null,
      next_question: { kind: 'choose', line: null, compare: ['A', 'B'] },
    })
    expect(body).not.toHaveProperty('goal')
    expect(body).not.toHaveProperty('evaluation')
    expect(answerBody(source, formOf(source, { answer: '使えない。' })).next_question).toBeNull()
  })

  it('まだ答えていない 2 つ目の問いは, テーマの問いの文と線を送る', () => {
    const source = sourceOf({ theme: themeOf(), question: SECOND })
    expect(answerBody(source, formOf(source))).toMatchObject({
      revision: 'r1',
      question: { text: '天気を足すと誤差が下がるか', line: 0.5 },
      conclusion: { answer: '12 店のうち 3 店で発注を増やす。' },
    })
  })
})

describe('書きかけ', () => {
  beforeEach(() => localStorage.clear())

  const NEW = 'dddddddddddd'
  /** 推論をやり直した後の元の値 */
  const renewed = sourceOf({ result: { id: NEW, level: 'good', bundle: BUNDLE } })
  const empty: AnswerDraft = { touched: {}, seen: {} }

  it('触った欄だけを, 見ていたものと一緒に問題ごとに残し, 空にすると消す', () => {
    const draft = draftOf({ answer: '使える。', limits: ['休日'] })
    writeDraft(PROBLEM, draft)
    expect(readDraft(PROBLEM)).toEqual(draft)
    expect(readDraft('222222222222')).toEqual(empty)
    writeDraft(PROBLEM, draftOf({}))
    expect(localStorage).toHaveLength(0)
  })

  it('壊れた値と形の違う欄は除く', () => {
    for (const saved of ['{', 'null', '3', '{"touched":null}']) {
      localStorage.setItem(`studio-answer:${PROBLEM}`, saved)
      expect(readDraft(PROBLEM)).toEqual(empty)
    }
    const touched = {
      answer: 3,
      limits: [1],
      verdict: 'maybe',
      kind: 'usable',
      layers: { opened: true },
      toString: 'x',
    }
    const saved = { touched, seen: 3, given: [1] }
    localStorage.setItem(`studio-answer:${PROBLEM}`, JSON.stringify(saved))
    expect(readDraft(PROBLEM)).toEqual({ touched: { kind: 'usable' }, seen: {} })
  })

  it('推論の結果だけを一緒に残していた前の書きかけも読む', () => {
    const saved = { touched: { answer: '使える。', line: '1' }, result: RESULT }
    localStorage.setItem(`studio-answer:${PROBLEM}`, JSON.stringify(saved))
    const draft = readDraft(PROBLEM)
    expect(draft).toEqual(draftOf({ answer: '使える。', line: '1' }))
    expect(outdatedOf(sourceOf(), draft)).toBeNull()
    expect(outdatedOf(renewed, draft)).toEqual({ cause: 'result', written: true })
    // 測った結果は見ていなかったので, 測り終えたら確かめてもらう
    const after = withMeasured(measuringOf(), measuredOf())
    expect(outdatedOf(after, draft)).toEqual({ cause: 'measured', written: true })
  })

  it('推論の結果が替わると, 前に選んだ答えを外し, 書いた文は使うかを選ぶまで残す', () => {
    const draft = draftOf({ verdict: 'good', line: '0.5', answer: '線に届く。' })
    expect(outdatedOf(sourceOf(), draft)).toBeNull()
    expect(outdatedOf(renewed, draft)).toEqual({ cause: 'result', written: true })
    expect(formFrom(renewed, draft)).toMatchObject({ verdict: null, answer: '線に届く。' })
    // 答えの欄を触っていなければ, 新しい下書きに替わるだけ
    expect(outdatedOf(renewed, draftOf({ goal: '別の目標', nextText: '次' }))).toBeNull()

    // 答えを選び直しただけでは, 前の結果を見て書いた文を確定できない
    const chosen = editDraft(renewed, draft, 'verdict', 'unclear')
    expect(formFrom(renewed, chosen).verdict).toBe('unclear')
    expect(outdatedOf(renewed, chosen)).toEqual({ cause: 'result', written: true })
    expect(formErrors(renewed, formFrom(renewed, chosen), true)).toHaveProperty('answer')
    // 書き直すか, そのまま使うと決めれば確定できる. 答えを選び直していなければ, 選ぶまで残る
    expect(outdatedOf(renewed, editDraft(renewed, chosen, 'answer', '線に届かない。'))).toBeNull()
    expect(outdatedOf(renewed, withSeen(renewed, chosen))).toBeNull()
    expect(outdatedOf(renewed, withSeen(renewed, draft))).toEqual({
      cause: 'result',
      written: false,
    })
    expect(withoutAnswer(renewed, draft)).toEqual({ touched: { line: '0.5' }, seen: {} })
  })

  it('新しい下書きに替えても, 使う人が書いた限界だけは残す', () => {
    const source = withMeasured(measuringOf(), measuredOf())
    const [note, holiday] = source.draft.limits as [string, string]
    const other = '評価に使う行のうち 3 行は、測れていません。'
    const now = withMeasured(
      measuringOf(),
      measuredOf({
        draft: { ...measuredOf().draft, answer: '線に届いていません。', limits: [other, holiday] },
        cautions: [other],
      }),
    )
    // 下書きから入った限界は, 新しい下書きのものに替わる. 直した限界は, 使う人が書いたものとする
    const written = draftOf(
      { limits: [note, `${holiday}特に冬。`, '夜は確かめていない。'] },
      source,
    )
    expect(ownLimits(written)).toEqual([`${holiday}特に冬。`, '夜は確かめていない。'])
    const replaced = withoutAnswer(now, written)
    const limits = [other, holiday, `${holiday}特に冬。`, '夜は確かめていない。']
    expect(formFrom(now, replaced)).toMatchObject({ answer: '線に届いていません。', limits })
    expect(outdatedOf(now, replaced)).toBeNull()
    // 残した後に画面を開き直しても, もう一度替えても, 書いた限界は残る
    writeDraft(PROBLEM, replaced)
    expect(withoutAnswer(source, readDraft(PROBLEM)).touched.limits).toEqual([
      ...source.draft.limits,
      `${holiday}特に冬。`,
      '夜は確かめていない。',
    ])
    // 空の欄と, 下書きの限界を消しただけなら, 残すものは無い
    const removed = draftOf({ limits: [holiday, ' '] }, source)
    expect(withoutAnswer(now, removed).touched).toEqual({})
    // 前の下書きから入った限界も, 押して足した注意も, 使う人が書いた限界には数えない
    const added = editDraft(now, written, 'limits', [note, other, '夜は確かめていない。'])
    expect(ownLimits(added)).toEqual(['夜は確かめていない。'])
    // 書いた限界と同じ文が新しい下書きにあれば, 重ねない
    const same = draftOf({ limits: [other] }, source)
    expect(withoutAnswer(now, same).touched).toEqual({})
  })

  it('前の答えに書き足した限界は, 前の答えを直しているときも残す', () => {
    const past = conclusionOf({ limits: ['休日は確かめていない。', '夜は確かめていない。'] })
    const source = again(firstOf({ conclusions: [past] }))
    const written = draftOf({ limits: [...past.limits, '冬も確かめていない。'] }, source)
    expect(withoutAnswer({ ...source, keeps: false }, written).touched.limits).toEqual([
      '休日は確かめていない。',
      '夜は確かめていない。',
      '冬も確かめていない。',
    ])
  })

  it('測った結果か線が変わって下書きが変わると, 前の下書きに書き足した文を確かめてもらう', () => {
    const source = measuringOf()
    const [seen, evidence] = [withMeasured(source, measuredOf()), measuredOf().draft.evidence]
    const draft = draftOf({ answer: '使ってよい線に届いています。店長も納得。', line: '1' }, seen)
    expect(outdatedOf(seen, draft)).toBeNull()
    // 測り直している間は, 変わったかがまだ分からない
    expect(outdatedOf(source, draft)).toBeNull()

    const [rows, ...rest] = evidence
    const text = '評価用の同じ 598 行で、前のモデルが 0.1。'
    const cases: [cause: 'draft' | 'lost', changed: Partial<Measured['draft']>][] = [
      ['draft', { answer: '使ってよい線に届いていません。' }],
      ['draft', { evidence: [{ ...rows!, text }, ...rest] }],
      ['lost', { evidence: rest }],
    ]
    for (const [cause, changed] of cases) {
      const now = withMeasured(source, measuredOf({ draft: { ...measuredOf().draft, ...changed } }))
      expect(outdatedOf(now, draft)).toEqual({ cause, written: true })
      const kept = withSeen(now, draft)
      expect(outdatedOf(now, kept)).toBeNull()
      // 測れないのを見て書いた文は, 測れるようになったことを伝える
      const back = { cause: cause === 'lost' ? 'found' : 'draft', written: true }
      expect(outdatedOf(seen, kept)).toEqual(back)
    }
    // 番号が替わっても, 下書きと数の文が同じなら確かめてもらわない
    const same = [{ ...rows!, id: 'm9' }, ...rest]
    const renumbered = measuredOf({ draft: { ...measuredOf().draft, evidence: same } })
    expect(outdatedOf(withMeasured(source, renumbered), draft)).toBeNull()
  })

  it('測り終える前に書いた文は, 測り終えたら確かめてもらう', () => {
    const source = measuringOf()
    const after = withMeasured(source, measuredOf())
    expect(outdatedOf(after, draftOf({ answer: '良くなるはず。' }, source))).toEqual({
      cause: 'measured',
      written: true,
    })
    // 前に測った結果を見て書いた文の続きを, 測り終える前に書いても, 見ていたことは残る
    const before = draftOf({ answer: '使える。' }, after)
    expect(outdatedOf(after, editDraft(source, before, 'answer', '使えそう。'))).toBeNull()
  })

  it('ほかの欄を直しても, 前の結果を見て書いた文を確かめたことにはしない', () => {
    const draft = draftOf({ kind: 'describe', answer: '0.4 だった。' })
    const form = formFrom(renewed, draft)
    expect(formErrors(renewed, form, true)).toHaveProperty('answer')
    expect(formErrors(renewed, form, false)).toEqual({})
    expect(outdatedOf(renewed, editDraft(renewed, draft, 'line', '1'))).not.toBeNull()
    expect(outdatedOf(renewed, editDraft(renewed, draft, 'answer', '0.9 だった。'))).toBeNull()
  })

  it('もう進んだ問いと同じ文は, 次の問いの欄から外す', () => {
    const source = sourceOf({ theme: themeOf(), question: FIRST })
    const next = { nextText: ' 天気を足すと誤差が下がるか ', nextKind: 'describe' } as const
    expect(settleNext(source, draftOf({ answer: '使える。', ...next })).touched).toEqual({
      answer: '使える。',
    })
    const other = draftOf({ nextText: '休日も同じか' })
    expect(settleNext(source, other)).toEqual(other)
    expect(settleNext(sourceOf(), draftOf(next)).touched).toEqual(next)
    expect(withoutNext(draftOf({ nextCompare: 'A', line: '1' })).touched).toEqual({ line: '1' })
  })

  it('送った答えと次の問いがもう残っているかを見分ける', () => {
    const before = sourceOf()
    const evidence = before.draft.evidence.map((item) => ({
      ...item,
      problem: { id: PROBLEM, name: '需要', missing: false },
    }))
    const { answer, verdict } = before.draft
    const latest = conclusionOf({ answer, verdict, evidence })
    const now = (question: Partial<Question> = {}, theme: Partial<Theme> = {}) =>
      sourceOf({
        theme: themeOf({
          questions: [firstOf({ conclusions: [latest], ...question }), secondOf()],
          ...theme,
        }),
        question: FIRST,
      })
    const saved = (touched: Partial<AnswerForm>, after = now()) =>
      isSaved(before, answerBody(before, formOf(before, { line: '0.5', ...touched })), after)
    expect(saved({})).toBe(true)
    expect(saved({ nextText: '天気を足すと誤差が下がるか' })).toBe(true)
    // 1 つでも違えば, 残っているのはほかの画面の答え
    const touched: Partial<AnswerForm>[] = [
      { goal: '欠品を減らす' },
      { metric: '売り切れの数' },
      { better: 'higher' },
      { text: '別の問い' },
      { kind: 'describe' },
      { line: '0.4' },
      { answer: '別の答え' },
      { verdict: 'bad' },
      { limits: [] },
      { nextText: '休日も同じか' },
      { nextText: '天気を足すと誤差が下がるか', nextKind: 'describe' },
    ]
    for (const item of touched) expect([item, saved(item)]).toEqual([item, false])
    // 別の結果を根拠にした答えと, 見直しが要る前の答えは, 送った答えではない
    const other = conclusionOf({ answer, verdict })
    expect(saved({}, now({ conclusions: [other] }))).toBe(false)
    expect(saved({}, now({ marks: [{ target: 'question', id: FIRST }] }))).toBe(false)
    expect(saved({}, sourceOf())).toBe(false)
  })

  describe('数の表のある答え', () => {
    const table = numbersOf()
    const { origin, range, count } = NAMES.number_limits
    const needed = [origin, range, count]
    const asked = (changed: Partial<Question> = {}) =>
      firstOf({ text: 'どの店で多いか', kind: 'describe', line: null, ...changed })
    const answeredBy = (limits: string[], numbers = table) =>
      conclusionOf({
        answer: '駅前に多い。',
        verdict: null,
        evidence: [
          ...sourceOf().draft.evidence.map((item) => ({
            ...item,
            problem: { id: PROBLEM, name: '需要', missing: false },
          })),
          numbers,
        ],
        limits,
      })
    const sourceWith = (conclusions: Conclusion[], changed: Partial<AnswerSource> = {}) =>
      sourceOf({
        theme: themeOf({ questions: [asked({ conclusions })] }),
        question: FIRST,
        keeps: true,
        fixed: ['1 度だけ測った。'],
        ...changed,
      })

    it.each([
      ['読めた', [...needed, '1 度だけ測った。', '8 月だけの数。'], false],
      ['読めない', [...needed, '1 度だけ測った。', '8 月だけの数。'], true],
      ['読めた (並びが画面と同じ)', ['1 度だけ測った。', ...needed, '8 月だけの数。'], false],
    ])(
      '名前の表を%s画面で開き直しても, 変えていなければ変えていないとみなす',
      (_, limits, lost) => {
        const names = lost ? null : NAMES
        const draft = draftOf({})
        const source = withTableLimits(sourceWith([answeredBy(limits)]), draft, names)
        expect(isUnchanged(source, formFrom(source, draft))).toBe(true)
        // 使う人が書いた限界を直せば, 変えたとみなす
        const edited = draftOf({ limits: ['7 月だけの数。'] }, source)
        expect(isUnchanged(source, formFrom(source, edited))).toBe(false)
        // 測り直して, 必ず残す注意が増えていれば, 変えたとみなす
        const noted = { ...source, fixed: [...source.fixed, '見た人は 1 人です。'] }
        expect(isUnchanged(noted, formFrom(noted, draft))).toBe(false)
      },
    )

    it('測った表は, 文を直して確定し直しても残っているままの形で送り, 知らせは直せる限界に入れない', () => {
      const measured = layersOf()
      const { notes } = measured.source
      const before = sourceWith([
        answeredBy([...notes, '1 度だけ測った。', '8 月だけの数。'], evidenceWith(measured)),
      ])
      const sourceOn = (draft: AnswerDraft) => withTableLimits(before, draft, NAMES)
      const draft = draftOf({})
      expect(formFrom(sourceOn(draft), draft).limits).toEqual(['8 月だけの数。'])
      expect(isUnchanged(sourceOn(draft), formFrom(sourceOn(draft), draft))).toBe(true)
      const sent = (touched: Partial<AnswerForm>) => {
        const edited = draftOf(touched, before)
        const source = sourceOn(edited)
        return answerBody(source, formFrom(source, edited)).conclusion
      }
      const answer = '郊外に多い。'
      expect(sent({ answer })).toMatchObject({
        evidence: [{ kind: 'result' }, { kind: 'experiment' }, evidenceWith(measured)],
        limits: ['1 度だけ測った。', ...notes, '8 月だけの数。'],
      })
      // 測った表を外すと, その知らせも送らず, 前の答えの限界としても勧めない
      expect(sent({ answer, tables: [] })?.limits).toEqual(['1 度だけ測った。', '8 月だけの数。'])
      expect(sourceOn(draftOf({ tables: [] })).unfit).toEqual(expect.arrayContaining(notes))
      // 測った表だけでも, 問い方を替えると残らないことを知らせる
      expect(hasUnsentTables(formFrom(before, draftOf({ kind: 'usable' }, before)))).toBe(true)
    })

    it('名前の表を読めないまま送っても, 残っている答えが送った答えかを見分ける', () => {
      const draft = draftOf({
        answer: '駅前に多い。',
        limits: ['8 月だけの数。'],
        tables: [numbersFormOf(table.numbers!)],
      })
      const saved = (names: ScreenNames | null, limits: string[], numbers = table) => {
        const before = withTableLimits(sourceWith([]), draft, names)
        const sent = answerBody(before, formFrom(before, draft))
        return isSaved(before, sent, sourceWith([answeredBy(limits, numbers)]))
      }
      const lost = [...needed, '1 度だけ測った。', '8 月だけの数。']
      const shown = ['1 度だけ測った。', ...needed, '8 月だけの数。']
      expect(saved(null, lost)).toBe(true)
      expect(saved(NAMES, shown)).toBe(true)
      expect(saved(null, [...needed, '1 度だけ測った。', '7 月だけの数。'])).toBe(false)
      expect(saved(null, ['8 月だけの数。'])).toBe(false)
      // 数が 1 つでも違えば, ほかの画面の答え
      const [row, ...rest] = table.numbers!.rows
      const other = numbersOf({ rows: [{ ...row!, value: row!.value + 1 }, ...rest] })
      expect(saved(null, lost, other)).toBe(false)
      expect(saved(NAMES, shown, other)).toBe(false)
    })
  })

  it('次の問いだけを送ったときは, 前提にした答えが替わっていなければ残っているとみなす', () => {
    const before = again()
    const sent = answerBody(before, formOf(before, { nextText: '天気を足すと誤差が下がるか' }))
    const after = (conclusions = firstOf().conclusions) =>
      sourceOf({
        theme: themeOf({ questions: [firstOf({ conclusions }), secondOf()] }),
        question: FIRST,
      })
    expect(sent.conclusion).toBeNull()
    expect(isSaved(before, sent, after())).toBe(true)
    expect(isSaved(before, sent, before)).toBe(false)
    const newer = conclusionOf({ version: 2, answer: '使えない。' })
    expect(isSaved(before, sent, after([conclusionOf(), newer]))).toBe(false)
  })

  it('答えを確定した問いでは, その答えを見て選び直した問い方だけを使う', () => {
    expect(formFrom(again(), draftOf({ kind: 'describe' })).kind).toBe('usable')
    const reasked = draftOf({ kind: 'describe' }, again())
    expect(formFrom(again(), reasked).kind).toBe('describe')
    writeDraft(PROBLEM, reasked)
    expect(readDraft(PROBLEM)).toEqual(reasked)
    // ほかの画面で確定し直されたら, 新しい答えの問い方に戻す
    const newer = firstOf({ conclusions: [conclusionOf(), conclusionOf({ version: 2 })] })
    expect(formFrom(again(newer), reasked).kind).toBe('usable')
    const second = sourceOf({ theme: themeOf(), question: SECOND })
    expect(formOf(second, { kind: 'describe' }).kind).toBe('describe')
  })

  it('テーマができて送れなくなった, 目指すことと測る項目だけを言い表す', () => {
    const touched = { goal: '欠品を減らす', metric: '売り切れの数', better: 'higher' } as const
    expect(unsentOf(sourceOf(), draftOf(touched))).toEqual([])
    expect(unsentOf(again(), draftOf(touched))).toEqual([
      '目指すことに書いた「欠品を減らす」',
      '測る項目に書いた「売り切れの数」',
      '線の向きに選んだ「以上」',
    ])
    const same = { goal: ' 売り切れを減らす ', metric: '誤差', better: 'lower' } as const
    expect(unsentOf(again(), draftOf(same))).toEqual([])
  })
})

describe('線をいつどう決めたかの注意', () => {
  const loaded = startingOf()
  const shown = withMeasured(loaded, aloneOf())

  /** 欄を順に直した後の, 限界の下書きに足した文 */
  const notesOf = (
    source: AnswerSource,
    steps: [AnswerSource, keyof AnswerForm, string][],
    first: AnswerDraft = { touched: {}, seen: {} },
  ) => {
    const draft = steps.reduce(
      (left, [seen, key, value]) => editDraft(seen, left, key, value),
      first,
    )
    const noted = withLineNotes(source, draft)
    const added = noted.draft.limits.slice(source.draft.limits.length)
    expect(noted.cautions).toEqual([...source.cautions, ...added])
    return added
  }

  it('測った結果を見る前に決めた線には, 何も足さない', () => {
    expect(notesOf(shown, [])).toEqual([])
    expect(notesOf(shown, [[loaded, 'line', '0.4']])).toEqual([])
  })

  it('結果を見てから線を足したか緩めたら限界に残し, 厳しくしただけなら残さない', () => {
    // 誤差は小さいほど良いので, 大きくすると緩む
    expect(notesOf(shown, [[shown, 'line', '0.4']])).toEqual([LATE_LINE])
    const before: [AnswerSource, keyof AnswerForm, string] = [loaded, 'line', '0.4']
    expect(notesOf(shown, [before, [shown, 'line', '0.5']])).toEqual([LATE_LINE])
    expect(notesOf(shown, [before, [shown, 'line', '0.3']])).toEqual([])
    // 書いている途中の数ではなく, 見たときの線と比べる
    expect(notesOf(shown, [before, [shown, 'line', '0.'], [shown, 'line', '0.35']])).toEqual([])
    expect(notesOf(shown, [before, [shown, 'line', '0.3'], [shown, 'line', '0.5']])).toEqual([
      LATE_LINE,
    ])
    // 線を消したか, 線を使わない問い方にしたら, 残さない
    expect(
      notesOf(shown, [
        [shown, 'line', '0.4'],
        [shown, 'line', ''],
      ]),
    ).toEqual([])
    expect(
      notesOf(shown, [
        [shown, 'line', '0.4'],
        [shown, 'kind', 'describe'],
      ]),
    ).toEqual([])
  })

  it('測る項目を替えると, 前の線とは比べられないので, 線を足したものとする', () => {
    const steps: [AnswerSource, keyof AnswerForm, string][] = [
      [loaded, 'line', '0.4'],
      [shown, 'metric', '当たった割合'],
      [shown, 'line', '0.3'],
    ]
    expect(notesOf(shown, steps)).toEqual([LATE_LINE])
  })

  it('モデルを作り直したら前の結果を見て決めた線は咎めないが, 同じモデルで推論し直しただけなら残す', () => {
    const inferredBy = (bundle: string) =>
      withMeasured(startingOf({ result: { id: 'dddddddddddd', level: 'good', bundle } }), aloneOf())
    expect(notesOf(inferredBy('ffffffffffff'), [[shown, 'line', '0.4']])).toEqual([])
    expect(notesOf(inferredBy(BUNDLE), [[shown, 'line', '0.4']])).toEqual([LATE_LINE])
  })

  it('2 つ目からの問いでも同じ. 確定した答えに残した文は, 線を直さなくても消さない', () => {
    const second = withMeasured(measuringOf(), measuredOf())
    expect(notesOf(second, [])).toEqual([])
    expect(notesOf(second, [[second, 'line', '0.6']])).toEqual([LATE_LINE])
    const evidence = [
      { ...evidenceOf(second)[0]!, problem: { id: PROBLEM, name: null, missing: false } },
    ]
    const kept = secondOf({ conclusions: [conclusionOf({ limits: [LATE_LINE], evidence })] })
    const theme = themeOf({ questions: [firstOf(), kept] })
    const again = withMeasured(measuringOf({ theme }), measuredOf())
    expect(notesOf(again, [])).toEqual([LATE_LINE])
    // 推論し直しても, 測ったモデルと行が同じなら残す
    expect(notesOf({ ...again, renewed: true }, [])).toEqual([LATE_LINE])
    const other = measuredOf()
    other.draft.evidence[0]!.id = 'm2'
    const remade = withMeasured(measuringOf({ theme, renewed: true }), other)
    expect(notesOf(remade, [])).toEqual([])
  })

  it('2 つのモデルが作ったものを見比べる問いでは, 見比べた後に線を書いても何も足さない', () => {
    const sided = withMeasured(sidingOf(), countedOf())
    expect(notesOf(sided, [[sided, 'line', '0.6']])).toEqual([])
  })

  it('測れない問題で「使ってよい」と答えるときは, 線を確かめていないことを残す', () => {
    const source = sourceOf({ draft: { ...sourceOf().draft, verdict: 'good' } })
    expect(notesOf(source, [])).toEqual([])
    const words = (ground: string) =>
      `使ってよい線に届いているかは、${ground}では確かめていません。`
    expect(notesOf(source, [[source, 'line', '0.4']])).toEqual([words('評価用の行')])
    const moving = { ...source, period: true }
    expect(notesOf(moving, [[moving, 'line', '0.4']])).toEqual([words('新しい期間')])
    const careful: [AnswerSource, keyof AnswerForm, string] = [source, 'verdict', 'unclear']
    expect(notesOf(source, [[source, 'line', '0.4'], careful])).toEqual([])
  })

  it('いつ線を決めたかは, 書きかけと一緒に残して読める', () => {
    const draft = editDraft(shown, { touched: {}, seen: {} }, 'line', '0.4')
    writeDraft(PROBLEM, draft)
    expect(readDraft(PROBLEM).shown).toEqual({ bundle: BUNDLE, line: '' })
    writeDraft(PROBLEM, { ...draft, shown: { bundle: null, line: 3 as unknown as string } })
    expect(readDraft(PROBLEM).shown).toBeUndefined()
  })
})

describe('何で測るかがまだ決まっていない, テーマの中の問い', () => {
  /** 問題の無い問いから始めたテーマで, 初めて作った問題の元の値 */
  const problem = { id: PROBLEM, name: '需要', missing: false }
  const unsettled = (changed: Partial<Question> = {}) =>
    sourceOf({
      theme: openThemeOf({ questions: [openOf({ kind: 'usable', problem, ...changed })] }),
      question: FIRST,
      metrics: [{ name: '誤差', better: 'lower', label: '誤差', note: null }],
    })

  it('目指すことは送らず, 見ていたバージョンと評価を送る', () => {
    const source = unsettled()
    const body = answerBody(source, formOf(source, { metric: '売り切れの数' }))
    expect(body).toMatchObject({
      revision: 'r1',
      evaluation: { metric: { name: '売り切れの数', better: 'lower' }, method: 'fixed' },
    })
    expect(body).not.toHaveProperty('goal')
    expect(measureBody(source, formOf(source))).toMatchObject({
      evaluation: { metric: { name: '誤差' } },
    })
    expect(formErrors(source, formOf(source, { metric: ' ', goal: '' }))).toMatchObject({
      metric: '測る項目の名前を書いてください。',
    })
    expect(formErrors(source, formOf(source, { goal: '' }))).not.toHaveProperty('goal')
    // 測る項目は答えと一緒に送れるので, 保存されていないとは言わない
    expect(unsentOf(source, draftOf({ metric: '売り切れの数', better: 'higher' }))).toEqual([])
  })

  it('見ている間に評価が決まったら, 送った値から変わった所を重ねずに伝える', () => {
    const before = unsettled({ kind: 'usable' })
    const sent = answerBody(before, formOf(before, { metric: '売り切れの数' }))
    const settled = openOf({ kind: 'usable', problem, evaluation: 'eeeeeeeeeeee', line: 0.4 })
    const now = sourceOf({
      theme: themeOf({ revision: 'r2', questions: [settled] }),
      question: FIRST,
    })
    expect(isSaved(before, sent, now)).toBe(false)
    expect(sourceChanges(before, sent, now, null)).toEqual([
      '線を 0.4 に決めました。',
      '何で測るかが決まりました。',
      '測る項目が「売り切れの数」から「誤差」に変わりました。',
    ])
    // 評価がまだ決まっていなければ, 下書きの評価と比べた違いは出さない
    const goal = sourceOf({
      theme: openThemeOf({ ...before.theme, revision: 'r2', goal: '廃棄を減らす' }),
      question: FIRST,
    })
    expect(sourceChanges(before, sent, goal, null)).toEqual([
      '目指すことが「廃棄を減らす」に変わりました。',
    ])
  })
})

describe('次の問いへの進み方', () => {
  it('問いだけを足すときだけ問題を作らないと送り, 書きかけに残して, 進んだら外す', () => {
    const body = (touched: Partial<AnswerForm>) =>
      answerBody(sourceOf(), formOf(sourceOf(), { nextText: '次', ...touched }))
    expect(body({})).not.toHaveProperty('with_problem')
    expect(body({ nextWay: 'question' })).toMatchObject({ with_problem: false })
    const draft = draftOf({ answer: '途中', nextText: '次', nextWay: 'question' })
    writeDraft(PROBLEM, draft)
    expect(readDraft(PROBLEM)).toEqual(draft)
    expect(withoutNext(draft).touched).toEqual({ answer: '途中' })
    writeDraft(PROBLEM, { ...draft, touched: { nextWay: 'other' as 'question' } })
    expect(readDraft(PROBLEM).touched).toEqual({})
  })
})

describe('次の問いで測るものを替えるとき', () => {
  /** 答えを確定した 1 つ目の問い (選べるのは, 別のものか, 前に使った評価) */
  const asking = (changed: Partial<Question> = {}, source: Partial<AnswerSource> = {}) =>
    sourceOf({
      theme: themeOf({
        questions: [firstOf({ next_choices: [newChoiceOf(), backChoiceOf()], ...changed })],
      }),
      question: FIRST,
      keeps: true,
      ...source,
    })
  const draftOf = (touched: Partial<AnswerForm>): AnswerDraft => ({ touched, seen: {} })
  const next = (touched: Partial<AnswerForm>, source = asking()) =>
    answerBody(source, formFrom(source, draftOf({ nextText: '次', ...touched }))).next_question

  it('選んだものを送り, 線と範囲は引き継がない. 選ばなければ何も足さない', () => {
    expect(next({ nextKind: 'usable' })).toEqual({
      text: '次',
      kind: 'usable',
      line: 0.5,
      margin: null,
      compare: [],
    })
    expect(next({ nextKind: 'usable', nextMeasure: 'new' })).toMatchObject({
      line: null,
      evaluation_choice: 'new',
    })
    const choosing = asking({ kind: 'choose', line: null, margin: 0.1, compare: ['A'] })
    const chosen = { nextKind: 'choose', nextCompare: 'A' } as const
    expect(next(chosen, choosing)).toMatchObject({ margin: 0.1 })
    expect(next({ ...chosen, nextMeasure: backChoiceOf().choice }, choosing)).toMatchObject({
      margin: null,
      evaluation_choice: backChoiceOf().choice,
    })
  })

  it('書きかけに残し, もう選べないものは同じ測り方に戻し, 進んだら外す', () => {
    const source = asking()
    writeDraft(PROBLEM, draftOf({ nextText: '次', nextMeasure: 'new' }))
    const read = readDraft(PROBLEM)
    expect(formFrom(source, read).nextMeasure).toBe('new')
    expect(formFrom(asking({ next_choices: [] }), read).nextMeasure).toBeNull()
    expect(withoutNext(read).touched).toEqual({})
    // 同じものに選び直したことも残す
    writeDraft(PROBLEM, draftOf({ nextText: '次', nextMeasure: null }))
    expect(readDraft(PROBLEM).touched).toEqual({ nextText: '次', nextMeasure: null })
    // 形の違う値は読まない
    writeDraft(PROBLEM, draftOf({ nextText: '次', nextMeasure: 3 as unknown as string }))
    expect(readDraft(PROBLEM).touched).toEqual({ nextText: '次' })
    localStorage.clear()
  })

  it('同じ文でも違うものを測る問いなら, 残ったとはみなさず, 書きかけも外さない', () => {
    const source = asking()
    const draft = draftOf({ nextText: '次', nextKind: 'describe', nextMeasure: 'new' })
    const sent = answerBody(source, formFrom(source, draft))
    const now = (changed: Partial<Question>) =>
      asking(
        {},
        {
          theme: themeOf({
            questions: [
              firstOf({ next_choices: [newChoiceOf(), backChoiceOf()] }),
              secondOf({ text: '次', kind: 'describe', line: null, ...changed }),
            ],
          }),
        },
      )
    const added = now({ evaluation: null, evaluation_choice: 'new' })
    expect(isSaved(source, sent, added)).toBe(true)
    expect(isSaved(source, sent, now({}))).toBe(false)
    expect(settleNext(added, draft).touched).toEqual({})
    expect(settleNext(now({}), draft)).toBe(draft)
  })

  it('答えにモデルが無ければ, 測るものに合わせて, 次の問題が始まる前の問題を選ぶ', () => {
    const source = asking(
      { conclusions: [] },
      {
        result: null,
        keeps: false,
        origin: { id: NEXT_PROBLEM, name: '前の需要' },
        new_origin: { id: '333333333333', name: '来る人の数' },
        draft: { ...sourceOf().draft, evidence: [] },
      },
    )
    const far = (nextMeasure: string | null, from = source) =>
      farStartOf(from, formFrom(from, draftOf({ nextText: '次', nextMeasure })))?.name
    expect(far(null)).toBe('前の需要')
    expect(far('new')).toBe('来る人の数')
    // 答えがモデルから出れば, どちらも今の問題から始まる
    const made = { ...source, result: sourceOf().result, draft: sourceOf().draft }
    expect(far(null, made)).toBeUndefined()
    expect(far('new', made)).toBeUndefined()
  })

  it('前に使った評価に戻るときは, この答えによらず, 比べる相手の問題から始まる', () => {
    const back = backChoiceOf()
    const formWith = (source: AnswerSource, nextMeasure: string | null) =>
      formFrom(source, draftOf({ nextText: '次', nextMeasure }))
    const source = asking()
    expect(backStartOf(source, formWith(source, back.choice))).toEqual(back)
    expect(backStartOf(source, formWith(source, 'new'))).toBeNull()
    expect(backStartOf(source, formWith(source, null))).toBeNull()
    // 比べる相手が無ければ, 今の答えから始まる
    const apart = asking({ next_choices: [backChoiceOf({ compares_with: null })] })
    expect(backStartOf(apart, formWith(apart, back.choice))).toBeNull()
    // 引き継ぐ元の問題が全て消えていれば, 問いだけを足す
    const lost = asking({ next_choices: [backChoiceOf({ source: null, start: null })] })
    expect(nextWayOf(lost, formWith(lost, back.choice))).toBe('question')
    expect(answerBody(lost, formWith(lost, back.choice))).toMatchObject({ with_problem: false })
    expect(nextWayOf(source, formWith(source, back.choice))).toBe('problem')
    // 比べる相手のモデルが残っていなければ, 「別のもの」と同じに, 今の答えから始まる
    const gone = asking({ problem: { id: PROBLEM, name: null, missing: true } })
    expect(backStartOf(gone, formWith(gone, back.choice))).toBeNull()
  })

  it('次の問いを書いていなければ, 残っている選んだものは使わない', () => {
    const source = asking()
    const formWith = (nextText: string) =>
      formFrom(source, draftOf({ nextText, nextMeasure: backChoiceOf().choice }))
    expect(nextMeasureOf(formWith('次'))).toBe(backChoiceOf().choice)
    expect(nextMeasureOf(formWith(' '))).toBeNull()
    expect(backStartOf(source, formWith(' '))).toBeNull()
  })
})
