/**
 * 共通の部品の正の画面のテスト (ML-Studio の docs/DESIGN.md の R12). scripts/lint_parts.sh が
 * 正と一緒にアプリの src の下へ写して, そのアプリの vitest で動かす. 各アプリには写さない
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import {
  Badge,
  Card,
  DoneMark,
  Fold,
  MoreMenu,
  ShortPath,
  VerdictBadge,
  type MenuAction,
} from './common'
import { FETCH_FAILED_TEXT, errorText, fetchApi, formatDateTime, shortPath } from './common-utils'

// テストの中で差し替える navigator.clipboard と document.execCommand の元の形
let clipboardBefore: PropertyDescriptor | undefined
let execCommandBefore: PropertyDescriptor | undefined

beforeEach(() => {
  clipboardBefore = Object.getOwnPropertyDescriptor(navigator, 'clipboard')
  execCommandBefore = Object.getOwnPropertyDescriptor(document, 'execCommand')
})

afterEach(() => {
  if (clipboardBefore) Object.defineProperty(navigator, 'clipboard', clipboardBefore)
  else Reflect.deleteProperty(navigator, 'clipboard')
  if (execCommandBefore) Object.defineProperty(document, 'execCommand', execCommandBefore)
  else Reflect.deleteProperty(document, 'execCommand')
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** navigator.clipboard を差し替える (undefined なら API が無い http の形) */
function stubClipboard(writeText: ((text: string) => Promise<void>) | undefined) {
  Object.defineProperty(navigator, 'clipboard', {
    value: writeText ? { writeText } : undefined,
    configurable: true,
  })
}

/** document.execCommand を差し替える (文字の欄を選んでコピーする代わりの道) */
function stubExecCommand(result: boolean) {
  const execCommand = vi.fn(() => result)
  Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
  return execCommand
}

/** バッジの要素と頭の印を返す */
function badgeOf(text: string) {
  const badge = screen.getByText(text)
  return { badge, mark: badge.querySelector('[data-mark]') }
}

test('「済み」のバッジは灰の地に緑のチェックで, 塗りの緑にしない', () => {
  render(<Badge tone="done">済み</Badge>)
  const { badge, mark } = badgeOf('済み')
  expect(badge).toHaveClass('bg-surface-2', 'text-ink-2')
  expect(badge).not.toHaveClass('bg-label-done-bg')
  expect(mark).toHaveAttribute('data-mark', 'done')
  expect(mark).toHaveClass('text-label-done-text')
  expect(mark).toHaveAttribute('aria-hidden', 'true')
  // 読み上げと文字で探すときは状態の語だけ
  expect(badge).toHaveTextContent(/^済み$/)
})

test('済んだ印は「済み」のバッジと同じ灰の地に緑のチェックで, 名前は読み上げだけに出す', () => {
  render(<DoneMark label="回答済み" />)
  const label = screen.getByText('回答済み')
  expect(label).toHaveClass('sr-only')
  const mark = label.parentElement
  expect(mark).toHaveClass('bg-surface-2')
  expect(mark).not.toHaveClass('bg-label-done-bg')
  expect(mark?.querySelector('[data-mark]')).toHaveAttribute('data-mark', 'done')
})

test('進みのバッジは意味ごとに印が違う', () => {
  render(
    <>
      <Badge tone="running">実行中</Badge>
      <Badge tone="warn">古い</Badge>
      <Badge tone="fail">失敗</Badge>
      <Badge tone="todo">未着手</Badge>
    </>,
  )
  expect(badgeOf('実行中').mark).toHaveAttribute('data-mark', 'running')
  expect(badgeOf('古い').mark).toHaveAttribute('data-mark', 'warn')
  expect(badgeOf('失敗').mark).toHaveAttribute('data-mark', 'fail')
  expect(badgeOf('未着手').mark).toHaveAttribute('data-mark', 'todo')
  expect(badgeOf('失敗').badge).toHaveClass('bg-label-fail-bg')
  const shapes = ['実行中', '古い', '失敗', '未着手'].map(
    (text) => badgeOf(text).mark?.getAttribute('class') ?? '',
  )
  expect(new Set(shapes).size).toBe(4)
})

test('状態でないラベルは mark={false} で印を出さない', () => {
  render(
    <Badge tone="todo" mark={false}>
      列の名前
    </Badge>,
  )
  expect(badgeOf('列の名前').mark).toBeNull()
  expect(screen.getByText('列の名前').querySelector('svg')).toBeNull()
})

test('良し悪しのバッジは渡したラベルを出し, 判定ごとに色と印が違う', () => {
  render(
    <>
      <VerdictBadge text="この結果: 良い" level="good" />
      <VerdictBadge text="学習の評価: 注意" level="caution" />
      <VerdictBadge text="この結果: 失敗" level="bad" />
      <VerdictBadge text="学習の評価: 判定できない" level="unknown" />
    </>,
  )
  const good = badgeOf('この結果: 良い')
  expect(good.badge).toHaveClass('bg-label-done-bg', 'text-label-done-text')
  expect(good.mark).toHaveAttribute('data-mark', 'done')
  const caution = badgeOf('学習の評価: 注意')
  expect(caution.badge).toHaveClass('bg-label-warn-bg')
  expect(caution.mark).toHaveAttribute('data-mark', 'warn')
  const bad = badgeOf('この結果: 失敗')
  expect(bad.badge).toHaveClass('bg-label-fail-bg')
  expect(bad.mark).toHaveAttribute('data-mark', 'fail')
  const unknown = badgeOf('学習の評価: 判定できない')
  expect(unknown.badge).toHaveClass('bg-label-todo-bg')
  expect(unknown.mark).toHaveAttribute('data-mark', 'todo')
})

test('良いの判定と「済み」は別の形で見せる', () => {
  render(
    <>
      <Badge tone="done">済み</Badge>
      <VerdictBadge text="この結果: 良い" level="good" />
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
function renderMenu(actions?: MenuAction[]) {
  const rename = vi.fn()
  const exportFile = vi.fn()
  const remove = vi.fn()
  const view = render(
    <MoreMenu
      actions={
        actions ?? [
          { label: '名前を付ける', onSelect: rename },
          { label: '書き出す', onSelect: exportFile, disabled: true },
          { label: '消す', onSelect: remove, danger: true },
        ]
      }
    />,
  )
  return {
    ...view,
    rename,
    exportFile,
    remove,
    trigger: screen.getByRole('button', { name: 'その他の操作' }),
  }
}

test('たたむ欄は初めはたたみ, 見出しの行に要約を出す', () => {
  render(
    <Fold title="調整する" summary="既定のまま">
      <label>
        学習率
        <input />
      </label>
    </Fold>,
  )
  const button = screen.getByRole('button', { name: '調整する、既定のまま' })
  expect(button).toHaveAttribute('aria-expanded', 'false')
  // 中身は開くまで描かない. 結んだ先の欄はたたんでいても木にある
  const panel = document.getElementById(button.getAttribute('aria-controls') ?? '')
  expect(panel).not.toBeNull()
  expect(panel).not.toBeVisible()
  expect(screen.queryByRole('textbox')).toBeNull()
  // 区域の名前は見出しだけ (要約が変わっても同じ名前で探せるように)
  expect(screen.getByRole('region', { name: '調整する' })).toContainElement(button)
  expect(screen.getByRole('heading', { level: 2 })).toContainElement(button)
})

test('たたむ欄は見出しの行を押すと開け閉めし, 一度開いた中身はたたんでも残す', () => {
  render(
    <Fold title="調整する" summary="3 項目を変えた">
      <label>
        学習率
        <input />
      </label>
    </Fold>,
  )
  const button = screen.getByRole('button', { name: /^調整する/ })
  expect(button).toHaveTextContent('3 項目を変えた')
  fireEvent.click(button)
  expect(button).toHaveAttribute('aria-expanded', 'true')
  const input = screen.getByRole('textbox', { name: '学習率' })
  expect(input).toBeVisible()
  fireEvent.change(input, { target: { value: '0.01' } })
  fireEvent.click(button)
  expect(button).toHaveAttribute('aria-expanded', 'false')
  expect(input).not.toBeVisible()
  fireEvent.click(button)
  expect(screen.getByRole('textbox', { name: '学習率' })).toHaveValue('0.01')
})

test('たたむ欄の開け閉めは button なので, キーボードで focus して操作できる', () => {
  render(
    <Fold title="詳しく見る">
      <p>学習曲線</p>
    </Fold>,
  )
  const button = screen.getByRole('button', { name: '詳しく見る' })
  expect(button.tagName).toBe('BUTTON')
  expect(button).toHaveAttribute('type', 'button')
  button.focus()
  expect(button).toHaveFocus()
  // Enter と Space はブラウザが click にするので, ここでは click で開いたことを見る
  fireEvent.click(button)
  expect(screen.getByText('学習曲線')).toBeVisible()
})

test('たたむ欄は要約なしと見出しの段 3 と, 開いた形で始めることができる', () => {
  render(
    <Fold title="詳しく見る" level={3} defaultOpen>
      <p>学習曲線</p>
    </Fold>,
  )
  const button = screen.getByRole('button', { name: '詳しく見る' })
  expect(button).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByRole('heading', { level: 3 })).toContainElement(button)
  expect(screen.getByText('学習曲線')).toBeVisible()
})

test('たたむ欄は要約が替わっても区域の名前を替えず, defaultOpen は初めの値だけを使う', () => {
  const { rerender } = render(
    <Fold title="調整する" summary="既定のまま">
      <p>学習率</p>
    </Fold>,
  )
  const button = screen.getByRole('button', { name: '調整する、既定のまま' })
  const panel = document.getElementById(button.getAttribute('aria-controls') ?? '')
  expect(panel?.hidden).toBe(true)
  rerender(
    <Fold title="調整する" summary="3 項目を変えた" defaultOpen>
      <p>学習率</p>
    </Fold>,
  )
  expect(screen.getByRole('button', { name: '調整する、3 項目を変えた' })).toBe(button)
  expect(screen.getByRole('region', { name: '調整する' })).toContainElement(button)
  expect(button).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(button)
  expect(panel?.hidden).toBe(false)
})

test('「…」のメニューは押すと開き, 最初の操作に focus を移す', () => {
  const { trigger } = renderMenu()
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveAttribute('aria-haspopup', 'menu')
  expect(trigger).toHaveAttribute('aria-expanded', 'false')
  // 見た目は 32px 角で, 押せる範囲は `after:` の擬似要素で四方に 6px 広げた 44px 角
  expect(trigger).toHaveClass('size-8', 'after:-inset-1.5')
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
  fireEvent.keyDown(menu, { key: 'Home' })
  expect(screen.getByRole('menuitem', { name: '名前を付ける' })).toHaveFocus()
})

test('「…」のメニューで項目に focus が無いときの上の矢印は最後の操作へ移る', () => {
  const { trigger } = renderMenu()
  fireEvent.click(trigger)
  const menu = screen.getByRole('menu')
  act(() => menu.focus())
  fireEvent.keyDown(menu, { key: 'ArrowUp' })
  expect(screen.getByRole('menuitem', { name: '消す' })).toHaveFocus()
})

test('「…」のメニューは選べる操作が無いとき, メニューに focus を置いて Esc で閉じられる', () => {
  const { trigger } = renderMenu([{ label: '消す', onSelect: vi.fn(), disabled: true }])
  fireEvent.click(trigger)
  const menu = screen.getByRole('menu')
  expect(menu).toHaveAttribute('tabindex', '-1')
  expect(menu).toHaveFocus()
  fireEvent.keyDown(menu, { key: 'Escape' })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()
})

test('「…」のメニューで選ぶと閉じて操作を呼び, focus を「…」のボタンに戻す', () => {
  const { trigger, remove, exportFile } = renderMenu()
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole('menuitem', { name: '書き出す' }))
  expect(exportFile).not.toHaveBeenCalled()
  // 操作を呼んだときには, もう「…」に focus が戻っている
  remove.mockImplementation(() => expect(trigger).toHaveFocus())
  fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
  expect(remove).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()
})

test('「…」のメニューは Esc, Tab, もう一度「…」を押すと閉じ, focus を「…」に戻す', () => {
  const { trigger } = renderMenu()
  fireEvent.click(trigger)
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()

  fireEvent.keyDown(trigger, { key: 'ArrowDown' })
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Tab' })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()

  fireEvent.click(trigger)
  expect(screen.getByRole('menuitem', { name: '名前を付ける' })).toHaveFocus()
  fireEvent.click(trigger)
  expect(screen.queryByRole('menu')).toBeNull()
  expect(trigger).toHaveFocus()
})

test('「…」のメニューは外を押すと閉じ, Esc を外へ伝えない', () => {
  const outer = vi.fn()
  const rename = vi.fn()
  render(
    <div onKeyDown={outer}>
      <MoreMenu actions={[{ label: '名前を付ける', onSelect: rename }]} />
    </div>,
  )
  const trigger = screen.getByRole('button', { name: 'その他の操作' })
  fireEvent.click(trigger)
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
  expect(outer).not.toHaveBeenCalled()
  fireEvent.click(trigger)
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('menu')).toBeNull()
  expect(rename).not.toHaveBeenCalled()
})

test('「…」のメニューは開いている間に操作の並びが替わっても focus を先頭に戻さない', () => {
  const actions = (firstDisabled: boolean): MenuAction[] => [
    { label: '名前を付ける', onSelect: vi.fn(), disabled: firstDisabled },
    { label: '書き出す', onSelect: vi.fn() },
    { label: '消す', onSelect: vi.fn() },
  ]
  const { trigger, rerender } = renderMenu(actions(false))
  fireEvent.click(trigger)
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'End' })
  expect(screen.getByRole('menuitem', { name: '消す' })).toHaveFocus()
  // 最初の操作が押せなくなると, 選べる操作の先頭は「書き出す」に替わる. 開いた瞬間だけ
  // 送るので, 先頭へ送り直さず「消す」に focus が残る
  rerender(<MoreMenu actions={actions(true)} />)
  expect(screen.getByRole('menuitem', { name: '名前を付ける' })).toBeDisabled()
  expect(screen.getByRole('menuitem', { name: '消す' })).toHaveFocus()
})

test('「…」のメニューは同じ名前の操作が並んでも全て出す', () => {
  const { trigger } = renderMenu([
    { label: '消す', onSelect: vi.fn() },
    { label: '消す', onSelect: vi.fn() },
  ])
  fireEvent.click(trigger)
  expect(screen.getAllByRole('menuitem', { name: '消す' })).toHaveLength(2)
})

/**
 * 「…」のボタンの矩形とメニューの大きさを決めて開き, メニューのそろえ方を返す. 画面は
 * jsdom の既定 (1024 x 768). ResizeObserver は大きさが変わったと伝える関数を返す
 */
function openMenuAt(trigger: { left: number; top: number }) {
  const resized: (() => void)[] = []
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: () => void) {
        resized.push(callback)
      }
      observe() {}
      disconnect() {}
    },
  )
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this.getAttribute('role') === 'menu') return new DOMRect(0, 0, 160, 120)
    if (this.getAttribute('aria-haspopup') === 'menu')
      return new DOMRect(trigger.left, trigger.top, 44, 44)
    return new DOMRect()
  })
  const view = renderMenu()
  fireEvent.click(view.trigger)
  const menu = screen.getByRole('menu')
  const align = () => [menu.dataset.side, menu.dataset.up]
  const resize = () => act(() => resized.forEach((callback) => callback()))
  return { align, resize, menu }
}

test('「…」のメニューは既定で右端をそろえて下に開く', () => {
  const { align, menu } = openMenuAt({ left: 500, top: 100 })
  expect(align()).toEqual(['right', 'false'])
  expect(menu).toHaveClass('right-0', 'top-full')
})

test('「…」のメニューは左にはみ出すときは左端をそろえる', () => {
  const { align, menu } = openMenuAt({ left: 10, top: 100 })
  expect(align()).toEqual(['left', 'false'])
  expect(menu).toHaveClass('left-0')
})

test('「…」のメニューは下にはみ出すときは上に開く', () => {
  const { align, menu } = openMenuAt({ left: 960, top: 700 })
  expect(align()).toEqual(['right', 'true'])
  expect(menu).toHaveClass('bottom-full')
})

test('「…」のメニューは大きさが変わったら測り直す', () => {
  const trigger = { left: 500, top: 100 }
  const { align, resize } = openMenuAt(trigger)
  expect(align()).toEqual(['right', 'false'])
  trigger.left = 10
  trigger.top = 700
  resize()
  expect(align()).toEqual(['left', 'true'])
})

const PATH = '/data/ml-projects/解約の引き止め/outputs/dataset'

test('長いパスは末尾の 3 つの名前だけを出し, 全体を読み上げとホバーに出す', () => {
  render(<ShortPath path={PATH} />)
  const short = screen.getByText('…/解約の引き止め/outputs/dataset')
  expect(short).toHaveAttribute('title', PATH)
  expect(short).toHaveAttribute('aria-hidden', 'true')
  expect(screen.getByText(PATH)).toHaveClass('sr-only')
  // ボタンの名前で, どのパスのボタンかが分かる. ホバーの文は名前と同じで二度読まれない
  const button = screen.getByRole('button', {
    name: '…/解約の引き止め/outputs/dataset をコピーする',
  })
  expect(button).toHaveAttribute('title', '…/解約の引き止め/outputs/dataset をコピーする')
})

test('パスのコピーのボタンは全体をコピーし, コピーしたことを伝える', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  stubClipboard(writeText)
  render(<ShortPath path={PATH} />)
  const button = screen.getByRole('button', { name: /をコピーする$/ })
  await act(async () => {
    fireEvent.click(button)
  })
  expect(writeText).toHaveBeenCalledWith(PATH)
  expect(button.querySelector('[data-mark]')).toHaveAttribute('data-mark', 'done')
  expect(button).toHaveAttribute('title', 'コピーしました')
  expect(screen.getByRole('status')).toHaveTextContent('パスをコピーしました。')
})

test('クリップボードの API が無いときは, 文字の欄を選んでコピーする', async () => {
  stubClipboard(undefined)
  const execCommand = stubExecCommand(true)
  render(<ShortPath path={PATH} />)
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: /をコピーする$/ }))
  })
  expect(execCommand).toHaveBeenCalledWith('copy')
  expect(screen.getByRole('status')).toHaveTextContent('パスをコピーしました。')
  // コピーに使った欄は残さない
  expect(document.querySelector('textarea')).toBeNull()
})

test('文字の欄を選んでコピーした後も, ボタンが focus を持ち, 欄をボタンの近くに置く', async () => {
  stubClipboard(undefined)
  let parent: Element | null = null
  const execCommand = vi.fn(() => {
    parent = document.querySelector('textarea')?.parentElement ?? null
    return true
  })
  Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
  render(<ShortPath path={PATH} />)
  const button = screen.getByRole('button', { name: /をコピーする$/ })
  act(() => button.focus())
  await act(async () => {
    fireEvent.click(button)
  })
  expect(execCommand).toHaveBeenCalledWith('copy')
  expect(parent).toBe(button.parentElement)
  expect(button).toHaveFocus()
})

test('パスをコピーできないときは, 失敗の印とホバーの文と通知で見せる', async () => {
  stubClipboard(vi.fn().mockRejectedValue(new Error('denied')))
  stubExecCommand(false)
  render(<ShortPath path={PATH} />)
  const button = screen.getByRole('button', { name: /をコピーする$/ })
  await act(async () => {
    fireEvent.click(button)
  })
  expect(button.querySelector('[data-mark]')).toHaveAttribute('data-mark', 'failed')
  expect(button.querySelector('[data-mark]')).toHaveClass('text-critical-text')
  expect(button).toHaveAttribute('title', 'コピーできませんでした')
  expect(screen.getByRole('status')).toHaveTextContent('パスをコピーできませんでした。')
})

test('shortPath は短いパスをそのまま返し, 区切りの記号を元のまま残す', () => {
  expect(shortPath('outputs/dataset')).toBe('outputs/dataset')
  expect(shortPath('/a/b/c/d/e', 2)).toBe('…/d/e')
  expect(shortPath('C:\\Users\\someone\\ml\\data\\x.csv')).toBe('…\\ml\\data\\x.csv')
})

test('shortPath は UNC と末尾の区切りの記号を名前に数えない', () => {
  expect(shortPath('\\\\server\\share\\ml\\data\\x.csv')).toBe('…\\ml\\data\\x.csv')
  expect(shortPath('\\\\server\\share')).toBe('\\\\server\\share')
  expect(shortPath('/a/b/c/d/')).toBe('…/b/c/d')
})

test('shortPath の keep は 1 以上の整数に丸める', () => {
  expect(shortPath('/a/b/c/d', 0)).toBe('…/d')
  expect(shortPath('/a/b/c/d', -3)).toBe('…/d')
  expect(shortPath('/a/b/c/d', 2.7)).toBe('…/c/d')
  expect(shortPath('/a/b/c/d', Number.NaN)).toBe('…/d')
})

test('formatDateTime は時刻を「2026-12-12 01:19」の形にし, 読めない値は「-」', () => {
  // 時差の無い値と Date は手元の時刻として読むので, 走らせる所の TZ によらない
  expect(formatDateTime(new Date(2026, 11, 12, 1, 19, 45))).toBe('2026-12-12 01:19')
  expect(formatDateTime('2026-01-02T03:04:05')).toBe('2026-01-02 03:04')
  expect(formatDateTime('2026-01-02 03:04')).toBe('2026-01-02 03:04')
  expect(formatDateTime(null)).toBe('-')
  expect(formatDateTime(undefined)).toBe('-')
  expect(formatDateTime('')).toBe('-')
  expect(formatDateTime('読めない')).toBe('-')
})

test('formatDateTime は文字でない値が来ても例外にせず「-」を返す', () => {
  const values: unknown[] = [0, 1765470000, {}, [], true]
  for (const value of values) {
    expect(formatDateTime(value as string)).toBe('-')
  }
})

test('formatDateTime は日付だけの値を日付だけで返す', () => {
  expect(formatDateTime('2026-12-12')).toBe('2026-12-12')
})

test('formatDateTime は時差付きの値と秒の小数が 6 桁の値を手元の時刻にする', () => {
  // 期待する値は同じ時点の Date から作る (走らせる所の TZ によらない)
  const moment = new Date('2026-12-12T01:19:45.123+09:00')
  expect(formatDateTime('2026-12-12T01:19:45+09:00')).toBe(formatDateTime(moment))
  expect(formatDateTime('2026-12-12T01:19:45.123456+09:00')).toBe(formatDateTime(moment))
  expect(formatDateTime('2026-12-12T01:19:45.123456')).toBe('2026-12-12 01:19')
})

test('errorText は本文から文を作れない 500 以上の応答を日本語の文にする', () => {
  expect(errorText(500, 'Internal Server Error', undefined)).toBe(
    'サーバーから読めない応答が返りました (ステータスコード 500)。' +
      'サーバーを起動した端末に出ているログを確認してください。',
  )
  expect(errorText(502, 'Bad Gateway', { other: 1 })).toContain('ステータスコード 502')
  // detail があればその文, 500 未満は前と同じく状態の番号と文
  expect(errorText(500, 'Internal Server Error', { detail: '処理に失敗しました。' })).toBe(
    '処理に失敗しました。',
  )
  expect(errorText(418, "I'm a teapot", undefined)).toBe("418 I'm a teapot")
})

test('fetchApi はサーバーに接続できないとき日本語の文の Error を投げる', async () => {
  const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
  vi.stubGlobal('fetch', fetchMock)
  try {
    await expect(fetchApi('/api/info')).rejects.toThrow(FETCH_FAILED_TEXT)
    // 取りやめはそのまま
    const abort = new DOMException('aborted', 'AbortError')
    fetchMock.mockRejectedValueOnce(abort)
    await expect(fetchApi('/api/info')).rejects.toBe(abort)
    // 応答があればそのまま返す
    const response = new Response('{}', { status: 200 })
    fetchMock.mockResolvedValueOnce(response)
    await expect(fetchApi('/api/info', { method: 'GET' })).resolves.toBe(response)
    expect(fetchMock).toHaveBeenLastCalledWith('/api/info', { method: 'GET' })
    // 設定が無ければ fetch にも渡さない (fetch を直に呼んだときと同じ形)
    fetchMock.mockResolvedValueOnce(response)
    await fetchApi('/api/info')
    expect(fetchMock.mock.lastCall).toEqual(['/api/info'])
  } finally {
    vi.unstubAllGlobals()
  }
})
