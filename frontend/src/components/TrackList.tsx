import type { Track } from '../api'
import { clock, expiryLabel } from '../format'

interface Props {
  tracks: Track[]
  openId: string | null
  checked: Set<string>
  busyIds: Set<string>
  onOpen: (id: string) => void
  onCheck: (id: string, on: boolean) => void
  onCheckAll: (on: boolean) => void
  onCancel: (id: string) => void
  onRetry: (id: string) => void
  onDelete: (ids: string[]) => void
}

function StatusCell({ track }: { track: Track }) {
  switch (track.status) {
    case 'queued':
      return (
        <span className="text-stone-500">
          대기 중{track.queue_position ? ` (${track.queue_position}번째)` : ''}
        </span>
      )
    case 'separating': {
      const pct = Math.round(track.progress * 100)
      return (
        <span className="flex items-center gap-2" role="status">
          <span className="h-1.5 w-20 overflow-hidden rounded-full bg-stone-200 dark:bg-stone-800">
            <span className="block h-full bg-emerald-600 transition-[width]" style={{ width: `${pct}%` }} />
          </span>
          <span className="tabular-nums">분리 중 {pct}%</span>
        </span>
      )
    }
    case 'ready':
      return <span className="text-emerald-700 dark:text-emerald-400">완료</span>
    case 'failed':
      return (
        <span className="text-red-700 dark:text-red-400" title={track.error ?? undefined}>
          실패
        </span>
      )
    case 'canceled':
      return <span className="text-stone-500">취소됨</span>
  }
}

const smallButton =
  'rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-inset ring-stone-300 hover:bg-stone-100 disabled:opacity-50 dark:ring-stone-700 dark:hover:bg-stone-800'

export function TrackList(props: Props) {
  const { tracks, openId, checked, busyIds } = props
  const allChecked = tracks.length > 0 && tracks.every((t) => checked.has(t.id))

  if (tracks.length === 0) {
    return (
      <section aria-label="내 곡 목록">
        <h2 className="text-sm font-semibold text-stone-500">내 곡 목록</h2>
        <p className="mt-3 rounded-xl bg-stone-100 px-4 py-8 text-center text-sm text-stone-500 dark:bg-stone-900">
          아직 올린 곡이 없습니다. 위에서 노래 파일을 올려 보세요.
        </p>
      </section>
    )
  }

  return (
    <section aria-label="내 곡 목록">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-stone-500">내 곡 목록 ({tracks.length})</h2>
        <div className="flex items-center gap-3 text-sm">
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              className="size-4 accent-emerald-600"
              checked={allChecked}
              onChange={(e) => props.onCheckAll(e.target.checked)}
            />
            전체 선택
          </label>
          <button
            type="button"
            disabled={checked.size === 0}
            onClick={() => props.onDelete([...checked])}
            className="rounded-md bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700 disabled:bg-stone-300 disabled:text-stone-500 dark:disabled:bg-stone-800"
          >
            선택한 곡 삭제{checked.size ? ` (${checked.size})` : ''}
          </button>
        </div>
      </div>

      <ul className="mt-3 divide-y divide-stone-200 overflow-hidden rounded-xl ring-1 ring-stone-200 dark:divide-stone-800 dark:ring-stone-800">
        {tracks.map((t) => {
          const open = t.id === openId
          const busy = busyIds.has(t.id)
          return (
            <li
              key={t.id}
              className={`flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-3 ${
                open ? 'bg-emerald-50 dark:bg-emerald-950/30' : 'bg-white dark:bg-stone-950'
              }`}
            >
              <input
                type="checkbox"
                aria-label={`${t.name} 선택`}
                className="size-4 accent-emerald-600"
                checked={checked.has(t.id)}
                onChange={(e) => props.onCheck(t.id, e.target.checked)}
              />
              <button
                type="button"
                disabled={t.status !== 'ready'}
                onClick={() => props.onOpen(t.id)}
                aria-current={open ? 'true' : undefined}
                className="min-w-0 flex-1 basis-40 text-left disabled:cursor-default"
              >
                <span className={`block truncate font-medium ${t.status === 'ready' ? 'hover:underline' : ''}`}>
                  {t.name}
                </span>
                <span className="block text-xs text-stone-500">
                  {clock(t.duration_sec)} · {t.quality === 'best' ? '최고 품질' : '기본 품질'} ·{' '}
                  {expiryLabel(t.expires_at)}
                </span>
                {t.status === 'failed' && t.error && (
                  <span className="mt-0.5 block text-xs text-red-700 dark:text-red-400">{t.error}</span>
                )}
              </button>
              <span className="text-sm">
                <StatusCell track={t} />
              </span>
              <span className="ml-auto flex gap-1.5">
                {(t.status === 'queued' || t.status === 'separating') && (
                  <button type="button" disabled={busy} className={smallButton} onClick={() => props.onCancel(t.id)}>
                    취소
                  </button>
                )}
                {(t.status === 'failed' || t.status === 'canceled') && (
                  <button type="button" disabled={busy} className={smallButton} onClick={() => props.onRetry(t.id)}>
                    다시 시도
                  </button>
                )}
                {t.status === 'ready' && !open && (
                  <button type="button" className={smallButton} onClick={() => props.onOpen(t.id)}>
                    듣기
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  className={`${smallButton} text-red-700 dark:text-red-400`}
                  onClick={() => props.onDelete([t.id])}
                >
                  삭제
                </button>
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
