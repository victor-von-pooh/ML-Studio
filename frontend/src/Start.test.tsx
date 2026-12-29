import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'

import { StartPage } from './Start'
import { stubStudio, type Answer } from './test/themeFetch'
import { THEME, openOf, openThemeOf } from './test/themes'

// 問いから始める画面. 初めて使う人が開くので, 専門の語を使わないことも確かめる

const KEY = 'studio-start'
const text = openOf().text

function open(replies: Record<string, (Answer | Promise<Answer>)[]> = {}) {
  const sent = stubStudio(replies)
  const onStarted = vi.fn<(theme: string) => void>()
  const onLeave = vi.fn<() => void>()
  render(<StartPage onStarted={onStarted} onLeave={onLeave} />)
  return { sent, onStarted, onLeave }
}

const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })
const start = () => fireEvent.click(screen.getByRole('button', { name: 'この問いで始める' }))

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('問いから始める画面', () => {
  it('目指すことと最初の問いを送り, 始められたら書きかけを消して続きを開く', async () => {
    const { sent, onStarted } = open({ 'POST /themes': [[201, openThemeOf()]] })
    expect(document.body).not.toHaveTextContent('テーマ')
    write('目指すこと', ' 売り切れを減らす ')
    write('最初の問い', text)
    start()
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith(THEME))
    expect(sent).toHaveLength(1)
    expect(sent[0]!.body).toEqual({
      goal: '売り切れを減らす',
      // 書かなくても進められる欄は, 書いていないものとして送る
      scope: null,
      question: { text, kind: 'describe', line: null, margin: null, compare: [] },
    })
    expect(localStorage.getItem(KEY)).toBeNull()
  })

  it('足りない欄があれば送らず, 何を書けばよいかを出して初めの欄へ移る', async () => {
    const { sent } = open()
    start()
    expect(screen.getAllByTestId('field-error').map((item) => item.textContent)).toEqual([
      '目指すことを書いてください。',
      '最初の問いを書いてください。',
    ])
    await waitFor(() => expect(box('目指すこと')).toHaveFocus())
    expect(sent).toHaveLength(0)
  })

  it('書きかけはこのブラウザに残り, やめて戻っても続きから書ける', () => {
    const { onLeave } = open()
    write('目指すこと', '売り切れを減らす')
    write('使う範囲', '全店の発注')
    fireEvent.click(screen.getByRole('link', { name: 'やめて戻る' }))
    expect(onLeave).toHaveBeenCalledOnce()
    cleanup()
    open()
    expect(box('目指すこと')).toHaveValue('売り切れを減らす')
    expect(box('使う範囲')).toHaveValue('全店の発注')
    // 壊れた書きかけは, 空の欄から始める
    cleanup()
    localStorage.setItem(KEY, '{')
    open()
    expect(box('目指すこと')).toHaveValue('')
  })

  it('送っている間は 2 度送らず, 断られたら理由を出して書いた文を残す', async () => {
    let reply: (answer: Answer) => void = () => {}
    const { sent, onStarted } = open({
      'POST /themes': [new Promise<Answer>((resolve) => (reply = resolve))],
    })
    write('目指すこと', '売り切れを減らす')
    write('最初の問い', text)
    const form = screen.getByRole('button').closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(screen.getByRole('button', { name: '始めています。' })).toBeDisabled()
    await act(async () => reply([500, { detail: 'ディスクの空きを確かめてください。' }]))
    expect(sent).toHaveLength(1)
    expect(screen.getByRole('alert')).toHaveTextContent(
      '始められませんでした。ディスクの空きを確かめてください。',
    )
    expect(box('目指すこと')).toHaveValue('売り切れを減らす')
    expect(onStarted).not.toHaveBeenCalled()
    // 始められなかったと分かったので, 次に送るときは始めたものを探さない
    expect(JSON.parse(localStorage.getItem(KEY) ?? 'null')).not.toHaveProperty('unsure')
  })

  it('返事が届かなかった後は, もう始められていれば 2 つ目を作らずに続きを開く', async () => {
    const { sent, onStarted } = open({
      'POST /themes': [Promise.reject<Answer>(new TypeError('Failed to fetch'))],
      'GET /themes': [
        [200, { items: [openThemeOf({ id: 'other', goal: '別の目的' }), openThemeOf()] }],
      ],
    })
    write('目指すこと', '売り切れを減らす')
    write('最初の問い', text)
    start()
    await screen.findByRole('alert')
    start()
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith(THEME))
    expect(sent).toHaveLength(1)
  })

  it('返事が届かないまま離れて, 開き直してから送っても, 2 つ目を作らない', async () => {
    open({ 'POST /themes': [Promise.reject<Answer>(new TypeError('Failed to fetch'))] })
    write('目指すこと', '売り切れを減らす')
    write('最初の問い', text)
    start()
    await screen.findByRole('alert')
    cleanup()
    // 書き直して元に戻してからもう一度離れても, 忘れない
    open()
    write('目指すこと', '売り切れ')
    write('目指すこと', '売り切れを減らす')
    cleanup()
    const { sent, onStarted } = open({ 'GET /themes': [[200, { items: [openThemeOf()] }]] })
    start()
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith(THEME))
    expect(sent).toHaveLength(0)
  })

  it('始めている間にほかの画面へ移ったら, 始められても引き戻さない', async () => {
    let reply: (answer: Answer) => void = () => {}
    const { onStarted } = open({
      'POST /themes': [new Promise<Answer>((resolve) => (reply = resolve))],
    })
    write('目指すこと', '売り切れを減らす')
    write('最初の問い', text)
    start()
    expect(box('目指すこと')).toBeDisabled()
    // 返事を待つ間に開き直して送っても, 2 つ目を作らないように残す
    expect(JSON.parse(localStorage.getItem(KEY) ?? 'null')).toMatchObject({ unsure: true })
    cleanup()
    await act(async () => reply([201, openThemeOf()]))
    expect(onStarted).not.toHaveBeenCalled()
    expect(localStorage.getItem(KEY)).toBeNull()
  })

  it.each<[string, string, Answer]>([
    ['始められても', '目指すこと', [201, openThemeOf()]],
    ['始められても', '使う範囲', [201, openThemeOf()]],
    ['始められても', '最初の問い', [201, openThemeOf()]],
    ['断られても', '目指すこと', [500, { detail: 'ディスクの空きがありません。' }]],
  ])(
    '始めている間に離れて, 開き直して書き替えたら, 前の返事で%s残す (%s)',
    async (_, name, answer) => {
      let reply: (answer: Answer) => void = () => {}
      open({ 'POST /themes': [new Promise<Answer>((resolve) => (reply = resolve))] })
      write('目指すこと', '売り切れを減らす')
      write('最初の問い', text)
      start()
      cleanup()
      open()
      write(name, '書き替えた文')
      const saved = localStorage.getItem(KEY)
      await act(async () => reply(answer))
      expect(saved).toContain('書き替えた文')
      expect(localStorage.getItem(KEY)).toBe(saved)
    },
  )
})
