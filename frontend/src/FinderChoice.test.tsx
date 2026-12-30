import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

import { FinderChoice } from './FinderChoice'
import { stubStudio, type Answer } from './test/themeFetch'

// データの場所を Finder で選ぶ部品. 選ぶもの, 待っている間, やめたときと, 開いたまま閉じたときを確かめる

const FINDER = '/api/infer/finder'
const FILE = 'Finder で選ぶ (ファイル)'
const FOLDER = 'Finder で選ぶ (フォルダ)'

/** 部品を出す (選んだ場所を picked に残す) */
function open(picks: (Answer | Promise<Answer>)[], available = true) {
  const sent = stubStudio({
    [`GET ${FINDER}`]: [[200, { available }]],
    [`POST ${FINDER}`]: picks,
    [`DELETE ${FINDER}`]: [[200, {}]],
  })
  const picked: string[] = []
  const view = render(<FinderChoice onPick={(path) => picked.push(path)} />)
  return { ...view, sent, picked }
}

/** 後から決める返事 */
function later() {
  let answer: (value: Answer) => void = () => {}
  const reply = new Promise<Answer>((resolve) => {
    answer = resolve
  })
  return { reply, answer }
}

afterEach(() => vi.unstubAllGlobals())

it('ファイルかフォルダを選び, 選んだ場所を渡す. 選ばずに閉じたら渡さない', async () => {
  const { sent, picked, unmount } = open([
    [200, { path: '/data/a.csv' }],
    [200, { path: null }],
  ])
  fireEvent.click(await screen.findByRole('button', { name: FILE }))
  await waitFor(() => expect(picked).toEqual(['/data/a.csv']))
  fireEvent.click(screen.getByRole('button', { name: FOLDER }))
  await waitFor(() => expect(sent).toHaveLength(2))
  await waitFor(() => expect(screen.getByRole('status')).toBeEmptyDOMElement())
  expect(sent.map((item) => item.body)).toEqual([{ kind: 'file' }, { kind: 'folder' }])
  expect(picked).toEqual(['/data/a.csv'])
  // 開いていないダイアログは閉じない
  unmount()
  expect(sent).toHaveLength(2)
})

it('待っている間はほかを選べず, やめられる. 開けなければ理由を出す', async () => {
  const dialog = later()
  const { sent, picked } = open([dialog.reply, later().reply])
  fireEvent.click(await screen.findByRole('button', { name: FILE }))
  expect(screen.getByRole('status')).toHaveTextContent('Finder のダイアログが開いています。')
  expect(screen.getByRole('button', { name: FOLDER })).toHaveAttribute('aria-disabled', 'true')
  fireEvent.click(screen.getByRole('button', { name: FOLDER }))
  fireEvent.click(screen.getByRole('button', { name: 'やめる' }))
  expect(sent.map((item) => item.method)).toEqual(['POST', 'DELETE'])
  dialog.answer([500, { detail: 'Finder を開けません。' }])
  expect(await screen.findByText('Finder を開けません。')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'やめる' })).toBeNull()
  expect(picked).toEqual([])
  // もう一度開いたら, 前の理由は消す
  fireEvent.click(screen.getByRole('button', { name: FILE }))
  expect(screen.queryByText('Finder を開けません。')).toBeNull()
})

it('開いたまま画面を閉じたら, ダイアログも閉じ, 選んだ場所を使わない', async () => {
  const dialog = later()
  const { sent, picked, unmount } = open([dialog.reply])
  fireEvent.click(await screen.findByRole('button', { name: FILE }))
  unmount()
  expect(sent.map((item) => item.method)).toEqual(['POST', 'DELETE'])
  dialog.answer([200, { path: '/data/a.csv' }])
  await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
  expect(picked).toEqual([])
})

it('Finder を使えない環境では出さない', async () => {
  const { container } = open([], false)
  await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
  expect(container).toBeEmptyDOMElement()
})
