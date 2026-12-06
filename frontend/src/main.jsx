import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// Attach per-session CSRF token automatically to local backend requests
if (typeof window !== 'undefined' && typeof window.fetch === 'function') {
  const nativeFetch = window.fetch.bind(window)
  let cachedToken = ''
  let tokenPromise = null

  const ensureSessionToken = () => {
    if (cachedToken) return Promise.resolve(cachedToken)
    if (!tokenPromise) {
      tokenPromise = nativeFetch('http://127.0.0.1:8000/api/auth/session')
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d?.token) cachedToken = String(d.token)
          return cachedToken
        })
        .catch(() => '')
    }
    return tokenPromise
  }

  // Eagerly fetch once in background (non-blocking)
  void ensureSessionToken()

  window.fetch = async (input, init) => {
    const url = typeof input === 'string' ? input : (input?.url || '')
    const isLocalNovaApi = url.startsWith('http://127.0.0.1:8000/api/')
      || url.startsWith('http://localhost:8000/api/')
      || url.startsWith('/api/')
    if (isLocalNovaApi && !url.includes('/api/auth/session')) {
      const token = cachedToken || (await ensureSessionToken())
      if (token) {
        const nextInit = { ...(init || {}) }
        const headers = new Headers(nextInit.headers || (typeof input !== 'string' ? input.headers : undefined))
        if (!headers.has('X-NOVA-Token')) headers.set('X-NOVA-Token', token)
        nextInit.headers = headers
        return nativeFetch(input, nextInit)
      }
    }
    return nativeFetch(input, init)
  }
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
