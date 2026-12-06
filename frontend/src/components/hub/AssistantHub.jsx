import { useCallback, useEffect, useState } from 'react'
import './AssistantHub.css'
import PlatformPowerTabs from './PlatformPowerTabs.jsx'

const API = 'http://127.0.0.1:8000'

const TABS = [
  { id: 'reminders', label: 'Reminders' },
  { id: 'clipboard', label: 'Clipboard (20)' },
  { id: 'notes', label: 'Notes & Agenda' },
  { id: 'routines', label: 'Routines' },
  { id: 'screen', label: 'Screen & Docs' },
  { id: 'system', label: 'Media & PC' },
  { id: 'power', label: 'Power & Code' },
  { id: 'remote', label: 'Web & Remote' },
  { id: 'rag', label: 'Knowledge & RAG' },
  { id: 'dev', label: 'Dev Sandbox' },
  { id: 'automation', label: 'Watchers & MCP' },
  { id: 'security', label: 'Vault & Security' },
  { id: 'prefs', label: 'Preferences' },
]

export default function AssistantHub({ onAskNova, initialTab = 'reminders', onToggleAmbient, ambientKind = '', embedded = false }) {
  const [tab, setTab] = useState(initialTab)
  const [statusMsg, setStatusMsg] = useState('')

  // Reminders
  const [reminders, setReminders] = useState([])
  const [remText, setRemText] = useState('')

  // Clipboard
  const [clipItems, setClipItems] = useState([])

  // Notes & Calendar
  const [notes, setNotes] = useState([])
  const [noteTitle, setNoteTitle] = useState('')
  const [noteBody, setNoteBody] = useState('')
  const [events, setEvents] = useState([])
  const [evtTitle, setEvtTitle] = useState('')
  const [evtDate, setEvtDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [evtTime, setEvtTime] = useState('18:00')

  // Routines
  const [routines, setRoutines] = useState([])
  const [rtName, setRtName] = useState('')
  const [rtUrl, setRtUrl] = useState('')
  const [rtMins, setRtMins] = useState('25')

  // Screen & Docs
  const [screenPreview, setScreenPreview] = useState('')
  const [docPath, setDocPath] = useState('')
  const [docText, setDocText] = useState('')

  // System & Media
  const [pcStats, setPcStats] = useState(null)

  // Preferences
  const [prefs, setPrefs] = useState([])
  const [prefKey, setPrefKey] = useState('')
  const [prefVal, setPrefVal] = useState('')

  // Power & Code + Web & Remote
  const [orgFolder, setOrgFolder] = useState('')
  const [orgAnalysis, setOrgAnalysis] = useState(null)
  const [orgPreview, setOrgPreview] = useState(null)
  const [undoList, setUndoList] = useState([])
  const [codeQuery, setCodeQuery] = useState('')
  const [codeResults, setCodeResults] = useState([])
  const [gitInfo, setGitInfo] = useState(null)
  const [doctorInfo, setDoctorInfo] = useState(null)
  const [watchers, setWatchers] = useState([])
  const [watchLabel, setWatchLabel] = useState('')
  const [watchUrl, setWatchUrl] = useState('')
  const [digestUrl, setDigestUrl] = useState('')
  const [digestResult, setDigestResult] = useState(null)
  const [emailTo, setEmailTo] = useState('')
  const [emailSubj, setEmailSubj] = useState('')
  const [emailBody, setEmailBody] = useState('')
  const [imgPrompt, setImgPrompt] = useState('')
  const [imgResult, setImgResult] = useState('')
  const [remotePin, setRemotePin] = useState('')

  const flash = (msg) => {
    setStatusMsg(msg)
    setTimeout(() => setStatusMsg(''), 3200)
  }

  const loadAll = useCallback(async () => {
    try {
      const [r1, r2, r3, r4, r5, r6] = await Promise.all([
        fetch(`${API}/api/reminders`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/clipboard`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/notes`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/calendar`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/routines`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/preferences`).then((r) => r.json()).catch(() => ({})),
      ])
      if (r1.reminders) setReminders(r1.reminders)
      if (r2.items) setClipItems(r2.items)
      if (r3.notes) setNotes(r3.notes)
      if (r4.events) setEvents(r4.events)
      if (r5.routines) setRoutines(r5.routines)
      if (r6.preferences) setPrefs(r6.preferences)
    } catch {
      // Backend might be offline
    }
  }, [])

  useEffect(() => {
    setTab(initialTab)
  }, [initialTab])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const loadPowerAndRemote = useCallback(async () => {
    try {
      const [uRes, wRes, pRes] = await Promise.all([
        fetch(`${API}/api/actions/undo`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/watchers`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/remote/pin`).then((r) => r.json()).catch(() => ({})),
      ])
      if (uRes.actions) setUndoList(uRes.actions)
      if (wRes.watchers) setWatchers(wRes.watchers)
      if (pRes.pin) setRemotePin(pRes.pin)
    } catch {
      // offline
    }
  }, [])

  useEffect(() => {
    if (tab === 'power' || tab === 'remote') loadPowerAndRemote()
  }, [tab, loadPowerAndRemote])

  // Handlers
  const addNaturalReminder = async (input) => {
    const text = (input || remText).trim()
    if (!text) return
    const res = await fetch(`${API}/api/reminders`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ natural_time: text }),
    }).then((r) => r.json())
    if (res.ok) {
      setRemText('')
      flash('Reminder scheduled.')
      loadAll()
    } else {
      flash(res.error || 'Try e.g. "Call Alex in 15 minutes" or "Review notes at 6:30 pm"')
    }
  }

  const removeReminder = async (id) => {
    await fetch(`${API}/api/reminders/${id}`, { method: 'DELETE' })
    loadAll()
  }

  const copyClip = async (content) => {
    await fetch(`${API}/api/clipboard/copy`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    })
    flash('Copied to clipboard.')
  }

  const clearClips = async () => {
    await fetch(`${API}/api/clipboard`, { method: 'DELETE' })
    setClipItems([])
    flash('Clipboard history cleared.')
  }

  const createNote = async (e) => {
    e.preventDefault()
    if (!noteTitle.trim() && !noteBody.trim()) return
    await fetch(`${API}/api/notes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: noteTitle || 'Quick Note', content: noteBody }),
    })
    setNoteTitle('')
    setNoteBody('')
    flash('Note saved.')
    loadAll()
  }

  const removeNote = async (id) => {
    await fetch(`${API}/api/notes/${id}`, { method: 'DELETE' })
    loadAll()
  }

  const createEvent = async (e) => {
    e.preventDefault()
    if (!evtTitle.trim() || !evtDate) return
    await fetch(`${API}/api/calendar`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: evtTitle, event_date: evtDate, event_time: evtTime }),
    })
    setEvtTitle('')
    flash('Event added to agenda.')
    loadAll()
  }

  const removeEvent = async (id) => {
    await fetch(`${API}/api/calendar/${id}`, { method: 'DELETE' })
    loadAll()
  }

  const triggerRoutine = async (id) => {
    const res = await fetch(`${API}/api/routines/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
    }).then((r) => r.json())
    flash(res.ok ? `Ran "${res.routine}": ${(res.results || []).join(', ')}` : (res.error || 'Failed'))
    loadAll()
  }

  const createRoutine = async (e) => {
    e.preventDefault()
    if (!rtName.trim()) return
    const steps = []
    if (rtUrl.trim()) steps.push({ type: 'url', url: rtUrl.trim() })
    if (Number(rtMins) > 0) steps.push({ type: 'timer', minutes: Number(rtMins), label: `${rtName.trim()} Timer` })
    steps.push({ type: 'notify', message: `Routine "${rtName.trim()}" started.` })
    await fetch(`${API}/api/routines`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: rtName.trim(), description: 'Custom workflow', steps }),
    })
    setRtName('')
    setRtUrl('')
    flash('Routine saved.')
    loadAll()
  }

  const removeRoutine = async (id) => {
    await fetch(`${API}/api/routines/${id}`, { method: 'DELETE' })
    loadAll()
  }

  const captureScreen = async () => {
    const res = await fetch(`${API}/api/screen/capture`, { method: 'POST' }).then((r) => r.json())
    if (res.ok) {
      setScreenPreview(res.image_data_url)
      flash(`Captured ${res.width}×${res.height} screen.`)
    }
  }

  const extractDoc = async (e) => {
    e.preventDefault()
    if (!docPath.trim()) return
    const res = await fetch(`${API}/api/docs/extract`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ file_path: docPath.trim() }),
    }).then((r) => r.json())
    if (res.ok) {
      setDocText(res.text)
      flash(`Loaded ${res.source} (${res.chars} chars).`)
    } else {
      flash(res.error || 'Could not read document.')
    }
  }

  const runSystemAction = async (action) => {
    const res = await fetch(`${API}/api/system/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    }).then((r) => r.json())
    if (action === 'system_health' && res.ok) {
      setPcStats(res.data)
    } else if (res.ok) {
      flash(res.message || 'Done.')
    }
  }

  const savePref = async (e) => {
    e.preventDefault()
    if (!prefKey.trim() || !prefVal.trim()) return
    await fetch(`${API}/api/preferences`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key: prefKey.trim(), value: prefVal.trim() }),
    })
    setPrefKey('')
    setPrefVal('')
    flash('Preference saved.')
    loadAll()
  }

  const removePref = async (key) => {
    await fetch(`${API}/api/preferences/${encodeURIComponent(key)}`, { method: 'DELETE' })
    loadAll()
  }

  const exportNoteMd = (note) => {
    const blob = new Blob([`# ${note.title}\n\n${note.content || ''}`], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${(note.title || 'note').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.md`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    flash('Exported note as Markdown.')
  }

  return (
    <section className={`section-page nova-hub-page ${embedded ? 'is-embedded' : ''}`}>
      {!embedded && (
        <div className="nova-hub-header">
          <div>
            <p className="eyebrow">DESKTOP INTEGRATIONS</p>
            <h1>Assistant Hub.</h1>
          </div>
          {statusMsg && <div className="nova-hub-toast">{statusMsg}</div>}
        </div>
      )}
      {embedded && statusMsg && <div className="nova-hub-toast" style={{ alignSelf: 'flex-end' }}>{statusMsg}</div>}

      <div className="nova-hub-kpi-strip">
        <button type="button" className={`nova-hub-kpi ${tab === 'reminders' ? 'is-active' : ''}`} onClick={() => setTab('reminders')}>
          <span className="nova-hub-kpi-label">REMINDERS</span>
          <span className="nova-hub-kpi-val">{reminders.filter((r) => r.status === 'pending').length}</span>
        </button>
        <button type="button" className={`nova-hub-kpi ${tab === 'clipboard' ? 'is-active' : ''}`} onClick={() => setTab('clipboard')}>
          <span className="nova-hub-kpi-label">CLIPBOARD</span>
          <span className="nova-hub-kpi-val">{clipItems.length}/20</span>
        </button>
        <button type="button" className={`nova-hub-kpi ${tab === 'notes' ? 'is-active' : ''}`} onClick={() => setTab('notes')}>
          <span className="nova-hub-kpi-label">NOTES &amp; EVENTS</span>
          <span className="nova-hub-kpi-val">{notes.length + events.length}</span>
        </button>
        <button type="button" className={`nova-hub-kpi ${tab === 'routines' ? 'is-active' : ''}`} onClick={() => setTab('routines')}>
          <span className="nova-hub-kpi-label">ROUTINES</span>
          <span className="nova-hub-kpi-val">{routines.length}</span>
        </button>
      </div>

      <div className="settings-tabs nova-hub-tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? 'active' : ''}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="nova-hub-body">
        {tab === 'reminders' && (
          <div className="nova-hub-grid">
            <div className="settings-card nova-hub-card">
              <h2>Reminders & Timers</h2>
              <p className="nova-hub-sub">Type naturally like "Call Alex in 15 minutes" or "Standup at 10:30 am". Fires Windows toast + Companion bubble.</p>
              <div className="nova-hub-row">
                <input
                  className="nova-hub-input"
                  value={remText}
                  onChange={(e) => setRemText(e.target.value)}
                  placeholder="e.g. Water in 20m / 6pm"
                  onKeyDown={(e) => e.key === 'Enter' && addNaturalReminder()}
                />
                <button type="button" className="nova-hub-btn primary" onClick={() => addNaturalReminder()}>Set</button>
              </div>
              <div className="nova-hub-chips">
                {[5, 15, 25, 45].map((m) => (
                  <button key={m} type="button" className="nova-hub-chip" onClick={() => addNaturalReminder(`${m} minute timer in ${m} minutes`)}>
                    +{m}m Timer
                  </button>
                ))}
              </div>
              <div className="nova-hub-list">
                {reminders.length === 0 && <div className="nova-hub-empty">No reminders scheduled.</div>}
                {reminders.map((r) => (
                  <div key={r.id} className="nova-hub-item">
                    <div>
                      <strong>{r.title}</strong>
                      <small>{new Date(r.due_ts * 1000).toLocaleString()} · {r.status}</small>
                    </div>
                    <button type="button" className="nova-hub-btn ghost" onClick={() => removeReminder(r.id)}>Delete</button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === 'clipboard' && (
          <div className="settings-card nova-hub-card">
            <div className="nova-hub-card-top">
              <div>
                <h2>Clipboard Intelligence (Last 20)</h2>
                <p className="nova-hub-sub">Automatically tracks your last 20 copied items and lets you act on them with NOVA.</p>
              </div>
              <div className="nova-hub-row">
                <button type="button" className="nova-hub-btn ghost" onClick={loadAll}>Refresh</button>
                <button type="button" className="nova-hub-btn ghost" onClick={clearClips}>Clear</button>
              </div>
            </div>
            <div className="nova-hub-list">
              {clipItems.length === 0 && <div className="nova-hub-empty">Copy any text, URL, or error and it will appear here.</div>}
              {clipItems.map((c) => (
                <div key={c.id} className="nova-hub-item">
                  <div className="nova-hub-clip-copy">
                    <span className="nova-hub-badge">{c.kind}</span>
                    <code>{c.preview}</code>
                  </div>
                  <div className="nova-hub-actions">
                    <button type="button" className="nova-hub-btn ghost" onClick={() => copyClip(c.content)}>Copy</button>
                    <button
                      type="button"
                      className="nova-hub-btn primary"
                      onClick={() => onAskNova?.(`Explain or improve this ${c.kind} from my clipboard:\n\n${c.content.slice(0, 2000)}`)}
                    >
                      Ask NOVA
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'notes' && (
          <div className="nova-hub-two-col">
            <div className="settings-card nova-hub-card">
              <h2>Quick Notes</h2>
              <form className="nova-hub-form" onSubmit={createNote}>
                <input className="nova-hub-input" value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} placeholder="Note title" />
                <textarea className="nova-hub-textarea" rows={3} value={noteBody} onChange={(e) => setNoteBody(e.target.value)} placeholder="Write markdown or quick thoughts..." />
                <button type="submit" className="nova-hub-btn primary">Save Note</button>
              </form>
              <div className="nova-hub-list">
                {notes.map((n) => (
                  <div key={n.id} className="nova-hub-item">
                    <div>
                      <strong>{n.title}</strong>
                      <small>{n.content.slice(0, 110)}</small>
                    </div>
                    <div className="nova-hub-actions">
                      <button type="button" className="nova-hub-btn ghost" onClick={() => exportNoteMd(n)}>Export .md</button>
                      <button type="button" className="nova-hub-btn ghost" onClick={() => removeNote(n.id)}>Delete</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="settings-card nova-hub-card">
              <h2>Local Calendar & Agenda</h2>
              <form className="nova-hub-form" onSubmit={createEvent}>
                <input className="nova-hub-input" value={evtTitle} onChange={(e) => setEvtTitle(e.target.value)} placeholder="Event title" />
                <div className="nova-hub-row">
                  <input type="date" className="nova-hub-input" value={evtDate} onChange={(e) => setEvtDate(e.target.value)} />
                  <input type="time" className="nova-hub-input" value={evtTime} onChange={(e) => setEvtTime(e.target.value)} />
                </div>
                <button type="submit" className="nova-hub-btn primary">Add Event</button>
              </form>
              <div className="nova-hub-list">
                {events.map((ev) => (
                  <div key={ev.id} className="nova-hub-item">
                    <div>
                      <strong>{ev.title}</strong>
                      <small>{ev.event_date} {ev.event_time}</small>
                    </div>
                    <button type="button" className="nova-hub-btn ghost" onClick={() => removeEvent(ev.id)}>Delete</button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === 'routines' && (
          <div className="nova-hub-two-col">
            <div className="settings-card nova-hub-card">
              <h2>Saved Workflows</h2>
              <div className="nova-hub-list">
                {routines.map((rt) => (
                  <div key={rt.id} className="nova-hub-item">
                    <div>
                      <strong>{rt.name}</strong>
                      <small>{rt.description || `${rt.steps?.length || 0} step(s)`}</small>
                    </div>
                    <div className="nova-hub-actions">
                      <button type="button" className="nova-hub-btn primary" onClick={() => triggerRoutine(rt.id)}>Run</button>
                      <button type="button" className="nova-hub-btn ghost" onClick={() => removeRoutine(rt.id)}>Delete</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="settings-card nova-hub-card">
              <h2>Create Routine</h2>
              <form className="nova-hub-form" onSubmit={createRoutine}>
                <input className="nova-hub-input" value={rtName} onChange={(e) => setRtName(e.target.value)} placeholder="Routine name (e.g. Study Mode)" />
                <input className="nova-hub-input" value={rtUrl} onChange={(e) => setRtUrl(e.target.value)} placeholder="Optional URL to open (https://...)" />
                <input className="nova-hub-input" type="number" value={rtMins} onChange={(e) => setRtMins(e.target.value)} placeholder="Focus timer minutes (0 to skip)" />
                <button type="submit" className="nova-hub-btn primary">Save Routine</button>
              </form>
            </div>
          </div>
        )}

        {tab === 'screen' && (
          <div className="nova-hub-two-col">
            <div className="settings-card nova-hub-card">
              <h2>Screen Capture Q&A</h2>
              <p className="nova-hub-sub">Capture your screen and send it directly to NOVA for analysis.</p>
              <div className="nova-hub-row">
                <button type="button" className="nova-hub-btn primary" onClick={captureScreen}>Capture Screen</button>
                {screenPreview && (
                  <button
                    type="button"
                    className="nova-hub-btn ghost"
                    onClick={() => onAskNova?.('Analyze what is currently visible on my screen and help me with the next step.')}
                  >
                    Ask NOVA About Screen
                  </button>
                )}
              </div>
              {screenPreview && <img src={screenPreview} alt="Screen capture preview" className="nova-hub-screen-img" />}
            </div>

            <div className="settings-card nova-hub-card">
              <h2>Local Document Q&A</h2>
              <p className="nova-hub-sub">Extract text from PDF, DOCX, CSV, TXT, or code files and ask NOVA to summarize or analyze.</p>
              <form className="nova-hub-form" onSubmit={extractDoc}>
                <input className="nova-hub-input" value={docPath} onChange={(e) => setDocPath(e.target.value)} placeholder="Full file path (e.g. C:\Users\...\notes.pdf)" />
                <div className="nova-hub-row">
                  <button type="submit" className="nova-hub-btn primary">Load Document</button>
                  {docText && (
                    <button
                      type="button"
                      className="nova-hub-btn ghost"
                      onClick={() => onAskNova?.(`Summarize and answer key points from this document:\n\n${docText.slice(0, 6000)}`)}
                    >
                      Summarize with NOVA
                    </button>
                  )}
                </div>
              </form>
              {docText && <pre className="nova-hub-doc-pre">{docText.slice(0, 1200)}</pre>}
            </div>
          </div>
        )}

        {tab === 'system' && (
          <div className="nova-hub-two-col">
            <div className="settings-card nova-hub-card">
              <h2>Fast Media & Window Controls</h2>
              <div className="nova-hub-chips">
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('play_pause')}>Play / Pause</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('prev_track')}>Previous</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('next_track')}>Next</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('volume_down')}>Vol -</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('volume_up')}>Vol +</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('volume_mute')}>Mute</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('snap_left')}>Snap Left</button>
                <button type="button" className="nova-hub-chip" onClick={() => runSystemAction('snap_right')}>Snap Right</button>
              </div>
            </div>

            <div className="settings-card nova-hub-card">
              <div className="nova-hub-card-top">
                <h2>PC Memory & Top Processes</h2>
                <button type="button" className="nova-hub-btn primary" onClick={() => runSystemAction('system_health')}>Check Now</button>
              </div>
              {pcStats && (
                <div className="nova-hub-list">
                  <div className="nova-hub-item">
                    <strong>Free RAM</strong>
                    <span>{pcStats.freeGB} GB / {pcStats.totalGB} GB</span>
                  </div>
                  {(pcStats.top || []).map((p, idx) => (
                    <div key={idx} className="nova-hub-item">
                      <span>{p.ProcessName}</span>
                      <small>{p.MB} MB</small>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {tab === 'prefs' && (
          <div className="settings-card nova-hub-card">
            <h2>Personal Preferences & Habit Memory</h2>
            <p className="nova-hub-sub">Teach NOVA your defaults (e.g. preferred_browser = Brave, response_style = concise).</p>
            <form className="nova-hub-row" onSubmit={savePref}>
              <input className="nova-hub-input" value={prefKey} onChange={(e) => setPrefKey(e.target.value)} placeholder="Key (e.g. music_app)" />
              <input className="nova-hub-input" value={prefVal} onChange={(e) => setPrefVal(e.target.value)} placeholder="Value (e.g. Spotify)" />
              <button type="submit" className="nova-hub-btn primary">Save</button>
            </form>
            <div className="nova-hub-list">
              {prefs.length === 0 && <div className="nova-hub-empty">No personal preferences saved yet.</div>}
              {prefs.map((p) => (
                <div key={p.key} className="nova-hub-item">
                  <div>
                    <strong>{p.key}</strong>
                    <small>{p.value}</small>
                  </div>
                  <button type="button" className="nova-hub-btn ghost" onClick={() => removePref(p.key)}>Delete</button>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'power' && (
          <div className="nova-hub-two-col">
            <div className="settings-card nova-hub-card">
              <h2>Smart File Organizer & Disk Cleanup</h2>
              <p className="nova-hub-sub">Leave empty to analyze/clean your Downloads folder safely with full Undo support.</p>
              <div className="nova-hub-row">
                <input className="nova-hub-input" value={orgFolder} onChange={(e) => setOrgFolder(e.target.value)} placeholder="Folder path (optional = Downloads)" />
                <button type="button" className="nova-hub-btn" onClick={async () => {
                  const res = await fetch(`${API}/api/files/analyze`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: orgFolder || null }) }).then((r) => r.json())
                  setOrgAnalysis(res)
                }}>Analyze</button>
                <button type="button" className="nova-hub-btn primary" onClick={async () => {
                  const res = await fetch(`${API}/api/files/organize`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: orgFolder || null, dry_run: true }) }).then((r) => r.json())
                  setOrgPreview(res)
                }}>Preview Sort</button>
              </div>
              {orgAnalysis?.ok && (
                <div className="nova-hub-list">
                  <div className="nova-hub-item"><strong>{orgAnalysis.file_count} files</strong><span>{orgAnalysis.total_mb} MB total</span></div>
                  {orgAnalysis.potential_duplicates?.length > 0 && (
                    <div className="nova-hub-item"><small>Duplicates found: {orgAnalysis.potential_duplicates.length} group(s)</small></div>
                  )}
                </div>
              )}
              {orgPreview?.ok && (
                <div className="nova-hub-list" style={{ marginTop: 8 }}>
                  <div className="nova-hub-item">
                    <strong>{orgPreview.planned_count} files ready to sort</strong>
                    {orgPreview.planned_count > 0 && (
                      <button type="button" className="nova-hub-btn primary" onClick={async () => {
                        const res = await fetch(`${API}/api/files/organize`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: orgFolder || null, dry_run: false }) }).then((r) => r.json())
                        if (res.ok) { flash(`Sorted ${res.moved_count} files!`); setOrgPreview(null); loadPowerAndRemote() }
                      }}>Execute Sort</button>
                    )}
                  </div>
                </div>
              )}
              <div className="nova-hub-card-top" style={{ marginTop: 14 }}>
                <h3>Reversible Undo Ledger</h3>
                <button type="button" className="nova-hub-btn ghost" onClick={async () => {
                  const res = await fetch(`${API}/api/actions/undo`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json())
                  flash(res.message || res.error || 'Done')
                  loadPowerAndRemote()
                }}>Undo Latest</button>
              </div>
              <div className="nova-hub-list">
                {undoList.slice(0, 4).map((u) => (
                  <div key={u.id} className="nova-hub-item">
                    <span>{u.description}</span>
                    <small>{u.status}</small>
                  </div>
                ))}
              </div>
            </div>

            <div className="settings-card nova-hub-card">
              <div className="nova-hub-card-top">
                <h2>Codebase Indexer & Git Copilot</h2>
                <button type="button" className="nova-hub-btn primary" onClick={async () => {
                  const res = await fetch(`${API}/api/code/index`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json())
                  flash(`Indexed ${res.indexed_files} files (${res.symbols_extracted} symbols) in ${res.elapsed_ms}ms`)
                }}>Index Repo</button>
              </div>
              <div className="nova-hub-row">
                <input className="nova-hub-input" value={codeQuery} onChange={(e) => setCodeQuery(e.target.value)} placeholder="Search symbol or function (FTS5)…" />
                <button type="button" className="nova-hub-btn" onClick={async () => {
                  const res = await fetch(`${API}/api/code/search?q=${encodeURIComponent(codeQuery)}`).then((r) => r.json())
                  setCodeResults(res.results || [])
                }}>Search</button>
                <button type="button" className="nova-hub-btn" onClick={async () => {
                  const [g, d] = await Promise.all([
                    fetch(`${API}/api/git/status`).then((r) => r.json()),
                    fetch(`${API}/api/system/doctor`).then((r) => r.json()),
                  ])
                  setGitInfo(g)
                  setDoctorInfo(d)
                }}>Git + Doctor</button>
              </div>
              {codeResults.length > 0 && (
                <div className="nova-hub-list">
                  {codeResults.slice(0, 6).map((c) => (
                    <div key={c.path} className="nova-hub-item">
                      <div><strong>{c.path}</strong><small>{(c.symbols || []).slice(0, 4).join(', ')}</small></div>
                      <small>{c.line_count}L</small>
                    </div>
                  ))}
                </div>
              )}
              {gitInfo?.ok && (
                <div className="nova-hub-item" style={{ marginTop: 8 }}>
                  <div><strong>Git: {gitInfo.branch} ({gitInfo.changed_count} changed)</strong><small>{gitInfo.suggested_commit_message}</small></div>
                </div>
              )}
              {doctorInfo?.ok && (
                <div className="nova-hub-item" style={{ marginTop: 6 }}>
                  <div><strong>Doctor: RAM {doctorInfo.ram_percent}% ({doctorInfo.free_gb}GB free)</strong><small>{doctorInfo.advice?.[0]}</small></div>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === 'remote' && (
          <div className="nova-hub-two-col">
            <div className="settings-card nova-hub-card">
              <h2>Watchers, YouTube/Web Digest & Email Draft</h2>
              <div className="nova-hub-row">
                <input className="nova-hub-input" value={digestUrl} onChange={(e) => setDigestUrl(e.target.value)} placeholder="Paste video or article URL…" />
                <button type="button" className="nova-hub-btn primary" onClick={async () => {
                  const res = await fetch(`${API}/api/digest`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: digestUrl }) }).then((r) => r.json())
                  setDigestResult(res)
                }}>Digest</button>
              </div>
              {digestResult?.ok && (
                <div className="nova-hub-item"><div><strong>{digestResult.title}</strong><small>{digestResult.excerpt?.slice(0, 220)}…</small></div></div>
              )}
              <div className="nova-hub-row" style={{ marginTop: 10 }}>
                <input className="nova-hub-input" value={watchLabel} onChange={(e) => setWatchLabel(e.target.value)} placeholder="Watcher label" />
                <input className="nova-hub-input" value={watchUrl} onChange={(e) => setWatchUrl(e.target.value)} placeholder="https://…" />
                <button type="button" className="nova-hub-btn" onClick={async () => {
                  const res = await fetch(`${API}/api/watchers`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ label: watchLabel, url: watchUrl }) }).then((r) => r.json())
                  if (res.ok) { setWatchLabel(''); setWatchUrl(''); loadPowerAndRemote(); flash('Watcher added!') }
                }}>Watch</button>
              </div>
              <div className="nova-hub-list">
                {watchers.map((w) => (
                  <div key={w.id} className="nova-hub-item">
                    <div><strong>{w.label}</strong><small>{w.url}</small></div>
                    <button type="button" className="nova-hub-btn ghost" onClick={async () => {
                      await fetch(`${API}/api/watchers/${w.id}`, { method: 'DELETE' })
                      loadPowerAndRemote()
                    }}>Remove</button>
                  </div>
                ))}
              </div>
              <h3 style={{ marginTop: 12 }}>Quick Email Draft</h3>
              <div className="nova-hub-row">
                <input className="nova-hub-input" value={emailTo} onChange={(e) => setEmailTo(e.target.value)} placeholder="To" />
                <input className="nova-hub-input" value={emailSubj} onChange={(e) => setEmailSubj(e.target.value)} placeholder="Subject" />
                <input className="nova-hub-input" value={emailBody} onChange={(e) => setEmailBody(e.target.value)} placeholder="Message body..." />
                <button type="button" className="nova-hub-btn" onClick={async () => {
                  const res = await fetch(`${API}/api/email/draft`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ to: emailTo, subject: emailSubj, body: emailBody }) }).then((r) => r.json())
                  if (res.gmail_url) window.open(res.gmail_url, '_blank', 'noreferrer')
                }}>Open Gmail Draft</button>
              </div>
            </div>

            <div className="settings-card nova-hub-card">
              <h2>Focus Audio, SVG Visuals & Phone Remote</h2>
              <div className="nova-hub-chips" style={{ marginBottom: 12 }}>
                <button type="button" className={`nova-hub-chip ${ambientKind === 'rain' ? 'active' : ''}`} onClick={() => onToggleAmbient?.(ambientKind === 'rain' ? '' : 'rain')}>Rain Soundscape</button>
                <button type="button" className={`nova-hub-chip ${ambientKind === 'brown' ? 'active' : ''}`} onClick={() => onToggleAmbient?.(ambientKind === 'brown' ? '' : 'brown')}>Brown Noise</button>
                <button type="button" className="nova-hub-chip" onClick={() => onToggleAmbient?.('')}>Stop Audio</button>
              </div>
              <div className="nova-hub-item">
                <div>
                  <strong>Phone-to-PC Remote Pairing PIN: {remotePin || '------'}</strong>
                  <small>Open <code>http://&lt;your-pc-ip&gt;:8000/remote</code> on your phone on the same Wi-Fi.</small>
                </div>
                <button type="button" className="nova-hub-btn" onClick={async () => {
                  const res = await fetch(`${API}/api/remote/pin`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json())
                  if (res.pin) setRemotePin(res.pin)
                }}>Rotate PIN</button>
              </div>
              <div className="nova-hub-row" style={{ marginTop: 12 }}>
                <input className="nova-hub-input" value={imgPrompt} onChange={(e) => setImgPrompt(e.target.value)} placeholder="Visual concept prompt…" />
                <button type="button" className="nova-hub-btn primary" onClick={async () => {
                  const res = await fetch(`${API}/api/media/generate-image`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: imgPrompt }) }).then((r) => r.json())
                  if (res.svg) setImgResult(res.svg)
                }}>Generate Visual</button>
              </div>
              {imgResult && (
                <img
                  src={`data:image/svg+xml;utf8,${encodeURIComponent(imgResult)}`}
                  alt="NOVA Generated Concept Visual"
                  style={{ marginTop: 10, maxWidth: '100%', borderRadius: 12 }}
                />
              )}
            </div>
          </div>
        )}

        <PlatformPowerTabs activeSubTab={tab} onAskNova={onAskNova} flash={flash} />
      </div>
    </section>
  )
}
