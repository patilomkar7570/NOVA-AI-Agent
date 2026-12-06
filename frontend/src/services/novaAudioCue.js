/**
 * Lightweight zero-asset Web Audio completion chime
 * Inspired by ameen-abdullah.dev subtle micro-SFX
 */

let audioCtx = null

function getContext() {
  if (typeof window === 'undefined') return null
  if (!audioCtx) {
    const Ctx = window.AudioContext || window.webkitAudioContext
    if (Ctx) audioCtx = new Ctx()
  }
  if (audioCtx && audioCtx.state === 'suspended') {
    audioCtx.resume().catch(() => {})
  }
  return audioCtx
}

export function playCompletionChime() {
  try {
    if (typeof window !== 'undefined' && window.localStorage?.getItem('nova_mute_sfx') === '1') {
      return
    }
    const ctx = getContext()
    if (!ctx) return

    const now = ctx.currentTime
    const notes = [587.33, 880.0] // D5 -> A5 gentle fifth interval

    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(freq, now + idx * 0.085)

      gain.gain.setValueAtTime(0.0001, now + idx * 0.085)
      gain.gain.exponentialRampToValueAtTime(0.045, now + idx * 0.085 + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.085 + 0.32)

      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(now + idx * 0.085)
      osc.stop(now + idx * 0.085 + 0.34)
    })
  } catch {
    // Ignore audio context restrictions
  }
}
