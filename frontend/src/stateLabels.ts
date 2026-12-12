// 段階の状態の名前. e2e (node) からも読めるよう, 他の物を読まないファイルに分ける

/** 段階の状態 (docs/DESIGN.md 9 の節の R13) */
export type ProgressState = 'skip' | 'blocked' | 'running' | 'stale' | 'done' | 'none'

/** 段階の状態の名前 (目印と段階の名前に出す語) */
export const STATE_LABELS: Record<ProgressState, string> = {
  skip: '不要',
  blocked: '前提が不足',
  running: '実行中',
  stale: '古い',
  done: '済み',
  none: '未着手',
}

/** 古い段階より後ろの済みの段階の下に添える文 (段階の並びと問題のページで同じ文にする) */
export const AFTER_STALE_NOTE = '前の段階を作り直すと、この後の段階も古くなることがあります。'

/** 古い段階より後ろの済みの段階の, 読み上げで状態の文字の後に足す文字 */
export const AFTER_STALE_LABEL = '古いかもしれない'
