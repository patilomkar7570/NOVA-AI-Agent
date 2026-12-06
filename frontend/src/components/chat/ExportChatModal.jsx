import { useState } from 'react'
import './ExportChatModal.css'

function downloadBlob(filename, blobOrText, mime) {
  const blob = blobOrText instanceof Blob ? blobOrText : new Blob([blobOrText], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export default function ExportChatModal({ chat, isPinned = false, onTogglePin, onClose }) {
  const [busyFmt, setBusyFmt] = useState('')
  const [errMsg, setErrMsg] = useState('')

  if (!chat) return null
  const title = chat.title || 'NOVA Conversation'
  const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'nova-chat'
  const messages = Array.isArray(chat.messages) ? chat.messages : []

  const exportViaServer = async (fmt, ext) => {
    setBusyFmt(fmt)
    setErrMsg('')
    try {
      const res = await fetch('http://127.0.0.1:8000/api/chats/export', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ chat, format: fmt }),
      })
      if (!res.ok) {
        const d = await res.json().catch(() => ({}))
        throw new Error(d.error || `Export failed (HTTP ${res.status})`)
      }
      const blob = await res.blob()
      downloadBlob(`${slug}.${ext}`, blob)
      onClose()
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Export failed.')
    } finally {
      setBusyFmt('')
    }
  }

  const exportJson = () => {
    downloadBlob(`${slug}.json`, JSON.stringify({ title, exportedAt: new Date().toISOString(), messages }, null, 2), 'application/json')
    onClose()
  }

  const exportText = () => {
    const txt = `${title}\n${'='.repeat(title.length)}\n\n` + messages.map((m) => `[${m.role === 'user' ? 'You' : 'NOVA'}]\n${m.content || ''}`).join('\n\n')
    downloadBlob(`${slug}.txt`, txt, 'text/plain;charset=utf-8')
    onClose()
  }

  return (
    <div className="nova-export-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Export conversation">
      <div className="nova-export-modal" onClick={(e) => e.stopPropagation()}>
        <div className="nova-export-head">
          <div>
            <span className="nova-export-eyebrow">EXPORT WHOLE CHAT</span>
            <h3>{title}</h3>
          </div>
          <button type="button" className="nova-export-close" onClick={onClose} aria-label="Close export modal">×</button>
        </div>

        <p className="nova-export-sub">{messages.length} message(s) · Choose the document format for this conversation.</p>
        {errMsg && <p className="nova-export-err" style={{ color: '#ef4444', marginBottom: 10 }}>{errMsg}</p>}

        {onTogglePin && (
          <button type="button" className="nova-export-option" style={{ width: '100%', marginBottom: 12 }} onClick={() => { onTogglePin(chat.id); onClose() }}>
            <strong>{isPinned ? 'Unpin Conversation' : 'Pin Conversation to Top'}</strong>
            <small>{isPinned ? 'Remove from pinned chats' : 'Keep this chat at the top of the sidebar'}</small>
          </button>
        )}

        <div className="nova-export-grid">
          <button type="button" className="nova-export-option is-primary" disabled={Boolean(busyFmt)} onClick={() => void exportViaServer('pdf', 'pdf')}>
            <strong>{busyFmt === 'pdf' ? 'Building PDF…' : 'PDF Document'}</strong>
            <small>Native formatted report (.pdf)</small>
          </button>
          <button type="button" className="nova-export-option" disabled={Boolean(busyFmt)} onClick={() => void exportViaServer('docx', 'docx')}>
            <strong>{busyFmt === 'docx' ? 'Building DOCX…' : 'Word (.docx)'}</strong>
            <small>Editable Office document</small>
          </button>
          <button type="button" className="nova-export-option" disabled={Boolean(busyFmt)} onClick={() => void exportViaServer('pptx', 'pptx')}>
            <strong>{busyFmt === 'pptx' ? 'Building PPTX…' : 'PowerPoint (.pptx)'}</strong>
            <small>Slide deck generated from chat</small>
          </button>
          <button type="button" className="nova-export-option" disabled={Boolean(busyFmt)} onClick={() => void exportViaServer('html', 'html')}>
            <strong>{busyFmt === 'html' ? 'Building HTML…' : 'Interactive HTML'}</strong>
            <small>Self-contained web report</small>
          </button>
          <button type="button" className="nova-export-option" disabled={Boolean(busyFmt)} onClick={() => void exportViaServer('md', 'md')}>
            <strong>Markdown (.md)</strong>
            <small>Preserves code & diagrams</small>
          </button>
          <button type="button" className="nova-export-option" disabled={Boolean(busyFmt)} onClick={exportJson}>
            <strong>JSON (.json)</strong>
            <small>Structured chat archive</small>
          </button>
          <button type="button" className="nova-export-option" disabled={Boolean(busyFmt)} onClick={exportText}>
            <strong>Plain Text (.txt)</strong>
            <small>Clean readable transcript</small>
          </button>
        </div>
      </div>
    </div>
  )
}
