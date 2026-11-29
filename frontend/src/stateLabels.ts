// 段階の状態の名前. e2e (node) からも読めるよう, 他の物を読まないファイルに分ける

/** 段階の状態 (docs/DESIGN.md 9 の節の R13) */
export type ProgressState = 'skip' | 'blocked' | 'running' | 'stale' | 'done' | 'none'

/** 段階の状態の名前 (印と段階の名前に出す語) */
export const STATE_LABELS: Record<ProgressState, string> = {
  skip: '要らない',
  blocked: '前提が足りない',
  running: '動いている',
  stale: '古い',
  done: 'ある',
  none: 'まだ無い',
}
