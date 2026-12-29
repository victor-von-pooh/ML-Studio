import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { resetScreenNames } from './lib/names'
import type { Theme } from './lib/themes'
import { ThemePage, type ThemeActions } from './ThemePage'
import { drawAtOnce } from './test/frames'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  SECOND,
  THEME,
  firstOf,
  numbersOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  secondOf,
  takenOf,
  themeOf,
} from './test/themes'

// テーマの画面から, 今ある問題の付いていないテーマを消す操作を確かめる

const remove = (revision: string) => `DELETE /themes/${THEME}?revision=${revision}`
const draftOf = (question: string) => `studio-open-answer:${THEME}:${question}`
const problem = { id: NEXT_PROBLEM, name: '需要', missing: false }

async function open(themes: Theme[], replies: Record<string, (Answer | Promise<Answer>)[]> = {}) {
  const sent = stubStudio({
    [`GET /themes/${THEME}`]: themes.map((theme): Answer => [200, theme]),
    [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
    ...replies,
  })
  const onLeave = vi.fn<ThemeActions['onLeave']>()
  render(
    <ThemePage
      id={THEME}
      onOpenProblem={vi.fn()}
      onOpenAnswer={vi.fn()}
      onOpenStage={vi.fn()}
      onMade={vi.fn()}
      onLeave={onLeave}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  return { sent, onLeave }
}

const button = () => screen.queryByRole('button', { name: 'このテーマを消す' })
/** 確認のダイアログを開いて返す */
const ask = () => {
  fireEvent.click(button()!)
  return within(screen.getByTestId('delete-theme'))
}
const gone = () =>
  within(screen.getByRole('list', { name: '消える物' }))
    .getAllByRole('listitem')
    .map((item) => item.textContent)
const confirm = () => fireEvent.click(screen.getByRole('button', { name: '消す' }))

afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
  localStorage.clear()
})

describe('問題の無いテーマを消す', () => {
  it('何が消えるかを出して確かめ, 消したら書きかけも消してホームへ移る', async () => {
    const conclusions = [
      openConclusionOf(),
      openConclusionOf({ version: 2, evidence: [numbersOf()] }),
    ]
    const second = openOf({ id: SECOND, premises: [{ question: FIRST, conclusion: 2 }] })
    localStorage.setItem(draftOf(SECOND), JSON.stringify({ answer: '途中の文' }))
    const { sent, onLeave } = await open(
      [openThemeOf({ questions: [openOf({ conclusions }), second] })],
      { [remove('r1')]: [[200, { id: THEME }]] },
    )
    const dialog = ask()
    expect(dialog.getByText(/元に戻せません。/)).toBeInTheDocument()
    expect(gone()).toEqual([
      '目指すこと「売り切れを減らす」',
      '問い 2 個',
      '確定した答え 2 個（数の表 1 個も消えます）',
      'このブラウザに残っている書きかけ',
    ])
    // 確かめるまでは消さない
    expect(sent).toHaveLength(0)
    confirm()
    await waitFor(() => expect(onLeave).toHaveBeenCalledOnce())
    expect(sent).toHaveLength(1)
    expect(localStorage.getItem(draftOf(SECOND))).toBeNull()
  })

  it('やめると何も消さず, 送っている間は 2 度送らず閉じない', async () => {
    let reply: (answer: Answer) => void = () => {}
    const { sent, onLeave } = await open([openThemeOf()], {
      [remove('r1')]: [new Promise<Answer>((resolve) => (reply = resolve))],
    })
    fireEvent.click(ask().getByRole('button', { name: 'やめる' }))
    expect(screen.queryByTestId('delete-theme')).toBeNull()
    expect(sent).toHaveLength(0)
    ask()
    confirm()
    expect(screen.getByRole('button', { name: '消しています。' })).toBeDisabled()
    fireEvent(screen.getByTestId('delete-theme'), new Event('cancel', { cancelable: true }))
    expect(screen.getByTestId('delete-theme')).toBeInTheDocument()
    await act(async () => reply([200, { id: THEME }]))
    expect(sent).toHaveLength(1)
    expect(onLeave).toHaveBeenCalledOnce()
  })

  it('問題のあるテーマでは, 消すボタンを出さない', async () => {
    await open([themeOf()])
    expect(button()).toBeNull()
  })

  it('問題の一覧を読めず, 残っているか分からないときも出さない', async () => {
    const unknown = { ...problem, missing: null }
    await open([themeOf({ questions: [firstOf({ problem: unknown })] })])
    expect(button()).toBeNull()
  })

  it('問題が全て消されたテーマも消せて, 取り分けたデータが消えることを伝える', async () => {
    const missing = { ...problem, missing: true }
    const questions = [firstOf({ problem: missing }), secondOf({ problem: missing })]
    await open([themeOf({ evaluations: [takenOf()], questions })])
    ask()
    expect(gone()).toEqual([
      '目指すこと「売り切れを減らす」',
      '問い 2 個',
      '確定した答え 1 個',
      '答えの測り方 1 個（評価用に取り分けたデータも消えます）',
    ])
  })
})

describe('消せなかったとき', () => {
  it('ほかの画面で直されていたら, 今の中身を出してから, もう一度確かめてもらう', async () => {
    const now = openThemeOf({ revision: 'r2', questions: [openOf(), openOf({ id: SECOND })] })
    const { onLeave } = await open([openThemeOf(), now], {
      [remove('r1')]: [[409, { detail: '直されています。' }]],
      [remove('r2')]: [[200, { id: THEME }]],
    })
    ask()
    expect(gone()).toContain('問い 1 個')
    confirm()
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'ほかの画面で直されていたので、読み直しました。',
    )
    expect(gone()).toContain('問い 2 個')
    expect(onLeave).not.toHaveBeenCalled()
    // 送っている間に押せなくなったボタンから外れた focus を戻す
    await waitFor(() => expect(screen.getByRole('button', { name: 'やめる' })).toHaveFocus())
    confirm()
    await waitFor(() => expect(onLeave).toHaveBeenCalledOnce())
  })

  it('描き直しが次の描画に間に合わなくても, 「やめる」へ focus を戻す', async () => {
    drawAtOnce()
    await open([openThemeOf()], { [remove('r1')]: [[500, { detail: '返事がありません。' }]] })
    ask()
    confirm()
    expect(await screen.findByRole('alert')).toHaveTextContent('返事がありません。')
    expect(screen.getByRole('button', { name: 'やめる' })).toHaveFocus()
  })

  it('ほかの画面で問題が作られていたら, 消さずにそのことを伝える', async () => {
    const now = openThemeOf({ revision: 'r2', questions: [openOf({ problem })] })
    const { onLeave } = await open([openThemeOf(), now], {
      [remove('r1')]: [[409, { detail: '直されています。' }]],
    })
    ask()
    confirm()
    expect(await screen.findByRole('alert')).toHaveTextContent('テーマは消していません。')
    expect(button()).toBeNull()
    expect(screen.queryByTestId('delete-theme')).toBeNull()
    expect(onLeave).not.toHaveBeenCalled()
  })

  it('前に送った返事が届いていなかっただけなら, もう消えているのでホームへ移る', async () => {
    const { onLeave } = await open([openThemeOf()], {
      [remove('r1')]: [
        [500, { detail: '返事がありません。' }],
        [404, { detail: '見つかりません。' }],
      ],
    })
    ask()
    confirm()
    expect(await screen.findByRole('alert')).toHaveTextContent('返事がありません。')
    expect(onLeave).not.toHaveBeenCalled()
    confirm()
    await waitFor(() => expect(onLeave).toHaveBeenCalledOnce())
  })
})
