/**
 * このブラウザがまだ ML-Studio に入っていない (API が 401 を返した) ときに, 開く URL を知らせる文
 *
 * 同じ URL を開き直しても再読み込みしても直らず, 入る手段はトークン付きの URL だけなので,
 * 何を開けばよいかを書く. バックエンドの 401 の `detail` も同じ文にする (docs/DESIGN.md の 3 の節)
 */
export const SIGN_IN_NEEDED =
  'このブラウザではまだ ML-Studio に入っていません。make serve を動かしたターミナルに出た「ML-Studio を開く」の URL を、このブラウザで開いてください。'

/**
 * 上部のバーの問題の欄に出す短い 401 の文
 *
 * 手順は本文の欄が `SIGN_IN_NEEDED` で知らせる. バーにも長い文を出すと, 狭い画面で何行にも折り返すため
 */
export const SIGNED_OUT = 'このブラウザではまだ入っていません。'

/**
 * 読めなかった応答に出す文を決める (401 の扱いをここだけで決めるため)
 *
 * @param response - ok でなかった応答
 * @param fallback - 401 以外のときの文
 * @param signedOut - 401 のときの文 (既定は開く URL を知らせる文)
 * @returns 401 なら `signedOut`, 違えば `fallback`
 */
export function failureText(
  response: Response,
  fallback: string,
  signedOut: string = SIGN_IN_NEEDED,
): string {
  return response.status === 401 ? signedOut : fallback
}
