import { useState, useEffect, useRef, useMemo } from 'react'
import { previewOpenRoute } from '../../services/openRoutePreview'
import './DesktopChatView.css'
import novaLogo from '../../assets/nova-logo.png'
import { MermaidBlock, ChartBlock } from '../chat/InteractiveBlocks.jsx'

/**
 * Lightweight, zero-dependency Markdown parser and code block formatter
 * Supports: Fenced code blocks with language & copy button, inline code,
 * bold, italic, bullet lists, numbered lists, blockquotes, headers.
 */
function MarkdownMessage({ content }) {
  if (!content) return null

  // Split into code blocks and normal text blocks
  const parts = []
  const codeBlockRegex = /```([a-zA-Z0-9_+-]*)\n([\s\S]*?)```/g
  let lastIndex = 0
  let match

  while ((match = codeBlockRegex.exec(content)) !== null) {
    if (match.index > lastIndex) {
      parts.push({ type: 'text', content: content.slice(lastIndex, match.index) })
    }
    parts.push({ type: 'code', lang: match[1] || 'plaintext', code: match[2] })
    lastIndex = codeBlockRegex.lastIndex
  }

  if (lastIndex < content.length) {
    parts.push({ type: 'text', content: content.slice(lastIndex) })
  }

  return (
    <div className="nova-markdown-body">
      {parts.map((part, idx) => {
        if (part.type === 'code') {
          const lang = String(part.lang || '').toLowerCase()
          if (lang === 'mermaid') {
            return <MermaidBlock key={idx} code={part.code} />
          }
          if (lang === 'chart') {
            return <ChartBlock key={idx} rawSpec={part.code} />
          }
          return <CodeBlock key={idx} code={part.code} lang={part.lang} />
        }
        return <TextSegment key={idx} rawText={part.content} />
      })}
    </div>
  )
}

function CodeBlock({ code, lang }) {
  const [copied, setCopied] = useState(false)

  const handleCopy = () => {
    navigator.clipboard?.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="nova-code-block-wrapper">
      <div className="nova-code-header">
        <span className="nova-code-lang">{lang || 'code'}</span>
        <button type="button" className="nova-code-copy-btn" onClick={handleCopy} title="Copy code">
          {copied ? (
            <>
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><polyline points="20 6 9 17 4 12" /></svg>
              <span>Copied!</span>
            </>
          ) : (
            <>
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2" /><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" /></svg>
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="nova-code-pre">
        <code>{code.trim()}</code>
      </pre>
    </div>
  )
}

function TextSegment({ rawText }) {
  const lines = rawText.split('\n')
  return (
    <>
      {lines.map((line, lIdx) => {
        const trimmed = line.trim()
        if (!trimmed) {
          return <div key={lIdx} className="nova-md-spacing" />
        }

        // Headers
        if (trimmed.startsWith('### ')) {
          return <h4 key={lIdx} className="nova-md-h4">{renderInline(trimmed.slice(4))}</h4>
        }
        if (trimmed.startsWith('## ')) {
          return <h3 key={lIdx} className="nova-md-h3">{renderInline(trimmed.slice(3))}</h3>
        }
        if (trimmed.startsWith('# ')) {
          return <h2 key={lIdx} className="nova-md-h2">{renderInline(trimmed.slice(2))}</h2>
        }

        // Blockquotes
        if (trimmed.startsWith('> ')) {
          return <blockquote key={lIdx} className="nova-md-quote">{renderInline(trimmed.slice(2))}</blockquote>
        }

        // Bullet lists
        if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
          return (
            <div key={lIdx} className="nova-md-bullet">
              <span className="nova-md-dot" />
              <span>{renderInline(trimmed.slice(2))}</span>
            </div>
          )
        }

        // Numbered list (e.g. 1. )
        const numMatch = trimmed.match(/^(\d+)\.\s+(.*)$/)
        if (numMatch) {
          return (
            <div key={lIdx} className="nova-md-num-item">
              <span className="nova-md-num-badge">{numMatch[1]}.</span>
              <span>{renderInline(numMatch[2])}</span>
            </div>
          )
        }

        return <p key={lIdx} className="nova-md-p">{renderInline(line)}</p>
      })}
    </>
  )
}

function renderInline(text) {
  // Simple tokenization for bold, italic, and inline code
  const tokens = []
  const inlineRegex = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g
  let lastIdx = 0
  let match

  while ((match = inlineRegex.exec(text)) !== null) {
    if (match.index > lastIdx) {
      tokens.push(text.slice(lastIdx, match.index))
    }
    const raw = match[1]
    if (raw.startsWith('`') && raw.endsWith('`')) {
      tokens.push(<code key={match.index} className="nova-inline-code">{raw.slice(1, -1)}</code>)
    } else if (raw.startsWith('**') && raw.endsWith('**')) {
      tokens.push(<strong key={match.index}>{raw.slice(2, -2)}</strong>)
    } else if (raw.startsWith('*') && raw.endsWith('*')) {
      tokens.push(<em key={match.index}>{raw.slice(1, -1)}</em>)
    }
    lastIdx = inlineRegex.lastIndex
  }

  if (lastIdx < text.length) {
    tokens.push(text.slice(lastIdx))
  }

  return tokens
}

export default function DesktopChatView({
  conversationMessages = [],
  activeChatId,
  chatHistory = [],
  onSelectChat,
  onNewChat,
  onDeleteChat,
  running = false,
  taskStatus = 'idle',
  taskEvents = [],
  activeMode = 'auto',
  onModeChange,
  selectedAccent,
  accentTheme = 'sage',
  darkMode = true,
  isDesktopApp = false,
  desktopConfig,
  onUpdateDesktopConfig,
  onToggleTheme,
  onSubmitTask,
  onStopTask,
  pendingApproval,
  onRespondApproval,
  onOpenFullWorkspace,
}) {
  const [inputPrompt, setInputPrompt] = useState('')
  const [showHistoryDrawer, setShowHistoryDrawer] = useState(false)
  const [copiedMsgId, setCopiedMsgId] = useState(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)
  const routePreview = useMemo(() => previewOpenRoute(inputPrompt), [inputPrompt])

  // Auto-focus on load
  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  // Auto-grow prompt textarea
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 120)}px`
  }, [inputPrompt])

  // Auto-scroll on new message
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [conversationMessages, taskEvents, running])

  const handleFormSubmit = (e) => {
    e.preventDefault()
    if (!inputPrompt.trim() || running) return
    onSubmitTask?.(inputPrompt.trim())
    setInputPrompt('')
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleFormSubmit(e)
    }
  }

  const handleCopyMessage = (msgId, text) => {
    navigator.clipboard?.writeText(text)
    setCopiedMsgId(msgId)
    setTimeout(() => setCopiedMsgId(null), 2000)
  }

  // Quick Action Suggestions
  const STARTER_SUGGESTIONS = [
    { label: '🎬 Open YouTube (Browser)', prompt: 'open YouTube' },
    { label: '💬 Open Discord (Desktop)', prompt: 'open Discord' },
    { label: '⏰ Remind me to review notes at 6 PM', prompt: 'Remind me to review notes at 6 PM' },
    { label: '📁 Find downloaded PDF documents', prompt: 'Find downloaded PDF documents on my computer' },
  ]

  const MINI_SIZES = [
    { id: 'S', label: 'Compact (380×520)', w: 380, h: 520 },
    { id: 'M', label: 'Standard (440×640)', w: 440, h: 640 },
    { id: 'L', label: 'Expanded (540×740)', w: 540, h: 740 },
  ]

  const handleResizeMini = (preset) => {
    window.pywebview?.api?.resize_window?.(preset.w, preset.h)
    onUpdateDesktopConfig?.({ mini_width: preset.w, mini_height: preset.h })
  }

  return (
    <div
      className={`nova-desktop-container ${darkMode ? 'theme-dark' : 'theme-light'}`}
      data-accent-theme={accentTheme}
      style={{ '--accent-color': selectedAccent?.primary || '#a68b64' }}
    >
      
      {/* ========================================================= */}
      {/* TOP HEADER: BRANDING, STATUS, SIZE & WINDOW CONTROLS      */}
      {/* ========================================================= */}
      <header className="nova-desktop-header pywebview-drag-region">
        <div className="nova-header-left">
          <img src={novaLogo} alt="NOVA" className="nova-header-logo" />
          <div className="nova-header-title-box">
            <span className="nova-header-name">NOVA</span>
            <span className="nova-header-badge">Mini</span>
          </div>

          {/* Status Indicator */}
          <div className={`nova-status-pill ${running ? 'is-running' : 'is-idle'}`}>
            <span className="nova-status-dot" />
            <span>{running ? (taskStatus === 'executing' ? 'Working…' : 'Thinking…') : 'Ready'}</span>
          </div>
        </div>

        <div className="nova-header-right" style={{ WebkitAppRegion: 'no-drag' }}>
          {/* Mode Selector */}
          <div className="nova-mode-pills" role="radiogroup" aria-label="Execution mode">
            <button
              type="button"
              className={`nova-mode-btn ${activeMode === 'auto' ? 'is-active' : ''}`}
              onClick={() => onModeChange?.('auto')}
              title="Auto: Multi-Agent Specialist Routing"
            >
              ✨ Auto
            </button>
            <button
              type="button"
              className={`nova-mode-btn ${activeMode === 'desktop' ? 'is-active' : ''}`}
              onClick={() => onModeChange?.('desktop')}
              title="Desktop: Native Windows Automation"
            >
              🖥️ Desktop
            </button>
            <button
              type="button"
              className={`nova-mode-btn ${activeMode === 'browser' ? 'is-active' : ''}`}
              onClick={() => onModeChange?.('browser')}
              title="Browser: Playwright & Brave Controller"
            >
              🌐 Browser
            </button>
          </div>

          {/* Conversation History Drawer Button */}
          <button
            type="button"
            className={`nova-icon-btn ${showHistoryDrawer ? 'is-active' : ''}`}
            onClick={() => setShowHistoryDrawer(!showHistoryDrawer)}
            title="Chat History"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
          </button>

          {/* Theme Toggle */}
          <button
            type="button"
            className="nova-icon-btn"
            onClick={onToggleTheme}
            title={darkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
          >
            {darkMode ? (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>
            ) : (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
            )}
          </button>

          {/* Adjustable Mini Panel Size Presets */}
          {isDesktopApp && (
            <div className="nova-mode-pills" role="group" aria-label="Mini panel size">
              {MINI_SIZES.map((preset) => {
                const active = desktopConfig?.mini_width === preset.w && desktopConfig?.mini_height === preset.h
                return (
                  <button
                    key={preset.id}
                    type="button"
                    className={`nova-mode-btn ${active ? 'is-active' : ''}`}
                    onClick={() => handleResizeMini(preset)}
                    title={preset.label}
                  >
                    {preset.id}
                  </button>
                )
              })}
            </div>
          )}

          {/* CRITICAL BUTTON: OPEN FULL WORKSPACE */}
          <button
            type="button"
            className="nova-open-workspace-btn"
            onClick={onOpenFullWorkspace}
            title="Open complete local workspace website"
          >
            <span>Full App</span>
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
              <polyline points="15 3 21 3 21 9" />
              <line x1="10" y1="14" x2="21" y2="3" />
            </svg>
          </button>

          {isDesktopApp && (
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '2px', marginLeft: '2px' }}>
              <button
                type="button"
                className="nova-icon-btn"
                onClick={() => window.pywebview?.api?.minimize?.()}
                title="Minimize"
                aria-label="Minimize mini panel"
              >
                <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6"><line x1="2" y1="6" x2="10" y2="6" /></svg>
              </button>
              <button
                type="button"
                className="nova-icon-btn"
                onClick={() => window.pywebview?.api?.close?.()}
                title="Close"
                aria-label="Close mini panel"
              >
                <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"><line x1="2.5" y1="2.5" x2="9.5" y2="9.5" /><line x1="9.5" y1="2.5" x2="2.5" y2="9.5" /></svg>
              </button>
            </div>
          )}
        </div>
      </header>

      {/* ========================================================= */}
      {/* HISTORY DRAWER (COLLAPSIBLE SIDEBAR)                      */}
      {/* ========================================================= */}
      {showHistoryDrawer && (
        <aside className="nova-history-drawer">
          <div className="nova-history-header">
            <span>Conversations</span>
            <button type="button" className="nova-new-chat-btn" onClick={() => { onNewChat?.(); setShowHistoryDrawer(false); }}>
              + New Chat
            </button>
          </div>
          <div className="nova-history-list">
            {chatHistory.length === 0 ? (
              <div className="nova-history-empty">No previous chats recorded.</div>
            ) : (
              chatHistory.map((chat) => (
                <div
                  key={chat.id}
                  className={`nova-history-item ${chat.id === activeChatId ? 'is-selected' : ''}`}
                  onClick={() => { onSelectChat?.(chat.id); setShowHistoryDrawer(false); }}
                >
                  <div className="nova-history-title">{chat.title || 'Untitled Session'}</div>
                  <div className="nova-history-date">{chat.created_at ? new Date(chat.created_at).toLocaleDateString() : 'Recent'}</div>
                  {onDeleteChat && (
                    <button
                      type="button"
                      className="nova-history-del-btn"
                      onClick={(e) => { e.stopPropagation(); onDeleteChat(chat.id); }}
                      title="Delete chat"
                    >
                      ×
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </aside>
      )}

      {/* ========================================================= */}
      {/* CONVERSATION AREA                                         */}
      {/* ========================================================= */}
      <main className="nova-desktop-feed">
        {conversationMessages.length === 0 ? (
          <div className="nova-desktop-empty">
            <img src={novaLogo} alt="NOVA" className="nova-empty-logo" />
            <h1 className="nova-empty-title">What can NOVA do for you?</h1>
            <p className="nova-empty-subtitle">
              Your autonomous desktop companion. Capable of native Windows desktop control,
              file workflows, reminders, and web intelligence.
            </p>

            <div className="nova-starter-grid">
              {STARTER_SUGGESTIONS.map((item, idx) => (
                <button
                  key={idx}
                  type="button"
                  className="nova-starter-card"
                  onClick={() => onSubmitTask?.(item.prompt)}
                >
                  <span>{item.label}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="nova-message-stream">
            {conversationMessages.map((msg, index) => {
              const isUser = msg.role === 'user' || msg.role === 'you'
              const msgId = msg.id || index

              return (
                <article key={msgId} className={`nova-message-row ${isUser ? 'is-user-row' : 'is-assistant-row'}`}>
                  {!isUser && (
                    <div className="nova-msg-avatar">
                      <img src={novaLogo} alt="NOVA" />
                    </div>
                  )}

                  <div className={`nova-msg-bubble ${isUser ? 'is-user-bubble' : 'is-assistant-bubble'}`}>
                    {isUser ? (
                      <p className="nova-user-text">{msg.content}</p>
                    ) : (
                      <>
                        <MarkdownMessage content={msg.content} />
                        <div className="nova-msg-actions">
                          <button
                            type="button"
                            className="nova-action-copy-btn"
                            onClick={() => handleCopyMessage(msgId, msg.content)}
                            title="Copy response"
                          >
                            {copiedMsgId === msgId ? '✓ Copied' : 'Copy'}
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                </article>
              )
            })}

            {/* LIVE TOOL EXECUTION EVENTS CARD */}
            {running && taskEvents && taskEvents.length > 0 && (
              <div className="nova-tool-activity-card">
                <div className="nova-tool-card-header">
                  <span className="nova-tool-pulse-dot" />
                  <span className="nova-tool-header-title">AGENT ACTIVITY & TOOLS</span>
                </div>
                <div className="nova-tool-events-list">
                  {taskEvents.slice(-4).map((evt, eIdx) => (
                    <div key={eIdx} className="nova-tool-event-item">
                      <span className="nova-tool-event-chevron">›</span>
                      <span className="nova-tool-event-text">
                        {typeof evt === 'string' ? evt : (evt.message || evt.detail || evt.type || JSON.stringify(evt))}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* ACTION CONFIRMATION & APPROVAL CARD */}
            {pendingApproval && (
              <div className="nova-approval-card" role="alertdialog">
                <div className="nova-approval-badge">SAFETY CHECK REQUIRED</div>
                <h3 className="nova-approval-title">Approval Needed</h3>
                <p className="nova-approval-desc">{pendingApproval.reason || 'NOVA requested permission to perform a high-impact operation.'}</p>
                <div className="nova-approval-action-box">
                  <div className="nova-approval-action-label">PROPOSED ACTION</div>
                  <div className="nova-approval-action-text">{pendingApproval.objective}</div>
                </div>
                <div className="nova-approval-btn-group">
                  <button type="button" className="nova-approval-decline" onClick={() => onRespondApproval?.('deny')}>
                    Decline
                  </button>
                  <button type="button" className="nova-approval-accept" onClick={() => onRespondApproval?.('approve')}>
                    Approve Action
                  </button>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>
        )}
      </main>

      {/* ========================================================= */}
      {/* FROSTED GLASS LIVE STATUS PILL                            */}
      {/* ========================================================= */}
      {running && (
        <div className="nova-glass-status-pill" role="status" aria-live="polite">
          <span className="nova-glass-status-dot" />
          <span className="nova-glass-status-text">
            {taskEvents && taskEvents.length > 0
              ? (() => {
                  const last = taskEvents[taskEvents.length - 1]
                  return typeof last === 'string' ? last : (last.message || last.detail || last.type || 'Working…')
                })()
              : 'NOVA is thinking…'}
          </span>
        </div>
      )}

      {/* ========================================================= */}
      {/* PROMPT INPUT BAR                                          */}
      {/* ========================================================= */}
      <footer className="nova-desktop-footer">
        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginBottom: '6px' }}>
          <button
            type="button"
            className="nova-mode-btn"
            onClick={() => onSubmitTask?.('What is on my clipboard?')}
            title="Check latest clipboard item"
          >
            Clipboard
          </button>
          <button
            type="button"
            className="nova-mode-btn"
            onClick={() => fetch('http://127.0.0.1:8000/api/system/action', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'play_pause' }) }).catch(() => {})}
            title="Toggle media playback"
          >
            Play/Pause
          </button>
          <button
            type="button"
            className="nova-mode-btn"
            onClick={() => fetch('http://127.0.0.1:8000/api/reminders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ natural_time: '5 minute timer in 5 minutes' }) }).catch(() => {})}
            title="Set quick 5-minute timer"
          >
            +5m Timer
          </button>
          <button
            type="button"
            className="nova-mode-btn"
            onClick={() => onSubmitTask?.('Capture my screen and help me with what is visible.')}
            title="Ask NOVA about your screen"
          >
            Ask Screen
          </button>
        </div>
        <form className="nova-prompt-form" onSubmit={handleFormSubmit}>
          <div className={`nova-input-shell ${running ? 'is-running' : ''}`}>
            <textarea
              ref={inputRef}
              rows={1}
              value={inputPrompt}
              onChange={(e) => setInputPrompt(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask NOVA anything, set a reminder, or run a desktop task…"
              className="nova-prompt-textarea"
              disabled={running}
            />

            <div className="nova-input-controls">
              <span className="nova-input-hint">
                {routePreview ? `${routePreview.icon} Routes to ${routePreview.label}` : 'Enter to send • Shift+Enter for newline'}
              </span>

              {running ? (
                <button type="button" className="nova-stop-btn" onClick={onStopTask} title="Stop Task">
                  <span className="nova-stop-square" />
                  <span>Stop</span>
                </button>
              ) : (
                <button
                  type="submit"
                  className="nova-send-btn"
                  disabled={!inputPrompt.trim()}
                  title="Send to NOVA"
                >
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                    <line x1="22" y1="2" x2="11" y2="13" />
                    <polygon points="22 2 15 22 11 13 2 9 22 2" />
                  </svg>
                </button>
              )}
            </div>
          </div>
        </form>
      </footer>

    </div>
  )
}
