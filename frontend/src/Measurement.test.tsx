import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import { readDraft, type AnswerSource } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  PROBLEM,
  SECOND,
  THEME,
  firstOf,
  measuredOf,
  measuringOf,
  secondOf,
  sourceOf,
  themeOf,
} from './test/themes'

// 前のモデルと同じ行で測った結果から答えを決めるところ. 測っている間も書けることと, 書いた文を替えない
// ことと, 測れなくても先へ進めることを確かめる

const URL = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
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
) {
  const sent = stubStudio({
    [`GET ${URL}`]: sources.map((source): Answer => [200, source]),
    [`POST ${MEASURE}`]: measured,
    [`POST ${URL}`]: posts,
  })
  const onOpenTheme = vi.fn<(theme: string) => void>()
  const onOpenAnswer = vi.fn<(project: string) => void>()
  const never = vi.fn<() => void>()
  render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={never}
      onOpenProblem={never}
      onOpenTheme={onOpenTheme}
      onOpenAnswer={onOpenAnswer}
      onNext={never}
      onLeave={never}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  const asked = () => sent.filter((item) => item.path === MEASURE).map((item) => item.body)
  const confirmed = () => sent.filter((item) => item.path === URL).map((item) => item.body)
  return { asked, confirmed, onOpenTheme, onOpenAnswer }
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
    expect(asked()).toEqual([{ kind: 'usable', line: 0.5, margin: null, again: false }])

    answer([200, measuredOf()])
    await headline()
    expect(box('分かったこと')).toHaveValue('先に書いた答え')
    expect(box('限界 1')).toHaveValue('先に書いた限界')
    expect(radio('使ってよい')).toBeChecked()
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

  it('良くなったかの文と, 同じ行での値と幅と, 守る線と注意を出し, 下書きに入れる', async () => {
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
      '守る線「時間」は、測っていません。',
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
    expect(asked()[1]).toEqual({ kind: 'usable', line: 0.3, margin: null, again: false })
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
    const next = '測る件数を増やすと、はっきりします。'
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

  it('「どれにするか」では, 気にしない差の範囲を添えて答えを求め, 次の問いにも引き継ぐ', async () => {
    const { asked, confirmed } = await open([measuringOf()], [[200, measuredOf()]])
    await headline()
    expect(screen.queryByRole('textbox', { name: '気にしない差の範囲' })).toBeNull()
    fireEvent.click(radio('どれにするか'))
    expect(box('比べるもの')).toHaveValue('新しいモデル\n前のモデル')
    write('気にしない差の範囲', '-1')
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked()[1]).toEqual({ kind: 'choose', line: null, margin: null, again: false })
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
    const { confirmed } = await open(
      [measuringOf()],
      [
        [200, measuredOf()],
        [200, measuredOf({ measurement: 'm2', report })],
      ],
      [[409, { detail: '測った結果が変わりました。' }], done],
    )
    await headline()
    write('分かったこと', '自分で書いた答え')
    press('確定する')
    expect(await screen.findByText('評価用の行で測った結果が変わりました。')).toBeInTheDocument()
    expect(await screen.findByText('前のモデルと差がありません。')).toBeInTheDocument()
    expect(box('分かったこと')).toHaveValue('自分で書いた答え')
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(2))
    expect(confirmed()[1]).toMatchObject({ measurement: 'm2' })
  })
})

describe('前のモデルと同じ行で測れないとき', () => {
  /** 測れなかったときの返事 (答えは推論の結果の判定で決める) */
  const failed = (reason: string) => {
    const { draft, verdicts, undecided, ground, needs_line } = sourceOf()
    const parts = { draft, verdicts, undecided, ground, needs_line }
    return measuredOf({ measurement: null, name: null, report: null, reason, ...parts })
  }

  it('理由を出し, 推論の結果の判定から答えを決めて先へ進める', async () => {
    const reason = '評価に使う行に、列「問い合わせの回数」がありません。'
    const { asked, confirmed } = await open([measuringOf()], [[200, failed(reason)]])
    expect(await screen.findByText(reason)).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.getByText(/^推論の結果から下書きを入れました。/)).toBeInTheDocument()
    expect(box('分かったこと')).toHaveValue(sourceOf().draft.answer)
    expect(radio('条件付き')).toBeChecked()

    // もう一度測っても測れなければ, そのまま確定する
    press('もう一度測る')
    await waitFor(() => expect(asked()).toHaveLength(2))
    expect(asked().map((body) => body?.again)).toEqual([false, true])
    await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    expect(confirmed()[0]).toMatchObject({ measurement: null, conclusion: { verdict: 'unclear' } })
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
    const report = { ...measuredOf().report!, headline: title, detail }
    const name = '評価用の行で測った結果'
    await open([measuringOf()], [[200, measuredOf({ name, report })]])
    expect(await headline()).toHaveTextContent(new RegExp(`^${title}$`))
    expect(screen.getByText(/から下書きを入れました。/)).toHaveTextContent(
      new RegExp(`^${name}から`),
    )
    expect(screen.getByText(detail)).toBeInTheDocument()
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
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null }
    const passed = { evaluation_digest: null, ...rows, reason: unmatched, again }
    const theme = themeOf({ questions: [firstOf(), secondOf({ passed })] })
    const { onOpenAnswer } = await open([sourceOf({ theme, question: SECOND, unmatched })], [])
    expect(screen.getByText(again)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: '1 つ目の問いから、次の問いを足す' }))
    expect(onOpenAnswer).toHaveBeenCalledWith(PROBLEM)
  })

  it('比べる前のモデルが無い初めての問いでは, 比較の所を出さない', async () => {
    const { asked } = await open([sourceOf()], [])
    expect(screen.queryByRole('heading', { name: '前のモデルとの比較' })).toBeNull()
    expect(asked()).toHaveLength(0)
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

  it('ほかの項目も書け, 次の問いで前のモデルと比べられなくなることを添える', async () => {
    const { confirmed } = await open([choosing()], [])
    const field = screen.getByRole('combobox', { name: '測る項目' })
    fireEvent.change(field, { target: { value: '' } })
    write('測る項目の名前', '苦情の件数')
    const note =
      '書いた項目は自動では測れないので、次の問いで前のモデルと同じ行では比べられません。'
    expect(screen.getByText(note)).toBeInTheDocument()
    const side = screen.getByRole('combobox', { name: '線の向き' })
    fireEvent.change(side, { target: { value: 'lower' } })
    press('確定する')
    await waitFor(() => expect(confirmed()).toHaveLength(1))
    const metric = { name: '苦情の件数', better: 'lower' }
    expect(confirmed()[0]).toMatchObject({ evaluation: { metric } })
  })
})
