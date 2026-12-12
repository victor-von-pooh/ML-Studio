/**
 * このブラウザがまだ ML-Studio に入っていない (API が 401 を返した) ときに出す文
 *
 * 同じ URL を開き直しても再読み込みしても直らず, 入る手段はトークン付きの URL だけなので,
 * 何を開けばよいかを書く. バックエンドの 401 の `detail` も同じ文にする (docs/DESIGN.md の 3 の節)
 */
export const SIGN_IN_NEEDED =
  'このブラウザではまだ ML-Studio に入っていません。make serve を動かしたターミナルに出た「ML-Studio を開く」の URL を、このブラウザで開いてください。'

/**
 * 読めなかった応答に出す文を決める (401 の扱いをここだけで決めるため)
 *
 * @param response - ok でなかった応答
 * @param fallback - 401 以外のときの文
 * @returns 401 なら入り方の文, 違えば `fallback`
 */
export function failureText(response: Response, fallback: string): string {
  return response.status === 401 ? SIGN_IN_NEEDED : fallback
}
