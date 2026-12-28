import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import { declineRest, openStudio, SAMPLE_DATA } from './problems.ts'
import { chooser, makeBundle, post } from './sides.ts'

// 文を作る課題の 2 つ目の問いで, 前のモデルと新しいモデルが作った文を見比べて答えを決めるところ. 学習はせず,
// 小さなモデルの重みを学習のプロジェクトの出力先に置いて, 学習を終えた後と同じ形だけを作る (学習から通すのは
// journey-translate.spec.ts). 文の番号付けに transformers が要るので, 学習を含む通しと同じ組で流す

/** 答えを決める画面の待ちの上限. ほかの通しが作った問題が多いほど, 問題の一覧を読む時間が延びる */
const ANSWER_SHOWN = { timeout: 60_000 }

/** backend/tests/sample_text_models.py が書いた, 渡す文と小さなモデル */
const TEXTS = path.join(SAMPLE_DATA, 'texts')
const ROWS = path.join(TEXTS, 'rows.csv')

/** 問題に文を作るモデルを付け, 文を作らせる */
async function makeWriter(page: Page, project: string, name: string, seed: number) {
  const parts = JSON.parse(readFileSync(path.join(TEXTS, 'bundle.json'), 'utf8')) as object
  const id = await makeBundle(page, project, path.join(TEXTS, `weights-${seed}.pt`), {
    ...parts,
    name,
  })
  await post(page, `/api/infer/bundles/${id}/predict`, { source: ROWS })
  return id
}

/** 渡した文から文を作る問題を作る. 正解の良し悪しは人が決める課題にする */
async function openWriting(page: Page): Promise<string> {
  const problems = '/api/problem/problems'
  const { id } = await post<{ id: string }>(page, problems, { example: '解約の引き止め' })
  await post(page, `${problems}/${id}/data`, { path: ROWS })
  const answers: [string, unknown][] = [
    ['ml.parts.0.target.kind', 'text'],
    ['ml.parts.0.output', 'text'],
    ['ml.parts.0.target.column', 'reply'],
    ['ml.parts.0.target.source', 'human'],
    ['information.known', ['text']],
    ['information.forbidden', []],
    ['information.text_column', 'text'],
    ['ml.parts.0.method', 'finetune'],
    ['ml.parts.0.evaluation.metric', 'cer'],
    ['action.decision', { type: 'none' }],
  ]
  for (const [question, value] of answers) {
    const answered = await page.request.put(`${problems}/${id}/answers`, {
      data: { id: question, value },
    })
    expect(answered.ok(), `${question}: ${await answered.text()}`).toBe(true)
  }
  await declineRest(page, id)
  return id
}

test('2 つのモデルが作った文を見比べて答えを確定する. 数字で比べる方法にも替えられる', async ({
  page,
}) => {
  // 小さなモデルは transformers を入れた環境 (make extras EXTRAS="huggingface") にだけ書く.
  // CI は入れてから流すので, CI では飛ばさずに失敗させる
  test.skip(!process.env.CI && !existsSync(TEXTS), 'transformers が無い環境では流しません')
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await openStudio(page)
  const first = await openWriting(page)
  await makeWriter(page, first, '前の版', 0)

  // 1 つ目の問いは, 正解との近さの数字で測って答える
  await page.goto(`/themes/next?project=${first}`)
  const headline = page.getByTestId('measured-headline')
  await expect(headline).toHaveText(/^CER は /, ANSWER_SHOWN)
  const ways = page.getByRole('group', { name: '前のモデルとの比べ方' })
  await expect(ways).toHaveCount(0)
  await page.getByRole('textbox', { name: '目指すこと', exact: true }).fill('続きを自然に書く')
  await page.getByRole('textbox', { name: '問い', exact: true }).fill('そのまま使ってよいか')
  await page.getByRole('textbox', { name: '線', exact: true }).fill('0.01')
  const verdict = page.getByRole('group', { name: '使ってよいか', exact: true })
  await expect(verdict.getByRole('radio', { name: '使えない' })).toBeChecked(ANSWER_SHOWN)
  await page.getByRole('textbox', { name: '分かったこと' }).fill('まだ使えない。')
  await page.getByRole('textbox', { name: '次の問い' }).fill('作り直したモデルに替えるか')
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname.startsWith('/problem') &&
      ![null, first].includes(url.searchParams.get('project')),
  )
  const second = new URL(page.url()).searchParams.get('project')!
  await declineRest(page, second)
  const made = await makeWriter(page, second, '新しい版', 1)

  // 良し悪しを人が決める課題なので, 見比べが選ばれている. 数字に替えると, 同じ文で測った差が出る
  await page.goto(`/themes/next?project=${second}`)
  const eye = ways.getByRole('radio', { name: '作った文を見比べる' })
  await expect(eye).toBeChecked(ANSWER_SHOWN)
  await ways.getByRole('radio', { name: '正解との近さを数字で比べる' }).check()
  await expect(headline).toContainText('前のモデル', ANSWER_SHOWN)
  await eye.check()
  await expect(headline).toHaveCount(0, ANSWER_SHOWN)

  // 評価用に取り分けた文だけを渡し, 渡した文と 2 つの文を並べる. 正解の文は出さない
  const card = page.getByRole('region', { name: '前のモデルとの見比べ' })
  await page.getByRole('radio', { name: 'どれにするか' }).check()
  await card.getByRole('button', { name: '見比べる' }).click()
  await expect(page.getByRole('heading', { name: /^1 組目/ })).toBeVisible(ANSWER_SHOWN)
  const given = await page.getByLabel('1 組目の渡した文', { exact: true }).innerText()
  const learned = readFileSync(path.join(TEXTS, 'learned.csv'), 'utf8')
  expect(learned).not.toContain(`\n${given},`)
  await expect(page.getByText([...given].reverse().join(''), { exact: true })).toHaveCount(0)
  const count = await chooser(page, made, () => true)(1)
  await page.getByRole('button', { name: '結果を見る' }).click()
  await expect(page.getByRole('region', { name: '見比べた結果' })).toBeVisible(ANSWER_SHOWN)

  // 数えた結果と, 見比べでは確かめていないことが, 答えの下書きに入る
  await page.getByRole('link', { name: '答えを決める画面へ戻る' }).click()
  await expect(card.getByRole('row', { name: `新しいモデル ${count} 組` })).toBeVisible(
    ANSWER_SHOWN,
  )
  await expect(page.getByRole('textbox', { name: '分かったこと' })).toHaveValue(
    new RegExp(`${count} 組を見比べて、新しいモデルが ${count} 組、前のモデルが 0 組`),
  )
  const unchecked =
    '使ってよい線に決めた「CER が 0.01 以下」に届いているかは、見比べでは確かめていません。'
  await expect(page.getByRole('list', { name: '必ず残る限界' })).toContainText(unchecked)
  await page.getByRole('button', { name: '確定する' }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]{12}$/, ANSWER_SHOWN)
  await page.getByText('限界と根拠を見る').last().click()
  await expect(page.getByText(unchecked)).toBeVisible()
  expect(errors).toEqual([])
})
