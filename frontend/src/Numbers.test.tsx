import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { createRoot } from 'react-dom/client'

import { AnswerPage } from './Answer'
import { readDraft, type AnswerSource, type Answered } from './lib/answer'
import { resetScreenNames } from './lib/names'
import type { AnswerTable } from './lib/numbers'
import type { Numbers, Question } from './lib/themes'
import { NumbersFields, NumbersTable } from './Numbers'
import { ThemePage } from './ThemePage'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  PROBLEM,
  SECOND,
  THEME,
  baselineOf,
  conclusionOf,
  evidenceWith,
  firstOf,
  layersOf,
  numbersOf,
  secondOf,
  sourceOf,
  tableOf,
  themeOf,
} from './test/themes'

// アプリの外で測った数を, 答えの根拠として書くことと, 答えの下と次の問いで見られることを確かめる

const URL = `/problems/${PROBLEM}/answer`

const ORIGIN = '数の表の数は、使う人が手で入れたものです。ML-Studio では確かめていません。'
const MIXED =
  '「手で入れた数」と書いてある表の数は、使う人が手で入れたものです。ML-Studio では確かめていません。'
const NO_RANGE =
  '数の表に、幅を書いていない行があります。その行の値の違いが、たまたまかどうかは分かりません。'
const NO_COUNT =
  '数の表に、件数を書いていない行があります。その行の値を、何件で測ったかは分かりません。'

/** 「どうなっているか」の 1 つ目の問い */
const asked = (changed: Partial<Question> = {}): Question =>
  firstOf({ text: 'どの店で売り切れが多いか', kind: 'describe', line: null, ...changed })

/** 数の表を付けて確定した答え */
const answeredWith = (numbers = numbersOf()) =>
  conclusionOf({
    answer: '駅前に多い。',
    verdict: null,
    evidence: [...conclusionOf().evidence, numbers],
    limits: [ORIGIN, NO_RANGE, NO_COUNT, '8 月だけの数。'],
  })

/** まだ答えていない「どうなっているか」の問い */
const waiting = () =>
  sourceOf({ theme: themeOf({ questions: [asked({ conclusions: [] })] }), question: FIRST })

/** 数の表を付けて答えた問い */
const answered = (changed: Partial<AnswerSource> = {}) =>
  sourceOf({
    theme: themeOf({ questions: [asked({ conclusions: [answeredWith()] })] }),
    question: FIRST,
    keeps: true,
    ...changed,
  })

/** 答えを決める画面を開く. later は, 1 回目の確定が断られた後に読み直す元の値 */
async function open(source: AnswerSource, later?: AnswerSource) {
  const reply: Answered = { theme: themeOf(), question: FIRST, next: null, failure: null }
  const done: Answer = [201, reply]
  const refused: Answer = [409, { detail: 'ほかの画面で直されていました。' }]
  const sent = stubStudio({
    [`GET ${URL}`]:
      later === undefined
        ? [[200, source]]
        : [
            [200, source],
            [200, later],
          ],
    [`POST ${URL}`]: later === undefined ? [done] : [refused, done],
  })
  const onOpenTheme = vi.fn<(theme: string) => void>()
  const rest = {
    onOpenStage: vi.fn<() => void>(),
    onOpenProblem: vi.fn<() => void>(),
    onOpenAnswer: vi.fn<() => void>(),
    onNext: vi.fn<() => void>(),
    onLeave: vi.fn<() => void>(),
  }
  render(<AnswerPage project={PROBLEM} onOpenTheme={onOpenTheme} {...rest} />)
  await screen.findByRole('heading', { level: 1 })
  return { sent, onOpenTheme }
}

const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const fixed = () => {
  const list = screen.queryByRole('list', { name: '必ず残る限界' })
  return list === null
    ? []
    : within(list)
        .getAllByRole('listitem')
        .map((item) => item.textContent)
}
const PASTE = '表計算ソフトから貼り付ける'
const READ = '貼り付けた行を足す'

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('数の表を書く', () => {
  it('手で書いた行を答えの根拠に付け, 必ず残る限界を確定する前に見せる', async () => {
    const { sent, onOpenTheme } = await open(waiting())
    expect(fixed()).toEqual([])
    press('数の表を足す')
    expect(box('何の数か')).toHaveFocus()
    write('何の数か', '売り切れの回数')
    write('どうやって測ったか', '在庫が 0 になった日を数えた')
    write('1 行目の名前', '駅前')
    write('1 行目の値', '1,204')
    expect(fixed()).toEqual([ORIGIN, NO_RANGE, NO_COUNT])
    write('1 行目の下', '1,100')
    write('1 行目の上', '1,300')
    expect(fixed()).toEqual([ORIGIN, NO_COUNT])
    press('確定する')
    await waitFor(() => expect(onOpenTheme).toHaveBeenCalledWith(THEME))
    const { conclusion } = sent[0]!.body as { conclusion: Record<string, unknown[]> }
    expect(conclusion.evidence!.at(-1)).toEqual({
      kind: 'numbers',
      id: null,
      problem: null,
      text: null,
      numbers: {
        what: '売り切れの回数',
        how: '在庫が 0 になった日を数えた',
        origin: 'manual',
        unit: null,
        counted: null,
        measured_on: null,
        source: null,
        rows: [{ name: '駅前', value: 1204, low: 1100, high: 1300, count: null }],
      },
    })
    expect(conclusion.limits).toEqual([ORIGIN, NO_COUNT, '休日は確かめていない。'])
    expect(readDraft(PROBLEM).touched).toEqual({})
  })

  it('キーボードだけで行を足し引きできるように, 押したボタンが消えても focus を残す', async () => {
    await open(waiting())
    press('数の表を足す')
    press('行を足す')
    expect(box('2 行目の名前')).toHaveFocus()
    write('2 行目の名前', '郊外')
    press('1 行目を消す')
    expect(box('1 行目の名前')).toHaveValue('郊外')
    expect(screen.getByRole('button', { name: '1 行目を消す' })).toHaveFocus()
    // 最後の 1 行は, 欄を残して中身だけを消す
    press('1 行目を消す')
    expect(box('1 行目の名前')).toHaveValue('')
    press('数の表を消す')
    expect(screen.queryByTestId('numbers-field')).toBeNull()
    expect(screen.getByRole('button', { name: '数の表を足す' })).toHaveFocus()
  })

  it('画面が出た直後に押しても, 足した表の初めの欄へ focus を移す', async () => {
    function Host() {
      const [tables, setTables] = useState<AnswerTable[]>([])
      return <NumbersFields tables={tables} checked={false} onChange={setTables} />
    }
    // act は effect を先に流してしまうので, 使わずに描き, DOM に入ったらすぐに押す
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', false)
    const host = document.body.appendChild(document.createElement('div'))
    const root = createRoot(host)
    const observer = new MutationObserver(() => {
      observer.disconnect()
      host.querySelector('button')!.click()
    })
    observer.observe(host, { childList: true })
    try {
      root.render(<Host />)
      await waitFor(() => expect(host.querySelector('input')).not.toBeNull())
      expect(host.querySelector('input')).toHaveFocus()
    } finally {
      root.unmount()
      host.remove()
    }
  })

  it('足りない欄があれば送らず, どの欄をどう直すかを欄に結び付けて出す', async () => {
    const { sent } = await open(waiting())
    press('数の表を足す')
    write('1 行目の名前', '駅前')
    write('1 行目の値', '3')
    write('1 行目の下', '4')
    // 書いている間は責めない
    expect(screen.queryByTestId('field-error')).toBeNull()
    press('確定する')
    await screen.findAllByTestId('field-error')
    expect(box('何の数か')).toHaveAccessibleDescription(/何の数かを書いてください。$/)
    expect(box('どうやって測ったか')).toBeInvalid()
    expect(box('1 行目の下')).not.toBeInvalid()
    expect(box('1 行目の上')).toHaveAccessibleDescription('上も書くか、下を空にしてください。')
    write('1 行目の下', '')
    write('1 行目の上', '4')
    expect(box('1 行目の下')).toHaveAccessibleDescription('下も書くか、上を空にしてください。')
    expect(sent).toHaveLength(0)
  })

  it('問い方が「どうなっているか」でなければ, 数の表の欄を出さず, 書きかけの表も送らない', async () => {
    const { sent } = await open(sourceOf())
    expect(screen.queryByRole('button', { name: '数の表を足す' })).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: 'どうなっているか' }))
    press('数の表を足す')
    write('1 行目の名前', '駅前')
    const warning = '数の表は、このままでは残りません。'
    expect(screen.queryByText(warning)).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: '使ってよいか' }))
    expect(screen.queryByTestId('numbers-field')).toBeNull()
    expect(fixed()).toEqual([])
    // 書いた数が, 知らないうちに消えないようにする
    expect(screen.getByText(warning).closest('[role="alert"]')).toHaveTextContent(
      '問い方が「どうなっているか」の答えだけです。',
    )
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(JSON.stringify(sent[0]!.body)).not.toContain('numbers')
  })

  it('何も書いていない表だけなら, 問い方を替えても残らないことを知らせない', async () => {
    await open(sourceOf())
    fireEvent.click(screen.getByRole('radio', { name: 'どうなっているか' }))
    press('数の表を足す')
    fireEvent.click(screen.getByRole('radio', { name: '使ってよいか' }))
    expect(screen.queryByText(/このままでは残りません/)).toBeNull()
  })
})

describe('表計算ソフトからの貼り付け', () => {
  it('読めた行を足し, 読めなかった行は理由を出して欄に残す. 直せば続けて足せる', async () => {
    await open(waiting())
    press('数の表を足す')
    write(PASTE, '店\t回数\t下\t上\t日数\n駅前\t12\t9\t15\t31\n郊外\t約30')
    press(READ)
    expect(box('1 行目の名前')).toHaveValue('駅前')
    expect(box('1 行目の件数')).toHaveValue('31')
    expect(screen.queryByRole('textbox', { name: '2 行目の名前' })).toBeNull()
    const field = within(screen.getByTestId('numbers-field'))
    expect(field.getByRole('status')).toHaveTextContent('1 行を表に足しました。')
    expect(field.getByRole('status')).toHaveTextContent(
      '「店 回数 下 上 日数」は、見出しと見て飛ばしました。',
    )
    expect(field.getByRole('status')).toHaveTextContent(
      '読めなかった行が 1 行あります。上の欄に残したので、直してからもう一度足してください。「郊外 約30」: 値の「約30」を数として読めません。',
    )
    // 列の意味を決めた見出しも一緒に残す
    const heading = '店\t回数\t下\t上\t日数'
    expect(box(PASTE)).toHaveValue(`${heading}\n郊外\t約30`)
    write(PASTE, `${heading}\n郊外\t30`)
    press(READ)
    expect(box('1 行目の名前')).toHaveValue('駅前')
    expect(box('2 行目の値')).toHaveValue('30')
    expect(box(PASTE)).toHaveValue('')
  })

  it('見出しから列の意味が違うと分かれば 1 行も足さず, 貼り付けた文を残して直し方を伝える', async () => {
    await open(waiting())
    press('数の表を足す')
    const text = '層\t正解率\t標準偏差\t件数\n8 層\t0.74\t0.02\t200'
    write(PASTE, text)
    press(READ)
    expect(within(screen.getByTestId('numbers-field')).getByRole('status')).toHaveTextContent(
      /^1 行も足していません。「層 正解率 標準偏差 件数」を見出しと見ましたが、3 列目の「標準偏差」が、下、上、件数のどれか分かりません。/,
    )
    expect(box(PASTE)).toHaveValue(text)
    expect(box('1 行目の名前')).toHaveValue('')
    // 要らない列を消せば足せる
    write(PASTE, '層\t正解率\n8 層\t0.74')
    press(READ)
    expect(box('1 行目の値')).toHaveValue('0.74')
  })

  it('見出しの無い表では, どの列を何として読んだかを伝える', async () => {
    await open(waiting())
    press('数の表を足す')
    write(PASTE, '4 層\t0.61\t0.58\t0.64')
    press(READ)
    expect(within(screen.getByTestId('numbers-field')).getByRole('status')).toHaveTextContent(
      '見出しが無いので、3 列目を下、4 列目を上として読みました。違っていたら、表の行を直してください。',
    )
    expect(box('1 行目の上')).toHaveValue('0.64')
  })

  it('貼り付けたまま足していない行があれば, 気付かずに確定させない', async () => {
    const { sent } = await open(waiting())
    press('数の表を足す')
    write('何の数か', '売り切れの回数')
    write('どうやって測ったか', '数えた')
    write('1 行目の名前', '駅前')
    write('1 行目の値', '12')
    write(PASTE, '郊外\t30')
    press('確定する')
    await screen.findByTestId('field-error')
    expect(box(PASTE)).toHaveAccessibleDescription(
      /この欄の行は、まだ表に入っていません。「貼り付けた行を足す」を押すか、要らなければ欄を空にしてください。$/,
    )
    expect(sent).toHaveLength(0)
  })

  it('名前の欄に何行かを貼り付けても表として読み, 1 つの欄の中身はそのまま入れる', async () => {
    await open(waiting())
    press('数の表を足す')
    const paste = (text: string) =>
      fireEvent.paste(box('1 行目の名前'), { clipboardData: { getData: () => text } })
    // 既定の貼り付けを止めなければ真
    expect(paste('駅前')).toBe(true)
    expect(paste('駅前\t12\n郊外\t30')).toBe(false)
    expect(box('2 行目の名前')).toHaveValue('郊外')
  })

  it('欄に残った表に別の表をつないで押し直しても, 断った行を残った表の見出しで読まない', async () => {
    await open(waiting())
    press('数の表を足す')
    write(PASTE, '店\t回数\t下\t上\nB\t約12\t9\t15')
    press(READ)
    fireEvent.paste(box('1 行目の名前'), {
      clipboardData: { getData: () => '層\t正解率\t\t\nA\t0.74\t0.02\t100' },
    })
    const status = within(screen.getByTestId('numbers-field')).getByRole('status')
    expect(status).toHaveTextContent('3 列目に見出しがありません。')
    const kept = (box(PASTE) as HTMLTextAreaElement).value
    press(READ)
    expect(status).toHaveTextContent(
      '前の行「層 正解率 」が見出しなら、3 列目からの意味が変わります。',
    )
    expect(box('1 行目の名前')).toHaveValue('')
    expect(box(PASTE)).toHaveValue(kept)
  })

  it('値の列の見出しが数の表をつないで押し直しても, 断った列を残った表の見出しで読まない', async () => {
    await open(waiting())
    press('数の表を足す')
    write(PASTE, '店\t回数\t下\t上\nB\t約12\t9\t15')
    press(READ)
    fireEvent.paste(box('1 行目の名前'), {
      clipboardData: { getData: () => 'モデル\t2025\t標準偏差\t件数\nA\t0.74\t0.02\t100' },
    })
    const status = within(screen.getByTestId('numbers-field')).getByRole('status')
    expect(status).toHaveTextContent(/^1 行も足していません。/)
    press(READ)
    expect(status).toHaveTextContent('表に足せる行がありませんでした。')
    expect(box('1 行目の名前')).toHaveValue('')
  })

  it('画面を開き直しても, 書きかけの表から続けられる', async () => {
    await open(waiting())
    press('数の表を足す')
    write(PASTE, '駅前\t12')
    press(READ)
    write('何の数か', '売り切れの回数')
    cleanup()
    await open(waiting())
    expect(box('何の数か')).toHaveValue('売り切れの回数')
    expect(box('1 行目の値')).toHaveValue('12')
  })
})

describe('数の表のある答えを開き直したとき', () => {
  it('数を直していなければ次の問いだけを足し, 数だけを直しても答えを確定し直す', async () => {
    const { sent } = await open(answered())
    expect(screen.getByRole('button', { name: '次の問いへ進む' })).toBeInTheDocument()
    // 必ず残る限界は, 直せる欄に入れない
    expect(fixed()).toEqual([ORIGIN, NO_RANGE, NO_COUNT])
    expect(box('限界 1')).toHaveValue('8 月だけの数。')
    expect(screen.queryByRole('textbox', { name: '限界 2' })).toBeNull()

    write('1 行目の値', '13')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    const [row, ...others] = tableOf().rows
    const { evidence } = conclusionOf()
    expect(sent[0]!.body).toMatchObject({
      conclusion: {
        answer: '駅前に多い。',
        evidence: [
          { ...evidence[0], problem: PROBLEM },
          numbersOf({ rows: [{ ...row!, value: 13 }, ...others] }),
        ],
        limits: [ORIGIN, NO_RANGE, NO_COUNT, '8 月だけの数。'],
      },
    })
  })

  it('件数を後から足すと, 当てはまらなくなった限界は消え, 直せる欄にも出ない', async () => {
    const { sent } = await open(answered())
    for (const at of tableOf().rows.keys()) {
      write(`${at + 1} 行目の下`, '')
      write(`${at + 1} 行目の上`, '')
      write(`${at + 1} 行目の件数`, '31')
    }
    expect(fixed()).toEqual([ORIGIN, NO_RANGE])
    expect(box('限界 1')).toHaveValue('8 月だけの数。')
    expect(screen.queryByRole('textbox', { name: '限界 2' })).toBeNull()
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      conclusion: { limits: [ORIGIN, NO_RANGE, '8 月だけの数。'] },
    })
  })

  it('書きかけの表の形が壊れていれば, 確定した表から始める', async () => {
    const broken = { touched: { answer: '書きかけ', tables: [{ what: 1 }] }, seen: {} }
    localStorage.setItem(`studio-answer:${PROBLEM}`, JSON.stringify(broken))
    await open(answered())
    expect(box('1 行目の値')).toHaveValue('12')
  })

  it.each([
    ['書いていない', false],
    ['書いた', true],
  ])('ほかの画面が数の表を付けて確定しても, 自分が表を%s答えに混ぜない', async (_, own) => {
    const other = conclusionOf({
      ...answeredWith(numbersOf({ what: '相手の表' })),
      answer: '相手の答え',
    })
    const theme = themeOf({ revision: 'r9', questions: [asked({ conclusions: [other] })] })
    const { sent } = await open(waiting(), sourceOf({ theme, question: FIRST, keeps: true }))
    write('分かったこと', '自分の答え')
    if (own) {
      press('数の表を足す')
      write('何の数か', '自分の表')
      write('どうやって測ったか', '数えた')
      write('1 行目の名前', '駅前')
      write('1 行目の値', '3')
    }
    press('確定する')
    await screen.findByText('この画面を開いた後に、変わった所があります。')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(2))
    const { conclusion } = sent[1]!.body as {
      conclusion: { answer: string; evidence: { numbers?: { what: string } }[] }
    }
    expect(conclusion.answer).toBe('自分の答え')
    const tables = conclusion.evidence.flatMap(({ numbers }) => numbers?.what ?? [])
    expect(tables).toEqual(own ? ['自分の表'] : [])
  })

  it('推論の結果が新しくなって下書きを作り直しても, 人が書いた数は残す', async () => {
    await open(answered({ keeps: false, renewed: true }))
    expect(box('分かったこと')).toHaveValue('12 店のうち 3 店で発注を増やす。')
    expect(box('1 行目の名前')).toHaveValue('駅前')
    // 必ず残る限界は, 前の答えの限界として勧めない
    expect(screen.queryByText(ORIGIN, { selector: '[aria-label="限界"] *' })).toBeNull()
    expect(screen.getAllByText(ORIGIN)).toHaveLength(1)
  })
})

describe('ML-Studio が測った数の表のある答えを開き直したとき', () => {
  const MEASURED = '「層ごとの高さの誤差」を答えから外す'
  const { notes } = layersOf().source
  const measured = () => {
    const evidence = [layersOf(), baselineOf(), tableOf()].map(evidenceWith)
    const limits = [MIXED, NO_RANGE, NO_COUNT, ...notes, '8 月だけの数。']
    const before = answeredWith()
    const conclusions = [{ ...before, evidence: [before.evidence[0]!, ...evidence], limits }]
    const theme = themeOf({ questions: [asked({ conclusions })] })
    return sourceOf({ theme, question: FIRST, keeps: true })
  }

  it('測った表は見せるだけにし, 手で入れた数を直して確定し直しても, 測った表のまま残す', async () => {
    const { sent } = await open(measured())
    expect(screen.getByRole('button', { name: '次の問いへ進む' })).toBeInTheDocument()
    expect(fixed()).toEqual([MIXED, NO_RANGE, NO_COUNT, ...notes])
    // 直せる欄は手で入れた表だけに出し, 番号も手で入れた表だけで数える
    const tables = screen.getByTestId('measured-tables')
    expect(within(tables).queryByRole('textbox')).toBeNull()
    expect(within(tables).getAllByRole('table')).toHaveLength(2)
    expect(screen.getAllByTestId('numbers-field')).toHaveLength(1)
    expect(screen.getByRole('button', { name: '数の表を消す' })).toBeInTheDocument()
    write('1 行目の値', '13')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    const { conclusion } = sent[0]!.body as { conclusion: { evidence: object[]; limits: string[] } }
    expect(conclusion.evidence.slice(1, 3)).toEqual([layersOf(), baselineOf()].map(evidenceWith))
    expect(conclusion.evidence.at(-1)).toMatchObject({ numbers: { rows: [{ value: 13 }, {}] } })
    expect(conclusion.limits).toEqual([MIXED, NO_RANGE, NO_COUNT, ...notes, '8 月だけの数。'])
  })

  it('測った表を外すと, 比べる相手の表と知らせも外れ, 足すボタンへ focus を移す', async () => {
    const { sent } = await open(measured())
    press(MEASURED)
    expect(screen.queryByTestId('measured-tables')).toBeNull()
    expect(screen.getByRole('button', { name: '数の表をもう 1 つ足す' })).toHaveFocus()
    expect(fixed()).toEqual([ORIGIN, NO_RANGE, NO_COUNT])
    expect(box('限界 1')).toHaveValue('8 月だけの数。')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      conclusion: {
        evidence: [{ kind: 'result' }, numbersOf()],
        limits: [ORIGIN, NO_RANGE, NO_COUNT, '8 月だけの数。'],
      },
    })
  })

  it('測った表を付けた書きかけは開き直しても残り, 問い方を替えると残らないことを知らせる', async () => {
    const touched = { kind: 'describe', tables: [layersOf(), baselineOf()] }
    localStorage.setItem(`studio-answer:${PROBLEM}`, JSON.stringify({ touched, seen: {} }))
    await open(sourceOf())
    expect(within(screen.getByTestId('measured-tables')).getAllByRole('table')).toHaveLength(2)
    fireEvent.click(screen.getByRole('radio', { name: '使ってよいか' }))
    expect(screen.queryByTestId('measured-tables')).toBeNull()
    expect(screen.getByText('数の表は、このままでは残りません。')).toBeInTheDocument()
  })
})

describe('数の表を見る', () => {
  /** 表の中身を行ごとに読む */
  const cells = (table: HTMLElement) =>
    within(table)
      .getAllByRole('row')
      .map((row) => Array.from(row.children, (cell) => cell.textContent))

  it('次の問いに答える画面では, この問いの前に, 前提の問いの答えと数を出す', async () => {
    const questions = [
      asked({ conclusions: [answeredWith()] }),
      secondOf({ problem: { id: PROBLEM, name: '需要', missing: false } }),
    ]
    await open(sourceOf({ theme: themeOf({ questions }), question: SECOND }))
    const premise = screen.getByRole('region', { name: '前提の問いの数' })
    expect(premise).toHaveTextContent('1 つ目の問いの答え: 駅前に多い。')
    expect(within(premise).getByRole('table', { name: '8 月の売り切れの回数' })).toBeInTheDocument()
    const asking = screen.getByRole('region', { name: 'この問い' })
    expect(premise.compareDocumentPosition(asking)).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
  })

  it('前提の問いに数の表が無ければ, 何も出さない', async () => {
    const questions = [
      firstOf(),
      secondOf({ problem: { id: PROBLEM, name: '需要', missing: false } }),
    ]
    await open(sourceOf({ theme: themeOf({ questions }), question: SECOND }))
    expect(screen.queryByRole('region', { name: '前提の問いの数' })).toBeNull()
  })

  it('テーマの画面では, 確定した答えのすぐ下に畳まずに出し, 開くリンクは付けない', async () => {
    const reply: Answer = [200, themeOf({ questions: [asked({ conclusions: [answeredWith()] })] })]
    stubStudio({
      [`GET /themes/${THEME}`]: [reply],
      [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
    })
    const none = () => vi.fn<() => void>()
    render(
      <ThemePage
        id={THEME}
        onOpenProblem={none()}
        onOpenAnswer={none()}
        onOpenStage={none()}
        onMade={none()}
        onLeave={none()}
      />,
    )
    const table = await screen.findByRole('table', { name: '8 月の売り切れの回数' })
    expect(table.closest('details')).toBeNull()
    expect(screen.getByText('駅前に多い。').nextElementSibling).toContainElement(table)
    expect(cells(table)).toEqual([
      ['名前', '値（回）', '幅（下〜上）', '件数'],
      ['駅前', '12', '9〜15', '31'],
      ['郊外', '1,204.5', 'なし', 'なし'],
    ])
    const notes = screen.getByTestId('numbers-table')
    expect(notes).toHaveTextContent('測り方: 販売の記録から、在庫が 0 になった日を数えた')
    expect(notes).toHaveTextContent('件数の数え方: 営業日')
    expect(notes).toHaveTextContent('測った日: 2026-09-01')
    await act(async () => {})
    expect(notes).toHaveTextContent('手で入れた数')
    // 根拠の並びには, 開ける根拠だけを出す
    expect(screen.queryByRole('link', { name: /数の表/ })).toBeNull()
    expect(screen.getByRole('link', { name: '推論の結果を開く' })).toBeInTheDocument()
  })

  it('層ごとに測った表では, 何を測って, どの層を選んだかも出す', async () => {
    const show = (numbers: Numbers) => {
      cleanup()
      render(<NumbersTable numbers={numbers} />)
      return Array.from(screen.getByTestId('numbers-table').querySelectorAll('li'), (item) =>
        item.textContent.replace(/^(測り方|件数の数え方|測った日): .*/, ''),
      ).filter((text) => text !== '')
    }
    const details = [
      '測ったモデル: someone/speech（main、配布元の変更の番号 c0ffee1）',
      '測ったデータ: /data/voices',
      '読み取った答えの列: 高さ',
      '一番良い層: 層 8',
      '一番良い層と、差があると言い切れない層: 層 12',
      '選んだ層: 層 12',
      'layers',
    ]
    const layer = { name: '層 12', node: null, layer: 12 }
    expect(show(layersOf({ layer }))).toEqual(details)
    // 選ぶ層の無い, 比べる相手の表と, 使う人が書いた表には出さない
    expect(show(baselineOf())).toEqual(['layers'])
    expect(show(tableOf())).toEqual(['manual'])
    const model = {
      kind: null,
      rate: null,
      name: '/models/a',
      revision: null,
      commit: null,
      bundle: null,
      title: null,
    }
    const local = show(layersOf({ model, best: null, even: [] }))
    expect(local[0]).toBe('測ったモデル: /models/a')
    expect(local.join('')).not.toContain('一番良い層')
    const bundle = { ...model, name: null, bundle: 'b-1', title: '声の高さ' }
    expect(show(layersOf({ model: bundle }))[0]).toBe('測ったモデル: 推論パッケージ「声の高さ」')
  })

  it('測った表では, 値と幅を見比べられる桁に丸め, 件数と手で書いた数は丸めない', () => {
    const texts = (values: [number, number, number][], table: Numbers = layersOf()) => {
      cleanup()
      const rows = values.map(([value, low, high], at) => ({
        ...{ name: `層 ${at}`, count: 1234 },
        ...{ value, low, high },
      }))
      render(<NumbersTable numbers={{ ...table, rows }} />)
      return cells(screen.getByRole('table'))
        .slice(1)
        .map((row) => row.slice(1).join(' | '))
    }
    // 割合. 上の端が 1 でも, 小数 3 桁でそろえる
    const rates: [number, number, number][] = [
      [0.9888888888888889, 0.9483741249942388, 1],
      [0.5, 0.41034482758620694, 0.5896551724137931],
    ]
    expect(texts(rates)).toEqual(['0.989 | 0.948〜1.000 | 1,234', '0.500 | 0.410〜0.590 | 1,234'])
    // 大きい数の整数の桁は丸めない. 小さい数は, 有効数字を 3 桁残す
    expect(texts([[88577707.46041666, 81234567.891, 95123456.1]])).toEqual([
      '88,577,707 | 81,234,568〜95,123,456 | 1,234',
    ])
    expect(texts([[0.012345678, 0.0111111, 0.0133333]])).toEqual([
      '0.0123 | 0.0111〜0.0133 | 1,234',
    ])
    // 0 でない数が 0 に見えるか, 幅の両端が同じ数に見えるなら, 桁を足す
    expect(texts([[12.3456, 12.3451, 12.3462]])).toEqual(['12.346 | 12.345〜12.346 | 1,234'])
    expect(
      texts([
        [250.5, 240.25, 260.75],
        [0.004, 0.003, 0.005],
      ]),
    ).toEqual(['250.500 | 240.250〜260.750 | 1,234', '0.004 | 0.003〜0.005 | 1,234'])
    // 1 行だけ大きい数があっても, ほかの行の違う値を見分けられる
    const values = (all: number[]) =>
      texts(all.map((value) => [value, value - 1, value + 1])).map((row) => row.split(' | ')[0])
    expect(values([120.5, 4.21, 4.44])).toEqual(['120.5', '4.2', '4.4'])
    expect(values([120.5, 4.44, 4.41])).toEqual(['120.50', '4.44', '4.41'])
    expect(values([-120.5, -4.44, -4.41])).toEqual(['-120.50', '-4.44', '-4.41'])
    // 同じ値のためには桁を足さず, 有効数字が 3 桁に届けば, それより細かい差のためにも足さない
    expect(values([120.5, 4.44, 4.44])).toEqual(['121', '4', '4'])
    expect(values([120.5, 4.442, 4.441])).toEqual(['120.50', '4.44', '4.44'])
    expect(values([0.7123, 0.7119])).toEqual(['0.712', '0.712'])
    // とても小さい数だけの表と, 負の数と 0
    expect(texts([[1.23456e-9, 1.1e-9, 1.4e-9]])).toEqual(['1.23e-9 | 1.10e-9〜1.40e-9 | 1,234'])
    expect(texts([[-0.25, -0.5, -0]])).toEqual(['-0.250 | -0.500〜0.000 | 1,234'])
    expect(texts([[0, 0, 0]])).toEqual(['0 | 0〜0 | 1,234'])
    // 手で書いた数は, 書いたとおりに出す
    expect(texts([[0.9888888888888889, 0.94837, 1]], tableOf())).toEqual([
      '0.9888888888888889 | 0.94837〜1 | 1,234',
    ])
  })

  it('とても小さい数を, 0 に見せない', async () => {
    const [row] = tableOf().rows
    const rows = [1e-25, -0.000_000_5, 0.000_012, -0, 1_234_567.25].map((value, at) => ({
      ...row!,
      name: `条件 ${at}`,
      value,
      low: null,
      high: null,
      count: null,
    }))
    const questions = [
      asked({ conclusions: [answeredWith(numbersOf({ rows }))] }),
      secondOf({ problem: { id: PROBLEM, name: '需要', missing: false } }),
    ]
    await open(sourceOf({ theme: themeOf({ questions }), question: SECOND }))
    const shown = cells(screen.getByRole('table')).slice(1)
    expect(shown.map(([, value]) => value)).toEqual([
      '1e-25',
      '-5e-7',
      '0.000012',
      '0',
      '1,234,567.25',
    ])
  })

  it('幅も件数も書いていない表では, その列を出さない', async () => {
    const [row] = tableOf().rows
    const bare = numbersOf({
      unit: null,
      counted: null,
      measured_on: null,
      rows: [{ ...row!, low: null, high: null, count: null }],
    })
    const questions = [
      asked({ conclusions: [answeredWith(bare)] }),
      secondOf({ problem: { id: PROBLEM, name: '需要', missing: false } }),
    ]
    await open(sourceOf({ theme: themeOf({ questions }), question: SECOND }))
    expect(cells(screen.getByRole('table'))).toEqual([
      ['名前', '値'],
      ['駅前', '12'],
    ])
  })
})
