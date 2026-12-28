import { appendFileSync, copyFileSync, mkdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type Page } from '@playwright/test'

import { PROBLEM_STORE } from './problems.ts'

// 2 つのモデルが作ったものを見比べる e2e の部品. 画像 (side-by-side.spec.ts) と文
// (journey-text-sides.spec.ts) が使う

/** e2e/serve.sh が作業用にしたホーム */
export const HOME = path.resolve(import.meta.dirname, '.work', 'home')

/** 段階と ML-Studio の API を呼び, 断られたらその文でテストを落とす */
export async function post<T>(page: Page, url: string, data: unknown): Promise<T> {
  const response = await page.request.post(url, { data })
  expect(response.ok(), `${url}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

/** 問題にモデルを付け, 推論パッケージを作る. 重みは, 問題の学習のプロジェクトの出力先に置く */
export async function makeBundle(page: Page, project: string, from: string, parts: object) {
  const dir = path.join(HOME, 'ml-projects', `side-by-side-${project}`)
  const weights = path.join(dir, 'outputs', 'run', 'model.pt')
  mkdirSync(path.dirname(weights), { recursive: true })
  copyFileSync(from, weights)
  const file = path.join(PROBLEM_STORE, project, 'problem.yaml')
  expect(readFileSync(file, 'utf8')).not.toMatch(/^project:/m)
  appendFileSync(file, `project:\n  path: ${JSON.stringify(dir)}\n`)
  const made = await post<{ id: string }>(page, '/api/infer/bundles/create', { ...parts, weights })
  return made.id
}

/**
 * 開いている見比べで, 決めたほうのモデルをキーで選んでいく関数を返す. picksNew は, その番号の組で新しい
 * モデルを選ぶか. 見終わるまで画面と API はどちらのモデルかを明かさないので, 記録のファイルで知る
 */
export function chooser(page: Page, made: string, picksNew: (number: number) => boolean) {
  const id = new URL(page.url()).pathname.split('/').at(-1)!
  const record = path.join(HOME, '.ml-provide', 'side_by_side', id, 'comparison.json')
  const { models, pairs } = JSON.parse(readFileSync(record, 'utf8')) as {
    models: { bundle: string }[]
    pairs: { left: number }[]
  }
  return async (from: number, to: number = pairs.length) => {
    for (let number = from; number <= to; number += 1) {
      await expect(page.getByRole('heading', { name: new RegExp(`^${number} 組目`) })).toBeVisible()
      await expect(page.getByRole('button', { name: '同じくらい' })).toBeEnabled()
      const isLeft = models[pairs[number - 1]!.left]!.bundle === made
      await page.keyboard.press(isLeft === picksNew(number) ? 'ArrowLeft' : 'ArrowRight')
    }
    return pairs.length
  }
}
