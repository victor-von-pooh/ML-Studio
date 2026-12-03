/** 見本のデータを作って場所を返す ML-Studio の経路 (docs/DESIGN.md 9 の節の R21) */
export const SAMPLES_URL = '/api/samples'

/** 応答のエラーメッセージ (FastAPI の `detail`. 文字でなければ null) */
async function detailOf(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json()
    if (!body || typeof body !== 'object') return null
    const { detail } = body as { detail?: unknown }
    return typeof detail === 'string' && detail.trim() !== '' ? detail : null
  } catch {
    return null
  }
}

/**
 * 見本に当てる手元のデータを ML-Studio に作らせ, 場所を返す (問題の設定の段階の `prepareSampleData`)
 *
 * どの見本にどのデータを当てるかは ML-Studio のバックエンドが持つ. 当てるデータが無い見本は null.
 * 作れないとき (保存場所に利用者の物がある, 書けない, 通信の失敗) は, 利用者に出せる理由の文を
 * 持つ Error で reject する
 *
 * @param exampleId - 見本の名前 (ML-Quest の EXAMPLES の鍵)
 * @returns 見本のデータの絶対の場所か null
 */
export async function prepareSampleData(exampleId: string): Promise<string | null> {
  let response: Response
  try {
    response = await fetch(SAMPLES_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ example: exampleId }),
    })
  } catch {
    throw new Error('見本のデータを用意できませんでした. ML-Studio が動いているか確認してください')
  }
  if (!response.ok) {
    const detail = await detailOf(response)
    throw new Error(
      detail ??
        `見本のデータを用意できませんでした (${response.status}). ML-Studio を起動した端末の出力を確認してください`,
    )
  }
  const body: unknown = await response.json().catch(() => null)
  if (!body || typeof body !== 'object' || !('path' in body))
    throw new Error('見本のデータの場所を読めませんでした. ML-Studio を起動し直してください')
  const { path } = body as { path: unknown }
  if (path === null) return null
  if (typeof path !== 'string' || path === '')
    throw new Error('見本のデータの場所を読めませんでした. ML-Studio を起動し直してください')
  return path
}
