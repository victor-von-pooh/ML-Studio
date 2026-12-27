import { appendFileSync, copyFileSync, mkdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type Page, test } from '@playwright/test'

import { PROBLEM_STORE, SAMPLE_DATA, STAGE_SHOWN, openStudio } from './problems.ts'

// 画像を作る課題の 2 つ目の問いで, 前のモデルと新しいモデルが作った画像を見比べて答えを決めるところ. 学習は
// せず, 小さなモデルの重みを学習のプロジェクトの出力先に置いて, 学習を終えた後と同じ形だけを作る

/** e2e/serve.sh が作業用にしたホーム */
const HOME = path.resolve(import.meta.dirname, '.work', 'home')

/** 段階と ML-Studio の API を呼び, 断られたらその文でテストを落とす */
async function post<T>(page: Page, url: string, data: unknown): Promise<T> {
  const response = await page.request.post(url, { data })
  expect(response.ok(), `${url}: ${await response.text()}`).toBe(true)
  return (await response.json()) as T
}

/** 種を替えて作った, 小さなモデルの重み */
const weightsOf = (seed: number) => path.join(SAMPLE_DATA, 'denoiser', `weights-${seed}.pt`)

/** 問題に画像を作るモデルを付け, 画像を作らせる. 重みは, 問題の学習のプロジェクトの出力先に置く */
async function makeModel(page: Page, project: string, name: string, seed: number): Promise<string> {
  const dir = path.join(HOME, 'ml-projects', `side-by-side-${project}`)
  const weights = path.join(dir, 'outputs', 'run', 'model.pt')
  mkdirSync(path.dirname(weights), { recursive: true })
  copyFileSync(weightsOf(seed), weights)
  const file = path.join(PROBLEM_STORE, project, 'problem.yaml')
  expect(readFileSync(file, 'utf8')).not.toMatch(/^project:/m)
  appendFileSync(file, `project:\n  path: ${JSON.stringify(dir)}\n`)
  const { id } = await post<{ id: string }>(page, '/api/infer/bundles/create', {
    name,
    spec: path.join(SAMPLE_DATA, 'denoiser', 'denoiser.yaml'),
    weights,
    inputs: { noisy: { source: 'state' }, step: { source: 'time' } },
    form: 'image',
    output_options: { shape: [1, 8, 8] },
    procedure: { name: 'ddim', steps: 2, seed: 0 },
  })
  await post(page, `/api/infer/bundles/${id}/predict`, { count: 4, seed: 0 })
  return id
}

/** 1 つ目の問いに答え, 「どれにするか」の 2 つ目の問いの問題を作る */
async function askNext(page: Page, project: string): Promise<string> {
  const url = `/api/studio/problems/${project}/answer`
  const { result, draft } = (await (await page.request.get(url)).json()) as {
    result: { id: string }
    draft: { evidence: { kind: string; id: string; problem: string; text: string }[] }
  }
  const evidence = draft.evidence.map(({ kind, id, problem, text }) => ({
    kind,
    id,
    problem,
    text,
  }))
  const metric = { name: '人の目で見た良さ', better: 'higher' }
  const { next } = await post<{ next: { problem: string } }>(page, url, {
    goal: '商品の見本の絵を、手で描かずに用意する',
    evaluation: { name: '見本の絵の良さ', metric, guards: [], method: 'human' },
    result: result.id,
    question: { text: '見本に使ってよいか', kind: 'usable' },
    conclusion: { answer: 'まだ粗い。', verdict: 'bad', evidence, limits: [] },
    next_question: {
      text: '新しいモデルに替えるか',
      kind: 'choose',
      compare: ['新しいモデル', '前のモデル'],
    },
  })
  return next.problem
}

test('2 つのモデルが作った画像を見比べ, 途中で離れても続きから答え, 数えた結果で答えを確定する', async ({
  page,
}) => {
  test.setTimeout(120_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await openStudio(page)
  const first = await post<{ id: string }>(page, '/api/problem/problems', { name: '見本の絵' })
  await makeModel(page, first.id, '前の版', 0)
  const second = await askNext(page, first.id)
  const made = await makeModel(page, second, '新しい版', 1)

  // 見比べる前は, 答えを確定できない
  await page.goto(`/themes/next?project=${second}`)
  const card = page.getByRole('region', { name: '前のモデルとの見比べ' })
  await expect(card).toContainText('2 つのモデルが作ったものを見比べると、答えを決められます。')
  await expect(page.getByText('まだ答えを確定できません。', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '確定する' })).toHaveCount(0)
  await card.getByRole('button', { name: '見比べる' }).click()
  await expect(page.getByRole('heading', { name: /^1 組目/ })).toBeVisible(STAGE_SHOWN)

  // 見終わるまで画面と API はどちらのモデルかを明かさないので, 新しいモデルの側は記録のファイルで知る
  const id = new URL(page.url()).pathname.split('/').at(-1)!
  const record = path.join(HOME, '.ml-provide', 'side_by_side', id, 'comparison.json')
  const { models, pairs } = JSON.parse(readFileSync(record, 'utf8')) as {
    models: { bundle: string }[]
    pairs: { left: number }[]
  }
  const sideOf = (number: number) => {
    const isLeft = models[pairs[number - 1]!.left]!.bundle === made
    // 初めの 5 組は前のモデルを選ぶ
    return isLeft === number > 5 ? 'ArrowLeft' : 'ArrowRight'
  }
  const choose = async (from: number, to: number) => {
    for (let number = from; number <= to; number += 1) {
      await expect(page.getByRole('heading', { name: new RegExp(`^${number} 組目`) })).toBeVisible()
      await expect(page.getByRole('button', { name: '同じくらい' })).toBeEnabled()
      await page.keyboard.press(sideOf(number))
    }
  }
  const back = page.getByRole('link', { name: '答えを決める画面へ戻る' })
  await choose(1, 12)
  await expect(page.getByRole('heading', { name: /^13 組目/ })).toBeVisible()
  await back.click()
  await expect(card).toContainText('30 組のうち 12 組に答えました。')
  await card.getByRole('link', { name: '続きを見比べる' }).click()
  await choose(13, 30)
  await page.getByRole('button', { name: '結果を見る' }).click()
  await expect(page.getByText('見た人は 1 人です。')).toBeVisible()

  // 答えを決める画面へ戻ると, 数えた結果と答えの下書きが入っている
  await back.click()
  await expect(card.getByTestId('sides-headline')).toHaveText(
    '新しいモデルのほうが良いと言えます。',
  )
  await expect(card.getByRole('row', { name: '新しいモデル 25 組' })).toBeVisible()
  await expect(card.getByRole('row', { name: '前のモデル 5 組', exact: true })).toBeVisible()
  await expect(page.getByRole('textbox', { name: '分かったこと' })).toHaveValue(
    '新しいモデルを選びます。30 組を見比べて、新しいモデルが 25 組、前のモデルが 5 組、同じくらいが 0 組でした。',
  )
  await expect(page.getByRole('list', { name: '必ず残る限界' })).toHaveText('見た人は 1 人です。')

  // 同じ登録のまま重みを入れ替えると, 前の数では確定できず, 見比べ直すことになる. 戻せば前の数が使える
  const placed = path.join(HOME, '.ml-provide', 'bundles', made, 'final_model.pt')
  copyFileSync(weightsOf(0), placed)
  await page.reload()
  await expect(card).toContainText('新しいモデルの推論パッケージが作り直されました。')
  await expect(card.getByRole('button', { name: '見比べる' })).toBeVisible()
  await expect(page.getByRole('button', { name: '確定する' })).toHaveCount(0)
  copyFileSync(weightsOf(1), placed)
  await page.reload()
  await expect(card.getByTestId('sides-headline')).toBeVisible()
  await page.getByRole('button', { name: '確定する' }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]{12}$/)
  await page.getByText('限界と根拠を見る').last().click()
  await expect(page.getByText('見た人は 1 人です。')).toBeVisible()
  expect(errors).toEqual([])
})
