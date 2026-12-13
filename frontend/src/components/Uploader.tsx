import { useRef, useState } from 'react'
import type { Config, Quality } from '../api'
import { ApiError, uploadTrack } from '../api'
import { fileSize } from '../format'

interface Props {
  config: Config | null
  onUploaded: () => void
}

interface Sending {
  name: string
  fraction: number
  index: number
  total: number
}

const QUALITY_TEXT: Record<Quality, { title: string; hint: string }> = {
  standard: { title: '기본', hint: '빠릅니다. 대부분의 곡에 충분합니다.' },
  best: { title: '최고', hint: '보컬이 조금 더 깨끗하게 빠집니다. 약 4배 오래 걸립니다.' },
}

export function Uploader({ config, onUploaded }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [quality, setQuality] = useState<Quality>('standard')
  const [over, setOver] = useState(false)
  const [sending, setSending] = useState<Sending | null>(null)
  const [problems, setProblems] = useState<string[]>([])

  async function send(files: File[]) {
    if (!files.length || sending) return
    const found: string[] = []
    for (let i = 0; i < files.length; i++) {
      const file = files[i]
      // Check the size here first, so a file that is too big is never sent at all.
      if (config && file.size > config.max_upload_mb * 1024 * 1024) {
        found.push(
          `${file.name}: 파일이 너무 큽니다(${fileSize(file.size)}). ${config.max_upload_mb}MB 이하만 올릴 수 있습니다.`,
        )
        continue
      }
      setSending({ name: file.name, fraction: 0, index: i + 1, total: files.length })
      try {
        await uploadTrack(file, quality, (fraction) =>
          setSending({ name: file.name, fraction, index: i + 1, total: files.length }),
        )
        onUploaded()
      } catch (e) {
        found.push(`${file.name}: ${e instanceof ApiError ? e.message : '올리지 못했습니다.'}`)
      }
    }
    setSending(null)
    setProblems(found)
    if (input.current) input.current.value = ''
  }

  return (
    <section aria-label="노래 올리기" className="space-y-3">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          void send(Array.from(e.dataTransfer.files))
        }}
        className={`rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
          over
            ? 'border-emerald-500 bg-emerald-50 dark:bg-emerald-950/40'
            : 'border-stone-300 dark:border-stone-700'
        }`}
      >
        {sending ? (
          <div className="mx-auto max-w-md space-y-2" role="status">
            <p className="truncate text-sm">
              올리는 중{sending.total > 1 ? ` (${sending.index}/${sending.total})` : ''}: {sending.name}
            </p>
            <div className="h-2 overflow-hidden rounded-full bg-stone-200 dark:bg-stone-800">
              <div
                className="h-full bg-emerald-600 transition-[width]"
                style={{ width: `${Math.round(sending.fraction * 100)}%` }}
              />
            </div>
            <p className="text-xs text-stone-500">{Math.round(sending.fraction * 100)}%</p>
          </div>
        ) : (
          <>
            <p className="text-base">노래 파일을 여기에 끌어다 놓거나</p>
            <button
              type="button"
              onClick={() => input.current?.click()}
              className="mt-3 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600"
            >
              파일 선택
            </button>
            <p className="mt-3 text-xs text-stone-500">
              MP3, WAV, FLAC, M4A, OGG
              {config ? ` · ${config.max_upload_mb}MB, ${config.max_duration_min}분까지` : ''}
            </p>
          </>
        )}
        <input
          ref={input}
          type="file"
          multiple
          accept="audio/*,.mp3,.wav,.flac,.m4a,.aac,.ogg"
          className="hidden"
          onChange={(e) => void send(Array.from(e.target.files ?? []))}
        />
      </div>

      <fieldset className="flex flex-wrap gap-x-6 gap-y-2 text-sm" disabled={sending !== null}>
        <legend className="sr-only">분리 품질</legend>
        <span className="text-stone-500">분리 품질</span>
        {(['standard', 'best'] as const).map((q) => (
          <label key={q} className="flex cursor-pointer items-start gap-2">
            <input
              type="radio"
              name="quality"
              className="mt-1 accent-emerald-600"
              checked={quality === q}
              onChange={() => setQuality(q)}
            />
            <span>
              <span className="font-medium">{QUALITY_TEXT[q].title}</span>
              <span className="ml-2 text-stone-500">{QUALITY_TEXT[q].hint}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {problems.length > 0 && (
        <ul role="alert" className="space-y-1 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800 dark:bg-red-950/50 dark:text-red-200">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
    </section>
  )
}
