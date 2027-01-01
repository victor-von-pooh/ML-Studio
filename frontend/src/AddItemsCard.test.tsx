import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import { readOrder } from './lib/adding'
import type { AnswerSource, Measured } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  PROBLEM,
  addedOf,
  measuredOf,
  measuringOf,
  neededOf,
  sidingOf,
  sourceOf,
  themeOf,
  uncountedOf,
  unsureOf,
} from './test/themes'

// まだ言い切れない答えの評価に, 後から集めた行を足して測り直すところ. 足す前に分かること, 頼む内容, 足した結果, 足せ
// なかったときと, 画面を離れて戻ったときを確かめる

const ANSWER = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
const NEEDED = `/problems/${PROBLEM}/needed-items`
const ITEMS = `/problems/${PROBLEM}/evaluation-items`
const TITLE = '行を足して測り直す'
const PLACE = '足すデータの場所'

/** 評価に行を足した後の元の値 (テーマのバージョンが替わる) */
const grownSource = (): AnswerSource =>
  measuringOf({ theme: { ...measuringOf().theme!, revision: 'r2' }, rows: 718 })

/** 言い切れる, 測った結果 */
const sureOf = (): Measured => measuredOf({ measurement: 'm2' })

type Later = Answer | Promise<Answer>

/** 後から決める返事 */
function later() {
  let answer: (value: Answer) => void = () => {}
  const reply = new Promise<Answer>((resolve) => {
    answer = resolve
  })
  return { reply, answer }
}

/** つながらなかったときの返事 */
function broken(): Promise<Answer> {
  const reply = Promise.reject<Answer>(new TypeError('Failed to fetch'))
  // 使う前に「受け取られていない失敗」として, テストが止められないようにする
  reply.catch(() => {})
  return reply
}

/** 画面を出して, 読み終えるまで待つ */
async function open({
  sources = [[200, measuringOf()]],
  measured = [[200, unsureOf()]],
  needed = [[200, neededOf()]],
  items = [],
  more = {},
}: {
  sources?: Later[]
  measured?: Later[]
  needed?: Later[]
  items?: Later[]
  more?: Record<string, Answer[]>
} = {}) {
  const sent = stubStudio({
    [`GET ${ANSWER}`]: sources,
    [`POST ${MEASURE}`]: measured,
    [`POST ${NEEDED}`]: needed,
    [`POST ${ITEMS}`]: items,
    ...more,
  })
  const never = vi.fn<() => void>()
  const view = render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={never}
      onOpenProblem={never}
      onOpenTheme={never}
      onOpenAnswer={never}
      onNext={never}
      onLeave={never}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  const bodies = (path: string) =>
    sent.filter((item) => item.path === path).map((item) => item.body as Record<string, unknown>)
  return { ...view, bodies }
}

const card = (name = TITLE) => screen.findByRole('region', { name })
const noCard = () => expect(screen.queryByRole('region', { name: /を足して測り直す/ })).toBeNull()
const place = () => screen.getByRole('textbox', { name: PLACE })
const write = (name: string, value: string) =>
  fireEvent.change(screen.getByRole('textbox', { name }), { target: { value } })
const add = (name = TITLE) => screen.getByRole('button', { name })
const outcome = () => screen.findByTestId('add-items-outcome')
const needed = () => screen.getByTestId('add-items-needed')
const button = (name: string | RegExp) => screen.getByRole('button', { name })

/** 足せたか分からない頼みを, 確かめるかやめるかの説明 */
const EXPLAINED =
  '「もう一度確かめる」を押すと、もう足してあれば結果を出し、まだ頼みが届いていなければ今足します。「やめる」を押すと、この知らせを消します。もう足してある行は評価に残ります。'

/** 届いた返事を, 画面に出し終えるまで待つ */
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)))

/** 足すデータの場所を書いて, 足すボタンを押す */
async function send(source = '/data/later.csv') {
  await card()
  write(PLACE, source)
  fireEvent.click(add())
}

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('足す前', () => {
  it('足す数の目安を, 外れうることと一緒に出し, 言い切れるとは約束しない', async () => {
    const { bodies } = await open()
    await card()
    await waitFor(() =>
      expect(needed()).toHaveTextContent(
        '足す数の目安はあと 120 行ほどです。足した行でも値が今と変わらないとしたときの見積もりなので、足りないことも、もっと少なくて済むこともあります。',
      ),
    )
    expect(place()).toHaveValue('')
    // 測ったときと同じ問い方と線で, 見ている結果の番号を添えて見積もる
    const { reuse, ...asked } = bodies(MEASURE)[0]!
    expect(reuse).toBe(false)
    expect(bodies(NEEDED)).toEqual([{ ...asked, measurement: 'm1' }])
  })

  it('行を増やすかは囲みの目安に任せ, 答えの囲みでは勧めない. ほかの次にすることは残す', async () => {
    const undecided = {
      reason: '',
      next: '差がはっきりしません。評価用の行を増やすと、はっきりすることがあります。範囲を決めてください。',
      path: null,
    }
    const next = '差がはっきりしません。範囲を決めてください。'
    await open({
      measured: [[200, unsureOf({ next }, { undecided })]],
      needed: [[200, neededOf({ rows: null, small: true })]],
    })
    await waitFor(() => expect(needed()).toHaveTextContent('言い切れない見込みです。'))
    expect(screen.getByRole('alert')).toHaveTextContent(
      `まだ答えを確定できません。${next}行を足せば言い切れそうかは上の「行を足して測り直す」に出ています。`,
    )
    cleanup()
    // 足せない問いでは, 測った答えの文をそのまま出す
    const items = { reason: 'この問いには足せません。', left: [], notes: [] }
    await open({ measured: [[200, unsureOf({}, { undecided, items, growth: null })]] })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(undecided.next)
    expect(alert).not.toHaveTextContent('足せば言い切れそうか')
  })

  it('何倍に増やしても言い切れないときは, 探した所までを書き, 範囲を決めた人にだけ勧めないと書く', async () => {
    const small: Answer[] = [[200, neededOf({ rows: null, small: true, times: 50 })]]
    const enough = '今の行の 50 倍に増やしても、言い切れない見込み'
    // 範囲を決められない問い
    await open({ needed: small })
    await waitFor(() => expect(needed().textContent).toBe(`${enough}です。`))
    expect(place()).toBeInTheDocument()
    // 範囲を決めると, 言い切れることがある問い
    fireEvent.click(screen.getByRole('radio', { name: 'どれにするか' }))
    await waitFor(() =>
      expect(needed().textContent).toBe(
        `${enough}です。行を足す代わりに、上の「気にしない差の範囲」を決めると、答えられることがあります。`,
      ),
    )
    write('気にしない差の範囲', '0.02')
    await waitFor(() =>
      expect(needed().textContent).toBe(`${enough}なので、足すことは勧めません。`),
    )
    expect(place()).toBeInTheDocument()
    cleanup()
    // 書きかけの範囲を残さない
    localStorage.clear()
    // 比べる相手が無く, 範囲の欄の無い問い
    await open({ sources: [[200, measuringOf({ compares: false, models: 1 })]], needed: small })
    await card()
    fireEvent.click(screen.getByRole('radio', { name: 'どれにするか' }))
    await waitFor(() => expect(needed().textContent).toBe(`${enough}です。`))
    expect(screen.queryByRole('textbox', { name: '気にしない差の範囲' })).toBeNull()
    cleanup()
    localStorage.clear()
    // 範囲を決めても変わらない問い
    await open({ measured: [[200, unsureOf({ widens: false })]], needed: small })
    await card()
    fireEvent.click(screen.getByRole('radio', { name: 'どれにするか' }))
    expect(screen.getByRole('textbox', { name: '気にしない差の範囲' })).toBeInTheDocument()
    await waitFor(() => expect(needed().textContent).toBe(`${enough}です。`))
  })

  it.each([
    ['見積もれない', (): Answer => [200, neededOf({ rows: null })]],
    ['つながらない', () => broken()],
    ['500', (): Answer => [500, { detail: null }]],
  ])('%s ときは, 分からないことを書いて, 欄は出す', async (_name, reply: () => Later) => {
    await open({ needed: [reply()] })
    await card()
    await waitFor(() =>
      expect(needed()).toHaveTextContent(
        'あとどれだけ足せば言い切れそうかは見積もれませんでした。行を足しても、言い切れないことがあります。',
      ),
    )
    expect(screen.getByTestId('measured-headline')).toBeInTheDocument()
    expect(place()).not.toHaveFocus()
  })

  const STALE =
    '見ていた結果が、変わっているかもしれません。新しい結果を読むと、足す数の目安も見積もります。'
  const stale: Answer = [409, { detail: '画面を開き直してください。' }]

  it.each([
    ['ほかの画面で行を足していた', 'm2'],
    ['ML-Studio を動かし直しただけで, 同じ結果だった', 'm1'],
  ])('%s ときは, 目安の代わりに, その場で新しい結果を読めるようにする', async (_name, number) => {
    const [estimate, source] = [later(), later()]
    const { bodies } = await open({
      sources: [[200, measuringOf()], source.reply],
      measured: [
        [200, unsureOf()],
        [200, unsureOf({ looks: 1 }, { measurement: number })],
      ],
      needed: [stale, estimate.reply],
    })
    await card()
    await waitFor(() => expect(needed().textContent).toBe(STALE))
    expect(place()).toBeInTheDocument()
    // 自分で押すまでは読み直さない
    expect(bodies(MEASURE)).toHaveLength(1)
    const read = button('新しい結果を読む')
    fireEvent.click(read)
    fireEvent.click(read)
    expect(read).toHaveAttribute('aria-disabled', 'true')
    source.answer([200, grownSource()])
    await waitFor(() => expect(bodies(NEEDED)).toHaveLength(2))
    expect(bodies(NEEDED)[1]).toMatchObject({ measurement: number })
    expect(bodies(MEASURE)).toHaveLength(2)
    // 前に断られたことは新しい目安が届く前に消す
    expect(needed()).toHaveTextContent('足す数の目安を、見積もっています。')
    expect(screen.queryByRole('button', { name: '新しい結果を読む' })).toBeNull()
    expect(await outcome()).toHaveFocus()
    estimate.answer([200, neededOf({ rows: 80 })])
    await waitFor(() => expect(needed()).toHaveTextContent('あと 80 行ほどです。'))
  })

  it('行を足すのも断られたら, 新しい結果を読むボタンを 2 つ並べない', async () => {
    await open({ needed: [stale], items: [[409, { detail: '変わりました。' }]] })
    await send()
    const alert = within(await outcome()).getByRole('alert')
    expect(within(alert).getByRole('button', { name: '新しい結果を読む' })).toBeInTheDocument()
    expect(needed().textContent).toBe(STALE)
    expect(screen.getAllByRole('button', { name: '新しい結果を読む' })).toHaveLength(1)
  })

  it('測った結果を出してから目安を待ち, その間も行を足せる. 届いたら目安だけを替える', async () => {
    const estimate = later()
    const { bodies } = await open({ needed: [estimate.reply], items: [later().reply] })
    expect(await screen.findByTestId('measured-headline')).toBeInTheDocument()
    await card()
    expect(needed()).toHaveTextContent('足す数の目安を、見積もっています。')
    write(PLACE, '/data/later.csv')
    estimate.answer([200, neededOf({ rows: 80 })])
    await waitFor(() => expect(needed()).toHaveTextContent('あと 80 行ほどです。'))
    expect(place()).toHaveValue('/data/later.csv')
    expect(bodies(MEASURE)).toHaveLength(1)
    cleanup()
    const slow = await open({ needed: [later().reply], items: [later().reply] })
    await send()
    await waitFor(() => expect(slow.bodies(ITEMS)).toHaveLength(1))
  })

  it('線を直したら, 前の線での目安を消して頼み直し, 遅れて届いた前の目安は使わない', async () => {
    const [first, second, third, fourth] = [later(), later(), later(), later()]
    const { bodies } = await open({
      needed: [first.reply, second.reply, third.reply, fourth.reply],
    })
    await card()
    await waitFor(() => expect(bodies(NEEDED)).toHaveLength(1))
    write('線', '0.35')
    await waitFor(() => expect(bodies(NEEDED)).toHaveLength(2))
    expect(bodies(NEEDED).map(({ line }) => line)).toEqual([0.5, 0.35])
    // 新しい線で測り終えてから頼む
    expect(bodies(MEASURE)).toHaveLength(2)
    first.answer([200, neededOf({ rows: 7 })])
    await settle()
    expect(needed()).toHaveTextContent('見積もっています')
    write('線', '0.4')
    await waitFor(() => expect(bodies(NEEDED)).toHaveLength(3))
    third.answer([200, neededOf({ rows: 90 })])
    await waitFor(() => expect(needed()).toHaveTextContent('あと 90 行ほどです。'))
    second.answer([200, neededOf({ rows: 8 })])
    await settle()
    expect(needed()).toHaveTextContent('あと 90 行ほどです。')
    write('線', '0.45')
    expect(needed()).toHaveTextContent('見積もっています')
    // 新しい線で測り終えた後も, 新しい目安が届くまで, 前の線での目安は出さない
    await waitFor(() => expect(bodies(NEEDED)).toHaveLength(4))
    expect(needed()).toHaveTextContent('見積もっています')
  })

  it('足す行の決まりと, 足すたびに条件が厳しくなることを, 足した回数と一緒に出す', async () => {
    await open({ measured: [[200, unsureOf({ looks: 2 })]] })
    const texts = within(await card())
      .getAllByRole('listitem')
      .map((item) => item.textContent)
    expect(texts).toEqual([
      '足すのはどのモデルも学習に使っていなくて、まだ評価にも入っていない行だけです。それ以外は、選んだデータに入っていても足しません。',
      '結果を見てから足すので、足すたびに、言い切るための条件を厳しくします。何度も足して、たまたま良い結果が出たところでやめると、間違った答えになりやすいためです。これまでに 2 回足したので、その分だけ厳しくしてあります。',
    ])
    cleanup()
    await open()
    expect(await card()).not.toHaveTextContent('これまでに')
  })

  const APART =
    '「浅い木」は足す行を学習に使っていないかを確かめられないので、比べるモデルから外して、行を足します。'

  it('足すと比べるモデルから外れる候補があれば, 足すデータの欄より前に知らせる', async () => {
    const notes = [APART, 'ほかの知らせ。']
    await open({ measured: [[200, unsureOf({}, { items: { reason: null, left: [], notes } })]] })
    const shown = within(await card())
    for (const text of notes) {
      const note = shown.getByText(text)
      expect(note.compareDocumentPosition(place())).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
    }
    cleanup()
    // 外れた行を足し直すだけの問いでも, 足し直すボタンより前に出す
    const data = { source: '/data/later.csv', loader: null, options: null }
    const left = [{ data, key_columns: [], count: 40, digest: 'd1' }]
    const items = { reason: '足し直せます。', left, notes: [APART] }
    await open({ measured: [[200, measuredOf({ items })]] })
    const note = within(await card()).getByText(APART)
    expect(note.compareDocumentPosition(button(/外れた 40 行/))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    )
  })

  it('フォルダでは「件」と「データ」で書き, 列が無ければ列の欄も, 決めることが無ければ設定も出さない', async () => {
    const folder = { columns: [], key_columns: [] }
    await open({
      sources: [[200, measuringOf({ unit: '件' })]],
      measured: [[200, unsureOf(folder)]],
    })
    const shown = await card('データを足して測り直す')
    await waitFor(() => expect(shown).toHaveTextContent('あと 120 件ほどです。足したデータでも'))
    expect(shown).not.toHaveTextContent('行')
    expect(within(shown).queryByRole('group')).toBeNull()
    expect(within(shown).queryByRole('button', { name: /読み込みの設定/ })).toBeNull()
    cleanup()
    // 画像と領域の組では, 領域のフォルダを決められる
    await open({
      sources: [[200, measuringOf({ unit: '件' })]],
      measured: [[200, unsureOf({ ...folder, pair: true })]],
      items: [later().reply],
    }).then(async ({ bodies }) => {
      await card('データを足して測り直す')
      write(PLACE, '/data/cells')
      fireEvent.click(screen.getByRole('button', { name: /読み込みの設定/ }))
      write('領域のフォルダ', '/data/marks')
      fireEvent.click(add('データを足して測り直す'))
      await waitFor(() => expect(bodies(ITEMS)).toHaveLength(1))
      expect(bodies(ITEMS)[0]!.data).toEqual({
        source: '/data/cells',
        options: { masks: '/data/marks' },
      })
    })
  })

  it('足せない問いでは出さず, 期間で測って言い切れない問いでは, 代わりにできることだけを出す', async () => {
    const closed = {
      growth: null,
      items: { reason: 'この問いには足せません。', left: [], notes: [] },
    }
    const cases: [AnswerSource, Measured][] = [
      [measuringOf(), sureOf()],
      [measuringOf(), unsureOf({}, closed)],
      [measuringOf({ period: true }), measuredOf(closed)],
      [measuringOf({ period: true }), unsureOf({}, { ...closed, undecided: null })],
      [sidingOf(), uncountedOf({}, closed)],
    ]
    for (const [source, measured] of cases) {
      const { bodies } = await open({ sources: [[200, source]], measured: [[200, measured]] })
      await waitFor(() => expect(bodies(MEASURE)).toHaveLength(1))
      await settle()
      noCard()
      // 出さない目安は頼まない
      expect(bodies(NEEDED)).toEqual([])
      cleanup()
    }
    const reason =
      'この問いは新しい期間で測るので、評価に行を足せません。評価用の行を増やすと、はっきりすることがあります。'
    await open({
      sources: [[200, measuringOf({ period: true, rows: null })]],
      measured: [[200, unsureOf({}, { growth: null, items: { reason, left: [], notes: [] } })]],
    })
    const shown = await card()
    // 答えの囲みが出している文は繰り返さない
    expect(shown).toHaveTextContent('この問いは新しい期間で測るので、評価に行を足せません。')
    expect(shown).not.toHaveTextContent('はっきりすることがあります。')
    expect(within(shown).queryByRole('button')).toBeNull()
  })
})

describe('頼む内容', () => {
  it('見ていた問い方と線と結果を添えて送る. 列は前に選んだものを選んでおき, 書いていない設定は送らない', async () => {
    const { bodies } = await open({ items: [later().reply] })
    await screen.findByTestId('measured-headline')
    write('線', '0.35')
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    await waitFor(() => expect(add()).not.toHaveAttribute('aria-disabled', 'true'))
    const [store, day, price] = within(await card()).getAllByRole('checkbox')
    expect(store).toBeChecked()
    expect(day).not.toBeChecked()
    expect(price).toHaveAccessibleName('price')
    fireEvent.click(price!)
    fireEvent.click(screen.getByRole('button', { name: /読み込みの設定/ }))
    fireEvent.change(screen.getByRole('combobox', { name: '区切り文字' }), {
      target: { value: '\t' },
    })
    for (const value of ['cp932', ''])
      fireEvent.change(screen.getByRole('combobox', { name: '文字コード' }), { target: { value } })
    expect(screen.getByRole('textbox', { name: 'シート' })).toHaveValue('')
    write(PLACE, '  /data/later.tsv ')
    fireEvent.click(add())
    await waitFor(() => expect(bodies(ITEMS)).toHaveLength(1))
    expect(bodies(ITEMS)[0]).toEqual({
      kind: 'usable',
      line: 0.35,
      margin: null,
      data: { source: '/data/later.tsv', options: { sep: '\t' } },
      key_columns: ['store', 'price'],
      measurement: 'm1',
      revision: 'r1',
      left_digest: null,
    })
  })

  it('前に選んだ列を初めに並べ, 外せば, 列を選ばずに送る', async () => {
    const { bodies } = await open({
      measured: [[200, unsureOf({ key_columns: ['price'] })]],
      items: [later().reply],
    })
    const boxes = within(await card()).getAllByRole('checkbox')
    expect(boxes.map((box) => box.closest('label')!.textContent)).toEqual(['price', 'store', 'day'])
    expect(boxes[0]).toBeChecked()
    fireEvent.click(boxes[0]!)
    await send()
    await waitFor(() => expect(bodies(ITEMS)).toHaveLength(1))
    expect(bodies(ITEMS)[0]!.key_columns).toEqual([])
  })

  it('場所を書かずに押すと, 送らずに欄へ戻す. 欄で Enter を押しても, 答えの確定は送らない', async () => {
    const { bodies } = await open()
    await card()
    fireEvent.click(add())
    expect(place()).toHaveFocus()
    expect(place()).toBeInvalid()
    expect(place()).toHaveAccessibleDescription(/足すデータの場所を書いてください。/)
    // 既定の動きを止めていれば false が返る
    expect(fireEvent.keyDown(place(), { key: 'Enter' })).toBe(false)
    expect(fireEvent.keyDown(place(), { key: 'Enter', isComposing: true })).toBe(true)
    expect(fireEvent.keyDown(place(), { key: 'a' })).toBe(true)
    expect(fireEvent.keyDown(add(), { key: 'Enter' })).toBe(true)
    expect([bodies(ITEMS), bodies(ANSWER)]).toEqual([[], []])
  })

  it('測り直している間は, 押しても送らず, 書いていない場所を求めもしない', async () => {
    const data = { source: '/data/later.csv', loader: null, options: null }
    const left = [{ data, key_columns: [], count: 40, digest: 'd1' }]
    const { bodies } = await open({
      measured: [[200, unsureOf({}, { items: { reason: null, left, notes: [] } })], later().reply],
    })
    await card()
    write('線', '0.35')
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    for (const button of [add(), screen.getByRole('button', { name: /外れた 40 行/ })]) {
      expect(button).toHaveAttribute('aria-disabled', 'true')
      fireEvent.click(button)
    }
    expect(place()).toBeValid()
    expect(bodies(ITEMS)).toEqual([])
  })

  it('Finder で選んだ場所を欄に入れる. 表ではファイルだけを選べる', async () => {
    const finder = '/api/infer/finder'
    await open({
      more: {
        [`GET ${finder}`]: [[200, { available: true }]],
        [`POST ${finder}`]: [[200, { path: '/data/picked.csv' }]],
      },
    })
    await card()
    fireEvent.click(await screen.findByRole('button', { name: 'Finder で選ぶ (ファイル)' }))
    await waitFor(() => expect(place()).toHaveValue('/data/picked.csv'))
    expect(screen.queryByRole('button', { name: 'Finder で選ぶ (フォルダ)' })).toBeNull()
  })
})

describe('足した後', () => {
  it('足している間は 2 回押しても 1 度だけ送り, 足したら読み直して測り直し, 新しい答えを知らせる', async () => {
    const [adding, reading, measuring] = [later(), later(), later()]
    const { bodies } = await open({
      sources: [[200, measuringOf()], reading.reply],
      measured: [[200, unsureOf()], measuring.reply],
      items: [adding.reply],
    })
    await card()
    write(PLACE, '/data/later.csv')
    add().focus()
    // 描き直す前に 2 回押す
    act(() => {
      add().click()
      add().click()
    })
    expect(add()).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(add())
    expect(add()).toHaveFocus()
    const working = within(await card()).getByRole('status')
    expect(working).toHaveTextContent(
      '行を足しています。データが大きいと、数分かかることがあります。この画面を離れても続くので、戻って「もう一度確かめる」を押すと、結果を見られます。',
    )
    adding.answer([200, addedOf()])
    const shown = await outcome()
    await waitFor(() => expect(shown).toHaveFocus())
    const renewing = '足した行も入れて、測り直しています。'
    expect(within(shown).getByRole('status')).toHaveTextContent(renewing)
    expect(add()).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(add())
    expect(bodies(MEASURE)).toHaveLength(1)
    reading.answer([200, grownSource()])
    for (const text of [
      '評価に 120 行を足しました。',
      '評価用の行は 598 行から 718 行になりました。',
      '選んだデータの 150 行のうち、30 行は足していません。',
      '今の評価に無いので、使わなかった列があります: memo',
      '列「price」の値の書き方が、今までと違います。',
    ])
      expect(within(shown).getByText(text)).toBeInTheDocument()
    expect(
      within(shown)
        .getAllByRole('listitem')
        .map((item) => item.textContent),
    ).toEqual(['どれかのモデルが学習に使った行: 20 行', '正解の無い行: 10 行'])
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    expect(bodies(MEASURE)[1]).toMatchObject({ reuse: false })
    expect(within(shown).getByRole('status')).toHaveTextContent(renewing)
    expect(screen.queryByRole('textbox', { name: PLACE })).toBeNull()
    measuring.answer([200, sureOf()])
    await waitFor(() =>
      expect(within(shown).getByRole('status')).toHaveTextContent(
        '足した行も入れて、測り直しました。言い切れるようになりました。新しい結果は上の「前のモデルとの比較」に出ています。',
      ),
    )
    expect(bodies(ITEMS)).toHaveLength(1)
    expect(screen.queryByRole('textbox', { name: PLACE })).toBeNull()
    expect(readOrder(PROBLEM)).toBeNull()
    // 読み直したテーマのバージョンで確定できる
    fireEvent.click(screen.getByRole('button', { name: '確定する' }))
    await waitFor(() => expect(bodies(ANSWER)).toHaveLength(1))
    expect(bodies(ANSWER)[0]).toMatchObject({ revision: 'r2', measurement: 'm2' })
  })

  it('まだ言い切れなければ, そう書いて, 空にした欄からもう一度足せる', async () => {
    const { bodies } = await open({
      needed: [[200, neededOf()], later().reply],
      sources: [
        [200, measuringOf()],
        [200, grownSource()],
      ],
      measured: [
        [200, unsureOf()],
        [200, unsureOf({ looks: 1 }, { measurement: 'm2' })],
      ],
      items: [
        [200, addedOf({ before: null, after: null, left_out: [], unused_columns: [], notes: [] })],
      ],
    })
    await send()
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent('測り直しました。まだ言い切れません。'),
    )
    // 足す前の目安は残さない
    await waitFor(() => expect(bodies(NEEDED)).toHaveLength(2))
    expect(needed()).toHaveTextContent('見積もっています')
    expect(await outcome()).not.toHaveTextContent('になりました')
    expect(await outcome()).not.toHaveTextContent('足していません')
    expect(await outcome()).not.toHaveTextContent('使わなかった列')
    expect(place()).toHaveValue('')
    expect(await card()).toHaveTextContent('これまでに 1 回足したので')
    expect(await outcome()).toHaveTextContent('評価に 120 行を足しました。')
  })

  it('言い切れるかは足す前と同じ問い方と線で測り直したときだけ書き, 直したら消す', async () => {
    const back = later()
    const { bodies } = await open({
      measured: [[200, unsureOf()], [200, unsureOf()], [200, sureOf()], back.reply],
      items: [[200, addedOf()]],
    })
    await send()
    const shown = await outcome()
    const status = () => within(shown).getByRole('status')
    await waitFor(() => expect(status()).toHaveTextContent('まだ言い切れません。'))
    write('線', '0.35')
    expect(status()).toBeEmptyDOMElement()
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(3))
    await waitFor(() => expect(screen.queryByRole('textbox', { name: PLACE })).toBeNull())
    // 線を直して言い切れたのを, 足したからだとは書かない
    expect(status()).toBeEmptyDOMElement()
    expect(shown).toHaveTextContent('評価に 120 行を足しました。')
    expect(await card()).not.toHaveTextContent('言い切れるように')
    // 線を戻したら, その線で測り直してから書く
    write('線', '0.5')
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(4))
    expect(status()).toBeEmptyDOMElement()
    back.answer([200, unsureOf()])
    await waitFor(() => expect(status()).toHaveTextContent('まだ言い切れません。'))
  })

  const choose = () => fireEvent.click(screen.getByRole('radio', { name: 'どれにするか' }))
  it.each<[string, Partial<AnswerSource>, () => void, () => void]>([
    [
      '問い方',
      {},
      choose,
      () => fireEvent.click(screen.getByRole('radio', { name: 'どうなっているか' })),
    ],
    [
      '気にしない差の範囲',
      {},
      () => {
        choose()
        write('気にしない差の範囲', '0.02')
      },
      () => write('気にしない差の範囲', '0.05'),
    ],
    [
      '測る項目',
      { theme: null, question: null },
      () => write('測る項目', 'F1'),
      () => write('測る項目', 'AUC'),
    ],
  ])('%s を直したときも, 言い切れるかを消す', async (_name, changed, prepare, edit) => {
    const { bodies } = await open({
      sources: [[200, measuringOf(changed)]],
      items: [[200, addedOf()]],
    })
    const settled = (count: number) =>
      waitFor(() => {
        expect(bodies(MEASURE)).toHaveLength(count)
        expect(add()).toHaveAttribute('aria-disabled', 'false')
      })
    await card()
    prepare()
    await settled(2)
    await send()
    const shown = await outcome()
    const status = () => within(shown).getByRole('status')
    await waitFor(() => expect(status()).toHaveTextContent('まだ言い切れません。'))
    edit()
    expect(status()).toBeEmptyDOMElement()
    await settled(4)
    expect(status()).toBeEmptyDOMElement()
  })

  it('読み直して, 答えに選んだモデルが替わっていたら, 言い切れるかは書かない', async () => {
    const { bodies } = await open({
      sources: [[200, measuringOf({ chosen: 'result-a' })]],
      items: [[200, addedOf()]],
      more: { [`GET ${ANSWER}?chosen=result-a`]: [[200, measuringOf({ chosen: 'result-b' })]] },
    })
    await send()
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    await waitFor(() => expect(add()).toHaveAttribute('aria-disabled', 'false'))
    expect(await outcome()).toHaveTextContent('評価に 120 行を足しました。')
    expect(within(await outcome()).getByRole('status')).toBeEmptyDOMElement()
  })

  it('1 行も足せなければ, 理由を出して測り直さず, 書いた場所を残す', async () => {
    const reason = '足せる行がありません。学習に使っていない行を選んでください。'
    const left_out = [{ name: 'learned', text: 'どれかのモデルが学習に使った行', count: 150 }]
    const { bodies } = await open({
      items: [
        [200, addedOf({ added: 0, after: 598, left_out, notes: [], reason, revision: 'r1' })],
      ],
    })
    await send()
    const shown = await outcome()
    expect(shown).toHaveTextContent('行は足していません。評価は元のままです。')
    expect(shown).toHaveTextContent(reason)
    expect(shown).toHaveTextContent('選んだデータの 150 行はどれも足していません。')
    expect(shown).toHaveTextContent('どれかのモデルが学習に使った行: 150 行')
    expect(shown).not.toHaveTextContent('になりました')
    expect(within(shown).getByRole('status')).toBeEmptyDOMElement()
    await waitFor(() => expect(shown).toHaveFocus())
    expect(place()).toHaveValue('/data/later.csv')
    expect(add()).toHaveAttribute('aria-disabled', 'false')
    expect(bodies(MEASURE)).toHaveLength(1)
  })

  it('1 行も足していなくても, テーマのバージョンが替わっていれば読み直す', async () => {
    const { bodies } = await open({
      items: [[200, addedOf({ added: 0, reason: '足せる行がありません。', revision: 'r2' })]],
    })
    await send()
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    expect(await outcome()).toHaveTextContent('行は足していません。')
    await waitFor(async () =>
      expect(within(await outcome()).getByRole('status')).toHaveTextContent(
        '新しい結果は上の「前のモデルとの比較」に出ています。',
      ),
    )
    expect(await outcome()).not.toHaveTextContent('足した行も入れて')
  })

  it('数を数える前に断られたときは, 分からない数を書かない', async () => {
    const reason = '足すデータのファイルかフォルダが見つからないか、読めません。'
    const nothing = { given: null, before: null, after: null, left_out: [], notes: [] }
    const { bodies } = await open({
      items: [[200, addedOf({ ...nothing, added: 0, reason, unused_columns: [], revision: 'r1' })]],
    })
    await send('/data/gone.csv')
    const shown = await outcome()
    expect(shown.textContent).toBe(`行は足していません。評価は元のままです。${reason}`)
    expect(bodies(MEASURE)).toHaveLength(1)
  })

  it('測り直せなければ, 上の囲みの理由に任せて, 言い切れるとは書かない', async () => {
    const failed = measuredOf({ measurement: null, report: null, reason: '測れませんでした。' })
    await open({
      measured: [
        [200, unsureOf()],
        [200, failed],
      ],
      items: [[200, addedOf()]],
    })
    await send()
    expect(await screen.findByText('測れませんでした。')).toBeInTheDocument()
    expect(within(await outcome()).getByRole('status')).toBeEmptyDOMElement()
  })
})

describe('足せなかったとき', () => {
  it('見ていた結果が変わっていれば, 新しい結果を読む', async () => {
    const detail = '画面を開いた後に、測った結果が変わりました。行は足していません。'
    const { bodies } = await open({
      sources: [
        [200, measuringOf()],
        [200, grownSource()],
      ],
      measured: [
        [200, unsureOf()],
        [200, unsureOf({ looks: 1 })],
      ],
      items: [[409, { detail }]],
    })
    await send()
    const shown = await outcome()
    expect(within(shown).getByRole('alert')).toHaveTextContent(
      `見ていた結果が、変わっています。${detail}`,
    )
    expect(screen.queryByRole('button', { name: 'やめる' })).toBeNull()
    expect(readOrder(PROBLEM)).toBeNull()
    expect(bodies(MEASURE)).toHaveLength(1)
    fireEvent.click(within(shown).getByRole('button', { name: '新しい結果を読む' }))
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    const read = await outcome()
    expect(read).toHaveFocus()
    await waitFor(() =>
      expect(read.textContent).toBe('新しい結果は上の「前のモデルとの比較」に出ています。'),
    )
    expect(await card()).toHaveTextContent('これまでに 1 回足したので')
  })

  it('ほかの理由で断られたときは, 理由だけを出し, 頼みを残さない', async () => {
    await open({ items: [[400, { detail: '何で測るかを決めてください。' }]] })
    await send()
    const alert = within(await outcome()).getByRole('alert')
    expect(alert).toHaveTextContent('行を足せませんでした。何で測るかを決めてください。')
    expect(within(alert).queryByRole('button')).toBeNull()
    expect(readOrder(PROBLEM)).toBeNull()
    expect(place()).toHaveValue('/data/later.csv')
  })

  it.each([
    ['つながらない', () => broken()],
    ['502', (): Answer => [502, {}]],
    ['500', (): Answer => [500, { detail: null }]],
  ])(
    '足し終えたか分からなければ (%s), 押したときに同じ頼みを送って確かめる',
    async (_name, lost: () => Later) => {
      const again = later()
      const { bodies } = await open({ items: [lost(), again.reply] })
      await send()
      const alert = within(await outcome()).getByRole('alert')
      expect(alert).toHaveTextContent('行を足せたかを、確かめられませんでした。')
      expect(alert).toHaveTextContent(EXPLAINED)
      expect(readOrder(PROBLEM)?.body.data.source).toBe('/data/later.csv')
      // 足せたか分からないうちは, ほかの行を足せない
      expect(screen.queryByRole('textbox', { name: PLACE })).toBeNull()
      fireEvent.click(button('もう一度確かめる'))
      expect(await screen.findByText(/^行を足しています。/)).toBeInTheDocument()
      expect(screen.queryByTestId('add-items-outcome')).toBeNull()
      again.answer([200, addedOf()])
      await waitFor(async () =>
        expect(await outcome()).toHaveTextContent('評価に 120 行を足しました。'),
      )
      // focus は文が出た後の effect で移るので, 文だけを待つと遅い PC で間に合わない
      await waitFor(async () => expect(await outcome()).toHaveFocus())
      const [first, second] = bodies(ITEMS)
      expect(second).toEqual(first)
      expect(readOrder(PROBLEM)).toBeNull()
    },
  )

  it.each([
    [0, 40, '今の評価では、後から足した行が、頼む前より 40 行増えています。'],
    [40, 70, '今の評価では、後から足した行が、頼む前より 30 行増えています。'],
    [40, 40, '今の評価で、後から足した行は頼む前から増えていません。'],
    [0, 0, '今の評価に、後から足した行は入っていません。'],
    [
      // 頼んだ後に学習し直して, 前に足した行が外れている
      70,
      40,
      '今の評価には、後から足した行が 40 行入っています。前に足した分があれば、それも含む数です。',
    ],
  ])(
    '確かめ直して 409 なら, もう足してあるかもしれないと書き, 読み直すと足した行が増えたか (%i → %i) が分かる',
    async (before, added_rows, count) => {
      const detail = '画面を開いた後に、測った結果が変わりました。行は足していません。'
      const { bodies } = await open({
        sources: [
          [200, measuringOf()],
          [200, grownSource()],
        ],
        measured: [
          [200, unsureOf({}, { added_rows: before })],
          [200, unsureOf({}, { added_rows })],
        ],
        items: [
          [502, {}],
          [409, { detail }],
        ],
      })
      await send()
      await outcome()
      fireEvent.click(button('もう一度確かめる'))
      const alert = await screen.findByText(/もう足してあるかもしれません/)
      expect(alert.textContent).toBe(
        '前に頼んだ分はもう足してあるかもしれません。「新しい結果を読む」を押すと、後から足した行の数を確かめられます。',
      )
      expect(await outcome()).not.toHaveTextContent('行は足していません')
      expect(readOrder(PROBLEM)).toBeNull()
      expect(bodies(MEASURE)).toHaveLength(1)
      fireEvent.click(button('新しい結果を読む'))
      await waitFor(async () =>
        expect((await outcome()).textContent).toBe(
          `${count}新しい結果は上の「前のモデルとの比較」に出ています。`,
        ),
      )
      expect(bodies(ITEMS)).toHaveLength(2)
    },
  )

  it('足した後に新しい結果を読めなければ, 足した結果を残して, もう一度読める', async () => {
    const { bodies } = await open({
      sources: [
        [200, measuringOf()],
        [502, { detail: '読めません。' }],
        [200, grownSource()],
      ],
      measured: [
        [200, unsureOf()],
        [200, sureOf()],
      ],
      items: [[200, addedOf()]],
    })
    await send()
    const alert = await within(await outcome()).findByRole('alert')
    expect(alert).toHaveTextContent('新しい結果を読めませんでした。')
    expect(await outcome()).toHaveTextContent('評価に 120 行を足しました。')
    expect(within(await outcome()).getByRole('status')).toBeEmptyDOMElement()
    expect(bodies(MEASURE)).toHaveLength(1)
    fireEvent.click(within(alert).getByRole('button', { name: 'もう一度読む' }))
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent('言い切れるようになりました。'),
    )
    expect(bodies(ITEMS)).toHaveLength(1)
  })
})

describe('画面を離れて戻ったとき', () => {
  /** 返事の無いまま画面を離れ, もう一度開く */
  async function reopen(replies: Parameters<typeof open>[0]) {
    const first = await open({ items: [later().reply] })
    await send()
    await waitFor(() => expect(first.bodies(ITEMS)).toHaveLength(1))
    first.unmount()
    return { sent: first.bodies(ITEMS)[0], ...(await open(replies)) }
  }

  it('開いただけでは送らずに知らせ, 押したら同じ頼みを送り, 足し終えていれば結果を出して測り直す', async () => {
    const adding = later()
    const { bodies, sent } = await reopen({
      sources: [[200, grownSource()]],
      measured: [[200, sureOf()]],
      items: [adding.reply],
    })
    await screen.findByTestId('measured-headline')
    await settle()
    const alert = within(await outcome()).getByRole('alert')
    expect(alert).toHaveTextContent(
      `前に頼んだ行を足せたかが、まだ分かりません。足すデータ: /data/later.csv${EXPLAINED}`,
    )
    expect(bodies(ITEMS)).toEqual([])
    expect(readOrder(PROBLEM)).not.toBeNull()
    // 読み上げるものの無い段落を置かない
    expect(alert.querySelectorAll('p:empty')).toHaveLength(0)
    // 自分で押したのではないので, 読んでいる所から focus を動かさない
    expect(await outcome()).not.toHaveFocus()
    fireEvent.click(button('もう一度確かめる'))
    await waitFor(() => expect(bodies(ITEMS)).toEqual([sent]))
    adding.answer([200, addedOf()])
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent('言い切れるようになりました。'),
    )
    expect(bodies(MEASURE)).toHaveLength(2)
    expect(readOrder(PROBLEM)).toBeNull()
  })

  it('やめると, 頼みを送らずに忘れ, 隠していた欄を出す', async () => {
    const { bodies, unmount } = await reopen({})
    await card()
    expect(screen.queryByRole('textbox', { name: PLACE })).toBeNull()
    expect(screen.queryByRole('button', { name: TITLE })).toBeNull()
    fireEvent.click(button('やめる'))
    expect(screen.queryByTestId('add-items-outcome')).toBeNull()
    await waitFor(() => expect(place()).toHaveFocus())
    expect(readOrder(PROBLEM)).toBeNull()
    unmount()
    const next = await open()
    await card()
    expect(screen.queryByTestId('add-items-outcome')).toBeNull()
    expect([...bodies(ITEMS), ...next.bodies(ITEMS)]).toEqual([])
  })

  it.each([
    ['まだ確定していない', measuringOf()],
    // 問い方の欄が無い
    ['前に確定した', measuringOf({ previous: sourceOf().previous })],
  ])(
    '言い切れた答え (%s) でやめると, 囲みは消え, 次の「答え」の囲みへ focus を移す',
    async (_name, source) => {
      await reopen({ sources: [[200, source]], measured: [[200, sureOf()]] })
      await screen.findByTestId('measured-headline')
      const drop = await screen.findByRole('button', { name: 'やめる' })
      drop.focus()
      fireEvent.click(drop)
      noCard()
      await waitFor(() => expect(screen.getByRole('region', { name: '答え' })).toHaveFocus())
    },
  )

  it('確かめるまでは, 隠している目安を, 答えの囲みから指さない', async () => {
    const pointer = '行を足せば言い切れそうかは上の「行を足して測り直す」に出ています。'
    const answer = () => screen.getByRole('region', { name: '答え' })
    await reopen({})
    await waitFor(() => expect(answer()).toHaveTextContent('まだ答えを確定できません。'))
    expect(answer()).not.toHaveTextContent(pointer)
    // ほかの次にすることは残す
    expect(answer()).toHaveTextContent('前のモデルとの差がはっきりしません。')
    fireEvent.click(button('やめる'))
    expect(answer()).toHaveTextContent(pointer)
    cleanup()
    // 送った後に返事が無かったときも同じ
    await open({ items: [[502, {}]] })
    await send()
    await outcome()
    expect(answer()).not.toHaveTextContent(pointer)
  })

  it('頼む前の行数と印の無い, 前の形の頼みは新しいデータを足す頼みとして確かめる', async () => {
    const body = {
      kind: 'usable',
      line: 0.5,
      margin: null,
      data: { source: '/data/later.csv', loader: null, options: null },
      key_columns: [],
      measurement: 'm0',
      revision: 'r1',
    }
    localStorage.setItem(`studio-adding:${PROBLEM}`, JSON.stringify(body))
    const left = [{ data: body.data, key_columns: [], count: 40, digest: 'd1' }]
    const { bodies } = await open({
      measured: [[200, unsureOf({}, { items: { reason: null, left, notes: [] }, added_rows: 40 })]],
      items: [[409, { detail: '変わりました。' }]],
    })
    fireEvent.click(await screen.findByRole('button', { name: 'もう一度確かめる' }))
    fireEvent.click(await screen.findByRole('button', { name: '新しい結果を読む' }))
    expect(bodies(ITEMS)).toEqual([body])
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent(
        '今の評価には、後から足した行が 40 行入っています。前に足した分があれば、それも含む数です。',
      ),
    )
    cleanup()
    localStorage.setItem(`studio-adding:${PROBLEM}`, JSON.stringify(body))
    const gone = addedOf({ added: 0, source: 'gone', reason: '見つかりません。', revision: 'r1' })
    await open({
      measured: [[200, unsureOf({}, { items: { reason: null, left, notes: [] } })]],
      items: [[200, gone]],
    })
    fireEvent.click(await screen.findByRole('button', { name: 'もう一度確かめる' }))
    await waitFor(async () => expect(await outcome()).toHaveTextContent('見つかりません。'))
    expect(screen.queryByRole('button', { name: 'この場所から足し直す' })).toBeNull()
  })

  it('返事が無かった後にやめても, 書いた欄は残す', async () => {
    await open({ items: [[502, {}]] })
    await send()
    await outcome()
    fireEvent.click(button('やめる'))
    expect(place()).toHaveValue('/data/later.csv')
  })

  it('もう全て入っていると分かったときも, 外れているという知らせが消えるように読み直す', async () => {
    const same = addedOf({ added: 0, reason: 'もう全て入っています。', revision: 'r1' })
    const { bodies } = await reopen({ items: [[200, same]] })
    await card()
    fireEvent.click(button('もう一度確かめる'))
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    expect(await outcome()).toHaveTextContent('もう全て入っています。')
  })

  it('離れた後に届いた返事は使わず, 戻ったときに確かめられるように頼みを残す', async () => {
    const adding = later()
    const { bodies, unmount } = await open({ items: [adding.reply] })
    await send()
    unmount()
    adding.answer([200, addedOf()])
    await adding.reply
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(readOrder(PROBLEM)).not.toBeNull()
    expect(bodies(MEASURE)).toHaveLength(1)
  })

  it('残した頼みが読めなければ, 無いものとする', async () => {
    for (const saved of ['{', '1', '{}', 'null']) {
      localStorage.setItem(`studio-adding:${PROBLEM}`, saved)
      expect(readOrder(PROBLEM)).toBeNull()
    }
    const { bodies } = await open()
    expect(within(await card()).getByRole('status')).toBeEmptyDOMElement()
    expect(bodies(ITEMS)).toEqual([])
  })
})

describe('前に足した行が評価から外れているとき', () => {
  const data = { source: '/data/later.csv', loader: null, options: { sep: ',' } }
  const left = [{ data, key_columns: ['store'], count: 40, digest: 'd1' }]

  it('言い切れていても, 理由と一緒に足し直すボタンを出し, 前と同じデータと列を送る', async () => {
    const reason = '今の行で言い切れています。外れている 40 行は足し直せます。'
    const { bodies } = await open({
      measured: [
        [200, measuredOf({ items: { reason, left, notes: [] } })],
        [200, sureOf()],
      ],
      // もう全て評価にあると分かったときも, 外れているという知らせが消えるので測り直す
      items: [[200, addedOf({ added: 0, reason: 'もう全て入っています。', revision: 'r1' })]],
    })
    const shown = await card()
    expect(shown).toHaveTextContent(reason)
    expect(shown).not.toHaveTextContent('前に足した行のうち')
    expect(shown).toHaveTextContent('結果を見てから足した回数は 1 回増えます。')
    expect(screen.queryByRole('textbox', { name: PLACE })).toBeNull()
    fireEvent.click(
      within(shown).getByRole('button', { name: '外れた 40 行（later.csv）を足し直す' }),
    )
    await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
    expect(bodies(ITEMS)).toEqual([
      expect.objectContaining({
        data,
        key_columns: ['store'],
        measurement: 'm1',
        left_digest: 'd1',
      }),
    ])
    expect(await outcome()).toHaveTextContent('もう全て入っています。')
  })

  it('「どうなっているか」で足し直したら, 言い切れるかは書かない', async () => {
    await open({
      measured: [
        [200, measuredOf({ items: { reason: '足し直せます。', left, notes: [] } })],
        [200, measuredOf({ items: { reason: '足し直せます。', left, notes: [] } })],
        [200, measuredOf()],
      ],
      items: [[200, addedOf({ added: 40 })]],
    })
    await card()
    fireEvent.click(screen.getByRole('radio', { name: 'どうなっているか' }))
    const again = button(/外れた 40 行/)
    await waitFor(() => expect(again).toHaveAttribute('aria-disabled', 'false'))
    fireEvent.click(again)
    const shown = await outcome()
    await waitFor(() =>
      expect(within(shown).getByRole('status').textContent).toBe(
        '足した行も入れて、測り直しました。新しい結果は上の「前のモデルとの比較」に出ています。',
      ),
    )
  })

  const MOVED = '前と同じデータの、今の場所'
  const nothing = {
    added: 0,
    given: null,
    before: null,
    after: null,
    left_out: [],
    unused_columns: [],
    notes: [],
    reason: '足せる行がありません。学習に使っていない行を選んでください。',
    revision: 'r1',
  }

  it('前のデータが見つからないか, 中身が違えば, 分けて書き, 今の場所を選んで足し直せる', async () => {
    // 同じデータから, 違う列で足したものも外れている
    const same = { data, key_columns: [], count: 5, digest: 'd1' }
    const items = { reason: '足し直せます。', left: [...left, same], notes: [] }
    const { bodies } = await open({
      measured: [
        [200, measuredOf({ items })],
        [200, measuredOf({ items })],
        [200, sureOf()],
      ],
      items: [
        [200, addedOf({ ...nothing, source: 'gone' })],
        [200, addedOf({ ...nothing, source: 'other' })],
        [200, addedOf({ added: 40 })],
      ],
    })
    await card()
    expect(screen.queryByRole('textbox', { name: MOVED })).toBeNull()
    fireEvent.click(button(/外れた 40 行/))
    const shown = await outcome()
    expect(shown.textContent).toBe(
      '行は足していません。評価は元のままです。前に足したデータが、見つからないか、読めません。場所を移していれば、下で今の場所を選んでください。',
    )
    // 今の場所を選ぶ欄は押した行の分だけを出す
    const moved = () => screen.getByRole('textbox', { name: MOVED })
    expect(moved()).toHaveValue('/data/later.csv')
    write(MOVED, ' ')
    // 書き直している間は, まだ知らせない
    expect(moved()).toBeValid()
    fireEvent.click(button('この場所から足し直す'))
    expect(moved()).toHaveFocus()
    expect(moved()).toHaveAccessibleDescription(/今の場所を書いてください。/)
    expect(bodies(ITEMS)).toHaveLength(1)
    write(MOVED, ' /archive/later.csv ')
    // 測り直している間は送らない
    write('線', '0.35')
    fireEvent.click(button('この場所から足し直す'))
    expect(bodies(ITEMS)).toHaveLength(1)
    await waitFor(() =>
      expect(button('この場所から足し直す')).toHaveAttribute('aria-disabled', 'false'),
    )
    fireEvent.click(button('この場所から足し直す'))
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent(
        '選んだデータは前に足したときと中身が違います。中身を変えていないデータが残っていれば、下で場所を選んでください。',
      ),
    )
    // 何も替わっていないので測り直さず, 書いた場所を残す
    expect(bodies(MEASURE)).toHaveLength(2)
    expect(moved()).toHaveValue(' /archive/later.csv ')
    write(MOVED, '/archive/first.csv')
    fireEvent.click(button('この場所から足し直す'))
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent('評価に 40 行を足しました。'),
    )
    // どこを選んでも, 初めに足したときのデータと比べてもらう
    expect(bodies(ITEMS).map((body) => [body.data, body.key_columns, body.left_digest])).toEqual(
      ['/data/later.csv', '/archive/later.csv', '/archive/first.csv'].map((source) => [
        { ...data, source },
        ['store'],
        'd1',
      ]),
    )
  })

  it('まだ言い切れない答えで, 中身の違うデータを足し直そうとしたら, 新しいデータとして足せると伝える', async () => {
    const items = { reason: null, left, notes: [] }
    const other = addedOf({ ...nothing, source: 'other' })
    const { bodies } = await open({
      measured: [[200, unsureOf({}, { items })]],
      items: [
        [200, other],
        [200, addedOf({ ...nothing, source: 'gone' })],
        [200, other],
      ],
    })
    await card()
    fireEvent.click(button(/外れた 40 行/))
    const text =
      '行は足していません。評価は元のままです。選んだデータは前に足したときと中身が違います。中身を変えていないデータが残っていれば、下で場所を選んでください。'
    const fresh = '残っていなければ、「足すデータの場所」で選ぶと、新しいデータとして足せます。'
    expect((await outcome()).textContent).toBe(`${text}${fresh}`)
    fireEvent.click(button(/外れた 40 行/))
    await waitFor(async () =>
      expect(await outcome()).toHaveTextContent('見つからないか、読めません。'),
    )
    expect(await outcome()).not.toHaveTextContent(fresh)
    // 新しいデータを足す欄からは, 印を付けずに送り, 足し直しの文は出さない
    await send('/data/later.csv')
    await waitFor(() => expect(bodies(ITEMS)).toHaveLength(3))
    expect(bodies(ITEMS).map((body) => body.left_digest)).toEqual(['d1', 'd1', null])
    expect((await outcome()).textContent).toBe(
      `行は足していません。評価は元のままです。${nothing.reason}`,
    )
    expect(bodies(MEASURE)).toHaveLength(1)
  })

  it('Finder でも今の場所を選べる. 画像と離れた領域のフォルダも選び直せる', async () => {
    const finder = '/api/infer/finder'
    const options = { masks: '/data/marks', mask_suffix: '_m' }
    const pair = {
      data: { source: '/data/cells', loader: null, options },
      key_columns: [],
      count: 4,
      digest: 'd2',
    }
    const { bodies } = await open({
      sources: [[200, measuringOf({ unit: '件' })]],
      measured: [
        [200, measuredOf({ items: { reason: '足し直せます。', left: [pair], notes: [] } })],
      ],
      items: [[200, addedOf({ ...nothing, unit: '件', source: 'gone' })]],
      more: {
        [`GET ${finder}`]: [[200, { available: true }]],
        [`POST ${finder}`]: [
          [200, { path: '/archive/cells' }],
          [200, { path: '/archive/marks' }],
        ],
      },
    })
    await card('データを足して測り直す')
    fireEvent.click(button(/外れた 4 件/))
    const picks = await screen.findAllByRole('button', { name: 'Finder で選ぶ (フォルダ)' })
    expect(picks).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Finder で選ぶ (ファイル)' })).toBeNull()
    fireEvent.click(picks[0]!)
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: MOVED })).toHaveValue('/archive/cells'),
    )
    const masks = () => screen.getByRole('textbox', { name: '前と同じ領域のフォルダの、今の場所' })
    fireEvent.change(masks(), { target: { value: '' } })
    fireEvent.click(button('この場所から足し直す'))
    expect(masks()).toHaveFocus()
    expect(masks()).toBeInvalid()
    expect(bodies(ITEMS)).toHaveLength(1)
    fireEvent.click(picks[1]!)
    await waitFor(() => expect(masks()).toHaveValue('/archive/marks'))
    fireEvent.click(button('この場所から足し直す'))
    await waitFor(() => expect(bodies(ITEMS)).toHaveLength(2))
    expect(bodies(ITEMS)[1]!.data).toEqual({
      source: '/archive/cells',
      loader: null,
      options: { masks: '/archive/marks', mask_suffix: '_m' },
    })
  })

  it.each([
    ['中身は同じなのに足せない', { source: 'same' as const }, /外れた 40 行/],
    ['新しいデータが見つからない', { source: 'gone' as const }, TITLE],
  ])('%s ときは, 足せなかった理由をそのまま出す', async (_name, changed, name) => {
    await open({
      measured: [[200, unsureOf({}, { items: { reason: null, left, notes: [] } })]],
      items: [[200, addedOf({ ...nothing, ...changed })]],
    })
    await card()
    write(PLACE, '/data/new.csv')
    fireEvent.click(button(name))
    expect(await outcome()).toHaveTextContent(nothing.reason)
    await settle()
    expect(screen.queryByRole('textbox', { name: MOVED })).toBeNull()
  })

  it('画面を離れて戻り, 確かめて足し直せなかったときも, 今の場所を選べる', async () => {
    const measured: Answer[] = [
      [200, measuredOf({ items: { reason: '足し直せます。', left, notes: [] } })],
    ]
    const first = await open({ measured, items: [later().reply] })
    await card()
    fireEvent.click(button(/外れた 40 行/))
    first.unmount()
    const { bodies } = await open({
      measured,
      items: [[200, addedOf({ ...nothing, source: 'gone' })]],
    })
    expect(await outcome()).toHaveTextContent('足すデータ: /data/later.csv')
    fireEvent.click(button('もう一度確かめる'))
    expect(await screen.findByRole('textbox', { name: MOVED })).toBeInTheDocument()
    expect(bodies(ITEMS)[0]).toEqual(first.bodies(ITEMS)[0])
    expect(bodies(ITEMS)[0]).toMatchObject({ left_digest: 'd1' })
  })

  it('まだ言い切れなければ, 新しいデータを足す欄と一緒に出す', async () => {
    await open({ measured: [[200, unsureOf({}, { items: { reason: null, left, notes: [] } })]] })
    const shown = await card()
    expect(place()).toBeInTheDocument()
    expect(shown).toHaveTextContent(
      '前に足した行のうち、モデルを学習し直したために、評価から外れたものがあります。前と同じデータから足し直せます。',
    )
    expect(within(shown).getByRole('button', { name: /外れた 40 行/ })).toBeInTheDocument()
    cleanup()
    // 理由をほかの囲みが出していても, 足し直すボタンは出す
    const next = '外れている 40 行は足し直せます。'
    const undecided = { reason: '今の行では分かりません。', next, path: null }
    const items = { reason: next, left, notes: [] }
    await open({ measured: [[200, unsureOf({}, { growth: null, items, undecided })]] })
    expect(within(await card()).getByRole('button', { name: /外れた 40 行/ })).toBeInTheDocument()
  })
})

it('テーマに付いていない問題では, テーマのバージョンを送らない', async () => {
  const { bodies } = await open({
    sources: [[200, measuringOf({ theme: null, question: null })]],
    items: [[200, addedOf({ revision: null })]],
  })
  await send()
  await waitFor(() => expect(bodies(ITEMS)).toHaveLength(1))
  expect(bodies(ITEMS)[0]).toMatchObject({ revision: null, evaluation: expect.anything() })
  expect(themeOf().revision).toBe('r1')
  // バージョンが無くても, 足したら測り直す
  await waitFor(() => expect(bodies(MEASURE)).toHaveLength(2))
})
