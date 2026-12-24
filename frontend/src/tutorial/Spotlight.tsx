import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { openDialog } from './driver'
import {
  BUBBLE_WIDTH,
  RING_GAP,
  bubblePlace,
  expandedTop,
  sameBox,
  type Box,
  type BubblePlace,
} from './place'
import { trace } from './trace'
import { GUIDE_ATTRIBUTE, guideTiming, type Guide } from './useGuide'

/** 塗りの緑のボタン (次に押すもの) */
const PRIMARY =
  'rounded-md border border-[var(--primary-border,#1a7f37)] bg-[var(--primary-bg,#1f883d)] px-3 py-1 text-sm font-bold text-[var(--primary-text,#ffffff)] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'
/** 枠だけのボタン */
const PLAIN =
  'rounded-md border border-line px-3 py-1 text-sm hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/**
 * フェードアウトを終えた後, 吹き出しを移すのを待つ長さの上限 (ms). 移す先の要素がスクロールで動いている間と,
 * 吹き出しがまだ消えきっていない間に待つ
 */
const SETTLE_LIMIT = 1000
/** 吹き出しを移す先の要素が, この長さ (ms) 続けて動かなければ止まったとみなす */
const SETTLE_CALM = 100
/** 吹き出しの不透明度 (opacity) がこれ以下なら, 消えきったとみなす (移してよい) */
const GONE = 0.02

/**
 * 画面の案内の重ねと吹き出し (docs/DESIGN.md の 12 の節の「画面の案内」). 今光らせる要素のまわりを残して
 * 画面を暗くし, 横に吹き出しを出す. 吹き出しの文は 1 つずつ出し, 替えるときはフェードアウトしてから次の文を
 * フェードインする. 重ねは押せない (pointer-events: none) ので, 使う人は光らせた所も
 * 他の所も触れる. ダイアログが開いている間は, ダイアログの外の物を押せないので, 重ねと吹き出しを
 * 開いているダイアログの中に描く
 */
export function Spotlight({ guide }: { guide: Guide }) {
  const { active, phase, step, index, total, message, asking, waited, line, currentTarget } = guide
  // 描く先 (開いているダイアログか body)
  const [parent, setParent] = useState<HTMLElement | null>(null)
  // 光らせる枠 (光らせる要素が無いか, 画面から消えたか見えなくなったときは null)
  const [box, setBox] = useState<Box | null>(null)
  // 吹き出しを置く基準の枠. 光らせる要素が画面から消えたか見えなくなったときは, 前の枠のままにする (枠は消し,
  // 吹き出しは前の置き場所に残す. 光らせる所の無い置き場所 (画面の下の中ほど) へ跳ばないため). 光らせる所が
  // 無い手順では null
  const [anchor, setAnchor] = useState<Box | null>(null)
  // 枠と吹き出しを置いている要素 (光らせる所が無ければ null)
  const [lit, setLit] = useState<Element | null>(null)
  // 文ごとに光らせる所を決めた手順で, 同じ所を光らせたまま文が替わるときは, その所で測った一番高い吹き出しの
  // 高さで置き場所を決める (短い文と長い文が替わるたびに, 吹き出しが光らせる所の上と横を行き来して跳ばないため).
  // on は高さを測ったときに置いていた要素
  const [tallest, setTallest] = useState<{ on: Element | null; height: number }>({
    on: null,
    height: 0,
  })
  // 光らせる所を含むチュートリアルの欄の枠 (吹き出しを欄の左に置くため. 欄の外を光らせるときは null). 吹き出しを
  // 前の置き場所に残す間は, anchor と同じく前の枠のままにする
  const [panel, setPanel] = useState<Box | null>(null)
  // 案内をやめたら戻す (次に始めたときに, 前の回の置いた要素と吹き出しの高さで置き場所を決めないため)
  if (
    !active &&
    (lit !== null ||
      anchor !== null ||
      panel !== null ||
      tallest.on !== null ||
      tallest.height !== 0)
  ) {
    setLit(null)
    setAnchor(null)
    setPanel(null)
    setTallest({ on: null, height: 0 })
  }
  // 開いているダイアログの枠 (吹き出しを枠の外に置くため. 無ければ null)
  const [frame, setFrame] = useState<Box | null>(null)
  const scrolled = useRef<Element | null>(null)
  // 枠を光らせている要素と, 枠を動きで移す (transition) 時刻の終わり. 光らせる要素が替わったときだけ枠を
  // 動きで移し, 同じ要素がスクロールや描き直しで動いたときは, 遅れずに付いていく
  const ringOn = useRef<Element | null>(null)
  // 枠を光らせている要素が最後に見えていたときの, 手順の番号と phase (stranded と同じ形). その要素が消えたときに
  // 吹き出しを前の置き場所に残すのは, 今の手順と phase で見えていた要素だけにする (前の手順で光らせたまま隠れて
  // 画面に残った要素が, 次の手順で消えたとみなされ, その手順の間ずっと吹き出しが前の置き場所に残るのを防ぐため)
  const litStage = useRef<string | null>(null)
  const glideUntil = useRef(0)
  const [glide, setGlide] = useState(false)
  // 光らせる要素が替わったとき (次の手順で押す所へ移るとき, アプリが押す所を指したときなど) は, 吹き出しを
  // フェードアウトしてから新しい所へ移し, フェードインする. to は移る先の要素 (光らせる所が無くなるときは
  // null), until はフェードアウトを終える時刻, at は移る先の要素を前のフレームで読んだ位置, moved は移る先の
  // 要素が最後に動いた時刻. 移る先の要素がスクロールで動いている間は, SETTLE_CALM 続けて止まるまで移すのを
  // 待つ (動いている所に出すと, 置き場所が光らせる所の上から横へ替わるなどして, 出てくる途中の吹き出しが跳ぶ
  // ため). 吹き出しがまだ消えきっていないときも待つ. どちらも, フェードアウトを終えてから SETTLE_LIMIT まで.
  // 移し終えたら null に戻す (移した後に移る先が動いても, 吹き出しは消え直さずに付いて動く)
  const moving = useRef<{
    to: Element | null
    until: number
    at: { top: number; left: number } | null
    moved: number
  } | null>(null)
  // 吹き出しを描いている先 (ダイアログが開くか閉じて描く先が替わったときも, 吹き出しを消してから出すため)
  const drawnIn = useRef<HTMLElement | null>(null)
  // 光らせていた要素が画面から消えたか見えなくなり, 次に光らせる所がまだ無いか (その間は, 吹き出しを前の置き
  // 場所に残す. 光らせる所の無い置き場所 (画面の下の中ほど) へ移すと, 次に光らせる所へもう一度移るため).
  // 前の置き場所に残すのは同じ手順を流している間だけなので, 残し始めたときの手順の番号と phase を覚える
  const stranded = useRef<string | null>(null)
  const [hiding, setHiding] = useState(false)
  // 吹き出しの要素
  const bubble = useRef<HTMLDivElement>(null)
  // 案内を始めてから, 吹き出しを一度置いたか (始めた所では, フェードせずにすぐ置くため)
  const placed = useRef(false)
  // 手順を終えて「次へ」を待つ形に戻ったら, 「次へ」(最後の手順では「案内を閉じる」) に focus を移す
  // (キーボードでも続けて進めるように). 吹き出しを消して移している間は移さず, 出してから移す (見えない
  // 「次へ」に focus を置かないため). focusLater は, focus をまだ移していないかどうか
  const nextButton = useRef<HTMLButtonElement>(null)
  const focusLater = useRef(false)
  // focus を後で移すと決めたときに focus があった所. 吹き出しを出すまでの間に使う人が別の所へ focus を移していたら,
  // 「次へ」へ移さない (使う人が入れ始めた欄などから focus を取らないため)
  const focusFrom = useRef<Element | null>(null)
  // 文ごとに光らせる所を決めた手順 (画面を操作しない章) か. 手順を流している間は, アプリが押す所へスクロール
  // しない (押す所を指さない) ので, 光らせる所が替わったらここでスクロールする
  const byLine = step?.lineTargets !== undefined
  // 毎フレーム, 光らせる要素の位置と開いているダイアログを読み直す (段階の中の枠のスクロール, 折りたたみの開閉,
  // 遅れて届く値による段のずれを全て拾うため. 案内を出している間だけ動かす)
  useEffect(() => {
    if (!active) {
      placed.current = false
      moving.current = null
      drawnIn.current = null
      stranded.current = null
      return
    }
    let request = 0
    const tick = () => {
      const dialog = openDialog()
      const want = dialog ?? document.body
      setParent((now) => (now === want ? now : want))
      const target = currentTarget()
      // 待っている間 (文ごとに光らせる所を決めた手順は流している間も) に新しく光らせる要素は, 見える所まで
      // スクロールする. 画面の半分より高い要素 (付録の答えの一覧など) は頭を見せる (真ん中に合わせると, 画面に
      // 収まらない要素の頭が隠れるため). 動きを減らす設定のときは, 動きを付けずにスクロールする
      if (target !== null && target !== scrolled.current && (phase !== 'running' || byLine)) {
        scrolled.current = target
        const tall = target.getBoundingClientRect().height > window.innerHeight / 2
        target.scrollIntoView?.({
          block: tall ? 'start' : 'center',
          behavior: guideTiming().motion ? 'smooth' : 'auto',
        })
      }
      // ダイアログが開いている間は, ダイアログの外の要素を光らせない (暗い背景の下に隠れるため)
      let shown = target !== null && (dialog === null || dialog.contains(target)) ? target : null
      // 光らせる要素が替わったら, フェードアウトを終えるまでは前の要素に枠と吹き出しを残す (前に光らせる所が
      // 無かったときは, 吹き出しを前の置き場所 (画面の下の中ほど) に残す). 「次へ」を待つ間だけでなく, 手順を
      // 流している間 (アプリが押す所を指したとき, 文と一緒に光らせる所が替わったとき, 使う人を待つ所を光らせた
      // とき) も同じにする (前の文のままの吹き出しが, 見えたまま新しい所へ跳ばないようにするため. 文の
      // フェードアウトと同じ長さなので, 前の所で消えて新しい所で次の文と出る). 前の要素が画面から消えていても,
      // 前の置き場所でフェードアウトしてから移す. 前の要素が消えて次に光らせる所がまだ無い間は, 同じ手順を
      // 流している間だけ, 移さずに前の置き場所に残す. 光らせる所の無い文や手順に替わるとき (吹き出しを画面の
      // 真ん中か下の中ほどへ移すとき) と, ダイアログが開くか閉じて描く先が替わったときも, フェードしてから出す.
      // フェードの長さが 0 (動きを減らす設定, e2e) のときはすぐ移す. 案内を始めた所では, 前に置いた所が無いので
      // フェードせずにすぐ置く
      const from = ringOn.current
      const fade = guideTiming().fade
      // 最後の手順を終えたときも, 光らせる所が替われば消してから移す
      const movable =
        phase === 'ready' || ((phase === 'running' || phase === 'done') && placed.current)
      const redrawn = drawnIn.current !== null && drawnIn.current !== want
      drawnIn.current = want
      // 手順の番号と phase. 止めたときとエラーのときは, 流している間と同じとみなし, 前の置き場所に残したままにする
      // (止めた後は吹き出しを消してから移す動きをしないので, 残すのをやめると光らせる所の無い置き場所へ見えたまま跳ぶため)
      const stage = `${index}:${phase === 'paused' || phase === 'error' ? 'running' : phase}`
      // 吹き出しを消して移している間は記録しない (前の要素から既に移し始めている). 今の手順と phase で見えて
      // いなかった要素が消えても残さない (光らせる所が無くなったときと同じく, 消してから移す)
      if (
        shown === null &&
        from !== null &&
        moving.current === null &&
        litStage.current === stage
      ) {
        const last = from.getBoundingClientRect()
        if (!from.isConnected || last.width + last.height === 0) stranded.current = stage
      }
      // 手順か phase が替わったら, 前の置き場所に残すのをやめる. 光らせる所がまだ無ければ, 前の置き場所で
      // フェードアウトしてから光らせる所の無い置き場所へ移す (前に光らせた所は既に外してあり, 光らせる所が
      // 替わったと判定できないので, ここで移し始める). ダイアログが開くか閉じて描く先が替わったときもやめる
      // (描く先が替わると吹き出しを描き直すので, 前の置き場所には残せない. 前の要素の枠だけで置き直すと,
      // ダイアログの枠の外に置いていた所と違う所に出るため)
      if (stranded.current !== null && (stranded.current !== stage || redrawn)) {
        stranded.current = null
        if (movable && fade > 0 && shown === null && moving.current === null) {
          moving.current = { to: null, until: Date.now() + fade, at: null, moved: Date.now() }
          trace('balloon-move', { fade })
        }
      }
      if (!movable || fade === 0) moving.current = null
      else if (
        (shown !== from || redrawn) &&
        moving.current?.to !== shown &&
        !(stranded.current !== null && shown === null && !redrawn)
      ) {
        moving.current = { to: shown, until: Date.now() + fade, at: null, moved: Date.now() }
        trace('balloon-move', { fade })
      }
      const now = Date.now()
      if (moving.current !== null && moving.current.to !== null) {
        const at = moving.current.to.getBoundingClientRect()
        const last = moving.current.at
        if (last !== null && Math.abs(at.top - last.top) + Math.abs(at.left - last.left) > 1)
          moving.current.moved = now
        moving.current.at = { top: at.top, left: at.left }
      }
      // 吹き出しが消えきったか. 画面の描き直しが重いと, フェードアウトが始まるのが遅れ, フェードの長さが過ぎても
      // 吹き出しが半分見えていることがある. そのまま移すと, 半分見えた吹き出しが跳ぶため
      const gone =
        bubble.current === null || Number(getComputedStyle(bubble.current).opacity) <= GONE
      const held =
        moving.current !== null &&
        moving.current.to === shown &&
        (now < moving.current.until ||
          ((!gone || now - moving.current.moved < SETTLE_CALM) &&
            now < moving.current.until + SETTLE_LIMIT))
      // 移し終えたら, 移す動きを終える (移した後に移る先が動いても, 消え直さずに付いて動くため)
      if (!held && moving.current !== null && now >= moving.current.until) moving.current = null
      // 消している間は前の要素に残す. 前の要素が開いたダイアログの外にあれば, 枠は描かない
      if (held) shown = from !== null && (dialog === null || dialog.contains(from)) ? from : null
      setHiding((now) => (now === held ? now : held))
      if (focusLater.current && !held && nextButton.current !== null) {
        focusLater.current = false
        // focus があった所が画面から消えて body に戻ったときは, 使う人が移したのではないので移す
        const now = document.activeElement
        const from = focusFrom.current
        const kept =
          now === from ||
          ((now === null || now === document.body) && (from === null || !from.isConnected))
        if (kept) nextButton.current.focus()
      }
      const rect = shown?.getBoundingClientRect()
      const next =
        rect && rect.width + rect.height > 0
          ? { top: rect.top, left: rect.left, width: rect.width, height: rect.height }
          : null
      if (shown !== ringOn.current) {
        if (ringOn.current !== null && shown !== null) glideUntil.current = Date.now() + 250
        ringOn.current = shown
      }
      if (next !== null && !held) litStage.current = stage
      setGlide(Date.now() < glideUntil.current)
      setLit((now) => (now === shown ? now : shown))
      setBox((now) => {
        if (sameBox(now, next)) return now
        trace('ring', { box: next })
        return next
      })
      // 光らせる要素が画面から消えたか見えなくなったときと, 吹き出しを消している間は, 吹き出しを前の置き場所に
      // 残す
      if (!held && shown !== null) stranded.current = null
      setAnchor((now) => {
        const place = next ?? (shown === null && stranded.current === null && !held ? null : now)
        return sameBox(now, place) ? now : place
      })
      const edge = dialog?.getBoundingClientRect()
      const around = edge
        ? { top: edge.top, left: edge.left, width: edge.width, height: edge.height }
        : null
      setFrame((now) => (sameBox(now, around) ? now : around))
      // 欄の枠も, 吹き出しを置く基準の枠 (anchor) と同じく, 前の置き場所に残す間は前の枠のままにする (欄の中で
      // 光らせていた所が消えたときに, 吹き出しが欄に重ならないため)
      const side = next === null ? null : shown?.closest('#tutorial-panel')?.getBoundingClientRect()
      const beside = side
        ? { top: side.top, left: side.left, width: side.width, height: side.height }
        : null
      setPanel((now) => {
        const place =
          next !== null ? beside : shown === null && stranded.current === null && !held ? null : now
        return sameBox(now, place) ? now : place
      })
      placed.current = true
      request = window.requestAnimationFrame(tick)
    }
    tick()
    return () => window.cancelAnimationFrame(request)
  }, [active, currentTarget, phase, index, byLine])
  // 描く先ごとに 1 つの入れ物を作って足す (ダイアログが閉じると入れ物も一緒に外れる). 案内をやめたら
  // 入れ物を外す (ダイアログや body に空の入れ物を残さないため)
  const host = useMemo(() => {
    if (!active || parent === null) return null
    const element = document.createElement('div')
    element.setAttribute(GUIDE_ATTRIBUTE, '')
    return element
  }, [active, parent])
  useLayoutEffect(() => {
    if (parent === null || host === null) return
    parent.append(host)
    return () => host.remove()
  }, [parent, host])
  const [height, setHeight] = useState(180)
  // 畳んだ吹き出しを使う人が開いたか (手順が替わると畳んだ形に戻す)
  const [expanded, setExpanded] = useState(false)
  const [expandedFor, setExpandedFor] = useState(index)
  if (expandedFor !== index) {
    setExpandedFor(index)
    setExpanded(false)
  }
  const planned = byLine && tallest.on === lit ? Math.max(tallest.height, height) : height
  const view = { width: window.innerWidth, height: window.innerHeight }
  // 吹き出しをフェードアウトしてから移す間は, フェードアウトを始めた時の置き場所から動かさない (前の要素が
  // スクロールで動くと, 置き場所が光らせる所の横から上へ替わるなどして, 消える途中の吹き出しが跳ぶため)
  const placeNow = bubblePlace(anchor, planned, view, frame, step?.centered === true, panel)
  const [kept, setKept] = useState<BubblePlace | null>(null)
  if (hiding && kept === null) setKept(placeNow)
  if (!hiding && kept !== null) setKept(null)
  const place = hiding && kept !== null ? kept : placeNow
  // 止まったとき, 失敗したとき, 最後の手順を終えたときは畳まない (理由の文を読み, 吹き出しのボタンを押す
  // 場面のため)
  const mustOpen = phase === 'paused' || phase === 'error' || phase === 'done'
  const opened = expanded || mustOpen
  const folded = place.compact && !opened
  const wasRunning = useRef(false)
  useEffect(() => {
    // focus は毎フレームの処理で, 吹き出しを出しているときに移す
    if ((phase === 'ready' || phase === 'done') && wasRunning.current) {
      focusLater.current = true
      focusFrom.current = document.activeElement
    }
    if (phase !== 'ready' && phase !== 'done') focusLater.current = false
    wasRunning.current = phase === 'running'
  }, [phase, index])
  // 使う人がする所を待っている間 (ファイルを選ぶ, 使う人が決める確認)
  const waiting = phase === 'running' && asking !== null
  // 待ち終えた後は, 次の文を出すまで最後の待つ文を出しておく (待つ前の文へ戻さない)
  const text =
    phase === 'paused'
      ? '画面を触ったので、入れるのを止めました。続きを任せるか、自分で進めるかを選んでください。'
      : phase === 'error'
        ? (message ?? '画面が案内の想定と違い、続けられませんでした。')
        : waiting
          ? asking
          : phase === 'running' && waited !== null
            ? waited
            : (step?.lines[line] ?? '')
  // 出している文. 文が替わったら, 前の文をフェードアウトしてから次の文に替えてフェードインする
  // (フェードの長さが 0 のときは, すぐに替える)
  const fade = guideTiming().fade
  const [faded, setFaded] = useState(text)
  useEffect(() => {
    if (text === faded) return
    const timer = window.setTimeout(() => setFaded(text), fade)
    return () => window.clearTimeout(timer)
  }, [text, faded, fade])
  const shown = fade === 0 ? text : faded
  const visible = shown === text
  // 吹き出しの高さを測り直す (文とボタンが替わると高さが変わり, 上に置くときの位置が変わるため). 文は
  // フェードアウトを終えてから替わるので, 出している文 (shown) が替わったときも測る (文の番号が替わった時点では
  // 前の文の高さのままで, 次の文が長いと吹き出しが下へ伸びて光らせる所に重なるため).
  // 畳んだ形の高さは測らない (開いた高さで, 枠の外に入るかを決めるため)
  useLayoutEffect(() => {
    const measured = bubble.current?.offsetHeight
    if (!measured || folded) return
    setHeight(measured)
    setTallest((now) =>
      now.on !== lit
        ? { on: lit, height: measured }
        : measured > now.height
          ? { on: lit, height: measured }
          : now,
    )
  }, [phase, index, message, asking, host, folded, line, shown, lit])
  // 文が見え始めた時刻と消え始めた時刻を, e2e で本当の速さの動きを測るときの記録に残す. 見え始めた時刻は
  // 案内にも伝える (文を出しておく時間を, 見え始めてから測るため)
  const { onShown } = guide
  // 案内に伝えた, 見せている文と見せ始めた時刻. hidden は, その文のまま吹き出しを消して移し始めた時刻 (消して
  // いなければ null). logged は, 消え始めたことを記録に残した文 (同じ文の消え始めを 2 度残さないため)
  const seen = useRef<{ text: string; at: number; hidden: number | null; logged: string | null }>({
    text: '',
    at: 0,
    hidden: null,
    logged: null,
  })
  // 吹き出しを消して移している間に替わった文は, 吹き出しを出したときから測る. 文を出している途中で吹き出しを
  // 消して移したときは, 消していた間を足す (どちらも, 文を出しておく時間を, 読める時間で守るため. 出し直す
  // たびに測り直すと, 文が操作より遅れるため)
  useEffect(() => {
    // 案内をやめたら戻す (次に始めたときに, 前の回の文と時刻を使わないため)
    if (!active) seen.current = { text: '', at: 0, hidden: null, logged: null }
    if (!active || shown === '') return
    const now = Date.now()
    const last = seen.current
    if (!visible) {
      if (last.logged !== shown) trace('fading', { text: shown })
      seen.current = { text: '', at: 0, hidden: null, logged: shown }
    } else if (hiding) {
      if (last.text === shown && last.hidden === null) last.hidden = now
    } else if (last.text !== shown) {
      trace('shown', { text: shown })
      seen.current = { text: shown, at: now, hidden: null, logged: null }
      onShown(shown, now)
    } else if (last.hidden !== null) {
      last.at += now - last.hidden
      last.hidden = null
      onShown(shown, last.at)
    }
  }, [active, shown, visible, hiding, onShown])
  if (!active || step === null || host === null) return null
  const top = place.compact && opened ? expandedTop(place, height, view) : place.top
  // 最後の手順を終えたら, 「次へ」を出さずに文と「案内を閉じる」だけを出す
  const closing = phase === 'done'
  const fadeStyle = { opacity: visible ? 1 : 0, transition: `opacity ${fade}ms ease-in-out` }
  // 吹き出しを次に押す所の近くへ移す間は, 吹き出しごとフェードアウトし, 移した所でフェードインする
  // (消している間は, 見えない吹き出しが押されないようにする)
  const moveStyle = {
    opacity: hiding ? 0 : 1,
    transition: `opacity ${fade}ms ease-in-out`,
    pointerEvents: hiding ? ('none' as const) : undefined,
  }
  const showNext = !closing && !waiting && (phase === 'ready' || phase === 'running')
  const nextControl = (
    <button
      ref={nextButton}
      type="button"
      onClick={guide.next}
      disabled={phase === 'running'}
      className={PRIMARY}
    >
      次へ
    </button>
  )
  // 畳んだ吹き出しを開く, 開いた吹き出しを畳むボタン (畳んで置く所でだけ出す. 畳まない場面では出さない)
  const fold = place.compact && !mustOpen && (
    <button
      type="button"
      aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}
      className={`shrink-0 ${PLAIN}`}
    >
      {expanded ? '畳む' : '文を読む'}
    </button>
  )
  return createPortal(
    <>
      {box !== null && (
        <div
          aria-hidden
          data-testid="tutorial-spotlight"
          className={`pointer-events-none fixed z-[60] rounded-lg outline-3 outline-[#f59e0b] ${glide ? 'transition-all duration-200 motion-reduce:transition-none' : ''}`}
          style={{
            top: box.top - RING_GAP,
            left: box.left - RING_GAP,
            width: box.width + RING_GAP * 2,
            height: box.height + RING_GAP * 2,
            boxShadow: '0 0 0 9999px rgba(15, 23, 42, 0.45)',
          }}
        />
      )}
      {folded ? (
        <div
          ref={bubble}
          role="region"
          aria-label="画面の案内"
          data-compact=""
          className="fixed z-[61] flex items-center gap-2 rounded-lg border border-line bg-surface px-2 py-1.5 text-ink shadow-xl"
          style={{
            top,
            left: place.left,
            width: Math.min(BUBBLE_WIDTH, view.width - 24),
            ...moveStyle,
          }}
        >
          <span className="shrink-0 text-xs text-ink-2">
            <span className="font-bold text-accent-text">案内</span> {index + 1} / {total}
          </span>
          <p
            aria-live="polite"
            className="min-w-0 flex-1 truncate text-xs"
            title={shown}
            style={fadeStyle}
          >
            {shown}
          </p>
          {fold}
          {showNext && nextControl}
        </div>
      ) : (
        <div
          ref={bubble}
          role="region"
          aria-label="画面の案内"
          className="fixed z-[61] flex flex-col gap-2 rounded-lg border border-line bg-surface p-3 text-ink shadow-xl"
          style={{
            top,
            left: place.left,
            width: Math.min(BUBBLE_WIDTH, view.width - 24),
            ...moveStyle,
          }}
        >
          <div className="flex items-center gap-2 text-xs text-ink-2">
            <span className="font-bold text-accent-text">画面の案内</span>
            <span>
              {index + 1} / {total}
            </span>
            {fold && <span className="ml-auto">{fold}</span>}
          </div>
          <p aria-live="polite" className="text-base font-medium" style={fadeStyle}>
            {shown}
          </p>
          {/* 画面を操作しない章 (byLine) はアプリが操作しないので, 触っても止まらない. 注意を出さない */}
          {phase === 'running' && !waiting && !byLine && (
            <p role="status" className="text-xs text-ink-2">
              アプリが操作している間に触ると止まります。
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {showNext && (
              <>
                {nextControl}
                <button type="button" onClick={guide.stop} className={`ml-auto ${PLAIN}`}>
                  案内をやめる
                </button>
              </>
            )}
            {waiting && (
              <button type="button" onClick={guide.stop} className={`ml-auto ${PLAIN}`}>
                案内をやめる
              </button>
            )}
            {phase === 'paused' && (
              <>
                <button type="button" onClick={guide.resume} className={PRIMARY}>
                  続きを任せる
                </button>
                <button type="button" onClick={guide.stop} className={PLAIN}>
                  自分で進める
                </button>
              </>
            )}
            {phase === 'error' && (
              <>
                <button type="button" onClick={guide.resume} className={PRIMARY}>
                  もう一度試す
                </button>
                <button type="button" onClick={guide.stop} className={`ml-auto ${PLAIN}`}>
                  案内をやめる
                </button>
              </>
            )}
            {closing && (
              <button ref={nextButton} type="button" onClick={guide.stop} className={PLAIN}>
                案内を閉じる
              </button>
            )}
          </div>
        </div>
      )}
    </>,
    host,
  )
}
