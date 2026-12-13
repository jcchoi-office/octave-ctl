// Everything the screen asks of the server lives here.

export type TrackStatus = 'queued' | 'separating' | 'ready' | 'failed' | 'canceled'
export type RenderStatus = 'queued' | 'rendering' | 'ready' | 'failed'
export type Quality = 'standard' | 'best'
export type Format = 'mp3' | 'wav' | 'flac'

export interface Render {
  semitones: number
  status: RenderStatus
  error: string | null
}

export interface Track {
  id: string
  name: string
  size_bytes: number
  duration_sec: number
  quality: Quality
  status: TrackStatus
  progress: number
  error: string | null
  queue_position: number | null
  created_at: string
  expires_at: string
  renders: Render[]
}

export interface Config {
  max_upload_mb: number
  max_duration_min: number
  retention_days: number
  key_min: number
  key_max: number
  formats: Format[]
  qualities: Quality[]
}

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const BASE = '/api/v1'
const OFFLINE = '서버에 연결할 수 없습니다. 잠시 뒤 다시 시도해 주세요.'
const UNKNOWN = '요청을 처리하지 못했습니다.'

async function toError(res: Response): Promise<ApiError> {
  try {
    const body = await res.json()
    return new ApiError(res.status, body.code ?? 'error', body.message ?? UNKNOWN)
  } catch {
    return new ApiError(res.status, 'error', UNKNOWN)
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(BASE + path, init)
  } catch {
    throw new ApiError(0, 'network', OFFLINE)
  }
  if (!res.ok) throw await toError(res)
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T)
}

export const getConfig = () => call<Config>('/config')

export const listTracks = () => call<{ tracks: Track[] }>('/tracks').then((r) => r.tracks)

export const getTrack = (id: string) => call<Track>(`/tracks/${id}`)

export const cancelTrack = (id: string) => call<Track>(`/tracks/${id}/cancel`, { method: 'POST' })

export const retryTrack = (id: string) => call<Track>(`/tracks/${id}/retry`, { method: 'POST' })

export const deleteTrack = (id: string) => call<void>(`/tracks/${id}`, { method: 'DELETE' })

export const deleteTracks = (ids: string[]) =>
  call<{ deleted: number; results: { id: string; deleted: boolean }[] }>('/tracks/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  })

export const requestRender = (id: string, semitones: number) =>
  call<Render>(`/tracks/${id}/renders/${semitones}`, { method: 'PUT' })

export const renderStatus = (id: string, semitones: number) =>
  call<Render>(`/tracks/${id}/renders/${semitones}`)

export const previewUrl = (id: string, semitones: number) =>
  `${BASE}/tracks/${id}/audio/${semitones}/preview`

export const sourcePreviewUrl = (id: string) => `${BASE}/tracks/${id}/audio/source/preview`

export const downloadUrl = (id: string, semitones: number, format: Format) =>
  `${BASE}/tracks/${id}/audio/${semitones}/download?format=${format}`

// Upload sends the file itself as the request body, so the browser can report progress
// and the server can stop reading as soon as the size limit is passed.
export function uploadTrack(
  file: File,
  quality: Quality,
  onProgress: (fraction: number) => void,
): Promise<Track> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const query = new URLSearchParams({ name: file.name, quality })
    xhr.open('POST', `${BASE}/tracks?${query}`)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total)
    }
    xhr.onerror = () => reject(new ApiError(0, 'network', OFFLINE))
    xhr.onload = () => {
      let body: { code?: string; message?: string } & Partial<Track> = {}
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        // keep the empty body: the status code decides below
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Track)
      else reject(new ApiError(xhr.status, body.code ?? 'error', body.message ?? UNKNOWN))
    }
    xhr.send(file)
  })
}
