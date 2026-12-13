import { useCallback, useEffect, useState } from 'react'
import type { Config, Track } from './api'
import { ApiError, cancelTrack, deleteTrack, deleteTracks, getConfig, listTracks, retryTrack } from './api'
import { ConfirmDialog } from './components/ConfirmDialog'
import { Player } from './components/Player'
import { TrackList } from './components/TrackList'
import { Uploader } from './components/Uploader'

// Ask often while something is being worked on, rarely when everything is at rest.
const POLL_BUSY_MS = 1000
const POLL_IDLE_MS = 15000

function isBusy(tracks: Track[]): boolean {
  return tracks.some(
    (t) =>
      t.status === 'queued' ||
      t.status === 'separating' ||
      t.renders.some((r) => r.status === 'queued' || r.status === 'rendering'),
  )
}

export default function App() {
  const [config, setConfig] = useState<Config | null>(null)
  const [tracks, setTracks] = useState<Track[] | null>(null)
  const [offline, setOffline] = useState(false)
  const [openId, setOpenId] = useState<string | null>(null)
  const [checked, setChecked] = useState<Set<string>>(new Set())
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set())
  const [toDelete, setToDelete] = useState<string[] | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  // Bumping this restarts the polling loop right away (used after every action).
  const [kick, setKick] = useState(0)
  const refresh = useCallback(() => setKick((k) => k + 1), [])

  useEffect(() => {
    getConfig().then(setConfig).catch(() => {})
  }, [])

  useEffect(() => {
    let alive = true
    let timer: number | undefined
    async function tick() {
      let next = POLL_IDLE_MS
      try {
        const list = await listTracks()
        if (!alive) return
        setTracks(list)
        setOffline(false)
        if (isBusy(list)) next = POLL_BUSY_MS
      } catch {
        if (!alive) return
        setOffline(true)
        next = 3000
      }
      timer = window.setTimeout(() => void tick(), next)
    }
    void tick()
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [kick])

  async function act(id: string, action: (id: string) => Promise<unknown>) {
    setBusyIds((s) => new Set(s).add(id))
    setNotice(null)
    try {
      await action(id)
    } catch (e) {
      setNotice(e instanceof ApiError ? e.message : '요청을 처리하지 못했습니다.')
    }
    setBusyIds((s) => {
      const next = new Set(s)
      next.delete(id)
      return next
    })
    refresh()
  }

  async function confirmDelete() {
    if (!toDelete) return
    setDeleting(true)
    setNotice(null)
    try {
      if (toDelete.length === 1) await deleteTrack(toDelete[0])
      else await deleteTracks(toDelete)
      if (openId && toDelete.includes(openId)) setOpenId(null)
      setChecked((s) => new Set([...s].filter((id) => !toDelete.includes(id))))
    } catch (e) {
      // "Not found" means it is already gone, which is what was wanted.
      if (!(e instanceof ApiError && e.status === 404)) {
        setNotice(e instanceof ApiError ? e.message : '지우지 못했습니다.')
      }
    }
    setDeleting(false)
    setToDelete(null)
    refresh()
  }

  const list = tracks ?? []
  // Tracks that are no longer on the server (deleted here, or expired) drop out of the selection.
  const aliveIds = new Set(list.map((t) => t.id))
  const checkedAlive = new Set([...checked].filter((id) => aliveIds.has(id)))
  const open = list.find((t) => t.id === openId && t.status === 'ready') ?? null
  const deleteNames = toDelete?.map((id) => list.find((t) => t.id === id)?.name ?? '').filter(Boolean) ?? []

  return (
    <div className="min-h-dvh bg-stone-50 text-stone-900 dark:bg-stone-900 dark:text-stone-100">
      <main className="mx-auto max-w-3xl space-y-8 px-4 py-8 sm:px-6">
        <header>
          <h1 className="text-2xl font-semibold tracking-tight">octave-ctl</h1>
          <p className="mt-1 text-sm text-stone-500">
            노래에서 목소리를 빼고 반주(MR)만 남깁니다. 미리 듣고, 키를 맞춰서 내려받으세요.
          </p>
        </header>

        {offline && (
          <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800 dark:bg-red-950/50 dark:text-red-200">
            서버에 연결할 수 없습니다. 연결되면 자동으로 다시 표시합니다.
          </p>
        )}
        {notice && (
          <p role="alert" className="flex items-start justify-between gap-3 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:bg-amber-950/50 dark:text-amber-200">
            <span>{notice}</span>
            <button type="button" className="shrink-0 underline" onClick={() => setNotice(null)}>
              닫기
            </button>
          </p>
        )}

        <Uploader config={config} onUploaded={refresh} />

        {tracks === null && !offline ? (
          <p className="text-sm text-stone-500">곡 목록을 불러오는 중…</p>
        ) : (
          <TrackList
            tracks={list}
            openId={open?.id ?? null}
            checked={checkedAlive}
            busyIds={busyIds}
            onOpen={setOpenId}
            onCheck={(id, on) =>
              setChecked((s) => {
                const next = new Set(s)
                if (on) next.add(id)
                else next.delete(id)
                return next
              })
            }
            onCheckAll={(on) => setChecked(on ? new Set(list.map((t) => t.id)) : new Set())}
            onCancel={(id) => void act(id, cancelTrack)}
            onRetry={(id) => void act(id, retryTrack)}
            onDelete={setToDelete}
          />
        )}

        {open && (
          <Player
            key={open.id}
            track={open}
            config={config}
            onChanged={refresh}
            onGone={() => {
              setNotice('이 곡은 서버에서 삭제되어 더 이상 재생할 수 없습니다.')
              setOpenId(null)
              refresh()
            }}
          />
        )}

        <footer className="border-t border-stone-200 pt-4 text-xs leading-relaxed text-stone-500 dark:border-stone-800">
          <p>본인이 권리를 가진 음원이나 개인적으로 이용하는 범위에서만 사용해 주세요.</p>
          {config && (
            <p>
              올린 곡과 만든 MR은 {config.retention_days}일 뒤 서버에서 자동으로 지워집니다. 그 전에 목록에서 직접 지울 수도
              있습니다.
            </p>
          )}
        </footer>
      </main>

      {toDelete && (
        <ConfirmDialog
          title={toDelete.length === 1 ? '이 곡을 지울까요?' : `곡 ${toDelete.length}개를 지울까요?`}
          body={`${deleteNames.slice(0, 5).join('\n')}${deleteNames.length > 5 ? `\n… 외 ${deleteNames.length - 5}곡` : ''}\n\n올린 원곡과 만든 MR이 서버에서 모두 지워집니다. 되돌릴 수 없습니다.`}
          confirmLabel="삭제"
          busy={deleting}
          onConfirm={() => void confirmDelete()}
          onCancel={() => !deleting && setToDelete(null)}
        />
      )}
    </div>
  )
}
