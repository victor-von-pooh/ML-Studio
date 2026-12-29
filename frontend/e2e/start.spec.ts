import { expect, test } from '@playwright/test'

import { STAGE_SHOWN, openStudio } from './problems.ts'

// 問題を作らずに問いから始め, 分かったことを答えに残しながら進み, 必要になった所で初めて問題を作るまでの通し.
// モデルは作らないので, 学習はしない

test('問いから始め, 数の表を付けて答え, 問いだけを足した後に, 次の問いの問題を作って進む', async ({
  page,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const tag = `${testInfo.repeatEachIndex}-${testInfo.retry}`
  const goal = `売り切れを減らす ${tag}`
  const questions = [
    '先月、売り切れはどの店で何回あったか',
    'なぜ駅前の店だけ多いか',
    `翌日の売り切れを前日に当てられるか ${tag}`,
  ] as const
  await openStudio(page)

  // 1. ホームから, 目指すことと最初の問いを書いて始める. 専門の語は出さない
  await page.getByRole('link', { name: '問いから始める' }).click()
  await expect(page).toHaveURL(/\/themes\/new$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('問いから始める')
  await expect(page.getByRole('main')).not.toContainText('テーマ')
  await page.getByRole('textbox', { name: '目指すこと' }).fill(goal)
  await page.getByRole('textbox', { name: '最初の問い' }).fill(questions[0])
  await page.getByRole('button', { name: 'この問いで始める' }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]{12}$/)
  const theme = page.url()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(goal)

  // 2. 書きかけは, 画面を読み直しても残る
  const cards = page.getByTestId('theme-question')
  await cards.first().getByRole('button', { name: '答えを書く' }).click()
  const known = page.getByRole('textbox', { name: '分かったこと' })
  await expect(known).toBeFocused()
  await known.fill('駅前の店だけが多く、12 回あった。')
  await page.reload()
  await expect(known).toHaveValue('駅前の店だけが多く、12 回あった。', STAGE_SHOWN)

  // 3. 表計算ソフトから貼り付けた数の表を付けて確定する
  await page.getByRole('button', { name: '数の表を足す' }).click()
  await page.getByRole('textbox', { name: '何の数か' }).fill('先月の売り切れの回数')
  await page.getByRole('textbox', { name: 'どうやって測ったか' }).fill('販売の記録を数えた')
  await page.getByRole('textbox', { name: '1 行目の名前' }).fill('駅前')
  await page.getByRole('textbox', { name: '1 行目の値' }).fill('12')
  await page.getByRole('button', { name: '確定する', exact: true }).click()
  await expect(page.getByRole('form', { name: 'この問いの答え' })).toHaveCount(0)
  await expect(cards.first()).toContainText('駅前の店だけが多く、12 回あった。')
  await expect(cards.first().getByRole('table')).toContainText('駅前')
  // 使う人が書いた数を, ML-Studio が確かめた数と取り違えないように, 限界に残る
  await cards.first().getByText('限界と根拠を見る').click()
  await expect(cards.first()).toContainText('ML-Studio では確かめていません。')

  // 4. ホームには, 問題がまだ無くても続きが出る
  await openStudio(page)
  const row = page.getByTestId('home-open-theme').filter({ hasText: goal })
  await expect(row).toContainText('次にすること 次の問いへ進む')
  await row.getByRole('link', { name: goal }).click()
  await expect(page).toHaveURL(theme)

  // 5. 次の問いだけを足すと, 足した問いへ移る
  await cards.first().getByRole('button', { name: '次の問いへ進む' }).click()
  await page.getByRole('textbox', { name: '次の問い' }).fill(questions[1])
  await expect(page.getByRole('radio', { name: '問いだけを足す' })).toBeChecked()
  await page.getByRole('button', { name: '次の問いを足す' }).click()
  await expect(cards).toHaveCount(2)
  await expect(cards.nth(1)).toBeFocused()

  // 6. 前の答えの数を見ながら答え, 次の問いは問題を作って進む
  await cards.nth(1).getByRole('button', { name: '答えを書く' }).click()
  await expect(cards.nth(1).getByTestId('premise-tables')).toContainText('先月の売り切れの回数')
  await known.fill('駅前の店は、夕方の客が見込みより多かった。')
  await page.getByRole('textbox', { name: '次の問い' }).fill(questions[2])
  await page
    .getByRole('group', { name: '次の問い方' })
    .getByRole('radio', { name: '使ってよいか' })
    .check()
  await expect(page.getByRole('radio', { name: '問題を作って進む' })).toBeChecked()
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()

  // 7. 問いの文を名前にした問題ができ, 問題の設定の段階が開く
  await expect(page).toHaveURL(/\/problem.*[?&]project=[0-9a-f]{12}/, STAGE_SHOWN)
  const project = new URL(page.url()).searchParams.get('project')!
  await expect(page.getByRole('combobox', { name: '問題', exact: true })).toHaveValue(project)

  // 8. 答えを決める画面では, 目指すことはもう聞かず, 何で測るかを決められる
  await page.goto(`/themes/next?project=${project}`)
  await expect(page.getByRole('textbox', { name: '問い', exact: true })).toHaveValue(
    questions[2],
    STAGE_SHOWN,
  )
  await expect(page.getByRole('textbox', { name: '目指すこと' })).toHaveCount(0)
  await expect(page.getByRole('main')).toContainText(`テーマ「${goal}」の 3 つ目の問い`)

  // 9. 問題ができた後は, ホームでは同じ目指すことの問題として並ぶ
  await openStudio(page)
  await expect(page.getByTestId('home-open-theme').filter({ hasText: goal })).toHaveCount(0)
  const group = page.getByTestId('home-theme').filter({ hasText: goal })
  await expect(group.getByTestId('home-problem')).toContainText('3 つ目の問い')
  await expect(group.getByRole('link', { name: questions[2] })).toBeVisible()
  expect(errors).toEqual([])
})

test('間違えて始めたテーマを, 何が消えるかを確かめてから消すと, ホームに残らない', async ({
  page,
}, testInfo) => {
  const goal = `間違えて始めたこと ${testInfo.repeatEachIndex}-${testInfo.retry}`
  await openStudio(page)
  await page.getByRole('link', { name: '問いから始める' }).click()
  await page.getByRole('textbox', { name: '目指すこと' }).fill(goal)
  await page.getByRole('textbox', { name: '最初の問い' }).fill('書き間違えた問い')
  await page.getByRole('button', { name: 'この問いで始める' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(goal)
  const theme = page.url()

  // やめると何も消えず, 押したボタンへ戻る
  const remove = page.getByRole('button', { name: 'このテーマを消す' })
  const dialog = page.getByRole('dialog', { name: 'このテーマを消しますか' })
  await remove.click()
  await expect(dialog.getByRole('list', { name: '消える物' })).toContainText(goal)
  await expect(dialog.getByRole('list', { name: '消える物' })).toContainText('問い 1 個')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(remove).toBeFocused()

  await remove.click()
  await dialog.getByRole('button', { name: '消す', exact: true }).click()
  await expect(page).not.toHaveURL(theme)
  await openStudio(page)
  await expect(page.getByRole('link', { name: '問いから始める' })).toBeVisible()
  await expect(page.getByText(goal)).toHaveCount(0)
  await page.goto(theme)
  await expect(page.getByRole('link', { name: '問題の一覧を開く' })).toBeVisible()
})
