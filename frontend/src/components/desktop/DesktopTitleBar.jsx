import { useState } from 'react'
import './DesktopTitleBar.css'
import novaLogo from '../../assets/nova-logo.png'

export default function DesktopTitleBar({ title = 'NOVA' }) {
  const [maximized, setMaximized] = useState(false)

  const handleMinimize = () => {
    window.pywebview?.api?.minimize?.()
  }

  const handleToggleMaximize = async () => {
    if (window.pywebview?.api?.toggle_maximize) {
      const next = await window.pywebview.api.toggle_maximize()
      setMaximized(Boolean(next))
    }
  }

  const handleClose = () => {
    if (window.pywebview?.api?.close) {
      window.pywebview.api.close()
    } else {
      window.close()
    }
  }

  return (
    <header
      className="nova-desktop-titlebar pywebview-drag-region"
      onDoubleClick={handleToggleMaximize}
      role="banner"
      aria-label="Window title bar"
    >
      <div className="nova-titlebar-brand">
        <img src={novaLogo} alt="NOVA" className="nova-titlebar-logo" />
        <span className="nova-titlebar-title">{title}</span>
      </div>

      <div className="nova-titlebar-controls">
        <button
          type="button"
          className="nova-titlebar-btn"
          onClick={handleMinimize}
          title="Minimize"
          aria-label="Minimize window"
        >
          <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5">
            <line x1="2" y1="6" x2="10" y2="6" />
          </svg>
        </button>

        <button
          type="button"
          className="nova-titlebar-btn"
          onClick={handleToggleMaximize}
          title={maximized ? 'Restore' : 'Maximize'}
          aria-label={maximized ? 'Restore window' : 'Maximize window'}
        >
          {maximized ? (
            <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.3">
              <rect x="2" y="4" width="6" height="6" rx="1" />
              <path d="M4 4V2.5A.5.5 0 0 1 4.5 2H9.5a.5.5 0 0 1 .5.5v5a.5.5 0 0 1-.5.5H8" />
            </svg>
          ) : (
            <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.3">
              <rect x="2" y="2" width="8" height="8" rx="1.2" />
            </svg>
          )}
        </button>

        <button
          type="button"
          className="nova-titlebar-btn is-close"
          onClick={handleClose}
          title="Close"
          aria-label="Close window"
        >
          <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
            <line x1="2.5" y1="2.5" x2="9.5" y2="9.5" />
            <line x1="9.5" y1="2.5" x2="2.5" y2="9.5" />
          </svg>
        </button>
      </div>
    </header>
  )
}
