import { render, screen } from '@testing-library/react'

import type { GuideStep } from './script'
import { Spotlight } from './Spotlight'
import { GUIDE_ATTRIBUTE, type Guide } from './useGuide'

// 画面の案内の吹き出し (docs/DESIGN.md 12 の節の「画面の案内」) のボタンと, 描く先の入れ物を確かめる

/** テスト用の手順 */
const step = (handOff: boolean): GuideStep => ({
  text: '手順の文です。',
  panelStep: 0,
  target: () => null,
  run: async () => {},
  handOff,
})

/** テスト用の案内の値 */
function fakeGuide(over: Partial<Guide>): Guide {
  return {
    active: true,
    index: 0,
    phase: 'ready',
    message: null,
    attempt: 0,
    asking: null,
    available: true,
    step: step(false),
    total: 2,
    currentTarget: () => null,
    start: () => {},
    next: () => {},
    resume: () => {},
    stop: () => {},
    ...over,
  }
}

describe('画面の案内の吹き出し', () => {
  it('途中の手順は「次へ」と「案内をやめる」を出す', () => {
    render(<Spotlight guide={fakeGuide({})} />)
    expect(screen.getByRole('button', { name: '次へ' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '案内をやめる' })).toBeInTheDocument()
  })

  it('使う人に任せる最後の手順は, 「次へ」を出さずに文と「案内を閉じる」だけを出す', () => {
    render(<Spotlight guide={fakeGuide({ index: 1, step: step(true) })} />)
    expect(screen.getByText('手順の文です。')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '次へ' })).toBeNull()
    expect(screen.getByRole('button', { name: '案内を閉じる' })).toBeInTheDocument()
  })

  it('案内をやめたら描く先の入れ物を外す', () => {
    const { rerender } = render(<Spotlight guide={fakeGuide({})} />)
    expect(document.querySelectorAll(`[${GUIDE_ATTRIBUTE}]`)).toHaveLength(1)
    rerender(<Spotlight guide={fakeGuide({ active: false })} />)
    expect(document.querySelectorAll(`[${GUIDE_ATTRIBUTE}]`)).toHaveLength(0)
  })

  it('使う人を待っている間は, 待つ文と「案内をやめる」だけを出す', () => {
    render(
      <Spotlight guide={fakeGuide({ phase: 'running', asking: 'ファイルを選んでください。' })} />,
    )
    expect(screen.getByText('ファイルを選んでください。')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '次へ' })).toBeNull()
    expect(screen.queryByRole('status')).toBeNull()
    expect(screen.getByRole('button', { name: '案内をやめる' })).toBeInTheDocument()
  })

  describe('ダイアログが画面の全てを占めるとき', () => {
    let dialog: HTMLDialogElement
    beforeEach(() => {
      dialog = document.createElement('dialog')
      dialog.setAttribute('open', '')
      dialog.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 0, y: 0, width: window.innerWidth, height: window.innerHeight })
      document.body.append(dialog)
    })
    afterEach(() => dialog.remove())

    it('途中の手順は 1 行に畳み, 「文を読む」を出す', () => {
      render(<Spotlight guide={fakeGuide({})} />)
      expect(screen.getByRole('region', { name: '画面の案内' })).toHaveAttribute('data-compact')
      expect(screen.getByRole('button', { name: '文を読む' })).toBeInTheDocument()
    })

    it.each([
      ['止まったとき', { phase: 'paused' as const }, '続きを任せる'],
      ['失敗したとき', { phase: 'error' as const, message: '続けられません。' }, 'もう一度試す'],
      ['最後の手順', { index: 1, step: step(true) }, '案内を閉じる'],
    ])('%sは畳まずに開いて出し, 吹き出しのボタンを見せる', (_, over, button) => {
      render(<Spotlight guide={fakeGuide(over)} />)
      expect(screen.getByRole('region', { name: '画面の案内' })).not.toHaveAttribute('data-compact')
      expect(screen.getByRole('button', { name: button })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: '文を読む' })).toBeNull()
    })
  })
})
