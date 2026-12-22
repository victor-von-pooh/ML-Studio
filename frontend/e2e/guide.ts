import type { Page } from '@playwright/test'

import { INSTANT_GUIDE } from '../src/tutorial/driver.ts'

/**
 * チュートリアルの画面の案内の待ち (1 字 45ms で入れる間と, 光らせてから押すまでの 0.45 秒) を 0 にする
 * (docs/DESIGN.md の 12 の節の「画面の案内」). 光らせる所, 入れる値, 押すボタンは変わらず, 待つ時間だけが
 * 縮む. 画面を開く前に呼ぶ. 入れている途中で画面を触る e2e では呼ばない (入れ終わるのが速すぎて触れないため)
 */
export async function instantGuide(page: Page): Promise<void> {
  await page.addInitScript(`window[${JSON.stringify(INSTANT_GUIDE)}] = true`)
}
