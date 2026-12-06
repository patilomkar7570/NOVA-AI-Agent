import { useEffect, useMemo, useState } from 'react'
import { previewOpenRoute } from '../../services/openRoutePreview'
import './CommandPaletteModal.css'

export default function CommandPaletteModal({
  isOpen,
  onClose,
  onRunPrompt,
  onTriggerDictate,
  onOpenHub,
  onToggleAmbient,
  ambientKind,
  onStartFocus,
  onUndoLast,
  onExportChat,
}) {
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const isMac = typeof navigator !== 'undefined' && /mac/i.test(navigator.platform || navigator.userAgent || '')
  const shortcutLabel = isMac ? 'Cmd+K' : 'Ctrl+K'

  const quickActions = useMemo(() => [
    { id: 'youtube', label: 'Open YouTube (Browser)', group: 'Web', prompt: 'open YouTube', run: () => { onClose(); onRunPrompt('open YouTube') } },
    { id: 'discord', label: 'Open Discord (Desktop)', group: 'Desktop', prompt: 'open Discord', run: () => { onClose(); onRunPrompt('open Discord') } },
    { id: 'dictate', label: 'Start Voice Dictation (Alt+V)', group: 'Voice', run: () => { onClose(); onTriggerDictate() } },
    { id: 'focus25', label: 'Start 25-Min Focus + DND', group: 'Focus', run: () => { onClose(); onStartFocus(25) } },
    { id: 'ambient', label: ambientKind ? `Stop Ambient Audio (${ambientKind})` : 'Play Ambient Focus Rain Sound', group: 'Focus', run: () => { onToggleAmbient(ambientKind ? '' : 'rain') } },
    { id: 'screen', label: 'Ask NOVA About My Screen', group: 'Context', prompt: 'Capture and explain what is currently on my screen', run: () => { onClose(); onRunPrompt('Capture and explain what is currently on my screen') } },
    { id: 'doctor', label: 'Run Laptop Performance Doctor', group: 'System', prompt: 'Why is my laptop lagging?', run: () => { onClose(); onRunPrompt('Why is my laptop lagging?') } },
    { id: 'git', label: 'Summarize Uncommitted Git Changes', group: 'Coder', prompt: 'git status', run: () => { onClose(); onRunPrompt('git status') } },
    { id: 'organize', label: 'Analyze & Clean Up Downloads Folder', group: 'Files', run: () => { onClose(); onOpenHub('power') } },
    { id: 'undo', label: 'Undo Last Reversible Action', group: 'Safety', run: () => { onClose(); onUndoLast() } },
    ...(onExportChat ? [{ id: 'export', label: 'Export Chat (PDF / DOCX / PPTX / HTML)', group: 'Share', run: () => { onClose(); onExportChat() } }] : []),
    { id: 'hub', label: 'Open Assistant Hub (Reminders, Clipboard, Watchers)', group: 'Hub', run: () => { onClose(); onOpenHub() } },
  ], [ambientKind, onClose, onExportChat, onOpenHub, onRunPrompt, onStartFocus, onToggleAmbient, onTriggerDictate, onUndoLast])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return quickActions
    return quickActions.filter((a) => (
      a.label.toLowerCase().includes(q) || a.group.toLowerCase().includes(q)
    ))
  }, [query, quickActions])

  const routePreview = useMemo(() => previewOpenRoute(query), [query])

  useEffect(() => {
    if (isOpen) {
      setQuery('')
      setSelectedIndex(0)
    }
  }, [isOpen])

  useEffect(() => {
    setSelectedIndex(0)
  }, [query])

  if (!isOpen) return null

  const handleKeyDown = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
      return
    }
    if (e.key === 'ArrowDown' && filtered.length > 0) {
      e.preventDefault()
      setSelectedIndex((i) => (i + 1) % filtered.length)
      return
    }
    if (e.key === 'ArrowUp' && filtered.length > 0) {
      e.preventDefault()
      setSelectedIndex((i) => (i - 1 + filtered.length) % filtered.length)
      return
    }
    if (e.key === 'Tab' && filtered[selectedIndex]?.prompt) {
      e.preventDefault()
      setQuery(filtered[selectedIndex].prompt)
      return
    }
    if (e.key === 'Enter') {
      e.preventDefault()
      if (query.trim()) {
        onClose()
        onRunPrompt(query.trim())
      } else if (filtered[selectedIndex]) {
        filtered[selectedIndex].run()
      }
    }
  }

  return (
    <div className="nova-palette-backdrop" onClick={onClose} role="presentation">
      <div className="nova-palette-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="NOVA Quick Command Palette">
        <div className="nova-palette-input-row">
          <span className="nova-palette-kbd">{shortcutLabel}</span>
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a command (e.g. open YouTube, open Discord) or pick a tool…"
          />
          {routePreview && (
            <span className={`nova-palette-route-badge is-${routePreview.target}`} title={`Routes directly to ${routePreview.label}`}>
              {routePreview.icon} {routePreview.label}
            </span>
          )}
          {query.trim() && (
            <button type="button" className="nova-palette-run" onClick={() => { onClose(); onRunPrompt(query.trim()) }}>
              Ask NOVA ↵
            </button>
          )}
        </div>

        <div className="nova-palette-list">
          {filtered.length > 0 ? filtered.map((item, idx) => (
            <button
              key={item.id}
              type="button"
              className={`nova-palette-item ${idx === selectedIndex ? 'is-selected' : ''}`}
              onMouseEnter={() => setSelectedIndex(idx)}
              onClick={item.run}
            >
              <span>{item.label}</span>
              <span className="nova-palette-group">{item.group}</span>
            </button>
          )) : (
            <div className="nova-palette-empty">
              Press <strong>Enter</strong> to run “{query.trim()}”
            </div>
          )}
        </div>

        <div className="nova-palette-footer">
          <span>↑↓ Navigate</span>
          <span>Tab Autocomplete</span>
          <span>Enter Run</span>
          <span>Esc Close</span>
        </div>
      </div>
    </div>
  )
}
