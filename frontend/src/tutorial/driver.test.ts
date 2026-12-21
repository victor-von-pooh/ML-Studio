import { act, render } from '@testing-library/react'
import { createElement, useState } from 'react'

import {
  GuideAborted,
  GuideMismatch,
  accessibleName,
  findByRole,
  nearestByRole,
  nextQuestionId,
  openDialog,
  questionField,
  typeText,
  waitFor,
} from './driver'

describe('画面の案内の要素の探し方', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('役割と名前で探し, 名前は aria-label, label, 中の文字の順に読む', () => {
    document.body.innerHTML = `
      <button aria-label="1 行目を消す">x</button>
      <button>  確定  </button>
      <label for="name">問題の名前 (課題の言葉で)</label><input id="name" />
      <label><input type="checkbox" /> 機械学習で手伝う</label>
      <a href="/problem">新しい問題を作る</a>
      <div hidden><button>隠れたボタン</button></div>`
    expect(findByRole(document, 'button', '1 行目を消す')?.textContent).toBe('x')
    expect(findByRole(document, 'button', '確定')).not.toBeNull()
    expect(findByRole(document, 'textbox', /^問題の名前/)?.id).toBe('name')
    expect(findByRole(document, 'checkbox', '機械学習で手伝う')).not.toBeNull()
    expect(findByRole(document, 'link', '新しい問題を作る')).not.toBeNull()
    // hidden の枠の中は見えないので探さない
    expect(findByRole(document, 'button', '隠れたボタン')).toBeNull()
    const input = document.getElementById('name')!
    expect(accessibleName(input)).toBe('問題の名前 (課題の言葉で)')
  })

  it('同じ名前のボタンが幾つもあるときは, 要素から外へたどって一番近いものを選ぶ', () => {
    document.body.innerHTML = `
      <div id="a"><input id="q-issue.owner" /><button id="first">確定</button></div>
      <div id="b"><textarea id="q-issue.pain"></textarea><button id="second">確定</button></div>`
    const pain = questionField('issue.pain')!
    expect(nearestByRole(pain, 'button', '確定')?.id).toBe('second')
  })

  it('次に答える問いの識別子を「次に答える問い」の文の id から読む', () => {
    document.body.innerHTML = `
      <p id="n-other">別の文</p>
      <div><p id="n-issue.current">次に答える問い</p><textarea id="q-issue.current"></textarea></div>`
    expect(nextQuestionId()).toBe('issue.current')
    document.body.innerHTML = '<p id="n-issue.current" hidden>次に答える問い</p>'
    expect(nextQuestionId()).toBeNull()
  })

  it('開いている一番上のダイアログを返す', () => {
    document.body.innerHTML =
      '<dialog id="one" open></dialog><dialog id="two" open></dialog><dialog id="three"></dialog>'
    expect(openDialog()?.id).toBe('two')
    document.body.innerHTML = ''
    expect(openDialog()).toBeNull()
  })
})

describe('画面の案内の入れ方', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  /** React の制御された欄 (変わった値を全て記録する) */
  function Field({ seen }: { seen: string[] }) {
    const [value, setValue] = useState('前の値')
    return createElement('input', {
      'aria-label': '名前',
      value,
      onChange: (event: { target: { value: string } }) => {
        seen.push(event.target.value)
        setValue(event.target.value)
      },
    })
  }

  it('React の制御された欄に 1 字ずつ入れる (前の値は先に消す)', async () => {
    const seen: string[] = []
    const { getByLabelText } = render(createElement(Field, { seen }))
    const input = getByLabelText('名前') as HTMLInputElement
    const controller = new AbortController()
    const done = typeText(input, '自分で', controller.signal, 40)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(200)
    })
    await done
    expect(seen).toEqual(['', '自', '自分', '自分で'])
    expect(input.value).toBe('自分で')
  })

  it('止める合図が来たら途中で GuideAborted を投げる', async () => {
    const seen: string[] = []
    const { getByLabelText } = render(createElement(Field, { seen }))
    const input = getByLabelText('名前') as HTMLInputElement
    const controller = new AbortController()
    const done = typeText(input, '3 日後', controller.signal, 40)
    const caught = done.catch((error: unknown) => error)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50)
    })
    controller.abort()
    expect(await caught).toBeInstanceOf(GuideAborted)
    expect(input.value.length).toBeLessThan('3 日後'.length)
  })

  it('待つ物が出なければ, 待っている物の名前を入れた GuideMismatch を投げる', async () => {
    const controller = new AbortController()
    const waiting = waitFor(() => null, controller.signal, '「作る」', 300).catch(
      (error: unknown) => error,
    )
    await vi.advanceTimersByTimeAsync(500)
    const error = await waiting
    expect(error).toBeInstanceOf(GuideMismatch)
    expect((error as Error).message).toBe('「作る」が画面に出ませんでした。')
  })
})
