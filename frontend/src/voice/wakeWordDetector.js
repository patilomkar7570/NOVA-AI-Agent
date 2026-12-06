/**
 * Reliable Wake Word Detector for NOVA ("Hey NOVA", "NOVA", etc.)
 *
 * Runs continuous background speech listening when enabled in settings,
 * allowing the user to trigger Voice Mode hands-free anywhere in speech.
 * Includes fuzzy phonetic matching (e.g. "noah", "no va") and Web Audio
 * harmonic chime feedback.
 */

import { getBrowserSpeechRecognitionConstructor } from './browserSpeechRecognition.js';
import { normalizeNOVAAssistantNameTranscript } from './conversationLanguage.js';

// Regex matching primary wake phrases and fuzzy ASR misrecognitions
const WAKE_WORD_REGEX = /(?:^|\b)(?:(?:hey|hi|hii|hello|yo|ok|okay)\s+)?(?:nova|no[\s-]*va|noah)\b[\s,.:;!?-]*(.*)$/i;

/**
 * Test a transcript string for the presence of the wake word.
 * Returns match details and any command spoken immediately after.
 */
export function matchWakeWord(transcript) {
  if (!transcript || typeof transcript !== 'string') return null;
  const normalized = normalizeNOVAAssistantNameTranscript(transcript.trim());
  const match = WAKE_WORD_REGEX.exec(normalized);
  if (match) {
    const remainder = (match[1] || '').trim();
    const wakePhrase = match[0].slice(0, match[0].length - (match[1] ? match[1].length : 0)).trim();
    return {
      matched: true,
      wakePhrase,
      remainder,
      raw: transcript,
    };
  }
  return null;
}

/**
 * Play a high-clarity 2-tone melodic harmonic chime (D5 -> A5)
 * using the Web Audio API without requiring any external audio files.
 */
export function playWakeChime() {
  try {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) return;
    const ctx = new AudioContextClass();
    const now = ctx.currentTime;

    // Tone 1: 587.33 Hz (D5)
    const osc1 = ctx.createOscillator();
    const gain1 = ctx.createGain();
    osc1.type = 'sine';
    osc1.frequency.setValueAtTime(587.33, now);
    gain1.gain.setValueAtTime(0.0001, now);
    gain1.gain.exponentialRampToValueAtTime(0.2, now + 0.025);
    gain1.gain.exponentialRampToValueAtTime(0.001, now + 0.14);
    osc1.connect(gain1);
    gain1.connect(ctx.destination);
    osc1.start(now);
    osc1.stop(now + 0.14);

    // Tone 2: 880.0 Hz (A5)
    const osc2 = ctx.createOscillator();
    const gain2 = ctx.createGain();
    osc2.type = 'sine';
    osc2.frequency.setValueAtTime(880.0, now + 0.07);
    gain2.gain.setValueAtTime(0.0001, now + 0.07);
    gain2.gain.exponentialRampToValueAtTime(0.24, now + 0.10);
    gain2.gain.exponentialRampToValueAtTime(0.0001, now + 0.32);
    osc2.connect(gain2);
    gain2.connect(ctx.destination);
    osc2.start(now + 0.07);
    osc2.stop(now + 0.32);

    setTimeout(() => {
      try { ctx.close(); } catch { /* ignore */ }
    }, 450);
  } catch (err) {
    console.debug('Could not play wake chime:', err);
  }
}

/**
 * Continuous Background Wake Word Listener.
 *
 * Uses browser-native speech recognition in continuous mode with low overhead,
 * firing onWakeWord immediately upon detection.
 */
export class WakeWordListener {
  constructor({ onWakeWord, onStatusChange, onError, locale = 'en-US' } = {}) {
    this.onWakeWord = onWakeWord;
    this.onStatusChange = onStatusChange;
    this.onError = onError;
    this.locale = locale;
    this.recognition = null;
    this.active = false;
    this.paused = false;
    this.restartTimer = null;
    this.lastTriggerTime = 0;
    this.debounceMs = 3000;
  }

  isSupported() {
    return Boolean(getBrowserSpeechRecognitionConstructor(window));
  }

  start() {
    if (this.active) return;
    const SpeechRecognition = getBrowserSpeechRecognitionConstructor(window);
    if (!SpeechRecognition) {
      this.onError?.('Speech recognition is not supported in this browser.');
      return;
    }

    this.active = true;
    this.paused = false;
    this._initRecognition();
  }

  pause() {
    this.paused = true;
    this._stopRecognitionInstance();
    this.onStatusChange?.('paused');
  }

  resume() {
    if (!this.active) return;
    this.paused = false;
    this.onStatusChange?.('listening');
    this._initRecognition();
  }

  stop() {
    this.active = false;
    this.paused = false;
    if (this.restartTimer) {
      clearTimeout(this.restartTimer);
      this.restartTimer = null;
    }
    this._stopRecognitionInstance();
    this.onStatusChange?.('stopped');
  }

  _stopRecognitionInstance() {
    if (this.recognition) {
      try {
        this.recognition.onstart = null;
        this.recognition.onresult = null;
        this.recognition.onerror = null;
        this.recognition.onend = null;
        this.recognition.abort();
      } catch { /* ignore */ }
      this.recognition = null;
    }
  }

  _initRecognition() {
    if (!this.active || this.paused) return;
    const SpeechRecognition = getBrowserSpeechRecognitionConstructor(window);
    if (!SpeechRecognition) return;

    this._stopRecognitionInstance();

    try {
      const rec = new SpeechRecognition();
      rec.continuous = true;
      rec.interimResults = true;
      rec.maxAlternatives = 3;
      rec.lang = this.locale || 'en-US';

      rec.onstart = () => {
        if (this.active && !this.paused) {
          this.onStatusChange?.('listening');
        }
      };

      rec.onresult = (event) => {
        if (!this.active || this.paused) return;

        for (let i = event.resultIndex; i < event.results.length; ++i) {
          const res = event.results[i];
          for (let alt = 0; alt < res.length; ++alt) {
            const transcript = res[alt].transcript;
            const match = matchWakeWord(transcript);
            if (match) {
              const now = Date.now();
              if (now - this.lastTriggerTime > this.debounceMs) {
                this.lastTriggerTime = now;
                console.info('[NOVA WAKE WORD] Trigger word detected:', match.wakePhrase, 'remainder:', match.remainder);
                playWakeChime();
                this.onWakeWord?.(match);
              }
              return;
            }
          }
        }
      };

      rec.onerror = (event) => {
        // 'no-speech' and 'aborted' are normal background events; silently restart
        if (event.error === 'no-speech' || event.error === 'aborted') {
          return;
        }
        if (event.error === 'not-allowed') {
          console.warn('[NOVA WAKE WORD] Microphone permission not allowed for wake word listener.');
          this.onError?.('Microphone permission denied for trigger word listener.');
          this.stop();
          return;
        }
        console.debug('[NOVA WAKE WORD] Recognition error:', event.error);
      };

      rec.onend = () => {
        if (this.active && !this.paused) {
          // Restart with slight backoff to avoid thrashing
          if (this.restartTimer) clearTimeout(this.restartTimer);
          this.restartTimer = setTimeout(() => {
            if (this.active && !this.paused) {
              this._initRecognition();
            }
          }, 350);
        }
      };

      rec.start();
      this.recognition = rec;
    } catch (err) {
      console.debug('[NOVA WAKE WORD] Failed to start recognition instance:', err);
      if (this.active && !this.paused) {
        if (this.restartTimer) clearTimeout(this.restartTimer);
        this.restartTimer = setTimeout(() => this._initRecognition(), 1000);
      }
    }
  }
}
