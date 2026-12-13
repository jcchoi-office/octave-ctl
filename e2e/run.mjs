// End-to-end check of the real screen against a running container.
//
//   BASE     address of the service            (default http://localhost:8000)
//   SONG     a short audio file to upload      (required; 20-30 seconds is enough)
//   BROWSER  chrome | msedge | firefox         (default chrome)
//
// Example:  SONG=./song.mp3 BROWSER=msedge node run.mjs
// The server must start empty or hold only tracks you do not mind losing: the script deletes all tracks.
import { chromium, firefox } from 'playwright'
import path from 'node:path'
import fs from 'node:fs'
import os from 'node:os'

const BASE = process.env.BASE || 'http://localhost:8000'
const BROWSER = process.env.BROWSER || 'chrome'
if (!process.env.SONG) {
  console.error('Set SONG to the path of a short audio file.')
  process.exit(2)
}
const SONG = path.resolve(process.env.SONG)
const SONG_NAME = path.basename(SONG)
const STEM = SONG_NAME.replace(/\.[^.]+$/, '')
const OUT = fs.mkdtempSync(path.join(os.tmpdir(), 'octave-e2e-'))
const results = []
const check = (name, ok, extra = '') => {
  results.push(ok)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? '  — ' + extra : ''}`)
}
const audioState = (page) =>
  page.evaluate(() => {
    const a = document.querySelector('audio')
    return a && { src: a.src, t: a.currentTime, paused: a.paused, dur: a.duration }
  })

const browser =
  BROWSER === 'firefox'
    ? await firefox.launch({ headless: true, firefoxUserPrefs: { 'media.autoplay.default': 0 } })
    : await chromium.launch({ channel: BROWSER, headless: true, args: ['--autoplay-policy=no-user-gesture-required'] })
console.log(`browser: ${BROWSER} ${browser.version()}   output: ${OUT}`)
const ctx = await browser.newContext({ acceptDownloads: true, viewport: { width: 1100, height: 900 } })
const page = await ctx.newPage()
const requests = []
page.on('request', (r) => requests.push(`${r.method()} ${new URL(r.url()).pathname}`))
const consoleErrors = []
page.on('console', (m) => m.type() === 'error' && consoleErrors.push(m.text()))
page.on('pageerror', (e) => consoleErrors.push(String(e)))

{ // start from an empty server
  const old = (await (await fetch(`${BASE}/api/v1/tracks`)).json()).tracks.map((t) => t.id)
  if (old.length) await fetch(`${BASE}/api/v1/tracks/delete`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids: old }) })
}
await page.goto(BASE)
await page.getByText('아직 올린 곡이 없습니다').waitFor()
check('빈 화면: 안내와 이용 고지 표시', await page.getByText('본인이 권리를 가진 음원').isVisible())
check('제한 표시(200MB, 20분)', await page.getByText('200MB, 20분까지').isVisible())
await page.screenshot({ path: path.join(OUT, 'shot-1-empty.png'), fullPage: true })

// --- refused upload: not audio
const fake = path.join(OUT, '가짜.mp3')
fs.writeFileSync(fake, 'this is not audio '.repeat(200))
await page.locator('input[type=file]').setInputFiles(fake)
await page.getByRole('alert').filter({ hasText: '음원 파일로 읽을 수 없습니다' }).waitFor()
check('음원이 아닌 파일: 한국어로 거절 이유 표시', true)

// --- upload a real song
await page.locator('input[type=file]').setInputFiles(SONG)
await page.getByText(SONG_NAME).first().waitFor()
check('올린 곡이 목록에 나타남', true)
const sawProgress = await page.getByText(/분리 중|대기 중/).first().waitFor({ timeout: 20000 }).then(() => true, () => false)
check('분리 진행 상태 표시', sawProgress)
await page.reload()
check('새로 고침 후에도 곡이 남아 있음', await page.getByText(SONG_NAME).first().isVisible().catch(() => false) || await page.getByText(SONG_NAME).first().waitFor().then(() => true))
await page.getByText('완료').first().waitFor({ timeout: 120000 })
check('분리 완료', true)
check('삭제 예정일 표시', await page.getByText(/12\/20 삭제 예정/).isVisible())

// --- player
await page.getByRole('button', { name: '듣기' }).click()
await page.getByRole('button', { name: '재생' }).waitFor()
await page.getByRole('button', { name: '재생' }).click()
await page.waitForFunction(() => document.querySelector('audio')?.currentTime > 1.5, null, { timeout: 15000 })
let a = await audioState(page)
check('MR 재생', !a.paused && a.src.endsWith('/audio/0/preview'), `t=${a.t.toFixed(1)} dur=${a.dur.toFixed(1)}`)

// seek
await page.getByLabel('재생 위치').fill('10')
await page.waitForTimeout(400)
a = await audioState(page)
check('구간 이동', a.t >= 9.9 && a.t < 12, `t=${a.t.toFixed(1)}`)

// compare with the original, position kept
await page.getByRole('button', { name: '원곡', exact: true }).click()
await page.waitForFunction(() => document.querySelector('audio')?.src.endsWith('/audio/source/preview') && !document.querySelector('audio').paused && document.querySelector('audio').currentTime > 9)
a = await audioState(page)
check('원곡 전환: 위치 유지하고 계속 재생', a.t > 9.9 && a.t < 14, `t=${a.t.toFixed(1)}`)
await page.getByRole('button', { name: 'MR', exact: true }).click()
await page.waitForFunction(() => document.querySelector('audio')?.src.endsWith('/audio/0/preview'))

// restart from the beginning so the clip does not end during the key test
await page.getByLabel('재생 위치').fill('1')

// --- key: three quick presses become one request
requests.length = 0
const plus = page.getByRole('button', { name: '+반음' })
await plus.click(); await plus.click(); await plus.click()
check('키 숫자가 바로 바뀜', (await page.getByLabel('현재 키 변경량').innerText()).includes('+3'))
check('만드는 중 표시', await page.getByText('키를 만드는 중입니다').isVisible())
check('원곡 비교는 원래 키에서만', await page.getByRole('button', { name: '원곡', exact: true }).isDisabled())
check('만드는 동안 내려받기 막힘', await page.getByText('키를 만든 뒤 내려받을 수 있습니다').isVisible())
const before = await audioState(page)
const beforeAt = Date.now()
await page.waitForFunction(() => document.querySelector('audio')?.src.endsWith('/audio/3/preview'), null, { timeout: 60000 })
await page.waitForFunction(() => !document.querySelector('audio').paused && document.querySelector('audio').currentTime > 0.5, null, { timeout: 10000 })
a = await audioState(page)
const puts = requests.filter((r) => r.startsWith('PUT '))
check('연달아 눌러도 마지막 키 하나만 요청', puts.length === 1 && puts[0].endsWith('/renders/3'), puts.join(', '))
// The old key keeps playing while the new one is made, so the expected position is
// where it was plus the time that passed.
const expected = before.t + (Date.now() - beforeAt) / 1000
check('변환 후 듣던 위치에서 이어서 재생', !a.paused && Math.abs(a.t - expected) < 3,
  `변환 전 ${before.t.toFixed(1)}s, ${((Date.now() - beforeAt) / 1000).toFixed(0)}초 뒤 ${a.t.toFixed(1)}s (기대 ${expected.toFixed(1)}s)`)
check('만들어 둔 키 목록에 +3', await page.getByRole('button', { name: '+3', exact: true }).isVisible())
await page.screenshot({ path: path.join(OUT, 'shot-2-player.png'), fullPage: true })

// --- download: three formats, names
for (const [fmt, ext] of [['mp3', 'mp3'], ['wav', 'wav'], ['flac', 'flac']]) {
  await page.locator('select').selectOption(fmt)
  const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: /MR 내려받기/ }).click()])
  const file = path.join(OUT, `dl.${ext}`)
  await dl.saveAs(file)
  const head = fs.readFileSync(file).subarray(0, 4).toString('latin1')
  const magic = { mp3: /^(ID3|\xff[\xfb\xf3\xf2])/, wav: /^RIFF/, flac: /^fLaC/ }[ext]
  check(`내려받기 ${fmt}`, dl.suggestedFilename() === `${STEM}_MR_+3.${ext}` && magic.test(head) && fs.statSync(file).size > 10000,
    `${dl.suggestedFilename()} (${fs.statSync(file).size} bytes)`)
}

// --- back to the original key: no waiting, download name without key
await page.getByRole('button', { name: '원래 키' }).click()
await page.waitForFunction(() => document.querySelector('audio')?.src.endsWith('/audio/0/preview'), null, { timeout: 5000 })
await page.locator('select').selectOption('mp3')
const [dl0] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'MR 내려받기' }).click()])
check('원래 키 내려받기 이름', dl0.suggestedFilename() === `${STEM}_MR.mp3`, dl0.suggestedFilename())

// --- range limits and quality warning
const minusWhole = page.getByRole('button', { name: '−한음' })
for (let i = 0; i < 18; i++) await minusWhole.click()
check('범위 끝(-36)에서 내림 버튼 꺼짐', (await page.getByLabel('현재 키 변경량').innerText()).includes('−36') && await minusWhole.isDisabled() && await page.getByRole('button', { name: '−반음' }).isDisabled())
check('1옥타브 초과 음질 안내', await page.getByText('1옥타브를 넘게 바꾸면 음질이 많이 변합니다').isVisible())
await page.waitForFunction(() => document.querySelector('audio')?.src.endsWith('/audio/-36/preview'), null, { timeout: 90000 })
check('-36 키 변환 완료', true)
const plusWhole = page.getByRole('button', { name: '+한음' })
for (let i = 0; i < 36; i++) await plusWhole.click()
check('범위 끝(+36)에서 올림 버튼 꺼짐', (await page.getByLabel('현재 키 변경량').innerText()).includes('+36') && await plusWhole.isDisabled() && await plus.isDisabled())
await page.waitForFunction(() => document.querySelector('audio')?.src.endsWith('/audio/36/preview'), null, { timeout: 120000 })
check('+36 키 변환 완료', true)

// --- mobile width
await page.setViewportSize({ width: 375, height: 800 })
await page.waitForTimeout(300)
const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
check('모바일 폭(375px)에서 가로로 넘치지 않음', overflow <= 0, `overflow=${overflow}px`)
await page.screenshot({ path: path.join(OUT, 'shot-3-mobile.png'), fullPage: true })
await page.setViewportSize({ width: 1100, height: 900 })

// --- delete one (the open one): player closes
await page.locator('input[type=file]').setInputFiles(SONG)
await page.getByRole('listitem').nth(1).waitFor()
await page.waitForFunction(() => document.querySelectorAll('li').length === 2 && [...document.querySelectorAll('li')].every((li) => li.textContent.includes('완료')), null, { timeout: 120000 })
const openRow = page.getByRole('listitem').filter({ has: page.locator('[aria-current=true]') })
await openRow.getByRole('button', { name: '삭제', exact: true }).click()
await page.getByText('이 곡을 지울까요?').waitFor()
check('삭제 전 확인 창', await page.getByText('되돌릴 수 없습니다').isVisible())
await page.getByRole('dialog').getByRole('button', { name: '삭제' }).click()
await page.waitForFunction(() => document.querySelectorAll('li').length === 1)
check('한 곡 삭제 후 목록 갱신, 플레이어 닫힘', (await page.locator('audio').count()) === 0)

// --- delete several with select all
await page.locator('input[type=file]').setInputFiles(SONG)
await page.waitForFunction(() => document.querySelectorAll('li').length === 2)
await page.getByLabel('전체 선택').check()
await page.getByRole('button', { name: /선택한 곡 삭제 \(2\)/ }).click()
await page.getByText('곡 2개를 지울까요?').waitFor()
await page.getByRole('dialog').getByRole('button', { name: '삭제' }).click()
await page.getByText('아직 올린 곡이 없습니다').waitFor({ timeout: 15000 })
check('전체 선택 후 여러 곡 삭제(분리 중인 곡 포함)', true)
const left = await (await fetch(`${BASE}/api/v1/tracks`)).json()
check('서버에도 곡이 남지 않음', left.tracks.length === 0)

// --- cancel and retry from the list
await page.locator('input[type=file]').setInputFiles(SONG)
await page.getByRole('button', { name: '취소', exact: true }).click({ timeout: 20000 })
await page.getByText('취소됨').waitFor({ timeout: 10000 })
check('분리 취소 버튼', true)
await page.getByRole('button', { name: '다시 시도' }).click()
await page.getByText(/대기 중|분리 중|완료/).first().waitFor({ timeout: 10000 })
check('다시 시도 버튼', !(await page.getByText('취소됨').isVisible()))
await page.getByRole('listitem').getByRole('button', { name: '삭제', exact: true }).click()
await page.getByRole('dialog').getByRole('button', { name: '삭제' }).click()
await page.getByText('아직 올린 곡이 없습니다').waitFor({ timeout: 15000 })
check('진행 중인 곡 삭제', true)

check('브라우저 콘솔 오류 없음', consoleErrors.filter((e) => !/400|413|404/.test(e)).length === 0, consoleErrors.slice(0, 3).join(' | '))
await browser.close()
console.log(`\n${results.filter(Boolean).length}/${results.length} passed`)
process.exit(results.every(Boolean) ? 0 : 1)
