import { SIGNED_OUT, SIGN_IN_NEEDED, failureText } from './auth'

describe('failureText', () => {
  it('401 はどの URL を開けば入れるかを出す', () => {
    const text = failureText(new Response('{}', { status: 401 }), '読めません。')
    expect(text).toBe(SIGN_IN_NEEDED)
    expect(text).toContain('このブラウザではまだ ML-Studio に入っていません。')
    expect(text).toContain('「ML-Studio を開く」の URL を、このブラウザで開いてください。')
  })

  it('401 のときの文を渡すと, 401 だけその文にする', () => {
    expect(failureText(new Response('{}', { status: 401 }), '読めません。', SIGNED_OUT)).toBe(
      'このブラウザではまだ入っていません。',
    )
    expect(failureText(new Response('{}', { status: 500 }), '読めません。', SIGNED_OUT)).toBe(
      '読めません。',
    )
  })

  it('401 以外は渡した文のまま', () => {
    expect(failureText(new Response('{}', { status: 500 }), '読めません。')).toBe('読めません。')
    expect(failureText(new Response('{}', { status: 403 }), '読めません。')).toBe('読めません。')
  })
})
