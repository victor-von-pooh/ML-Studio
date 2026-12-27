import type { AnswerSource, Outdated } from './answer'

// 評価用の行で測る代わりに, 2 つを比べた結果から答える問いの文. 作ったものを人が見比べる問いと, 方策を環境で
// 動かして比べる問いの 2 つで, 何をしたかだけが違う

/** 答えの元が変わったことの見出しと, いつの答えが残っているかの言い方 */
export type OutdatedTexts = Record<Outdated['cause'], [title: string, when: string]>

/** 2 つを比べた結果から答える問いの文 */
export interface ComparedTexts {
  outdated: OutdatedTexts
  /** 答えを確定した後に比べ終えたこと (前の答えの横に出す) */
  later: string
  /** 比べた結果が, 答えを確定したときから変わったこと */
  changed: string
  /** 比べた結果を, 今は確かめられないこと */
  lost: string
  /** 下書きがいつ入るか */
  drafted: string
  /** 根拠がいつ入るか */
  evidence: string
  /** 引き継ぐものがいつ選べるようになるか */
  carried: string
  /** いつ確定できるか */
  waiting: string
  /** 読めていないので, まだ確定できないこと */
  failed: string
}

const SIDED: ComparedTexts = {
  outdated: {
    result: ['推論の結果が新しくなりました。', '前の結果を見て'],
    measured: ['前のモデルとの見比べを読み終えました。', '読み終える前に'],
    lost: ['前に見比べた結果は、今は使えません。', '見比べた結果の下書きを見て'],
    found: ['2 つのモデルを見比べ終えました。', '見比べる前の下書きを見て'],
    draft: ['2 つのモデルを見比べた結果が変わりました。', '変わる前の下書きを見て'],
  },
  later: '前に確定した後に、2 つのモデルを見比べ終えました。',
  changed: '2 つのモデルを見比べた結果が、前に確定したときから変わりました。',
  lost: '前に見比べた結果を、今は確かめられません。',
  drafted: '前のモデルとの見比べを読み終えたら、下書きを入れます。',
  evidence: '前のモデルとの見比べを読み終えると入ります。',
  carried: '見比べた結果を読み終えると選べます。',
  waiting: '前のモデルとの見比べを読み終えると、確定できます。',
  failed:
    '前のモデルとの見比べを読めていないので、まだ確定できません。上の「もう一度読む」を押してください。',
}

const TRIED: ComparedTexts = {
  outdated: {
    result: ['新しい方策を学習し終えました。', '前の方策を見て'],
    measured: ['前の方策と比べた結果を読み終えました。', '読み終える前に'],
    lost: ['前に方策を動かした結果は、今は使えません。', '動かした結果の下書きを見て'],
    found: ['2 つの方策を動かし終えました。', '動かす前の下書きを見て'],
    draft: ['2 つの方策を動かした結果が変わりました。', '変わる前の下書きを見て'],
  },
  later: '前に確定した後に、2 つの方策を動かし終えました。',
  changed: '2 つの方策を動かした結果が、前に確定したときから変わりました。',
  lost: '前に方策を動かした結果を、今は確かめられません。',
  drafted: '前の方策と比べた結果を読み終えたら、下書きを入れます。',
  evidence: '前の方策と比べた結果を読み終えると入ります。',
  carried: '前の方策と比べた結果を読み終えると選べます。',
  waiting: '前の方策と比べた結果を読み終えると、確定できます。',
  failed:
    '前の方策と比べた結果を読めていないので、まだ確定できません。上の「もう一度読む」を押してください。',
}

// 1 つ目の問いでは, 比べる前の方策が無く, 学習した方策だけを動かす
const TRIED_ONE: ComparedTexts = {
  outdated: {
    ...TRIED.outdated,
    measured: ['方策を動かした結果を読み終えました。', '読み終える前に'],
    found: ['方策を動かし終えました。', '動かす前の下書きを見て'],
    draft: ['方策を動かした結果が変わりました。', '変わる前の下書きを見て'],
  },
  later: '前に確定した後に、方策を動かし終えました。',
  changed: '方策を動かした結果が、前に確定したときから変わりました。',
  lost: TRIED.lost,
  drafted: '方策を動かした結果を読み終えたら、下書きを入れます。',
  evidence: '方策を動かした結果を読み終えると入ります。',
  carried: '方策を動かした結果を読み終えると選べます。',
  waiting: '方策を動かした結果を読み終えると、確定できます。',
  failed:
    '方策を動かした結果を読めていないので、まだ確定できません。上の「もう一度読む」を押してください。',
}

/** 見比べるか, 方策を動かした結果から答える問いの文 (評価用の行か新しい期間で測る問いと, 測らない問いでは null) */
export function comparedOf({
  sided,
  trial,
  compares,
}: Pick<AnswerSource, 'sided' | 'trial' | 'compares'>): ComparedTexts | null {
  if (sided) return SIDED
  if (!trial) return null
  return compares ? TRIED : TRIED_ONE
}
