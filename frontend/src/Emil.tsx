// マスコットのエミル (docs/DESIGN.md の「画面」). 絵の正は docs/brand/mascot/ にあり, 形を変えずに読む
import fruitUrl from '../../docs/brand/mascot/emil-fruit.svg'
import lookUpUrl from '../../docs/brand/mascot/emil-look-up.svg'
import pointStillUrl from '../../docs/brand/mascot/emil-point-still.svg'
import pointSvg from '../../docs/brand/mascot/emil-point.svg?raw'
import sleepUrl from '../../docs/brand/mascot/emil-sleep.svg'
import tiltUrl from '../../docs/brand/mascot/emil-tilt.svg'
import { useMemo } from 'react'

/** エミルの姿勢 (`point` だけが動く) */
export type EmilPose = 'point' | 'point-still' | 'sleep' | 'fruit' | 'tilt' | 'look-up'

const STILL_URLS: Record<Exclude<EmilPose, 'point'>, string> = {
  'point-still': pointStillUrl,
  sleep: sleepUrl,
  fruit: fruitUrl,
  tilt: tiltUrl,
  'look-up': lookUpUrl,
}

/**
 * 動く絵の URL. 動かし直すたびに, 動かした回数を埋め込んだ別のデータ URL にする (同じ URL の `<img>` は
 * 前の動きの時刻を引き継ぐことがあるため)
 */
function pointUrl(play: number): string {
  const svg = pointSvg.replace('</svg>', `<!-- ${play} --></svg>`)
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

/**
 * エミルの絵. 飾りなので読み上げから外す (意味は横の文とボタンが伝える). `point` は `play` が替わるたびに
 * 置き直し, 首を 3 回伸ばす
 */
export function Emil({
  pose,
  play = 0,
  className,
}: {
  pose: EmilPose
  /** `point` を動かした回数 (替えると動かし直す) */
  play?: number
  className?: string
}) {
  // 動く絵の URL は回数ごとに 1 回だけ作る (再描画のたびに 3KB を符号化しないため)
  const moving = useMemo(() => pointUrl(play), [play])
  const src = pose === 'point' ? moving : STILL_URLS[pose]
  return (
    <img
      key={pose === 'point' ? `point-${play}` : pose}
      src={src}
      alt=""
      aria-hidden
      draggable={false}
      data-testid="emil"
      data-pose={pose}
      data-play={pose === 'point' ? play : undefined}
      className={`pointer-events-none shrink-0 select-none ${className ?? ''}`}
    />
  )
}
