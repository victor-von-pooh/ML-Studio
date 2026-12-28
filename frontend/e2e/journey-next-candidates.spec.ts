import { writeFileSync } from 'node:fs'

import { expect, test } from '@playwright/test'

import {
  exportAndGo,
  openLaunchDetails,
  openProblemStage,
  openSample,
  problemName,
  SAMPLE_DATA,
  STAGE_SHOWN,
} from './problems.ts'
import { learnAndInfer, solve } from './solve.ts'

/** 並べる 3 つのモデルの, エポック数と学習率 (2 つ目だけがよく学習し, 3 つ目は今までどおり初めに選ばれる) */
const SETTINGS = [
  ['1', '0.002'],
  ['30', '0.02'],
  ['1', '0.0001'],
] as const

/** 問い合わせの数と入ってからの月で解約が決まる, 会員の表を書く (幅が狭くなるように行を増やす) */
function writeMembers(path: string, rows: number) {
  const lines = Array.from({ length: rows }, (_, i) => {
    const [months, inquiries] = [1 + ((i * 7) % 36), (i * 5) % 11]
    const churned = inquiries >= 5 && months < 26 ? 'yes' : 'no'
    const plan = ['basic', 'standard', 'premium'][i % 3]
    return `m${i},${plan},${months},${inquiries},${1000 + (i % 3) * 500},${churned}`
  })
  writeFileSync(
    path,
    ['member_id,plan,months,inquiries,monthly_fee,churned', ...lines, ''].join('\n'),
  )
}

// 1 つの問題で設定を変えて 3 つのモデルを作り, 答えを決める画面で同じ行の値を並べて 1 つを選び, 選んだモデルを
// 引き継いで次の問いへ進むまでの通し
test('3 つのモデルを同じ行で並べて 1 つを選び, 選んだモデルから次の問いへ進む', async ({
  page,
}) => {
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 1. 1 つ目のモデルを, 問題の設定から推論まで進めて作る
  await openProblemStage(page)
  writeMembers(`${SAMPLE_DATA}/members.csv`, 900)
  const opened = await openSample(page, '解約の引き止め', 'members.csv', [
    ['action.decision', { type: 'none' }],
    ['ml.parts.0.evaluation.metric', 'accuracy'],
  ])
  const name = await problemName(page, opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  const made = /^学習に使う列を学習できる形にする手順を作って保存しました/
  await solve(page, opened, name, projectDir, made, /役割に合う雛形 mlp を開きました/, false)

  // モデルが 1 つだけのうちは, 並べる表を出さない
  await page.goto(`/themes/next?project=${opened}`)
  const headline = page.getByTestId('measured-headline')
  await expect(headline).toContainText('accuracy は', { timeout: 60_000 })
  const lineup = page.getByRole('region', { name: '作ったモデルの比較' })
  await expect(lineup).toHaveCount(0)

  // 2. 設定を変えて, あと 2 つのモデルを作る
  const projects = (await (await page.request.get('/api/train/projects')).json()) as {
    id: string
    path: string
  }[]
  const { id: project } = projects.find((item) => item.path === projectDir)!
  for (const [epochs, rate] of SETTINGS.slice(1)) {
    await page.goto(`/train/projects/${project}/launch?project=${opened}`)
    await openLaunchDetails(page)
    for (const [label, value] of [
      ['エポック数', epochs],
      ['lr', rate],
    ] as const) {
      const field = page.getByLabel(label, { exact: true })
      await field.fill(value)
      await field.press('Enter')
    }
    await learnAndInfer(page, opened, name)
  }

  // 3. 答えを決める画面に, 3 つのモデルを同じ行で測った値が並ぶ. 初めは一番新しいモデルが選ばれている
  await page.goto(`/themes/next?project=${opened}`)
  await expect(lineup).toBeVisible({ timeout: 90_000 })
  const choices = lineup.getByRole('radio')
  await expect(choices).toHaveCount(SETTINGS.length)
  await expect(choices.first()).toBeChecked()
  const best = lineup.getByRole('row').filter({ hasText: 'エポック数 30' })
  await expect(best).toHaveCount(1)
  await expect(best).toContainText('はっきり良い')
  await page.getByRole('radio', { name: 'どれにするか' }).first().check()
  await expect(page.getByRole('alert')).toContainText('まだ答えを確定できません。')

  // 選び直すと, 選んだモデルが答えの下書きになる
  await best.getByRole('radio').check()
  const answer = page.getByRole('textbox', { name: '分かったこと' })
  await expect(answer).toHaveValue(/を選びます。/, { timeout: 60_000 })
  await expect(page.getByRole('alert')).toHaveCount(0)
  // 画面を離れて戻っても, 選んだモデルのまま続けられる
  await page.goto('/')
  await page.goto(`/themes/next?project=${opened}`)
  await expect(best.getByRole('radio')).toBeChecked({ timeout: 60_000 })
  await expect(answer).toHaveValue(/を選びます。/, STAGE_SHOWN)

  // 4. 選んだモデルで確定して, 次の問いへ進む
  const question = `列を足すと、もっと当たるか ${opened}`
  await page.getByRole('textbox', { name: '次の問い' }).fill(question)
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname.startsWith('/problem') &&
      ![null, opened].includes(url.searchParams.get('project')),
  )
  const next = new URL(page.url()).searchParams.get('project')!
  await expect(page.getByRole('combobox', { name: '問題' }).locator('option:checked')).toHaveText(
    question,
  )

  // 5. テーマの画面には, 何と比べて選んだかと, 選んだために良く見えているおそれが残る
  await page.goto(`/overview?project=${next}`)
  await page.getByTestId('overview-theme').getByRole('link').click(STAGE_SHOWN)
  const answered = page.getByTestId('theme-question').first()
  await expect(answered).toContainText('並べて比べたモデルは、', STAGE_SHOWN)
  await expect(answered).toContainText('3 個のモデルを並べて、値を見て選んでいます。')
  await expect(answered.getByText('見直しが必要です')).toHaveCount(0)
  expect(errors).toEqual([])
})
