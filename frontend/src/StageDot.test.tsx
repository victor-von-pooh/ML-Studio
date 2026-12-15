import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StageCircle, StageDot } from './StageDot'
import type { ProgressState } from './stateLabels'

// 状態ごとの形と中の印. 問題のページの点と上部のバーの丸で同じにする
const CASES: { state: ProgressState; shape: 'circle' | 'triangle'; text: string }[] = [
  { state: 'done', shape: 'circle', text: '' },
  { state: 'running', shape: 'circle', text: '' },
  { state: 'stale', shape: 'triangle', text: '!' },
  { state: 'partial', shape: 'circle', text: '' },
  { state: 'blocked', shape: 'circle', text: '' },
  { state: 'skip', shape: 'circle', text: '' },
  { state: 'none', shape: 'circle', text: '' },
]

describe('StageDot', () => {
  it.each(CASES)('$state は上部のバーの丸と同じ形 ($shape) にする', ({ state, shape, text }) => {
    render(
      <>
        <StageDot stage="data" state={state} testId="dot" />
        <StageCircle stage="data" state={state} order={2} testId="circle" />
      </>,
    )
    const dot = screen.getByTestId('dot')
    const circle = screen.getByTestId('circle')
    expect(dot).toHaveAttribute('data-dot', state)
    expect(dot).toHaveAttribute('data-shape', shape)
    expect(circle).toHaveAttribute('data-shape', shape)
    // 三角の地は SVG で描く
    expect(dot.querySelector('svg[data-shape="triangle"]') !== null).toBe(shape === 'triangle')
    // 点は番号を入れない. 古いは丸と同じ印を入れる
    expect(dot).toHaveTextContent(text === '' ? /^$/ : text)
    if (text !== '') expect(circle).toHaveTextContent(text)
    // 読み上げから外す (状態はリンクの名前の文字で読む)
    expect(dot).toHaveAttribute('aria-hidden', 'true')
  })

  it('途中は灰の枠の丸の左半分を塗り, バーの丸にも番号を入れない', () => {
    render(<StageCircle stage="problem" state="partial" order={1} testId="circle" />)
    const circle = screen.getByTestId('circle')
    expect(circle.className).toContain('linear-gradient(90deg,#8c959f_50%,transparent_50%)')
    expect(circle).toHaveTextContent(/^$/)
  })

  it('済みは灰の地に緑のチェックにする (緑の塗りの地にしない)', () => {
    render(<StageDot stage="problem" state="done" testId="dot" />)
    const dot = screen.getByTestId('dot')
    expect(dot.querySelector('svg')).not.toBeNull()
    expect(dot).toHaveClass('bg-surface-2', 'text-label-done-text')
    expect(dot.className).not.toContain('bg-[#4ac26b]')
  })

  it('前提が不足は未着手と同じ灰の枠で赤にしない, 古い段階より後ろの済みは薄く出す', () => {
    render(
      <>
        <StageDot stage="model" state="blocked" testId="blocked" />
        <StageDot stage="model" state="none" testId="none" />
        <StageCircle stage="model" state="blocked" order={3} testId="circle" />
        <StageDot stage="train" state="done" testId="dim" dim />
      </>,
    )
    // 前提が不足は失敗でなく, まだ始めていない段階なので, 未着手と同じ灰の枠にする (赤は失敗だけ)
    expect(screen.getByTestId('blocked').className).toBe(screen.getByTestId('none').className)
    expect(screen.getByTestId('blocked').className).not.toContain('ff8182')
    expect(screen.getByTestId('circle')).toHaveTextContent(/^3$/)
    expect(screen.getByTestId('dim')).toHaveClass('opacity-60')
  })
})
