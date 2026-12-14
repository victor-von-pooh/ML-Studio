import studioIcon from '../../docs/brand/icon-studio.svg?raw'
import favicon from '../public/favicon.svg?raw'

describe('ロゴ', () => {
  it('タブのアイコンは docs/brand のアイコンを形を変えずに写したもの', () => {
    // 正は docs/brand に置き, 画面は写して使う (docs/DESIGN.md の 13 の節)
    expect(favicon).toBe(studioIcon)
  })
})
