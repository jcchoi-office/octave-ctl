import { useEffect, useRef, useState } from 'react'
import type { Config, Format, Track } from '../api'
import { ApiError, downloadUrl, getTrack, previewUrl, renderStatus, requestRender, sourcePreviewUrl } from '../api'
import { clock, describeKey, keyLabel } from '../format'

interface Props {
  track: Track
  config: Config | null
  onChanged: () => void // a new key was made: the list should refresh
  onGone: () => void // the audio is no longer on the server
}

// Wait this long after the last key press before asking the server (PRD F3).
const KEY_SETTLE_MS = 700
const POLL_MS = 1000
const QUALITY_WARNING_ABOVE = 12

const FORMAT_TEXT: Record<Format, string> = {
  mp3: 'MP3 (320kbps)',
  wav: 'WAV (무손실)',
  flac: 'FLAC (무손실 압축)',
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export function Player({ track, config, onChanged, onGone }: Props) {
  const audio = useRef<HTMLAudioElement>(null)
  // wantedKey: what the number shows. loadedKey: the key whose audio is actually loaded.
  const [wantedKey, setWantedKey] = useState(0)
  const [loadedKey, setLoadedKey] = useState(0)
  const [listening, setListening] = useState<'mr' | 'source'>('mr')
  const [problem, setProblem] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [length, setLength] = useState(track.duration_sec)
  const [format, setFormat] = useState<Format>('mp3')
  const [playProblem, setPlayProblem] = useState<string | null>(null)

  // Position and play state to restore after the audio source changes.
  const resume = useRef<{ time: number; play: boolean } | null>(null)
  const latest = useRef(0)

  const keyMin = config?.key_min ?? -36
  const keyMax = config?.key_max ?? 36
  const src = listening === 'source' ? sourcePreviewUrl(track.id) : previewUrl(track.id, loadedKey)

  function rememberPosition() {
    const el = audio.current
    if (el) resume.current = { time: el.currentTime, play: !el.paused }
  }

  function changeKey(next: number) {
    const clamped = Math.max(keyMin, Math.min(keyMax, next))
    if (clamped === wantedKey) return
    if (listening === 'source') {
      rememberPosition()
      setListening('mr')
    }
    setProblem(null)
    setWantedKey(clamped)
  }

  // Ask the server for the wanted key once the presses have settled, then switch to it.
  useEffect(() => {
    const mine = ++latest.current
    const current = () => latest.current === mine
    if (wantedKey === loadedKey) return
    const timer = setTimeout(async () => {
      try {
        let render = await requestRender(track.id, wantedKey)
        while (render.status !== 'ready') {
          if (!current()) return
          if (render.status === 'failed') throw new ApiError(500, 'render_failed', render.error ?? '키 변환에 실패했습니다.')
          await sleep(POLL_MS)
          if (!current()) return
          render = await renderStatus(track.id, wantedKey)
        }
        if (!current()) return
        rememberPosition()
        setLoadedKey(wantedKey)
        onChanged()
      } catch (e) {
        if (!current()) return
        if (e instanceof ApiError && e.status === 404) onGone()
        else setProblem(e instanceof ApiError ? e.message : '키 변환에 실패했습니다.')
      }
    }, KEY_SETTLE_MS)
    return () => clearTimeout(timer)
    // onChanged / onGone are stable enough; re-running on them would restart the request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantedKey, loadedKey, attempt, track.id])

  // The audio element failed. Find out whether the track was deleted, or the browser
  // simply could not play it, and say which.
  async function audioFailed() {
    setPlaying(false)
    try {
      await getTrack(track.id)
      setPlayProblem('이 브라우저에서 소리를 재생하지 못했습니다. 내려받기는 그대로 할 수 있습니다.')
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) onGone()
      else setPlayProblem('소리를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.')
    }
  }

  function toggleSource() {
    rememberPosition()
    setListening(listening === 'mr' ? 'source' : 'mr')
  }

  function togglePlay() {
    const el = audio.current
    if (!el) return
    if (el.paused) void el.play().catch(() => {})
    else el.pause()
  }

  const canCompare = loadedKey === 0 && wantedKey === 0
  const pendingKey = wantedKey !== loadedKey
  const making = pendingKey && problem === null
  const madeKeys = track.renders.filter((r) => r.status === 'ready').map((r) => r.semitones)
  const keyButton =
    'rounded-lg px-2 py-2 text-sm font-medium whitespace-nowrap sm:px-3 ring-1 ring-inset ring-stone-300 hover:bg-stone-100 disabled:opacity-40 disabled:hover:bg-transparent dark:ring-stone-700 dark:hover:bg-stone-800'

  return (
    <section aria-label="미리듣기와 내려받기" className="space-y-5 rounded-xl bg-white p-4 ring-1 sm:p-5 ring-stone-200 dark:bg-stone-950 dark:ring-stone-800">
      <h2 className="truncate text-lg font-semibold">{track.name}</h2>

      <audio
        ref={audio}
        src={src}
        preload="metadata"
        onLoadedMetadata={(e) => {
          const el = e.currentTarget
          if (Number.isFinite(el.duration)) setLength(el.duration)
          const back = resume.current
          resume.current = null
          if (back) {
            el.currentTime = Math.min(back.time, Number.isFinite(el.duration) ? el.duration : back.time)
            if (back.play) void el.play().catch(() => {})
          }
        }}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
        onPlay={() => {
          setPlaying(true)
          setPlayProblem(null)
        }}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onError={() => void audioFailed()}
      />

      {/* transport */}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={togglePlay}
          aria-label={playing ? '일시정지' : '재생'}
          className="grid size-11 shrink-0 place-items-center rounded-full bg-emerald-600 text-white hover:bg-emerald-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600"
        >
          {playing ? (
            <svg viewBox="0 0 24 24" className="size-5" fill="currentColor" aria-hidden="true">
              <rect x="6" y="5" width="4" height="14" rx="1" />
              <rect x="14" y="5" width="4" height="14" rx="1" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" className="size-5" fill="currentColor" aria-hidden="true">
              <path d="M8 5.14v13.72a1 1 0 0 0 1.52.86l11-6.86a1 1 0 0 0 0-1.72l-11-6.86A1 1 0 0 0 8 5.14Z" />
            </svg>
          )}
        </button>
        <input
          type="range"
          aria-label="재생 위치"
          min={0}
          max={length || 0}
          step={0.1}
          value={Math.min(time, length || 0)}
          onChange={(e) => {
            const t = Number(e.target.value)
            setTime(t)
            if (audio.current) audio.current.currentTime = t
          }}
          className="h-2 min-w-32 flex-1 cursor-pointer accent-emerald-600"
        />
        <span className="text-sm tabular-nums text-stone-500">
          {clock(time)} / {clock(length)}
        </span>
        <div className="flex overflow-hidden rounded-lg text-sm ring-1 ring-inset ring-stone-300 dark:ring-stone-700" role="group" aria-label="비교 듣기">
          {(['source', 'mr'] as const).map((which) => (
            <button
              key={which}
              type="button"
              aria-pressed={listening === which}
              disabled={which === 'source' && !canCompare}
              title={which === 'source' && !canCompare ? '원곡 비교는 원래 키에서만 할 수 있습니다' : undefined}
              onClick={() => listening !== which && toggleSource()}
              className={`px-3 py-1.5 disabled:opacity-40 ${
                listening === which ? 'bg-stone-900 text-white dark:bg-stone-100 dark:text-stone-900' : 'hover:bg-stone-100 dark:hover:bg-stone-800'
              }`}
            >
              {which === 'source' ? '원곡' : 'MR'}
            </button>
          ))}
        </div>
      </div>

      {playProblem && (
        <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 dark:bg-red-950/50 dark:text-red-200">
          {playProblem}
        </p>
      )}

      {/* key */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="text-sm text-stone-500">키</span>
          <div className="flex items-center gap-1.5 sm:gap-2">
          <button type="button" className={keyButton} disabled={wantedKey - 2 < keyMin} onClick={() => changeKey(wantedKey - 2)}>
            −한음
          </button>
          <button type="button" className={keyButton} disabled={wantedKey - 1 < keyMin} onClick={() => changeKey(wantedKey - 1)}>
            −반음
          </button>
          <output aria-label="현재 키 변경량" className="w-16 text-center sm:w-28">
            <span className="block text-2xl font-semibold tabular-nums">{keyLabel(wantedKey)}</span>
            <span className="block text-xs text-stone-500">{describeKey(wantedKey)}</span>
          </output>
          <button type="button" className={keyButton} disabled={wantedKey + 1 > keyMax} onClick={() => changeKey(wantedKey + 1)}>
            +반음
          </button>
          <button type="button" className={keyButton} disabled={wantedKey + 2 > keyMax} onClick={() => changeKey(wantedKey + 2)}>
            +한음
          </button>
          </div>
          <button type="button" className={keyButton} disabled={wantedKey === 0} onClick={() => changeKey(0)}>
            원래 키
          </button>
        </div>

        <div className="min-h-5 text-sm" aria-live="polite">
          {making && (
            <span className="text-emerald-700 dark:text-emerald-400">
              {keyLabel(wantedKey)} 키를 만드는 중입니다… 끝나면 듣던 위치에서 이어서 재생합니다.
              {` 지금 들리는 소리는 ${keyLabel(loadedKey)} 키입니다.`}
            </span>
          )}
          {problem && (
            <span role="alert" className="text-red-700 dark:text-red-400">
              {problem}{' '}
              <button
                type="button"
                className="underline"
                onClick={() => {
                  setProblem(null)
                  setAttempt(attempt + 1)
                }}
              >
                다시 시도
              </button>
            </span>
          )}
        </div>

        {Math.abs(wantedKey) > QUALITY_WARNING_ABOVE && (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950/50 dark:text-amber-200">
            1옥타브를 넘게 바꾸면 음질이 많이 변합니다.
          </p>
        )}

        {madeKeys.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-stone-500">만들어 둔 키</span>
            {[0, ...madeKeys].sort((a, b) => a - b).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => changeKey(k)}
                aria-pressed={k === wantedKey}
                className={`rounded-full px-2.5 py-1 tabular-nums ring-1 ring-inset ${
                  k === wantedKey
                    ? 'bg-stone-900 text-white ring-stone-900 dark:bg-stone-100 dark:text-stone-900'
                    : 'ring-stone-300 hover:bg-stone-100 dark:ring-stone-700 dark:hover:bg-stone-800'
                }`}
              >
                {keyLabel(k)}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* download */}
      <div className="flex flex-wrap items-center gap-3 border-t border-stone-200 pt-4 dark:border-stone-800">
        <label className="flex items-center gap-2 text-sm">
          <span className="text-stone-500">형식</span>
          <select
            value={format}
            onChange={(e) => setFormat(e.target.value as Format)}
            className="rounded-lg bg-transparent px-2 py-1.5 ring-1 ring-inset ring-stone-300 dark:bg-stone-950 dark:ring-stone-700"
          >
            {(config?.formats ?? (['mp3', 'wav', 'flac'] as const)).map((f) => (
              <option key={f} value={f}>
                {FORMAT_TEXT[f]}
              </option>
            ))}
          </select>
        </label>
        {pendingKey ? (
          <span className="rounded-lg bg-stone-200 px-4 py-2 text-sm font-medium text-stone-500 dark:bg-stone-800">
            키를 만든 뒤 내려받을 수 있습니다
          </span>
        ) : (
          <a
            href={downloadUrl(track.id, loadedKey, format)}
            download
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600"
          >
            {loadedKey === 0 ? 'MR 내려받기' : `${keyLabel(loadedKey)} 키 MR 내려받기`}
          </a>
        )}
      </div>
    </section>
  )
}
