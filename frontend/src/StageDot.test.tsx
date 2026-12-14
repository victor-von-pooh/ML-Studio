import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StageCircle, StageDot } from './StageDot'
import type { ProgressState } from './stateLabels'

// 状態ごとの形と中の印. 問題のページの点と上部のバーの丸で同じにする
const CASES: { state: ProgressState; shape: 'circle' | 'triangle'; text: string }[] = [
  { state: 'done', shape: 'circle', text: '' },
  { state: 'running', shape: 'circle', text: '' },
  { state: 'stale', shape: 'triangle', text: '!' },
  { state: 'blocked', shape: 'circle', text: '×' },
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
    // 点は番号を入れない. 古いと前提が不足は丸と同じ印を入れる
    expect(dot).toHaveTextContent(text === '' ? /^$/ : text)
    if (text !== '') expect(circle).toHaveTextContent(text)
    // 読み上げから外す (状態はリンクの名前の文字で読む)
    expect(dot).toHaveAttribute('aria-hidden', 'true')
  })

  it('済みは灰の地に緑のチェックにする (緑の塗りの地にしない)', () => {
    render(<StageDot stage="problem" state="done" testId="dot" />)
    const dot = screen.getByTestId('dot')
    expect(dot.querySelector('svg')).not.toBeNull()
    expect(dot).toHaveClass('bg-surface-2', 'text-label-done-text')
    expect(dot.className).not.toContain('bg-[#4ac26b]')
  })

  it('前提が不足は赤の丸, 古い段階より後ろの済みは薄く出す', () => {
    render(
      <>
        <StageDot stage="model" state="blocked" testId="blocked" />
        <StageDot stage="train" state="done" testId="dim" dim />
      </>,
    )
    expect(screen.getByTestId('blocked')).toHaveClass('rounded-full', 'bg-[#ff8182]')
    expect(screen.getByTestId('dim')).toHaveClass('opacity-60')
  })
})
