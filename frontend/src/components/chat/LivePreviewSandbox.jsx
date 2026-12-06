import { useEffect, useMemo, useRef, useState } from 'react'
import './LivePreviewSandbox.css'

export default function LivePreviewSandbox({ open, htmlContent, onClose, refreshNonce = 0, onLayoutChange }) {
  const [sizeMode, setSizeMode] = useState('half') // 'compact' | 'half' | 'wide' | 'full' | 'custom'
  const [customWidthPct, setCustomWidthPct] = useState(50)
  const [refreshKey, setRefreshKey] = useState(0)
  const [copied, setCopied] = useState(false)
  const [diskPreview, setDiskPreview] = useState({ available: false, files: [] })
  const [consoleErrors, setConsoleErrors] = useState([])
  const resizingRef = useRef(false)

  useEffect(() => {
    if (!onLayoutChange) return
    if (!open) {
      onLayoutChange(0)
      return
    }
    if (sizeMode === 'compact') onLayoutChange(35)
    else if (sizeMode === 'half') onLayoutChange(50)
    else onLayoutChange(0)
  }, [open, sizeMode, onLayoutChange])

  useEffect(() => {
    if (!open) return undefined
    let disposed = false
    fetch('http://127.0.0.1:8000/api/preview/info')
      .then((r) => r.json())
      .then((data) => { if (!disposed) setDiskPreview(data) })
      .catch(() => {})
    return () => { disposed = true }
  }, [open, refreshNonce, refreshKey])

  useEffect(() => {
    const onMsg = (ev) => {
      if (ev?.data?.type === 'nova-preview-error' && ev.data.message) {
        setConsoleErrors((prev) => [...prev.slice(-12), String(ev.data.message)])
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [])

  const startResize = (event) => {
    event.preventDefault()
    resizingRef.current = true
    const onMove = (e) => {
      if (!resizingRef.current) return
      const pct = Math.max(28, Math.min(100, Math.round(((window.innerWidth - e.clientX) / window.innerWidth) * 100)))
      setSizeMode('custom')
      setCustomWidthPct(pct)
    }
    const onUp = () => {
      resizingRef.current = false
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  const useInlineHtml = Boolean(htmlContent && htmlContent.trim())
  const srcDoc = useMemo(() => htmlContent, [htmlContent])
  const diskUrl = `http://127.0.0.1:8000/api/preview/index.html?v=${refreshNonce}-${refreshKey}`

  if (!open) return null

  const customStyle = sizeMode === 'custom' ? { width: `${customWidthPct}%`, maxWidth: '100vw' } : undefined

  const handleCopy = () => {
    navigator.clipboard?.writeText(useInlineHtml ? srcDoc : diskUrl)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <aside
      className={`nova-preview-sandbox is-${sizeMode}`}
      style={customStyle}
      aria-label="Live HTML Preview Sandbox"
    >
      <div
        className="nova-preview-resizer"
        onPointerDown={startResize}
        role="separator"
        aria-orientation="vertical"
        aria-label="Drag to resize preview"
      />

      <header className="nova-preview-header">
        <div className="nova-preview-title">
          <span className="nova-preview-dot" />
          <strong>Live UI Sandbox</strong>
          {!useInlineHtml && diskPreview.files?.length > 0 && (
            <small style={{ opacity: 0.65, fontSize: 11 }}>{diskPreview.files.length} files</small>
          )}
        </div>

        <div className="nova-preview-controls">
          <div className="nova-preview-sizes" role="group" aria-label="Preview width">
            <button type="button" className={sizeMode === 'compact' ? 'active' : ''} onClick={() => setSizeMode('compact')}>35%</button>
            <button type="button" className={sizeMode === 'half' ? 'active' : ''} onClick={() => setSizeMode('half')}>Half</button>
            <button type="button" className={sizeMode === 'wide' ? 'active' : ''} onClick={() => setSizeMode('wide')}>Wide</button>
            <button type="button" className={sizeMode === 'full' ? 'active' : ''} onClick={() => setSizeMode('full')}>Full</button>
          </div>
          {consoleErrors.length > 0 && (
            <span className="nova-preview-btn" style={{ color: '#ef4444' }} title={consoleErrors.join('\n')}>
              ! {consoleErrors.length} err
            </span>
          )}
          <button type="button" className="nova-preview-btn" onClick={() => { setConsoleErrors([]); setRefreshKey((k) => k + 1) }} title="Reload preview">Reload</button>
          {!useInlineHtml && diskPreview.available && (
            <a className="nova-preview-btn" href={diskUrl} target="_blank" rel="noreferrer" title="Open in browser tab">Tab ↗</a>
          )}
          <button type="button" className="nova-preview-btn" onClick={handleCopy}>{copied ? 'Copied' : (useInlineHtml ? 'Copy HTML' : 'Copy URL')}</button>
          <button type="button" className="nova-preview-btn is-close" onClick={onClose} title="Close preview">×</button>
        </div>
      </header>

      {useInlineHtml ? (
        <iframe
          key={`inline-${refreshKey}`}
          title="NOVA Live HTML Preview"
          className="nova-preview-iframe"
          sandbox="allow-scripts"
          srcDoc={srcDoc}
        />
      ) : diskPreview.available ? (
        <iframe
          key={`disk-${diskUrl}`}
          title="NOVA Generated Website Preview"
          className="nova-preview-iframe"
          sandbox="allow-scripts allow-forms allow-modals allow-same-origin"
          src={diskUrl}
        />
      ) : (
        <div className="nova-preview-empty-state" style={{ padding: 36, textAlign: 'center', margin: 'auto', opacity: 0.78 }}>
          <h3 style={{ margin: '0 0 8px' }}>NOVA Live UI Preview</h3>
          <p style={{ margin: 0, maxWidth: 320 }}>Ask the Coder Agent to build any website or UI component and it will render live right here.</p>
        </div>
      )}
    </aside>
  )
}
