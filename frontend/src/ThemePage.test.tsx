import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { resetScreenNames } from './lib/names'
import { madeOf, type Theme } from './lib/themes'
import { ThemePage, type ThemeActions } from './ThemePage'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  NO_OTHERS,
  PROBLEM,
  SECOND,
  THEME,
  carriedOf,
  conclusionOf,
  evaluationOf,
  firstOf,
  openOf,
  secondOf,
  takenOf,
  themeOf,
} from './test/themes'

// テーマの画面. 答えを後から読めることと, 線や評価を直したときの見直しの知らせを確かめる

/** 塗りのボタンの印になる class (1 つの画面に 1 つ) */
const FILLED = 'bg-primary-bg'

/** ホームの一覧の 1 件 (2 つ目の問題. 問題の設定の段階の問いが残っている) */
const mark = (state: string, next: unknown = null) => ({ state, summary: '', back: null, next })
const listed = {
  id: NEXT_PROBLEM,
  name: '天気を足すと誤差が下がるか',
  updated_at: null,
  broken: false,
  parts: [],
  progress: {
    problem: mark('none', { label: '問いに答える', detail: '', path: null }),
    data: mark('blocked'),
    model: mark('blocked'),
    train: mark('blocked'),
    infer: mark('blocked'),
  },
  part_progress: [],
}

async function open(themes: Theme[], replies: Record<string, Answer[]> = {}) {
  const sent = stubStudio({
    [`GET /themes/${THEME}`]: themes.map((theme): Answer => [200, theme]),
    [`GET /problems?theme=${THEME}`]: [[200, { items: [listed] }]],
    ...replies,
  })
  const actions = {
    onOpenProblem: vi.fn<ThemeActions['onOpenProblem']>(),
    onOpenAnswer: vi.fn<ThemeActions['onOpenAnswer']>(),
    onOpenStage: vi.fn<ThemeActions['onOpenStage']>(),
    onMade: vi.fn<ThemeActions['onMade']>(),
    onLeave: vi.fn<ThemeActions['onLeave']>(),
  }
  render(<ThemePage id={THEME} {...actions} />)
  await screen.findByRole('heading', { level: 1 })
  return { sent, actions }
}

const cards = () => screen.getAllByTestId('theme-question')
const filled = () =>
  Array.from(document.querySelectorAll(`.${FILLED}`)).map((item) => item.textContent)

afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('問いと答えの並び', () => {
  it('答えた問いは答えと確定した日を, 途中の問いは次にすることを出す', async () => {
    const { actions } = await open([themeOf({ scope: '全店の発注' })])
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('売り切れを減らす')
    expect(screen.getByText('使う範囲: 全店の発注')).toBeInTheDocument()
    const [first, second] = cards()
    expect(first).toHaveTextContent('1 つ目の問い')
    expect(first).toHaveTextContent('線: 誤差 が 0.5 以下なら使ってよい')
    expect(first).toHaveTextContent('条件付き')
    expect(first).toHaveTextContent('2026-12-01 に確定')
    expect(first).toHaveTextContent('平日の発注には使える。')
    await waitFor(() =>
      expect(second).toHaveTextContent('次にすること 問題の設定の段階で、問いに答える'),
    )
    expect(second).toHaveTextContent('調べている途中です。')
    // 塗りのボタンは, 途中の問いを進める 1 つだけ
    expect(filled()).toEqual(['続きを進める'])
    fireEvent.click(within(second!).getByRole('link', { name: '続きを進める' }))
    expect(actions.onOpenProblem).toHaveBeenCalledWith(NEXT_PROBLEM)
    fireEvent.click(within(first!).getByRole('link', { name: '問題「需要」を開く' }))
    expect(actions.onOpenProblem).toHaveBeenLastCalledWith(PROBLEM)
    // 答えた問いは, 後からでも答え直せる
    fireEvent.click(within(first!).getByRole('link', { name: '答えを見直す' }))
    expect(actions.onOpenAnswer).toHaveBeenCalledWith(PROBLEM)
  })

  it('全て答えたら, 最後の問いから次の問いへ進める', async () => {
    const { actions } = await open([themeOf({ questions: [firstOf()] })])
    expect(filled()).toEqual(['次の問いへ進む'])
    expect(screen.queryByRole('link', { name: '答えを見直す' })).toBeNull()
    fireEvent.click(screen.getByRole('link', { name: '次の問いへ進む' }))
    expect(actions.onOpenAnswer).toHaveBeenCalledWith(PROBLEM)
  })

  it('前に確定した答えは畳み, 確定した順に全て残す', async () => {
    const conclusions = [
      conclusionOf({ answer: '1 回目の答え' }),
      conclusionOf({ version: 2, answer: '2 回目の答え', verdict: 'good' }),
      conclusionOf({ version: 3, answer: '3 回目の答え', verdict: 'bad' }),
    ]
    await open([themeOf({ questions: [firstOf({ conclusions })] })])
    const past = screen.getByText('前に確定した答えを見る (2)').closest('details')!
    expect(past).not.toHaveAttribute('open')
    const items = within(past).getAllByText(/回目の答え/)
    expect(items.map((item) => item.textContent)).toEqual(['1 回目の答え', '2 回目の答え'])
    expect(past).not.toHaveTextContent('3 回目の答え')
  })

  it('元の問題が消えた根拠は, 残した文を出してリンクを付けない', async () => {
    const evidence = madeOf(conclusionOf().evidence).map((item) => ({
      ...item,
      problem: { ...item.problem, missing: true },
    }))
    await open([themeOf({ questions: [firstOf({ conclusions: [conclusionOf({ evidence })] })] })])
    const [first] = cards()
    expect(first).toHaveTextContent('誤差は 0.4元の問題は消されています。')
    expect(within(first!).queryByRole('link', { name: '推論の結果を開く' })).toBeNull()
  })

  it('次の問いに引き継ぐモデルを選んだ答えには, どちらを選んだかを出す', async () => {
    const problem = { id: PROBLEM, name: '需要', missing: false }
    const answered = (pick: 'new' | 'previous', missing = false) => {
      const carried = { pick, problem: { ...problem, missing }, result: 'r1' }
      return secondOf({ conclusions: [conclusionOf({ carried })] })
    }
    const lead = '次の問いに引き継ぐモデル: '
    await open([themeOf({ questions: [firstOf(), answered('previous')] })])
    const [first, second] = cards()
    expect(second).toHaveTextContent(`${lead}前のモデル（問題「需要」で作ったモデル）`)
    // 前のモデルが無い問いには出さない
    expect(first).not.toHaveTextContent(lead)

    cleanup()
    await open([themeOf({ questions: [firstOf(), answered('new')] })])
    expect(screen.getByText(`${lead}新しいモデル`)).toBeInTheDocument()

    cleanup()
    await open([themeOf({ questions: [firstOf(), answered('previous', true)] })])
    expect(cards()[1]).toHaveTextContent(
      `${lead}前のモデル（作った問題が消されたので、代わりに新しいモデルを引き継ぎます）`,
    )
  })

  it('問題がまだ無い問いと, 問題が消えた問いは, 問題を作って進める', async () => {
    const made = themeOf({ revision: 'r2' })
    const { sent, actions } = await open(
      [themeOf({ questions: [firstOf(), secondOf({ problem: null, ...carriedOf() })] })],
      { [`POST /themes/${THEME}/questions/${SECOND}/problem`]: [[201, made]] },
    )
    expect(cards()[1]).toHaveTextContent('この問いの問題は、まだありません。')
    // 何を引き継ぐかを, 作る前に出す
    const carried =
      /^前の問題「需要」の設定、データ、分析の手順、モデルの定義、学習の設定（エポック数など）を引き継いだ問題を作ります。/
    expect(within(cards()[1]!).getByText(carried)).toBeInTheDocument()
    expect(within(cards()[0]!).queryByText(carried)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'この問いの問題を作る' }))
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent[0]!.body).toEqual({ revision: 'r1' })
  })
})

describe('評価に使う行', () => {
  const waiting = secondOf({ problem: null, ...carriedOf() })
  const makeUrl = `POST /themes/${THEME}/questions/${SECOND}/problem`
  const make = () => fireEvent.click(screen.getByRole('button', { name: 'この問いの問題を作る' }))
  const taking = /前のモデルが使っていない行を、評価用に取り分けています。/

  it('取り分けた行の数を測り方に出し, データは元の表の名前のままにする', async () => {
    const { evaluation_digest } = takenOf().set_aside!
    const rows = { evaluation_rows: 598, rest_rows: 2402, excluded_rows: 0, ...NO_OTHERS }
    const passed = { evaluation_digest, ...rows, reason: null, again: null }
    await open([
      themeOf({ evaluations: [takenOf()], questions: [firstOf(), secondOf({ passed })] }),
    ])
    const evaluation = screen.getByTestId('theme-evaluation')
    expect(evaluation).toHaveTextContent(
      '評価に使う行598 行。次の問題には残りの 2,402 行を渡しました。',
    )
    expect(within(evaluation).getByText('sales.csv')).toHaveAttribute('title', '/data/sales.csv')
    expect(screen.queryByText('見直しが必要')).toBeNull()

    // 直す欄には測っている表の場所を出し, 触らなければ同じ場所のまま送る
    fireEvent.click(within(evaluation).getByRole('button', { name: '売り場の誤差を直す' }))
    const place = screen.getByRole('textbox', { name: 'データの場所' })
    expect(place).toHaveValue(takenOf().data!.source)
    expect(place).toHaveAccessibleDescription(
      '評価に使う行だけを取り分けた表です。替えなければ、同じ行で測り続けます。取り分ける前のデータは /data/sales.csv です。',
    )
  })

  it('同じ名前の評価が 2 つあれば, 見出しと直すボタンに, 初めに使った問いを添える', async () => {
    const added = takenOf({ id: 'f'.repeat(12) })
    const questions = [firstOf(), secondOf({ evaluation: added.id })]
    await open([themeOf({ evaluations: [takenOf(), added], questions })])
    const names = ['売り場の誤差（1 つ目の問い）', '売り場の誤差（2 つ目の問い）']
    const shown = screen.getAllByTestId('theme-evaluation')
    names.forEach((name, at) => {
      expect(within(shown[at]!).getByRole('heading')).toHaveTextContent(name)
      expect(within(shown[at]!).getByRole('button', { name: `${name}を直す` })).toBeVisible()
    })
    // 直す欄には, 残っている名前だけを入れる
    fireEvent.click(screen.getByRole('button', { name: `${names[1]}を直す` }))
    expect(screen.getByRole('textbox', { name: '評価の名前' })).toHaveValue('売り場の誤差')
  })

  it('画像や音声のフォルダでは「件」で数え, 「行」や「表」とは書かない', async () => {
    const { evaluation_digest } = takenOf().set_aside!
    const rows = { evaluation_rows: 598, rest_rows: 2402, excluded_rows: 0, ...NO_OTHERS }
    const passed = { evaluation_digest, ...rows, reason: null, again: null }
    const questions = [firstOf(), secondOf({ passed })]
    const units = { [takenOf().id]: '件' as const }
    await open([themeOf({ evaluations: [takenOf()], questions, units })])
    const evaluation = screen.getByTestId('theme-evaluation')
    expect(evaluation).toHaveTextContent(
      '評価に使うデータ598 件。次の問題には残りの 2,402 件を渡しました。',
    )
    fireEvent.click(within(evaluation).getByRole('button', { name: '売り場の誤差を直す' }))
    expect(screen.getByRole('textbox', { name: 'データの場所' })).toHaveAccessibleDescription(
      '評価に使うデータだけを取り分けたフォルダです。替えなければ、同じデータで測り続けます。取り分ける前のデータは /data/sales.csv です。',
    )
  })

  const original = { source: '/data/old.csv', loader: 'csv', options: { sep: ';' } }
  const taken = takenOf({ set_aside: { ...takenOf().set_aside!, original } })
  const unread = { loader: null, options: null }
  it.each([
    ['評価の名前だけを直す', '評価の名前', '別の名前', taken.data],
    ['場所の後ろに空白が付いただけの', 'データの場所', `${taken.data!.source} `, taken.data],
    [
      '取り分ける前の場所に戻す',
      'データの場所',
      original.source,
      { source: original.source, ...unread },
    ],
    ['別の場所に替える', 'データの場所', ' /data/new.csv ', { source: '/data/new.csv', ...unread }],
  ])(
    '%sときは, 場所を替えていなければ今の読み方を, 替えたら場所だけを送る',
    async (_, field, value, data) => {
      const { sent } = await open([themeOf({ evaluations: [taken] })], {
        [`PUT /themes/${THEME}/evaluations/${taken.id}`]: [[200, themeOf({ revision: 'r2' })]],
      })
      fireEvent.click(screen.getByRole('button', { name: '売り場の誤差を直す' }))
      fireEvent.change(screen.getByRole('textbox', { name: field }), { target: { value } })
      fireEvent.click(screen.getByRole('button', { name: '直した内容を残す' }))
      await waitFor(() => expect(sent).toHaveLength(1))
      expect(sent[0]!.body).toMatchObject({ data })
    },
  )

  it('方策を比べるテーマでは, 残した環境と引き継ぐ方策を出し, 行の比べ方には触れない', async () => {
    const source = '/store/themes/aaaaaaaaaaaa/evaluations/0f1e2d3c4b5a'
    const data = { source, loader: null, options: { seed: 30000, episodes: 100 } }
    const evaluation = evaluationOf({ method: 'environment', data })
    const { basis } = conclusionOf()
    const conclusion = conclusionOf({
      carried: {
        pick: 'previous',
        problem: { id: PROBLEM, name: '歩き方', missing: false },
        result: 'job-1',
      },
      basis: { ...basis, evaluation },
    })
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, ...NO_OTHERS }
    const reason = '評価に使う行を取り分けません。'
    const passed = { evaluation_digest: null, ...rows, reason, again: null }
    const theme = themeOf({
      evaluations: [evaluation],
      questions: [
        firstOf({ conclusions: [conclusion] }),
        secondOf({ passed }),
        secondOf({ id: 'q3', problem: null, ...carriedOf() }),
      ],
    })
    const { sent } = await open([theme], {
      [`PUT /themes/${THEME}/evaluations/${evaluation.id}`]: [[200, theme]],
    })
    expect(screen.getByText('テーマに残した環境')).toHaveAttribute('title', source)
    expect(
      screen.getByText('次の問いに引き継ぐ方策: 前の方策（問題「歩き方」で学習した方策）'),
    ).toBeInTheDocument()
    expect(screen.queryByText(/同じ行では比べられません/)).toBeNull()
    // 分析の手順は無く, モデルの定義は引き継がないので, 引き継ぐとは書かない
    expect(
      screen.getByText(
        /^前の問題「需要」の設定と環境を引き継いだ問題を作ります。モデルの定義と学習の設定は/,
      ),
    ).toBeVisible()
    // 環境の場所を替えても, 動かす回数は残す
    fireEvent.click(screen.getByRole('button', { name: '売り場の誤差を直す' }))
    const place = screen.getByRole('textbox', { name: 'データの場所' })
    fireEvent.change(place, { target: { value: '/work/walk' } })
    fireEvent.click(screen.getByRole('button', { name: '直した内容を残す' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({ data: { ...data, source: '/work/walk' } })
  })

  it('取り分けられなければ, 前のモデルと同じ行では比べられないことと理由を出す', async () => {
    const reason = '段に分けた問題では、評価に使う行を取り分けられません。'
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, ...NO_OTHERS }
    const passed = { evaluation_digest: null, ...rows, reason, again: null }
    await open([themeOf({ questions: [firstOf(), secondOf({ passed })] })])
    const evaluation = screen.getByTestId('theme-evaluation')
    expect(evaluation).toHaveTextContent(
      `評価に使う行2 つ目の問いは、前のモデルと同じ行では比べられません。${reason}`,
    )
    expect(within(evaluation).queryByRole('link')).toBeNull()
  })

  it('足し直せば取り分けられるときは, 次にすることと, 前の問いから足す入口を出す', async () => {
    const reason = '評価に使う行を取り分けられませんでした。'
    const again = '前の問いから、今と違う文で次の問いを足し直すと、もう一度取り分けます。'
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, ...NO_OTHERS }
    const passed = { evaluation_digest: null, ...rows, reason, again }
    const { actions } = await open([themeOf({ questions: [firstOf(), secondOf({ passed })] })])
    const evaluation = screen.getByTestId('theme-evaluation')
    expect(within(evaluation).getByText(again)).toBeInTheDocument()
    const link = within(evaluation).getByRole('link', { name: '1 つ目の問いから、次の問いを足す' })
    expect(link).toHaveAttribute('href', `/themes/next?project=${PROBLEM}`)
    fireEvent.click(link)
    expect(actions.onOpenAnswer).toHaveBeenCalledWith(PROBLEM)
  })

  it('問題を作る間は取り分けていることを伝え, 2 度押せないようにする', async () => {
    const { sent, actions } = await open([themeOf({ questions: [firstOf(), waiting] })], {
      [makeUrl]: [[201, themeOf({ revision: 'r2' })]],
    })
    expect(screen.queryByText(taking)).toBeNull()
    make()
    expect(screen.getByText(taking)).toHaveAttribute('role', 'status')
    const button = screen.getByRole('button', { name: '問題を作っています。' })
    expect(button).toBeDisabled()
    fireEvent.click(button)
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent).toHaveLength(1)
    expect(screen.queryByText(taking)).toBeNull()
  })

  it('取り分けた後に問題を作れなくても, 続けて作り直せる', async () => {
    const failure = '次の問いの問題を作れませんでした。'
    const taken = { evaluations: [takenOf()], questions: [firstOf(), waiting] }
    const { sent, actions } = await open(
      [themeOf({ questions: [firstOf(), waiting] }), themeOf({ ...taken, revision: 'r2' })],
      {
        [makeUrl]: [
          [502, { detail: failure }],
          [201, themeOf({ revision: 'r3' })],
        ],
      },
    )
    make()
    expect(await screen.findByText(failure)).toBeInTheDocument()
    expect(screen.getByTestId('theme-evaluation')).toHaveTextContent(
      '598 行。次の問題には残りの 2,402 行を渡します。',
    )
    make()
    // もう取り分けてあるので, 取り分けていることは出さない
    expect(screen.queryByText(taking)).toBeNull()
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.map((item) => item.body)).toEqual([{ revision: 'r1' }, { revision: 'r2' }])
  })
})

describe('見直しが必要な問い', () => {
  const marked = () =>
    themeOf({
      questions: [
        firstOf({ line: 0.4, marks: [{ target: 'question', id: FIRST }] }),
        secondOf({ marks: [{ target: 'premise', id: FIRST }] }),
      ],
    })

  it('変わった所を文で出し, 見直すか, このままでよいかを選べる', async () => {
    const { sent, actions } = await open([marked()], {
      [`POST /themes/${THEME}/questions/${FIRST}/kept`]: [[200, themeOf({ revision: 'r2' })]],
    })
    const reviews = screen.getAllByTestId('theme-review')
    expect(reviews[0]).toHaveTextContent('見直しが必要です線が 0.5 から 0.4 に変わりました。')
    // まだ答えていない問いでは, 前提だけを確かめてもらう
    expect(reviews[1]).toHaveTextContent(
      '前提を確かめてください前提にした 1 つ目の問いの答えが変わりました。',
    )
    expect(within(reviews[1]!).queryByRole('link')).toBeNull()
    expect(filled()).toEqual(['見直す'])
    fireEvent.click(within(reviews[0]!).getByRole('link', { name: '見直す' }))
    expect(actions.onOpenAnswer).toHaveBeenCalledWith(PROBLEM)

    fireEvent.click(within(reviews[0]!).getByRole('button', { name: 'このままでよい' }))
    await waitFor(() => expect(screen.queryByTestId('theme-review')).toBeNull())
    expect(sent[0]!.body).toEqual({ revision: 'r1' })
  })

  it('前の答えのままにできなければ, その訳を出して見直しの案内を残す', async () => {
    const detail =
      '前に答えを確定したときから、測った結果で言えることが変わりました。前の答えのままにはできません。「見直す」から答えを確定し直してください。'
    await open([marked(), marked()], {
      [`POST /themes/${THEME}/questions/${FIRST}/kept`]: [[409, { detail }]],
    })
    const review = () => within(screen.getAllByTestId('theme-review')[0]!)
    fireEvent.click(review().getByRole('button', { name: 'このままでよい' }))
    expect(review().getByRole('button', { name: '確かめています。' })).toBeDisabled()
    // ページの上ではなく, 押した問いの中に出す
    expect(await within(cards()[0]!).findByText(detail)).toBeInTheDocument()
    expect(screen.getAllByTestId('theme-review')).toHaveLength(2)
    expect(review().getByRole('button', { name: 'このままでよい' })).toBeEnabled()
    expect(review().getByRole('link', { name: '見直す' })).toBeInTheDocument()
  })

  it('問題が消えた問いは, 測り直せないことを先に伝え, 測り直さずに認めたことを残して見せる', async () => {
    const problem = { id: PROBLEM, name: null, missing: true }
    const unmeasured = 'この問いの問題が消されているので、測り直していません。'
    const measured = conclusionOf({
      evidence: [{ kind: 'measurement', id: 'm1', problem, text: '598 行で測りました。' }],
    })
    const [question] = marked().questions
    const marks = [{ target: 'premise' as const, id: SECOND }]
    const lost = { ...question!, problem, marks, conclusions: [measured] }
    const { basis } = measured
    const kept = { basis, kept_at: '2026-12-03T10:00:00+09:00', unmeasured }
    const done = themeOf({ questions: [{ ...lost, marks: [], kept }] })
    await open([themeOf({ questions: [lost] })], {
      [`POST /themes/${THEME}/questions/${FIRST}/kept`]: [[200, done]],
    })
    const review = within(screen.getByTestId('theme-review'))
    expect(review.queryByRole('link')).toBeNull()
    expect(review.getByText(/消されているので、測り直せません。/)).toBeInTheDocument()
    fireEvent.click(review.getByRole('button', { name: 'このままでよい' }))
    expect(
      await screen.findByText(`2026-12-03 に「このままでよい」としました。${unmeasured}`),
    ).toBeInTheDocument()
    expect(screen.queryByTestId('theme-review')).toBeNull()
    cleanup()

    // 測らずに答えた問いでは, 測り直せないことは関わらない
    await open([themeOf({ questions: [{ ...lost, conclusions: [conclusionOf()] }] })])
    expect(screen.getByTestId('theme-review')).toBeInTheDocument()
    expect(screen.queryByText(/消されているので、測り直せません。/)).toBeNull()
  })

  describe('問題が消えた後に線を変えた問い', () => {
    const problem = { id: PROBLEM, name: null, missing: true }
    const unkeepable =
      'この答えは、線が 0.5 のときに確定したものです。問題が消されているので、0.4 に届くかは確かめられません。線を 0.5 に戻せば、この答えをそのまま使えます。今の線で確かめるには、次の問いを足してください。'
    // ほかの問いの問題が残っているので, そこから引き継いで作れる
    const { start } = carriedOf()
    const lost = { ...marked().questions[0]!, problem, start, unkeepable }

    it('このままでよいを選べず, いつの線で決めた答えかと, 次にすることを出す', async () => {
      await open([themeOf({ questions: [lost, secondOf()] })])
      const review = within(screen.getByTestId('theme-review'))
      expect(review.getByText('線が 0.5 から 0.4 に変わりました。')).toBeInTheDocument()
      expect(review.getByText(unkeepable)).toBeInTheDocument()
      expect(review.queryByRole('button')).toBeNull()
      expect(review.queryByRole('link')).toBeNull()
      // もう次の問いがあるので, 塗りのボタンはそちらに出す
      expect(filled()).toEqual(['続きを進める'])
    })

    it('測る条件の改行は, 書いたとおりに出す', async () => {
      const conditions = '平日の昼だけで測る\n雨の日は除く'
      const text = `測る条件を「${conditions}」に戻せば、この答えをそのまま使えます。`
      const evaluations = [evaluationOf({ conditions })]
      await open([themeOf({ evaluations, questions: [{ ...lost, unkeepable: text }, secondOf()] })])
      const shown = screen.getAllByText(
        (_, element) => element?.textContent === text || element?.textContent === conditions,
      )
      const kept = shown.filter((element) => element.classList.contains('whitespace-pre-wrap'))
      expect(kept.map((element) => element.textContent)).toEqual([text, conditions])
    })

    it('次の問いを, この答えを前提に, 評価と線を引き継いで足せる', async () => {
      const old = secondOf({
        id: 'old',
        premises: [],
        conclusions: [conclusionOf()],
        kind: 'describe',
        line: null,
      })
      const added = { ...secondOf(), ...carriedOf(), problem: null, line: 0.4 }
      const { sent } = await open([themeOf({ questions: [old, lost] })], {
        [`POST /themes/${THEME}/questions`]: [
          [400, { detail: '問いを足せませんでした。' }],
          [201, themeOf({ revision: 'r2', questions: [old, lost, added] })],
        ],
      })
      expect(filled()).toEqual(['次の問いを足す'])
      fireEvent.click(screen.getByRole('button', { name: '次の問いを足す' }))
      const card = () => within(cards()[1]!)
      expect(card().getByText(/^線は、この問いと同じ 0.4 にします。/)).toBeInTheDocument()
      const text = card().getByRole('textbox', { name: '次の問い' })
      fireEvent.change(text, { target: { value: '天気を足すと届くか' } })
      fireEvent.click(card().getByRole('button', { name: '足す' }))
      // 足せなければ, 訳を出して書いた文を残す
      expect(await card().findByText('問いを足せませんでした。')).toBeInTheDocument()
      expect(text).toHaveValue('天気を足すと届くか')
      fireEvent.click(card().getByRole('button', { name: '足す' }))
      await waitFor(() => expect(cards()).toHaveLength(3))
      expect(sent[1]!.body).toEqual({
        text: '天気を足すと届くか',
        kind: 'usable',
        evaluation: lost.evaluation,
        line: 0.4,
        margin: null,
        compare: [],
        premises: [{ question: FIRST, conclusion: 1 }],
      })
      expect(screen.queryByRole('textbox', { name: '次の問い' })).toBeNull()
      expect(filled()).toEqual(['この問いの問題を作る'])
    })

    it('比べる問いを足すときは比べるものも送り, ほかの問い方では線を送らない', async () => {
      const { sent } = await open([themeOf({ questions: [lost, secondOf()] })], {
        [`POST /themes/${THEME}/questions`]: [[201, themeOf({ revision: 'r2' })]],
      })
      fireEvent.click(screen.getByRole('button', { name: '次の問いを足す' }))
      fireEvent.change(screen.getByRole('textbox', { name: '次の問い' }), {
        target: { value: 'どちらにするか' },
      })
      fireEvent.click(screen.getByRole('radio', { name: 'どれにするか' }))
      expect(screen.queryByText(/^線は、この問いと同じ/)).toBeNull()
      fireEvent.change(screen.getByRole('textbox', { name: '比べるもの' }), {
        target: { value: '前のモデル\n\n新しいモデル' },
      })
      fireEvent.click(screen.getByRole('button', { name: '足す' }))
      await waitFor(() => expect(sent).toHaveLength(1))
      expect(sent[0]!.body).toMatchObject({
        kind: 'choose',
        line: null,
        compare: ['前のモデル', '新しいモデル'],
      })
    })

    it('引き継げる問題がテーマに残っていなくても, 分かったことを書いて答える問いを足せる', async () => {
      const alone = { ...lost, start: null }
      const added = openOf({
        id: SECOND,
        evaluation: lost.evaluation,
        start: null,
        premises: [{ question: FIRST, conclusion: 1 }],
      })
      const { sent } = await open([themeOf({ questions: [alone] })], {
        [`POST /themes/${THEME}/questions`]: [[201, themeOf({ questions: [alone, added] })]],
      })
      expect(screen.getByText(unkeepable)).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: '次の問いを足す' }))
      const text = screen.getByRole('textbox', { name: '次の問い' })
      expect(text).toHaveAccessibleDescription(/次の問いの問題は作れません。/)
      expect(screen.getByRole('radio', { name: 'どうなっているか' })).toBeChecked()
      fireEvent.change(text, { target: { value: added.text } })
      fireEvent.click(screen.getByRole('button', { name: '足す' }))
      await waitFor(() => expect(cards()).toHaveLength(2))
      expect(sent[0]!.body).toMatchObject({ kind: 'describe', line: null })
      // 押しても作れないボタンは出さず, 作れない理由を出す
      const second = within(cards()[1]!)
      expect(second.queryByRole('button', { name: 'この問いの問題を作る' })).toBeNull()
      expect(
        second.getByText('前の問題が残っていないので、この問いの問題は作れません。'),
      ).toBeInTheDocument()
      expect(filled()).toEqual(['答えを書く'])
    })
  })
})

describe('問いと評価を直す', () => {
  it('問題をまだ付けていない問いでも, 引き継ぐ評価で線の意味を出し, 線を直せる', async () => {
    const question = secondOf({ evaluation: null, line: 0.8, problem: null, ...carriedOf() })
    await open([themeOf({ questions: [firstOf(), question] })])
    expect(cards()[1]).toHaveTextContent('線: 誤差 が 0.8 以下なら使ってよい')
    fireEvent.click(screen.getByRole('button', { name: '2 つ目の問いを直す' }))
    expect(screen.getByRole('textbox', { name: '使ってよいと言える線' })).toHaveValue('0.8')
  })

  it('測る項目は, 線の文と評価と線の欄で同じ名前にする', async () => {
    const evaluations = [
      evaluationOf({
        metric: { name: 'mae', better: 'lower' },
        guards: [{ name: 'mae', better: 'lower', line: 900 }],
      }),
    ]
    const marks = [{ target: 'evaluation' as const, id: evaluations[0]!.id }]
    await open([themeOf({ evaluations, questions: [firstOf({ marks })] })])
    await waitFor(() => expect(cards()[0]).toHaveTextContent('線: MAE が 0.5 以下なら使ってよい'))
    expect(cards()[0]).toHaveTextContent('測る項目が「誤差」から「MAE」に変わりました。')
    const evaluation = screen.getByTestId('theme-evaluation')
    expect(evaluation).toHaveTextContent('MAE (小さいほど良い)')
    expect(evaluation).toHaveTextContent('MAE が 900 以下')
    fireEvent.click(screen.getByRole('button', { name: '1 つ目の問いを直す' }))
    expect(
      screen.getByText('「MAE」の値です。これ以下なら使ってよいとします。'),
    ).toBeInTheDocument()
  })

  it('測るクラスは名前で出し, 直さなければ領域の値も残し, 別の項目に替えたら外す', async () => {
    const positive = { value: '2', name: '汚れ' }
    const evaluation = evaluationOf({ metric: { name: 'iou', better: 'higher', positive } })
    const path = `PUT /themes/${THEME}/evaluations/${evaluation.id}`
    const theme = themeOf({ evaluations: [evaluation] })
    const { sent } = await open([theme], {
      [path]: [
        [200, theme],
        [200, theme],
        [200, theme],
      ],
    })
    await waitFor(() =>
      expect(cards()[0]).toHaveTextContent('線: 「汚れ」の IoU が 0.5 以上なら使ってよい'),
    )
    const save = async (field: string, value: string) => {
      fireEvent.click(screen.getByRole('button', { name: `${evaluation.name}を直す` }))
      fireEvent.change(screen.getByRole('textbox', { name: field }), { target: { value } })
      fireEvent.click(screen.getByRole('button', { name: '直した内容を残す' }))
      await waitFor(() =>
        expect(screen.queryByRole('button', { name: '直した内容を残す' })).toBeNull(),
      )
      return (sent.at(-1)!.body as { metric: object }).metric
    }
    const metric = { name: 'iou', better: 'higher' }
    expect(await save('評価の名前', '別の名前')).toEqual({ ...metric, positive })
    const written = { value: 'きず', name: 'きず' }
    expect(await save('測るクラス', ' きず ')).toEqual({ ...metric, positive: written })
    expect(await save('測る項目', 'mae')).toEqual({ ...metric, name: 'mae' })
    fireEvent.click(screen.getByRole('button', { name: '1 つ目の問いを直す' }))
    expect(
      screen.getByText('「汚れ」の IoU の値です。これ以上なら使ってよいとします。'),
    ).toBeInTheDocument()
  })

  it('線を直す前に見直しが必要になることを知らせ, 文だけなら知らせない. 前提は受け取ったまま送る', async () => {
    const question = secondOf({
      premises: [{ question: FIRST, conclusion: 1 }],
      marks: [{ target: 'premise', id: FIRST }],
      conclusions: [conclusionOf()],
    })
    const first = firstOf({ conclusions: [conclusionOf(), conclusionOf({ version: 2 })] })
    const { sent } = await open([themeOf({ questions: [first, question] })], {
      [`PUT /themes/${THEME}/questions/${SECOND}`]: [[200, themeOf({ revision: 'r2' })]],
    })
    fireEvent.click(screen.getByRole('button', { name: '2 つ目の問いを直す' }))
    const card = within(cards()[1]!)
    fireEvent.change(card.getByRole('textbox', { name: '問い' }), {
      target: { value: '気温を足すと下がるか' },
    })
    expect(card.queryByTestId('review-notice')).toBeNull()
    const line = card.getByRole('textbox', { name: '使ってよいと言える線' })
    fireEvent.change(line, { target: { value: '半分' } })
    expect(card.getByTestId('field-error')).toHaveTextContent('線は数で書いてください。')
    fireEvent.change(line, { target: { value: '0.3' } })
    expect(card.getByTestId('review-notice')).toHaveTextContent(
      '直すと、2 つ目の問いの答えは見直しが必要になります。',
    )
    fireEvent.click(card.getByRole('button', { name: '直した内容を残す' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      text: '気温を足すと下がるか',
      line: 0.3,
      problem: NEXT_PROBLEM,
      premises: [{ question: FIRST, conclusion: 1 }],
      revision: 'r1',
    })
    // 直せたら欄を閉じる
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: '直した内容を残す' })).toBeNull(),
    )
  })

  it('評価を直す前に, その評価で答えた問いだけを挙げる', async () => {
    const third = firstOf({ id: '000000000003', evaluation: 'ffffffffffff' })
    const theme = themeOf({
      evaluations: [evaluationOf(), evaluationOf({ id: 'ffffffffffff', name: '人の目' })],
      questions: [firstOf(), secondOf(), third],
    })
    const { sent } = await open([theme], {
      [`PUT /themes/${THEME}/evaluations/${evaluationOf().id}`]: [[200, theme]],
    })
    const views = screen.getAllByTestId('theme-evaluation')
    expect(views[0]).toHaveTextContent('使っている問い1 つ目の問い、2 つ目の問い')
    // データは名前だけを出し, 場所はマウスを乗せたときと直す欄で分かるようにする
    expect(views[0]).not.toHaveTextContent('/data/')
    expect(within(views[0]!).getByText('sales.csv')).toHaveAttribute('title', '/data/sales.csv')
    fireEvent.click(screen.getByRole('button', { name: '売り場の誤差を直す' }))
    expect(screen.getByRole('textbox', { name: 'データの場所' })).toHaveValue('/data/sales.csv')
    fireEvent.change(screen.getByRole('textbox', { name: '評価の名前' }), {
      target: { value: '誤差の評価' },
    })
    expect(screen.queryByTestId('review-notice')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'しきい値を足す' }))
    // 足したばかりの空の欄を, 間違いとして出さない
    expect(screen.queryByTestId('field-error')).toBeNull()
    fireEvent.change(screen.getByRole('textbox', { name: 'しきい値 1 の項目' }), {
      target: { value: '時間' },
    })
    fireEvent.change(screen.getByRole('textbox', { name: 'しきい値 1 の値' }), {
      target: { value: '10' },
    })
    expect(screen.getByTestId('review-notice')).toHaveTextContent(
      '直すと、1 つ目の問いの答えは見直しが必要になります。',
    )
    fireEvent.click(screen.getByRole('button', { name: '直した内容を残す' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toEqual({
      name: '誤差の評価',
      metric: { name: '誤差', better: 'lower' },
      guards: [{ name: '時間', better: 'lower', line: 10 }],
      method: 'fixed',
      conditions: null,
      data: { source: '/data/sales.csv', loader: null, options: null },
      revision: 'r1',
    })
  })

  it('ほかの画面で直されていたら, 読み直したことを伝え, 書いた文は欄に残す', async () => {
    const { sent } = await open([themeOf(), themeOf({ revision: 'r2', goal: '欠品を減らす' })], {
      [`PUT /themes/${THEME}`]: [
        [409, { detail: 'ほかの画面で直されていました。' }],
        [200, themeOf({ revision: 'r3', goal: '自分が書いた目標' })],
      ],
    })
    fireEvent.click(screen.getByRole('button', { name: '目指すことを直す' }))
    const goal = screen.getByRole('textbox', { name: '目指すこと' })
    fireEvent.change(goal, { target: { value: '自分が書いた目標' } })
    fireEvent.click(screen.getByRole('button', { name: '直した内容を残す' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'ほかの画面で直されていたので、読み直しました。',
    )
    expect(goal).toHaveValue('自分が書いた目標')
    fireEvent.click(screen.getByRole('button', { name: '直した内容を残す' }))
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('自分が書いた目標')
    expect(sent.map((item) => item.body!.revision)).toEqual(['r1', 'r2'])
  })
})

describe('読めないテーマ', () => {
  const none = vi.fn()
  const props = {
    onOpenProblem: none,
    onOpenAnswer: none,
    onOpenStage: none,
    onMade: none,
    onLeave: none,
  }

  it('無いテーマは, 問題の一覧へ戻れる', async () => {
    stubStudio({ [`GET /themes/${THEME}`]: [[404, { detail: 'このテーマはありません。' }]] })
    render(<ThemePage id={THEME} {...props} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('このテーマはありません。')
    expect(screen.getByRole('link', { name: '問題の一覧を開く' })).toHaveAttribute('href', '/')
  })

  it('読めないファイルは, 理由と場所を出す', async () => {
    const broken = {
      ...themeOf({ evaluations: [], questions: [] }),
      broken: true,
      reason: '3 行目を読めません。',
      file: 'themes/a.yaml',
    }
    stubStudio({ [`GET /themes/${THEME}`]: [[200, broken]] })
    render(<ThemePage id={THEME} {...props} />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('このテーマのファイルを読めません。3 行目を読めません。')
    expect(alert).toHaveTextContent('themes/a.yaml')
  })
})
