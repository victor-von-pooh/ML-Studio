import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import { readDraft, type AnswerSource } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  NO_OTHERS,
  PROBLEM,
  SECOND,
  THEME,
  aloneOf,
  conclusionOf,
  firstOf,
  measuredOf,
  measuringOf,
  secondOf,
  sourceOf,
  startingOf,
  takenOf,
  themeOf,
} from './test/themes'

// 前のモデルと同じ行で測った結果から答えを決めるところ. 測っている間も書けることと, 書いた文を替えない
// ことと, 測れなくても先へ進めることを確かめる

const URL = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
const rowsText = measuredOf().draft.evidence[0]!.text
const done: Answer = [201, { theme: themeOf(), question: SECOND, next: null, failure: null }]

/** 後から決める返事 */
function later() {
  let answer: (value: Answer) => void = () => {}
  const reply = new Promise<Answer>((resolve) => {
    answer = resolve
  })
  return { reply, answer }
}

/** 画面を出して, 読み終えるまで待つ */
async function open(
  sources: AnswerSource[],
  measured: (Answer | Promise<Answer>)[],
  posts: Answer[] = [done],
  more: Record<string, Answer[]> = {},
) {
  const sent = stubStudio({
    [`GET ${URL}`]: sources.map((source): Answer => [200, source]),
    [`POST ${MEASURE}`]: measured,
    [`POST ${URL}`]: posts,
    ...more,
  })
  const onOpenTheme = vi.fn<(theme: string) => void>()
  const onOpenAnswer = vi.fn<(project: string) => void>()
  const never = vi.fn<() => void>()
  const onOpenProblem = vi.fn<() => void>()
  render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={never}
      onOpenProblem={onOpenProblem}
      onOpenTheme={onOpenTheme}
      onOpenAnswer={onOpenAnswer}
      onNext={never}
      onLeave={never}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  const asked = () => sent.filter((item) => item.path === MEASURE).map((item) => item.body)
  const confirmed = () => sent.filter((item) => item.path === URL).map((item) => item.body)
  return { asked, confirmed, onOpenTheme, onOpenAnswer, onOpenProblem }
}

const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const radio = (name: string) => screen.getByRole('radio', { name })
const headline = () => screen.findByTestId('measured-headline')

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('前のモデルと同じ行で測るとき', () => {
  it('画像や音声のフォルダでは, 測っている間の文を「件」と「データ」で書く', async () => {
    const waiting: [Partial<AnswerSource>, string][] = [
      [
        {},
        '前のモデルと新しいモデルを、評価用に取り分けた 598 件で測っています。終わるまで、ほかの欄を書いて待てます。',
      ],
      [
        { compares: false, rows: null },
        'モデルが学習に使っていないデータを取り分けて、測っています。データが大きいと、1 分ほどかかります。終わるまで、ほかの欄を書いて待てます。',
      ],
    ]
    for (const [changed, text] of waiting) {
      await open([{ ...measuringOf(), ...changed, unit: '件' }], [later().reply])
      expect(screen.getByRole('status')).toHaveTextContent(text)
      cleanup()
    }
  })

  it('測っている間もほかの欄を書け, 測り終えても書いた文は替えず, 見た結果を添えて確定する', async () => {
    const { reply, answer } = later()
    const { asked, confirmed, onOpenTheme } = await open([measuringOf()], [reply])
    expect(screen.getByRole('status')).toHaveTextContent(
      '前のモデルと新しいモデルを、評価用に取り分けた 598 行で測っています。終わるまで、ほかの欄を書いて待てます。',
    )
    expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
    expect(screen.getByText('前のモデルとの比較を測り終えると、確定できます。')).toBeInTheDocument()
    expect(box('分かったこと')).toHaveValue('')
    write('分かったこと', '先に書いた答え')
    press('限界を足す')
    write('限界 1', '先に書いた限界')
    await waitFor(() => expect(asked()).toHaveLength(1))
    expect(asked()).toEqual([{ kind: 'usable', line: 0.5, margin: null, reuse: false }])

    answer([200, measuredOf()])
    await headline()
    expect(box('分かったこと')).toHaveValue('先に書いた答え')
    expect(box('限界 1')).toHaveValue('先に書いた限界')
    expect(radio('使ってよい')).toBeChecked()
    // 結果を見る前に書いた文なので, 使うかを確かめてもらう
    expect(screen.getByRole('alert')).toHaveTextContent(
      '前のモデルとの比較を測り終えました。測り終える前に書いた文が残っています。今の結果に合うかを確かめて、どちらを使うかを選んでください。今の結果からの下書きは「使ってよい線に届いています。」です。',
    )
    press('書いた文を使う')
    expect(screen.queryByRole('alert')).toBeNull()
    // 自動では入らなかった注意は, 押すと限界の最後に足す
    press('この注意を限界に足す')
    expect(box('限界 1')).toHaveValue('先に書いた限界')
    expect(box('限界 2')).toHaveValue('評価に使う行が少ないので、幅が広めです。')
    expect(screen.queryByRole('button', { name: 'この注意を限界に足す' })).toBeNull()

    press('確定する')
    await waitFor(() => expect(onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(confirmed()[0]).toMatchObject({
      measurement: 'm1',
      question: { line: 0.5 },
      conclusion: {
        answer: '先に書いた答え',
        verdict: 'good',
        evidence: [{ kind: 'measurement', id: 'm1' }, { kind: 'result' }, { kind: 'experiment' }],
        limits: ['先に書いた限界', '評価に使う行が少ないので、幅が広めです。'],
      },
    })
  })

  it('片方のモデルだけが入力に使う列と, 学習の設定の違いがあれば, 差の文と一緒に出す', async () => {
    const inputs = '新しいモデルだけが入力に使う列があります（気温）。'
    const settings = '学習の設定が、前のモデルと違います（エポック数は 50 から 200）。'
    const report = { ...measuredOf().report!, inputs, settings }
    await open([measuringOf()], [[200, measuredOf({ report })]])
    await headline()
    expect(screen.getByText(inputs)).toBeInTheDocument()
    expect(screen.getByText(settings)).toBeInTheDocument()
  })

  it('良くなったかの文と, 同じ行での値と幅と, しきい値と注意を出し, 下書きに入れる', async () => {
    await open([measuringOf()], [[200, measuredOf()]])
    expect(await headline()).toHaveTextContent(measuredOf().report!.headline)
    const rows = within(screen.getByRole('table')).getAllByRole('row')
    expect(rows.map((row) => row.textContent)).toEqual([
      '比べるもの誤差（小さいほど良い）',
      '新しいモデル0.3200.290〜0.350',
      '前のモデル0.400',
      '今のやり方今のやり方をデータで書いていません。値なし',
    ])
    for (const text of [
      'どのモデルも学習に使っていない、評価用の同じ 598 行で測りました。',
      'しきい値「時間」は、測っていません。',
      '幅は 90% 信頼区間です。',
      /^前のモデルと同じ行で測った結果から下書きを入れました。/,
    ])
      expect(screen.getByText(text)).toBeInTheDocument()
    expect(box('分かったこと')).toHaveValue('使ってよい線に届いています。')
    expect(box('限界 1')).toHaveValue('評価に使う行が少ないので、幅が広めです。')
    expect(screen.queryByRole('button', { name: 'この注意を限界に足す' })).toBeNull()
    // 測った結果は開く画面が無いので, 文だけを出す
    const [evidence] = screen.getAllByText('測った結果').map((item) => item.closest('li')!)
    expect(evidence).toHaveTextContent('評価用の同じ 598 行で測りました。')
    expect(within(evidence!).queryByRole('link')).toBeNull()
    expect(screen.getByRole('link', { name: '推論の結果を開く' })).toBeInTheDocument()
  })

  it('線を直すと, 測った結果を出したまま答えだけを求め直す', async () => {
    const { reply, answer } = later()
    const { asked } = await open([measuringOf()], [[200, measuredOf()], reply])
    await headline()
    write('線', '0.3')
    expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
    expect(screen.getByRole('table')).toBeInTheDocument()
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked()[1]).toEqual({ kind: 'usable', line: 0.3, margin: null, reuse: true })
    const draft = { ...measuredOf().draft, answer: '線に届いていません。', verdict: 'bad' as const }
    const ground = '前のモデルと同じ行で測った結果が「使えない」'
    answer([200, measuredOf({ draft, verdicts: ['bad'], ground })])
    await waitFor(() => expect(radio('使えない')).toBeChecked())
    expect(box('分かったこと')).toHaveValue('線に届いていません。')
    expect(radio('使ってよい')).toHaveAccessibleDescription(
      '前のモデルと同じ行で測った結果が「使えない」なので、「使えない」だけを選べます。',
    )
    expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
  })

  it('まだ言い切れなければ, 理由と足りないものを出し, 確定させない', async () => {
    const next = '測る件数を増やすと、はっきりすることがあります。'
    const undecided = { reason: 'まだ言い切れません。', next, path: null }
    const draft = { ...measuredOf().draft, verdict: null }
    const reply = measuredOf({ verdicts: [], undecided, draft })
    const { asked } = await open([measuringOf()], [[200, reply]])
    await headline()
    expect(screen.getByText(`まだ言い切れません。${next}`)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
    // 推論の結果はあるので, 推論の段階へは戻さない
    expect(screen.queryByRole('link', { name: '推論の段階を開く' })).toBeNull()
    expect(
      screen.getByText('まだ答えを確定できません。足りないものは、上の「答え」に書いています。'),
    ).toBeInTheDocument()
    press('「どうなっているか」に替える')
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked()[1]).toMatchObject({ kind: 'describe', line: null })
    await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
  })

  it('確定した後に良くなったモデルで言い切れなくても, 問い方を替えて確定し, そのモデルと線を引き継げる', async () => {
    const kept = conclusionOf({ answer: '線に届いていません。', verdict: 'bad' })
    const settled = secondOf({
      problem: { id: PROBLEM, name: '需要', missing: false },
      conclusions: [kept],
    })
    const theme = themeOf({ evaluations: [takenOf()], questions: [firstOf(), settled] })
    const undecided = { reason: 'まだ言い切れません。', next: '', path: null }
    const draft = { ...measuredOf().draft, verdict: null }
    const unsure = measuredOf({ verdicts: [], undecided, draft })
    const gap = '前のモデルより、誤差が 0.08 小さくなりました。'
    const told = measuredOf({ undecided: null, draft: { ...draft, answer: gap } })
    const { asked, confirmed } = await open(
      [measuringOf({ theme, renewed: true })],
      [
        [200, unsure],
        [200, told],
        [200, unsure],
        [200, told],
      ],
    )
    await headline()
    expect(screen.queryByRole('group', { name: '問い方' })).toBeNull()
    expect(screen.queryByRole('region', { name: '次の問いに引き継ぐモデル' })).toBeNull()
    press('「どうなっているか」に替える')
    await waitFor(() => expect(box('分かったこと')).toHaveValue(gap))
    expect(asked()[1]).toMatchObject({ kind: 'describe', line: null })
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('答えを見直して')
    // 替えた後も, 前の問い方には戻せる. 答えの形が変わる, ほかの問い方は選べない
    const kinds = () => within(screen.getByRole('group', { name: '問い方' }))
    await waitFor(() => expect(kinds().getByRole('radio', { checked: true })).toHaveFocus())
    expect(kinds().queryByRole('radio', { name: 'どれにするか' })).toBeNull()
    fireEvent.click(kinds().getByRole('radio', { name: '使ってよいか' }))
    await screen.findByText('まだ答えを確定できません。')
    press('「どうなっているか」に替える')
    await waitFor(() => expect(box('分かったこと')).toHaveValue(gap))

    const carry = within(screen.getByRole('region', { name: '次の問いに引き継ぐモデル' }))
    expect(carry.getByRole('radio', { name: '新しいモデル' })).toBeChecked()
    write('次の問い', '写真を増やすと線に届くか')
    press('確定して次の問いへ進む')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({
      question: { kind: 'describe', line: 0.5 },
      conclusion: { answer: gap, verdict: null, carries: 'new' },
      next_question: { text: '写真を増やすと線に届くか', kind: 'usable', line: 0.5 },
    })
  })

  it('「どれにするか」では, 気にしない差の範囲を添えて答えを求め, 次の問いにも引き継ぐ', async () => {
    const { asked, confirmed } = await open([measuringOf()], [[200, measuredOf()]])
    await headline()
    expect(screen.queryByRole('textbox', { name: '気にしない差の範囲' })).toBeNull()
    fireEvent.click(radio('どれにするか'))
    expect(box('比べるもの')).toHaveValue('新しいモデル\n前のモデル')
    write('気にしない差の範囲', '-1')
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked()[1]).toEqual({ kind: 'choose', line: null, margin: null, reuse: true })
    await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
    press('確定する')
    expect(await screen.findByTestId('field-error')).toHaveTextContent(
      '範囲は 0 以上の数で書いてください。',
    )
    write('気にしない差の範囲', '0.01')
    write('次の問い', '天気も足すとどちらが良いか')
    fireEvent.click(screen.getAllByRole('radio', { name: 'どれにするか' })[1]!)
    fireEvent.change(screen.getAllByRole('textbox', { name: '比べるもの' })[1]!, {
      target: { value: '天気あり\n天気なし' },
    })
    await waitFor(() => expect(asked()).toHaveLength(3))
    expect(asked()[2]).toMatchObject({ margin: 0.01 })
    const button = () => screen.getByRole('button', { name: '確定して次の問いへ進む' })
    await waitFor(() => expect(button()).toBeEnabled())
    fireEvent.click(button())
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({
      question: { kind: 'choose', margin: 0.01 },
      conclusion: { verdict: null },
      next_question: { kind: 'choose', margin: 0.01 },
    })
  })

  it('確定するときに測った結果が替わっていたら, 知らせて新しい結果を出し, 書いた文は残す', async () => {
    const report = { ...measuredOf().report!, headline: '前のモデルと差がありません。' }
    const [rows, ...rest] = measuredOf().draft.evidence
    const evidence = [{ ...rows!, text: '前のモデルと差がありません。' }, ...rest]
    const draft = { ...measuredOf().draft, evidence }
    const { asked, confirmed } = await open(
      [measuringOf()],
      [
        [200, measuredOf()],
        [200, measuredOf({ measurement: 'm2', report, draft })],
      ],
      [[409, { detail: '測った結果が変わりました。' }], done],
    )
    await headline()
    write('分かったこと', '自分で書いた答え')
    press('確定する')
    expect(await screen.findByText('評価用の行で測った結果が変わりました。')).toBeInTheDocument()
    expect(await screen.findAllByText('前のモデルと差がありません。')).not.toHaveLength(0)
    expect(box('分かったこと')).toHaveValue('自分で書いた答え')
    // 確かめ直すときも, 読み直した画面でも, 覚えている結果ではなく測ってもらう
    expect(asked().map((body) => body?.reuse)).toEqual([false, false, false])
    press('書いた文を使う')
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(2))
    expect(confirmed()[1]).toMatchObject({
      measurement: 'm2',
      conclusion: {
        answer: '自分で書いた答え',
        evidence: [{ text: '前のモデルと差がありません。' }, {}, {}],
      },
    })
  })

  it('確定するときに測れなくなったか, 測れるようになっていたら, 起きたとおりに知らせる', async () => {
    const { draft } = sourceOf()
    const lost = measuredOf({
      measurement: null,
      name: null,
      report: null,
      reason: '無い。',
      draft,
    })
    const cases = [
      [
        measuredOf(),
        lost,
        '評価用の行で測れなくなりました。',
        '測れていたときの下書きを見て書いた文が残っています。',
      ],
      [
        lost,
        measuredOf(),
        '評価用の行で測れるようになりました。',
        '測れる前の下書きを見て書いた文が残っています。',
      ],
    ] as const
    for (const [before, after, text, when] of cases) {
      await open(
        [measuringOf()],
        [
          [200, before],
          [200, after],
        ],
        [[409, { detail: '確かめられませんでした。' }], done],
      )
      await waitFor(() => expect(box('分かったこと')).toHaveValue(before.draft.answer))
      write('分かったこと', '自分で書いた答え')
      press('確定する')
      await waitFor(() => expect(screen.getAllByText(text)).toHaveLength(2))
      expect(screen.getByText(new RegExp(`^${when}`))).toBeInTheDocument()
      expect(screen.queryByText('評価用の行で測った結果が変わりました。')).toBeNull()
      cleanup()
      localStorage.clear()
    }
  })

  it('確定するときだけ確かめられなかったときは, 断られた訳をそのまま出し, もう一度確定できる', async () => {
    const detail = '評価用の行で測った結果が今も同じかを、確かめられませんでした。'
    const { confirmed } = await open(
      [measuringOf()],
      [[200, measuredOf()]],
      [[409, { detail }], done],
    )
    await headline()
    press('確定する')
    expect(await screen.findByText(detail)).toBeInTheDocument()
    expect(screen.queryByText('この画面を開いた後に、変わった所があります。')).toBeNull()
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(2))
    expect(confirmed()[1]).toMatchObject({ measurement: 'm1' })
  })

  it('限界だけを書き足して線を直し, 新しい下書きに替えても, 書いた限界は残る', async () => {
    const limits = ['評価に使う行が少ないので、幅が広めです。']
    const answer = '線に届いていません。'
    const draft = { ...measuredOf().draft, answer, verdict: 'bad' as const, limits }
    const { confirmed } = await open(
      [measuringOf()],
      [
        [200, measuredOf()],
        [200, measuredOf({ draft, verdicts: ['bad'] })],
      ],
    )
    await headline()
    press('限界を足す')
    write('限界 3', '夜は確かめていない。')
    write('線', '0.3')
    await waitFor(() => expect(radio('使えない')).toBeChecked())
    expect(
      screen.getByText('自分で書いた限界は、新しい下書きに替えても残ります。'),
    ).toBeInTheDocument()
    press('新しい下書きに替える')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(box('分かったこと')).toHaveValue(answer)
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({
      conclusion: { answer, limits: [...limits, '夜は確かめていない。'] },
    })
  })

  it('下書きに書き足してから線を直すと, 書き足した文を使うかを選ぶまで確定させない', async () => {
    const draft = { ...measuredOf().draft, answer: '線に届いていません。', verdict: 'bad' as const }
    for (const [name, answer] of [
      ['書いた文を使う', '使ってよい線に届いています。店長も納得。'],
      ['新しい下書きに替える', '線に届いていません。'],
    ] as const) {
      const { confirmed } = await open(
        [measuringOf()],
        [
          [200, measuredOf()],
          [200, measuredOf({ draft, verdicts: ['bad'] })],
        ],
      )
      await headline()
      write('分かったこと', '使ってよい線に届いています。店長も納得。')
      write('線', '0.3')
      await waitFor(() => expect(radio('使えない')).toBeChecked())
      expect(screen.getByRole('alert')).toHaveTextContent(
        '測った結果から言えることが変わりました。変わる前の下書きを見て書いた文が残っています。',
      )
      expect(screen.queryByText(/^自分で書いた限界は、/)).toBeNull()
      press('確定する')
      expect(await screen.findByTestId('field-error')).toBeInTheDocument()
      expect(confirmed()).toHaveLength(0)
      press(name)
      expect(box('分かったこと')).toHaveValue(answer)
      press('確定する')
      await waitFor(() => expect(confirmed()).toHaveLength(1))
      expect(confirmed()[0]).toMatchObject({ conclusion: { answer, verdict: 'bad' } })
      cleanup()
      localStorage.clear()
    }
  })
})

it('線の欄と差の範囲の欄は, 測る項目を比較の表と同じ名前で出す', async () => {
  const theme = measuringOf().theme!
  const evaluations = [takenOf({ metric: { name: 'mae', better: 'lower' } })]
  await open([measuringOf({ theme: { ...theme, evaluations } })], [[200, measuredOf()]])
  await headline()
  const line = await screen.findByText('MAE')
  expect(line.parentElement).toHaveTextContent('MAEが以下なら使ってよい')
  fireEvent.click(radio('どれにするか'))
  expect(screen.getByText(/MAE の差で書いてください。/)).toBeInTheDocument()
})

describe('答えを確定した後に見直すとき', () => {
  const past = conclusionOf({
    answer: '使ってよい線に届いています。前のモデルより良い。店長も納得。',
    verdict: 'good',
    evidence: [
      {
        kind: 'measurement',
        id: 'm0',
        problem: { id: PROBLEM, name: '需要', missing: false },
        text: '前に測った数。',
      },
    ],
    limits: [
      '夜は確かめていない。',
      '評価に使う行が少ないので、幅が広めです。',
      '休日は確かめていない。',
    ],
  })
  const asked = secondOf({
    problem: { id: PROBLEM, name: '需要', missing: false },
    conclusions: [past],
    marks: [{ target: 'question', id: SECOND }],
  })
  const reviewing = () =>
    measuringOf({ theme: themeOf({ questions: [firstOf({ problem: null }), asked] }) })
  const day = '前の答え（2026-12-01 に確定）は'

  it('測った結果が変わっていれば, 下書きを作り直して前の答えを横に出し, 今測った根拠で確定する', async () => {
    const { reply, answer } = later()
    const { confirmed } = await open([reviewing()], [reply])
    // 測り終えるまでは, 前の答えを欄に入れない
    expect(box('分かったこと')).toHaveValue('')
    expect(screen.getByText(`${day}「${past.answer}」です。`)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '前の答えの限界も足す' })).toBeNull()

    answer([200, measuredOf()])
    await headline()
    expect(box('分かったこと')).toHaveValue('使ってよい線に届いています。')
    expect(
      screen.getByText(
        `測った結果から言えることが、前に確定したときから変わったので、下書きを作り直しました。${day}「${past.answer}」です。`,
      ),
    ).toBeInTheDocument()
    // 前の答えに書き足した限界も, 黙って消さない
    const missing = () => screen.getByText('夜は確かめていない。').closest('ul')!.children
    expect(missing()).toHaveLength(1)
    // 比較の注意は, 消しても前の答えの限界としては重ねて出さない
    const note = '評価に使う行が少ないので、幅が広めです。'
    write('限界 1', '')
    expect(screen.getByRole('button', { name: 'この注意を限界に足す' })).toBeInTheDocument()
    expect(missing()).toHaveLength(1)
    write('限界 1', note)
    press('前の答えの限界も足す')
    expect(box('限界 3')).toHaveValue('夜は確かめていない。')
    expect(screen.queryByRole('button', { name: '前の答えの限界も足す' })).toBeNull()

    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({
      measurement: 'm1',
      conclusion: {
        answer: '使ってよい線に届いています。',
        evidence: [
          { kind: 'measurement', id: 'm1', text: rowsText },
          { kind: 'result' },
          { kind: 'experiment' },
        ],
        limits: [...measuredOf().draft.limits, '夜は確かめていない。'],
      },
    })
  })

  it('測った数も言えることも同じなら, 前の答えを欄に入れ, 根拠の番号だけを今のものにする', async () => {
    const { confirmed } = await open([reviewing()], [[200, measuredOf({ keeps: true })]])
    await headline()
    expect(box('分かったこと')).toHaveValue(past.answer)
    expect(screen.queryByText(new RegExp(day))).toBeNull()
    expect(screen.queryByRole('button', { name: '前の答えの限界も足す' })).toBeNull()
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({
      conclusion: {
        answer: past.answer,
        evidence: [{ kind: 'measurement', id: 'm1', text: rowsText }],
        limits: past.limits,
      },
    })
  })

  it('書いた文が残っている間は, 下書きを作り直したとは言わない', async () => {
    const draft = { ...measuredOf().draft, answer: '線に届いていません。', verdict: 'bad' as const }
    const last = `${day}「${past.answer}」です。`
    const cases: [source: Partial<AnswerSource>, name: string | null, both: [string, string]][] = [
      [
        {},
        '評価用の行で測った結果',
        [
          '測った結果から言えることが、前に確定したときから変わりました。',
          '測った結果から言えることが、前に確定したときから変わったので、下書きを作り直しました。',
        ],
      ],
      [
        {},
        null,
        [
          '前に測った結果が今も正しいかを確かめられません。',
          '前に測った結果が今も正しいかを確かめられないので、下書きを作り直しました。',
        ],
      ],
      [
        { renewed: true },
        '評価用の行で測った結果',
        [
          '前に確定した後に、新しい推論の結果が出ました。',
          '新しい推論の結果から、下書きを作り直しました。',
        ],
      ],
    ]
    for (const [changed, name, [kept, remade]] of cases)
      for (const [choice, reason] of [
        ['書いた文を使う', kept],
        ['新しい下書きに替える', remade],
      ] as const) {
        await open(
          [{ ...reviewing(), ...changed }],
          [
            [200, measuredOf()],
            [200, measuredOf({ draft, name, verdicts: ['bad'] })],
          ],
        )
        await headline()
        write('分かったこと', '使ってよい線に届いています。店長も納得。')
        write('線', '0.3')
        await waitFor(() => expect(radio('使えない')).toBeChecked())
        // 知らせが変わったことを伝えているので, 前の答えだけを出す
        expect(screen.getByRole('alert')).toBeInTheDocument()
        expect(screen.getByText(last)).toBeInTheDocument()
        press(choice)
        expect(screen.queryByRole('alert')).toBeNull()
        expect(screen.getByText(`${reason}${last}`)).toBeInTheDocument()
        cleanup()
        localStorage.clear()
      }
  })
})

it('前に測らずに確定した答えを見直すときは, 変わったとは言わず, 測れたことを伝える', async () => {
  const past = conclusionOf({ answer: '使えそう。' })
  const asked = secondOf({
    problem: { id: PROBLEM, name: '需要', missing: false },
    conclusions: [past],
  })
  const theme = themeOf({ questions: [firstOf({ problem: null }), asked] })
  await open([measuringOf({ theme })], [[200, measuredOf()]])
  await headline()
  const last = '前の答え（2026-12-01 に確定）は「使えそう。」です。'
  const made = '前に確定したときは測れていなかった評価用の行で測れたので、下書きを作り直しました。'
  expect(screen.getByText(`${made}${last}`)).toBeInTheDocument()
  write('分かったこと', '線に届く。')
  const kept = '前に確定したときは測れていなかった評価用の行で、今は測れています。'
  expect(screen.getByText(`${kept}${last}`)).toBeInTheDocument()
})

describe('前のモデルと同じ行で測れないとき', () => {
  /** 測れなかったときの返事 (答えは推論の結果の判定で決める) */
  const failed = (reason: string) => {
    const { draft, verdicts, undecided, ground, needs_line, cautions } = sourceOf()
    const parts = { draft, verdicts, undecided, ground, needs_line, cautions }
    return measuredOf({ measurement: null, name: null, report: null, reason, ...parts })
  }

  it('理由を出し, 推論の結果の判定から答えを決めて先へ進める', async () => {
    const reason = '評価に使う行に、列「問い合わせの回数」がありません。'
    const { asked, confirmed } = await open([measuringOf()], [[200, failed(reason)]])
    expect(await screen.findByText(reason)).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
    const decide = '答えは、推論の結果の判定から決めてください。'
    expect(screen.getByText(decide)).toBeInTheDocument()
    expect(screen.getByText(/^推論の結果から下書きを入れました。/)).toBeInTheDocument()
    expect(box('分かったこと')).toHaveValue(sourceOf().draft.answer)
    expect(radio('条件付き')).toBeChecked()

    // もう一度測っても測れなければ, そのまま確定する
    press('もう一度測る')
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked().map((body) => body?.reuse)).toEqual([false, false])
    await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({ measurement: null, conclusion: { verdict: 'unclear' } })
  })

  it('評価用の行を多く学習に使っていたら, 除いたデータに替えて学習し直しに行ける', async () => {
    const reason = '評価用の行を除いたデータに替えて学習し直すと、比べられます。'
    const held = {
      rows: 360,
      total: 360,
      others: 0,
      rest_rows: 2040,
      columns: [],
      reason: null,
      unit: '行',
    }
    const taking = `/problems/${PROBLEM}/evaluation-rows`
    const refused: Answer = [502, { detail: '替えられませんでした。' }]
    const { onOpenProblem } = await open(
      [measuringOf()],
      [[200, { ...failed(reason), separable: true }]],
      [done],
      { [`POST ${taking}`]: [refused, [200, held]] },
    )
    expect(await screen.findByText(reason)).toBeInTheDocument()
    // 学習し直すまでは, 測り直しても同じ理由になる
    expect(screen.queryByRole('button', { name: 'もう一度測る' })).toBeNull()

    press('評価用の行を除いたデータに替える')
    expect(await screen.findByText('替えられませんでした。')).toBeInTheDocument()
    press('評価用の行を除いたデータに替える')
    expect(
      await screen.findByText(
        /^評価用の 360 行を除いた 2,040 行に替えました。学習し直すと、評価用の行で測れます。/,
      ),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: '問題のページを開く' }))
    expect(onOpenProblem).toHaveBeenCalledTimes(1)
  })

  it('除いた後も評価用の行が残っていれば, 学習し直せば測れるとは出さず, 理由を出す', async () => {
    const reason = '列「calls」の値を、評価用の行に入れられません。'
    const unsure = '評価「客数」に使う行を見分けられません。'
    const held = { rows: 75, total: 175, others: 0, rest_rows: 325, columns: ['calls'] }
    for (const [unit, changed, text] of [
      [
        '行',
        { reason, unsure },
        `このまま学習しても、評価用の行では正しく測れません。${reason}${unsure}`,
      ],
      ['件', { reason: null, unsure }, `学習し直すと、評価用のデータで測れます。${unsure}`],
    ] as const) {
      await open(
        [measuringOf({ unit })],
        [[200, { ...failed('測れません。'), separable: true }]],
        [done],
        { [`POST /problems/${PROBLEM}/evaluation-rows`]: [[200, { ...held, ...changed, unit }]] },
      )
      const take = unit === '行' ? '評価用の行を除いたデータ' : '評価用のデータを除いたフォルダ'
      fireEvent.click(await screen.findByRole('button', { name: `${take}に替える` }))
      expect(await screen.findByText(/^評価用の 75 /)).toHaveTextContent(
        `評価用の 75 ${unit}を除いた 325 ${unit}に替えました。${text}問題のページを開く`,
      )
      cleanup()
    }
  })

  it('値の変わった評価用の行を学習に使っていて言い切れないときも, 測った結果の下から除ける', async () => {
    await open([measuringOf()], [[200, measuredOf({ separable: true })]])
    expect(await headline()).toHaveTextContent(measuredOf().report!.headline)
    expect(
      screen.getByRole('button', { name: '評価用の行を除いたデータに替える' }),
    ).toBeInTheDocument()
  })

  it('「どれにするか」では, 推論の結果の判定から決めるようには勧めない', async () => {
    const reason = '推論パッケージのファイルが、消えたか壊れています。'
    const undecided = { reason: '比べられていません。', next: '', path: null }
    const stuck = { ...failed(reason), verdicts: [], undecided }
    const { asked } = await open(
      [measuringOf()],
      [
        [200, failed(reason)],
        [200, stuck],
      ],
    )
    expect(await screen.findByText(reason)).toBeInTheDocument()
    fireEvent.click(radio('どれにするか'))
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(await screen.findByText('比べられていません。')).toBeInTheDocument()
    expect(screen.queryByText('答えは、推論の結果の判定から決めてください。')).toBeNull()
    expect(screen.getByRole('button', { name: 'もう一度測る' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
  })

  it('返事を受け取れなければ, 書いた文を残したまま, もう一度測ってもらう', async () => {
    const { asked } = await open(
      [measuringOf()],
      [
        [502, { detail: '推論の段階から返事がありません。' }],
        [200, measuredOf()],
      ],
    )
    expect(await screen.findByText('推論の段階から返事がありません。')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
    expect(screen.getByText(/^前のモデルとの比較を受け取れていないので、/)).toBeInTheDocument()
    write('分かったこと', '自分で書いた答え')
    press('もう一度測る')
    await headline()
    expect(asked()).toHaveLength(2)
    expect(box('分かったこと')).toHaveValue('自分で書いた答え')
    expect(readDraft(PROBLEM).touched).toEqual({ answer: '自分で書いた答え' })
  })

  it('前のモデルだけを測れなかったときは, 次にすることを見出しと分けて出す', async () => {
    const [title, detail] = ['前のモデルとは比べられませんでした。', '推論し直してください。']
    const report = { ...measuredOf().report!, headline: title, detail, compared: false }
    const name = '評価用の行で測った結果'
    const { reply, answer } = later()
    const { asked } = await open(
      [measuringOf()],
      [[200, measuredOf({ name, report, measurement: 'm0' })], reply],
    )
    expect(await headline()).toHaveTextContent(new RegExp(`^${title}$`))
    expect(screen.getByText(/から下書きを入れました。/)).toHaveTextContent(
      new RegExp(`^${name}から`),
    )
    expect(screen.getByText(detail)).toBeInTheDocument()

    // ファイルを元に戻した後に, ここで測り直せる
    press('もう一度測る')
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked()[1]).toMatchObject({ reuse: false })
    expect(screen.getByRole('button', { name: '測っています。' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
    answer([200, measuredOf()])
    await waitFor(() => expect(screen.queryByText(detail)).toBeNull())
    expect(screen.queryByRole('button', { name: 'もう一度測る' })).toBeNull()
    expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
  })

  it('同じ行を取り分けられなかった問いでは, 測らずにその理由を出す', async () => {
    const unmatched = '段に分けた問題では、評価に使う行を取り分けられません。'
    const { asked } = await open([sourceOf({ unmatched })], [])
    expect(
      screen.getByText(`前のモデルと同じ行では比べられません。${unmatched}`),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
    expect(asked()).toHaveLength(0)
  })

  it('足し直せば取り分けられるときは, 次にすることと, 前の問いから足す入口を出す', async () => {
    const unmatched = '評価に使う行を取り分けられませんでした。'
    const again = '前の問いから、今と違う文で次の問いを足し直すと、もう一度取り分けます。'
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, ...NO_OTHERS }
    const passed = { evaluation_digest: null, ...rows, reason: unmatched, again }
    const theme = themeOf({ questions: [firstOf(), secondOf({ passed })] })
    const { onOpenAnswer } = await open([sourceOf({ theme, question: SECOND, unmatched })], [])
    expect(screen.getByText(again)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: '1 つ目の問いから、次の問いを足す' }))
    expect(onOpenAnswer).toHaveBeenCalledWith(PROBLEM)
  })

  it('測れない初めての問いでは, 測った結果の所を出さない', async () => {
    const { asked } = await open([sourceOf()], [])
    for (const name of ['前のモデルとの比較', '測った結果'])
      expect(screen.queryByRole('heading', { name })).toBeNull()
    expect(asked()).toHaveLength(0)
  })
})

describe('前のモデルが無い 1 つ目の問いを測るとき', () => {
  const lateLine = '使ってよい線は、測った結果を見てから決めました。'
  const evaluation = { metric: { name: '誤差', better: 'lower' } }

  it('学習に使っていない行で測った数を出し, 前のモデルの話をしない', async () => {
    const { reply, answer } = later()
    const { asked, confirmed } = await open([startingOf()], [reply])
    expect(screen.getByRole('heading', { name: '測った結果' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(
      'モデルが学習に使っていない行を取り分けて、測っています。データが大きいと、1 分ほどかかります。終わるまで、ほかの欄を書いて待てます。',
    )
    expect(screen.getByText('測り終えると、確定できます。')).toBeInTheDocument()
    expect(screen.getByText(/評価用の行で測り終えたら、下書きを入れます。/)).toBeInTheDocument()
    write('線', '0.4')
    await waitFor(() => expect(asked()).toHaveLength(1))
    expect(asked()[0]).toMatchObject({ kind: 'usable', reuse: false, evaluation })
    answer([200, aloneOf()])
    expect(await headline()).toHaveTextContent('誤差は 0.320（0.290〜0.350）です。')
    expect(screen.getByText('モデルが学習に使っていない 598 行で測りました。')).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/前のモデル|新しいモデル/)
    // 結果を見る前に決めた線なので, 注意は要らない
    expect(screen.queryByDisplayValue(lateLine)).toBeNull()
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({
      evaluation,
      measurement: 'm1',
      question: { line: 0.4 },
      conclusion: { verdict: 'good', limits: ['休日は確かめていない。'] },
    })
  })

  it('線を直すと測り直さずに答えが変わり, 結果を見て決めた線だと限界に残す', async () => {
    const short = aloneOf({ verdicts: ['bad'], ground: '評価用の行で測った結果が「使えない」' })
    const bad = { ...short, draft: { ...short.draft, answer: '届いていません。', verdict: 'bad' } }
    const { asked, confirmed } = await open(
      [startingOf()],
      [
        [200, aloneOf()],
        [200, bad],
      ],
    )
    await headline()
    expect(radio('使ってよい')).toBeChecked()
    write('線', '0.1')
    await waitFor(() => expect(radio('使えない')).toBeChecked())
    expect(asked()[1]).toMatchObject({ line: 0.1, reuse: true, evaluation })
    expect(box('分かったこと')).toHaveValue('届いていません。')
    expect(box('限界 2')).toHaveValue(lateLine)
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    const limits = ['休日は確かめていない。', lateLine]
    expect(confirmed()[0]).toMatchObject({ conclusion: { verdict: 'bad', limits } })
  })

  it('測る項目を替えると, その項目での結果を求め直す', async () => {
    const other = aloneOf({ measurement: 'm2' })
    const report = { ...other.report!, headline: '当たった割合は 0.900 です。' }
    const { asked } = await open(
      [startingOf()],
      [
        [200, aloneOf()],
        [200, { ...other, report }],
      ],
    )
    await headline()
    const field = screen.getByRole('combobox', { name: '測る項目' })
    fireEvent.change(field, { target: { value: '当たった割合' } })
    await waitFor(async () => expect(await headline()).toHaveTextContent(report.headline))
    const metric = { name: '当たった割合', better: 'higher' }
    expect(asked()[1]).toMatchObject({ evaluation: { metric } })
  })

  describe('画像を塗り分ける課題で, 測るクラスを名前で選ぶ', () => {
    const classes = [
      { value: '1', name: 'きず' },
      { value: '2', name: '2' },
    ]
    const painted = (listed = classes) => {
      const source = startingOf({
        metrics: [
          { name: 'iou', better: 'higher', label: 'IoU（重なり）', note: null, classes: listed },
        ],
      })
      const metric = { name: 'iou', better: 'higher' as const, positive: listed[0]! }
      const { draft } = source
      return { ...source, draft: { ...draft, evaluation: { ...draft.evaluation, metric } } }
    }

    it('選んだクラスで測り直して確定し, 結果を見て決めた線だと限界に残す', async () => {
      const { asked, confirmed } = await open(
        [painted()],
        [
          [200, aloneOf()],
          [200, aloneOf({ measurement: 'm2' })],
          [200, aloneOf({ measurement: 'm2' })],
        ],
      )
      await headline()
      const field = screen.getByRole('combobox', { name: '測るクラス' })
      const names = within(field).getAllByRole('option')
      expect(names.map((item) => item.textContent)).toEqual(['きず', '領域の値 2'])
      expect(screen.getByRole('group', { name: '使ってよいと言える線' })).toHaveTextContent(
        /^使ってよいと言える線「きず」の/,
      )
      fireEvent.change(field, { target: { value: '2' } })
      await waitFor(() => expect(asked()).toHaveLength(2))
      const metric = { name: 'iou', better: 'higher', positive: classes[1] }
      expect(asked()[1]).toMatchObject({ evaluation: { metric }, reuse: true })
      write('線', '0.4')
      await waitFor(() => expect(asked()).toHaveLength(3))
      await waitFor(() => expect(screen.getByDisplayValue(lateLine)).toBeInTheDocument())
      press('確定する')
      await waitFor(() => expect(confirmed()).toHaveLength(1))
      expect(confirmed()[0]).toMatchObject({ evaluation: { metric } })
    })

    it('クラスが 1 つなら選ばせず, ほかの項目に替えたらクラスを送らない', async () => {
      const { asked } = await open(
        [painted(classes.slice(0, 1))],
        [
          [200, aloneOf()],
          [200, aloneOf()],
        ],
      )
      await headline()
      expect(screen.queryByRole('combobox', { name: '測るクラス' })).toBeNull()
      expect(asked()[0]).toMatchObject({ evaluation: { metric: { positive: classes[0] } } })
      const field = screen.getByRole('combobox', { name: '測る項目' })
      fireEvent.change(field, { target: { value: '' } })
      write('測る項目の名前', '見落とし')
      await waitFor(() => expect(asked()).toHaveLength(2))
      const { evaluation: sent } = asked()[1] as { evaluation: { metric: object } }
      expect(sent.metric).toEqual({ name: '見落とし', better: 'higher' })
    })

    it('テーマに付いた後は, 決めたクラスの名前を出し, 選び直させない', async () => {
      const metric = { name: 'iou', better: 'higher' as const, positive: classes[0]! }
      const theme = themeOf({ evaluations: [takenOf({ metric })] })
      await open([measuringOf({ theme })], [[200, measuredOf()]])
      await headline()
      expect(screen.queryByRole('combobox', { name: '測るクラス' })).toBeNull()
      const line = screen.getByRole('group', { name: '使ってよいと言える線' })
      expect(line).toHaveTextContent(/「きず」の IoU/)
    })
  })

  it('測れなければ理由を出し, 推論の結果の判定で「どれにするか」にも答えられる', async () => {
    const { draft, verdicts, ground } = sourceOf()
    const reason = '評価用の行を取り分けられませんでした。'
    const failed = aloneOf({
      measurement: null,
      name: null,
      reason,
      report: null,
      draft,
      verdicts,
      ground,
      needs_line: true,
    })
    const { asked } = await open([startingOf()], [[200, failed]])
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('評価用の行では測れませんでした。')
    expect(alert).toHaveTextContent(reason)
    expect(alert).toHaveTextContent('答えは、推論の結果の判定から決めてください。')
    fireEvent.click(radio('どれにするか'))
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(screen.getByRole('alert')).toHaveTextContent(
      '答えは、推論の結果の判定から決めてください。',
    )
    // 比べる前のモデルが無いので, 気にしない差の範囲は聞かない
    expect(screen.queryByRole('textbox', { name: '気にしない差の範囲' })).toBeNull()
  })

  it('確かめていない線で「使ってよい」と答えるときは, そのことを限界に残す', async () => {
    const { draft } = sourceOf()
    await open([sourceOf({ draft: { ...draft, verdict: 'good' } })], [])
    write('線', '0.4')
    expect(box('限界 2')).toHaveValue(
      '使ってよい線に届いているかは、評価用の行では確かめていません。',
    )
  })
})

describe('測る項目', () => {
  const metrics: AnswerSource['metrics'] = [
    { name: 'accuracy', better: 'higher', label: 'accuracy（当たった割合）', note: null },
    { name: 'loss', better: 'lower', label: 'loss（学習の誤差）', note: '読みにくい数です。' },
  ]

  /** 測る項目の選択肢のある, 初めての答えの元の値 */
  const choosing = () => {
    const source = sourceOf({ metrics })
    const metric = { name: 'accuracy', better: 'higher' as const }
    const evaluation = { ...source.draft.evaluation, metric }
    return { ...source, draft: { ...source.draft, evaluation } }
  }

  it('自動で測れる項目から選び, 選ぶと良い向きも決まる', async () => {
    const { confirmed } = await open([choosing()], [])
    const field = screen.getByRole('combobox', { name: '測る項目' })
    expect(field).toHaveValue('accuracy')
    expect(screen.queryByRole('combobox', { name: '線の向き' })).toBeNull()
    expect(screen.getByText('以上')).toBeInTheDocument()
    fireEvent.change(field, { target: { value: 'loss' } })
    expect(screen.getByText('以下')).toBeInTheDocument()
    expect(screen.getByText('読みにくい数です。')).toBeInTheDocument()
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    const metric = { name: 'loss', better: 'lower' }
    expect(confirmed()[0]).toMatchObject({ evaluation: { metric } })
  })

  it('ほかの項目も書け, 線に届いたかも次の問いとの差も確かめられないことを添える', async () => {
    const { confirmed } = await open([choosing()], [])
    const field = screen.getByRole('combobox', { name: '測る項目' })
    fireEvent.change(field, { target: { value: '' } })
    write('測る項目の名前', '苦情の件数')
    const note =
      '書いた項目は自動では測れないので、線に届いたかを確かめられません。次の問いで、前のモデルと同じ行で比べることもできません。'
    expect(screen.getByText(note)).toBeInTheDocument()
    const side = screen.getByRole('combobox', { name: '線の向き' })
    fireEvent.change(side, { target: { value: 'lower' } })
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    const metric = { name: '苦情の件数', better: 'lower' }
    expect(confirmed()[0]).toMatchObject({ evaluation: { metric } })
  })
})

describe('学習に使っていない新しい期間で測るとき', () => {
  const period = { period: true, rows: null }

  it('測っている間と待っている間は, 行ではなく期間で測ると伝える', async () => {
    const { reply, answer } = later()
    await open([measuringOf(period)], [reply])
    expect(screen.getByRole('status')).toHaveTextContent(
      '前のモデルと新しいモデルを、どちらも学習に使っていない新しい期間で測っています。終わるまで、ほかの欄を書いて待てます。',
    )
    expect(
      screen.getByText(/前のモデルと同じ期間で測り終えたら、下書きを入れます。/),
    ).toBeInTheDocument()
    answer([200, measuredOf()])
    await headline()
  })

  it('1 つ目の問いでも期間で測ると伝え, 前のモデルの話をしない', async () => {
    const { reply, answer } = later()
    await open([startingOf(period)], [reply])
    expect(screen.getByRole('status')).toHaveTextContent(
      'モデルを、学習に使っていない新しい期間で測っています。終わるまで、ほかの欄を書いて待てます。',
    )
    expect(screen.getByText(/新しい期間で測り終えたら、下書きを入れます。/)).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/前のモデル|新しいモデル|評価用の行/)
    write('分かったこと', '先に書いた答え')
    answer([200, aloneOf()])
    await headline()
    expect(screen.getByRole('alert')).toHaveTextContent('新しい期間で測り終えました。')
  })

  it('比べられない理由を直せる「どれにするか」では, 推論の結果の判定から決めるようには勧めない', async () => {
    const reason = '学習に使った行のうち、新しい側の 2 行が、この問題のデータに見つかりません。'
    const undecided = {
      reason: `前のモデルと同じ期間で比べられていません。${reason}`,
      next: '',
      path: null,
    }
    const parts = { measurement: null, name: null, report: null, reason, verdicts: [], undecided }
    const asked = secondOf({ kind: 'choose', compare: ['前のモデル', '新しいモデル'] })
    const theme = themeOf({ questions: [firstOf({ problem: null }), asked] })
    await open([measuringOf({ ...period, theme })], [[200, measuredOf(parts)]])
    const title = await screen.findByText('前のモデルと同じ期間で測れませんでした。')
    const alert = title.closest<HTMLElement>('[role="alert"]')!
    expect(alert).toHaveTextContent(reason)
    expect(alert).not.toHaveTextContent('推論の結果の判定から決めてください。')
  })

  it('何をしても比べられない問題の「どれにするか」は, 推論の結果の判定から決められる', async () => {
    const { draft, verdicts, ground } = sourceOf()
    const reason =
      '時刻の順に分けた問題で前のモデルと比べられるのは、先の期の数を予測する問題だけです。'
    const parts = { measurement: null, name: null, report: null, reason, draft, verdicts, ground }
    const asked = secondOf({ kind: 'choose', compare: ['前のモデル', '新しいモデル'] })
    const theme = themeOf({ questions: [firstOf({ problem: null }), asked] })
    await open([measuringOf({ ...period, theme })], [[200, measuredOf(parts)]])
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(`前のモデルと同じ期間で測れませんでした。${reason}`)
    expect(alert).toHaveTextContent('答えは、推論の結果の判定から決めてください。')
  })
})
