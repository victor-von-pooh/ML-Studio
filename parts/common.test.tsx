/**
 * 共通の部品の正の画面のテスト (ML-Studio の docs/DESIGN.md の R12). scripts/lint_parts.sh が
 * 正と一緒にアプリの src の下へ写して, そのアプリの vitest で動かす. 各アプリには写さない
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'

import { Badge, Card, MoreMenu, ShortPath, VerdictBadge } from './common'
import { formatDateTime, shortPath } from './common-utils'

afterEach(() => {
  vi.useRealTimers()
})

/** バッジの要素と, 頭の印の lucide の class を返す */
function badgeOf(text: string) {
  const badge = screen.getByText(text)
  const mark = badge.querySelector('svg')
  return { badge, mark }
}

test('「済み」のバッジは灰の地に緑のチェックで, 塗りの緑にしない', () => {
  render(<Badge tone="done">済み</Badge>)
  const { badge, mark } = badgeOf('済み')
  expect(badge).toHaveClass('bg-surface-2', 'text-ink-2')
  expect(badge).not.toHaveClass('bg-label-done-bg')
  expect(mark).toHaveClass('lucide-circle-check', 'text-label-done-text')
  expect(mark).toHaveAttribute('aria-hidden', 'true')
  // 読み上げと文字で探すときは状態の語だけ
  expect(badge).toHaveTextContent(/^済み$/)
})

test('進みのバッジは意味ごとに印の形が違う', () => {
  render(
    <>
      <Badge tone="running">実行中</Badge>
      <Badge tone="warn">古い</Badge>
      <Badge tone="fail">前提が不足</Badge>
      <Badge tone="todo">未着手</Badge>
    </>,
  )
  expect(badgeOf('実行中').mark).toHaveClass('lucide-circle', 'fill-current')
  expect(badgeOf('古い').mark).toHaveClass('lucide-triangle-alert')
  expect(badgeOf('前提が不足').mark).toHaveClass('lucide-circle-x')
  expect(badgeOf('未着手').mark).toHaveClass('lucide-circle-minus')
  expect(badgeOf('前提が不足').badge).toHaveClass('bg-label-fail-bg')
})

test('良し悪しのバッジは「何の: 語」の短い形で, 判定ごとに色と印が違う', () => {
  render(
    <>
      <VerdictBadge subject="この結果" level="good" />
      <VerdictBadge subject="学習の評価" level="caution" />
      <VerdictBadge subject="この結果" level="bad" />
      <VerdictBadge subject="学習の評価" level="unknown" />
    </>,
  )
  const good = badgeOf('この結果: 良い')
  expect(good.badge).toHaveClass('bg-label-done-bg', 'text-label-done-text')
  expect(good.mark).toHaveClass('lucide-circle-check')
  const caution = badgeOf('学習の評価: 注意')
  expect(caution.badge).toHaveClass('bg-label-warn-bg')
  expect(caution.mark).toHaveClass('lucide-triangle-alert')
  const bad = badgeOf('この結果: 失敗')
  expect(bad.badge).toHaveClass('bg-label-fail-bg')
  expect(bad.mark).toHaveClass('lucide-circle-x')
  const unknown = badgeOf('学習の評価: 判定できない')
  expect(unknown.badge).toHaveClass('bg-label-todo-bg')
  expect(unknown.mark).toHaveClass('lucide-circle-minus')
})

test('良いの判定と「済み」は別の形で見せる', () => {
  render(
    <>
      <Badge tone="done">済み</Badge>
      <VerdictBadge subject="この結果" level="good" />
    </>,
  )
  expect(badgeOf('済み').badge.className).not.toBe(badgeOf('この結果: 良い').badge.className)
})

test('Card の danger の tone は太い赤の枠で, 見出しを名前にした区域のまま', () => {
  render(
    <Card title="この結論は当てにできません" tone="danger">
      理由
    </Card>,
  )
  const region = screen.getByRole('region', { name: 'この結論は当てにできません' })
  expect(region).toHaveClass('border-2', 'border-critical', 'bg-surface')
})

/** メニューの部品を描き, 呼ばれた操作を返す */
function renderMenu() {
  const rename = vi.fn()
  const exportFile = vi.fn()
  const remove = vi.fn()
  render(
    <MoreMenu
      actions={[
        { label: '名前を付ける', onSelect: rename },
        { label: '書き出す', onSelect: exportFile, disabled: true },
        { label: '消す', onSelect: remove, danger: true },
      ]}
    />,
  )
  return {
    rename,
    exportFile,
    remove,
    trigger: screen.getByRole('button', { name: 'その他の操作' }),
  }
}

test('「…」のメニューは押すと開き, 最初の操作に focus を移す', () => {
  const { trigger } = renderMenu()
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveAttribute('aria-haspopup', 'menu')
  expect(trigger).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(trigger)
  expect(trigger).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByRole('menu', { name: 'その他の操作' })).toBeInTheDocument()
  expect(screen.getByRole('menuitem', { name: '名前を付ける' })).toHaveFocus()
})

test('「…」のメニューは矢印で押せない操作を飛ばして移り, 取り消せない操作は赤の文字', () => {
  const { trigger } = renderMenu()
  fireEvent.click(trigger)
  const menu = screen.getByRole('menu')
  const remove = screen.getByRole('menuitem', { name: '消す' })
  expect(screen.getByRole('menuitem', { name: '書き出す' })).toBeDisabled()
  expect(remove).toHaveClass('text-critical-text')
  fireEvent.keyDown(menu, { key: 'ArrowDown' })
  expect(remove).toHaveFocus()
  fireEvent.keyDown(menu, { key: 'ArrowDown' })
  expect(screen.getByRole('menuitem', { name: '名前を付ける' })).toHaveFocus()
  fireEvent.keyDown(menu, { key: 'End' })
  expect(remove).toHaveFocus()
})

test('「…」のメニューで選ぶと閉じて操作を呼び, focus を「…」のボタンに戻す', () => {
  const { trigger, remove, exportFile } = renderMenu()
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole('menuitem', { name: '書き出す' }))
  expect(exportFile).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
  expect(remove).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()
})

test('「…」のメニューは Esc と外を押すと閉じる', () => {
  const { trigger, rename } = renderMenu()
  fireEvent.click(trigger)
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()
  fireEvent.keyDown(trigger, { key: 'ArrowDown' })
  expect(screen.getByRole('menu')).toBeInTheDocument()
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('menu')).toBeNull()
  expect(rename).not.toHaveBeenCalled()
})

test('長いパスは末尾の 3 つの区切りだけを出し, 全体を読み上げとホバーに出す', () => {
  const path = '/home/someone/ml-projects/解約の引き止め/outputs/dataset'
  render(<ShortPath path={path} />)
  const short = screen.getByText('…/解約の引き止め/outputs/dataset')
  expect(short).toHaveAttribute('title', path)
  expect(short).toHaveAttribute('aria-hidden', 'true')
  expect(screen.getByText(path)).toHaveClass('sr-only')
})

test('パスのコピーのボタンは全体をコピーし, コピーしたことを伝える', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
  const path = '/home/someone/ml-projects/解約の引き止め/outputs/dataset'
  render(<ShortPath path={path} />)
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'パスをコピーする' }))
  })
  expect(writeText).toHaveBeenCalledWith(path)
  expect(screen.getByRole('status')).toHaveTextContent('パスをコピーしました。')
})

test('shortPath は短いパスをそのまま返し, 区切りの記号を元のまま残す', () => {
  expect(shortPath('outputs/dataset')).toBe('outputs/dataset')
  expect(shortPath('/a/b/c/d/e', 2)).toBe('…/d/e')
  expect(shortPath('C:\\Users\\someone\\ml\\data\\x.csv')).toBe('…\\ml\\data\\x.csv')
})

test('formatDateTime は時刻を「2026-12-12 01:19」の形にし, 読めない値は「-」', () => {
  expect(formatDateTime(new Date(2026, 11, 12, 1, 19, 45))).toBe('2026-12-12 01:19')
  expect(formatDateTime('2026-01-02T03:04:05')).toBe('2026-01-02 03:04')
  expect(formatDateTime(null)).toBe('-')
  expect(formatDateTime(undefined)).toBe('-')
  expect(formatDateTime('読めない')).toBe('-')
})
