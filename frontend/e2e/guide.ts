import type { Page } from '@playwright/test'

import { INSTANT_GUIDE } from '../src/tutorial/driver.ts'

/**
 * チュートリアルの画面の案内の待ち (文を出しておく時間, フェード, カーソルの動き, 押す前後の間, 1 字の間) を
 * 0 にする (docs/DESIGN.md の 12 の節の「画面の案内」). 吹き出しに出る文, 光らせる所, 入れる値, 押すボタンは
 * 変わらず, 待つ時間だけが縮む. 画面を開く前に呼ぶ. 入れている途中で画面を触る e2e では呼ばない (入れ終わるのが速すぎて触れないため)
 */
export async function instantGuide(page: Page): Promise<void> {
  await page.addInitScript(`window[${JSON.stringify(INSTANT_GUIDE)}] = true`)
}
