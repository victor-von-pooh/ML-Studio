/**
 * 「Finder で選ぶ」のボタンの正の画面のテスト (ML-Studio の docs/DESIGN.md の R21).
 * scripts/lint_parts.sh が正と一緒にアプリの src の下へ写して, そのアプリの vitest で動かす.
 * 各アプリには写さない
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { FinderButtons } from './finder-buttons'

test('1 つの種類なら種類を添えずに出し, 押すとその種類で選ぶ', () => {
  const onChoose = vi.fn()
  render(
    <FinderButtons
      kinds={['folder']}
      waiting={false}
      error={null}
      onChoose={onChoose}
      onStop={vi.fn()}
    />,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Finder で選ぶ' }))
  expect(onChoose).toHaveBeenCalledWith('folder')
  expect(screen.queryByRole('button', { name: 'やめる' })).toBeNull()
})

test('2 つの種類なら種類を添え, 待っている間は押しても選ばず, やめるで止める', () => {
  const onChoose = vi.fn()
  const onStop = vi.fn()
  render(
    <FinderButtons
      kinds={['file', 'folder']}
      waiting
      error={null}
      onChoose={onChoose}
      onStop={onStop}
    />,
  )
  const file = screen.getByRole('button', { name: 'Finder で選ぶ (ファイル)' })
  expect(file).toHaveAttribute('aria-disabled', 'true')
  fireEvent.click(file)
  expect(onChoose).not.toHaveBeenCalled()
  expect(screen.getByRole('status')).toHaveTextContent('Finder のダイアログが開いています')
  fireEvent.click(screen.getByRole('button', { name: 'やめる' }))
  expect(onStop).toHaveBeenCalled()
})

test('エラーがあれば出す', () => {
  render(
    <FinderButtons
      kinds={['file']}
      waiting={false}
      error={new Error('Finder のダイアログを開けません。')}
      onChoose={vi.fn()}
      onStop={vi.fn()}
    />,
  )
  expect(screen.getByRole('alert')).toHaveTextContent('Finder のダイアログを開けません。')
})
