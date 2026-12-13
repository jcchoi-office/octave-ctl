// Small helpers for showing numbers and dates in Korean.

export function clock(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) seconds = 0
  const s = Math.floor(seconds)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export function keyLabel(semitones: number): string {
  if (semitones === 0) return '0'
  return semitones > 0 ? `+${semitones}` : `−${Math.abs(semitones)}`
}

export function fileSize(bytes: number): string {
  const mb = bytes / (1024 * 1024)
  return mb >= 10 ? `${Math.round(mb)}MB` : `${mb.toFixed(1)}MB`
}

export function expiryLabel(iso: string, now: Date = new Date()): string {
  const at = new Date(iso)
  const hours = (at.getTime() - now.getTime()) / 3_600_000
  if (hours <= 0) return '곧 삭제'
  if (hours < 24) return '오늘 삭제 예정'
  return `${at.getMonth() + 1}/${at.getDate()} 삭제 예정`
}

export function describeKey(semitones: number): string {
  if (semitones === 0) return '원래 키'
  const size = Math.abs(semitones)
  const octaves = Math.floor(size / 12)
  const rest = size % 12
  const parts = []
  if (octaves) parts.push(`${octaves}옥타브`)
  if (rest) parts.push(`${rest}반음`)
  return `${parts.join(' ')} ${semitones > 0 ? '올림' : '내림'}`
}
