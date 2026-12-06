import { useCallback, useEffect, useState } from 'react'

const API = 'http://127.0.0.1:8000'

export default function PlatformPowerTabs({ activeSubTab, onAskNova, flash }) {
  // RAG & CSV
  const [ragStatus, setRagStatus] = useState({ folders: [], doc_count: 0, chunk_count: 0 })
  const [ragFolder, setRagFolder] = useState('')
  const [ragQuery, setRagQuery] = useState('')
  const [ragResults, setRagResults] = useState([])
  const [csvPath, setCsvPath] = useState('')
  const [csvSql, setCsvSql] = useState('SELECT * FROM data LIMIT 15')
  const [csvRes, setCsvRes] = useState(null)

  // Dev Sandbox & Git
  const [pyCode, setPyCode] = useState('import math\nprint("Pi:", round(math.pi, 5))')
  const [pyOut, setPyOut] = useState(null)
  const [gitInfo, setGitInfo] = useState(null)
  const [gitReview, setGitReview] = useState(null)
  const [symQuery, setSymQuery] = useState('')
  const [symbols, setSymbols] = useState([])
  const [httpUrl, setHttpUrl] = useState('http://127.0.0.1:8000/api/health')
  const [httpRes, setHttpRes] = useState(null)
  const [rxPattern, setRxPattern] = useState('\\d+')
  const [rxSample, setRxSample] = useState('NOVA 0.6.0 · 100 features')
  const [rxRes, setRxRes] = useState(null)

  // Watchers, Cron, MCP, Reader
  const [watchers, setWatchers] = useState([])
  const [watchName, setWatchName] = useState('')
  const [watchUrl, setWatchUrl] = useState('')
  const [readerUrl, setReaderUrl] = useState('')
  const [readerOut, setReaderOut] = useState(null)
  const [mcpList, setMcpList] = useState([])
  const [cronJobs, setCronJobs] = useState([])
  const [cronName, setCronName] = useState('')
  const [cronExpr, setCronExpr] = useState('daily 09:00')
  const [cronPrompt, setCronPrompt] = useState('')

  // Security, Vault, Permissions, Backups, Personas, Updates
  const [vaultKeys, setVaultKeys] = useState([])
  const [vKey, setVKey] = useState('')
  const [vSecret, setVSecret] = useState('')
  const [perms, setPerms] = useState([])
  const [auditEvents, setAuditEvents] = useState([])
  const [backups, setBackups] = useState([])
  const [personas, setPersonas] = useState([])
  const [telemetry, setTelemetry] = useState([])
  const [dlPreview, setDlPreview] = useState(null)
  const [updateInfo, setUpdateInfo] = useState(null)

  const refresh = useCallback(async () => {
    try {
      const [r1, r2, r3, r4, r5, r6, r7, r8, r9, r10] = await Promise.all([
        fetch(`${API}/api/platform/rag`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/dev/git`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/watchers`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/mcp`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/cron`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/vault`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/permissions`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/audit`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/backups`).then((r) => r.json()).catch(() => ({})),
        fetch(`${API}/api/platform/personas`).then((r) => r.json()).catch(() => ({})),
      ])
      if (r1.folders) setRagStatus(r1)
      if (r2.ok) setGitInfo(r2)
      if (r3.watchers) setWatchers(r3.watchers)
      if (r4.connectors) setMcpList(r4.connectors)
      if (r5.jobs) setCronJobs(r5.jobs)
      if (r6.keys) setVaultKeys(r6.keys)
      if (r7.permissions) setPerms(r7.permissions)
      if (r8.events) setAuditEvents(r8.events)
      if (r9.backups) setBackups(r9.backups)
      if (r10.personas) setPersonas(r10.personas)
      const tel = await fetch(`${API}/api/platform/telemetry`).then((r) => r.json()).catch(() => ({}))
      if (tel.items) setTelemetry(tel.items)
    } catch {
      // ignore offline
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  if (activeSubTab === 'rag') {
    return (
      <div className="nova-hub-two-col">
        <div className="settings-card nova-hub-card">
          <h2>Local Folder Semantic RAG</h2>
          <p className="nova-hub-sub">Indexed: {ragStatus.doc_count} docs · {ragStatus.chunk_count} chunks</p>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={ragFolder} onChange={(e) => setRagFolder(e.target.value)} placeholder="Folder path (e.g. C:\Users\...\Notes)" />
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              const res = await fetch(`${API}/api/platform/rag/folder`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: ragFolder }) }).then((r) => r.json())
              flash(res.ok ? `Indexed ${res.indexed_docs} docs` : (res.error || 'Failed'))
              setRagFolder('')
              refresh()
            }}>Index Folder</button>
          </div>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={ragQuery} onChange={(e) => setRagQuery(e.target.value)} placeholder="Search indexed knowledge..." />
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              const res = await fetch(`${API}/api/platform/rag/search`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query: ragQuery }) }).then((r) => r.json())
              setRagResults(res.results || [])
            }}>Search</button>
          </div>
          <div className="nova-hub-list">
            {ragResults.map((r, i) => (
              <div key={i} className="nova-hub-item">
                <div><strong>{r.title} ({r.location})</strong><small>{r.excerpt.slice(0, 140)}...</small></div>
                <button type="button" className="nova-hub-btn ghost" onClick={() => onAskNova?.(`Using this excerpt from ${r.title} (${r.location}), answer: ${ragQuery}\n\n${r.excerpt}`)}>Ask</button>
              </div>
            ))}
          </div>
        </div>

        <div className="settings-card nova-hub-card">
          <h2>CSV SQL Query & Downloads Organizer</h2>
          <input className="nova-hub-input" value={csvPath} onChange={(e) => setCsvPath(e.target.value)} placeholder="CSV file path" />
          <input className="nova-hub-input" value={csvSql} onChange={(e) => setCsvSql(e.target.value)} placeholder="SELECT * FROM data LIMIT 15" />
          <div className="nova-hub-row">
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              const res = await fetch(`${API}/api/platform/rag/csv`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: csvPath, sql: csvSql }) }).then((r) => r.json())
              setCsvRes(res)
            }}>Run SQL</button>
            <button type="button" className="nova-hub-btn ghost" onClick={async () => {
              const res = await fetch(`${API}/api/platform/os/organize-downloads`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ dry_run: true }) }).then((r) => r.json())
              setDlPreview(res)
            }}>Preview Downloads Cleanup</button>
          </div>
          {csvRes && <pre className="nova-hub-doc-pre">{JSON.stringify(csvRes, null, 2).slice(0, 900)}</pre>}
          {dlPreview && (
            <div className="nova-hub-item">
              <span>{dlPreview.count} file(s) ready to organize</span>
              {dlPreview.count > 0 && <button type="button" className="nova-hub-btn primary" onClick={async () => {
                const res = await fetch(`${API}/api/platform/os/organize-downloads`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ dry_run: false }) }).then((r) => r.json())
                flash(`Organized ${res.count} files! (Undoable)`)
                setDlPreview(null)
              }}>Apply</button>}
            </div>
          )}
        </div>
      </div>
    )
  }

  if (activeSubTab === 'dev') {
    return (
      <div className="nova-hub-two-col">
        <div className="settings-card nova-hub-card">
          <div>
            <span className="settings-card-label">PYTHON SANDBOX & REGEX</span>
            <h2>Sandboxed Python & Regex Playground</h2>
          </div>
          <textarea className="nova-hub-textarea" rows={4} value={pyCode} onChange={(e) => setPyCode(e.target.value)} />
          <button type="button" className="nova-hub-btn primary" onClick={async () => {
            const res = await fetch(`${API}/api/platform/dev/python`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code: pyCode }) }).then((r) => r.json())
            setPyOut(res)
          }}>Run in Sandbox</button>
          {pyOut && <pre className="nova-hub-doc-pre">{pyOut.stdout || pyOut.stderr || pyOut.error || 'Done'}</pre>}

          <div className="nova-hub-row">
            <input className="nova-hub-input" value={rxPattern} onChange={(e) => setRxPattern(e.target.value)} placeholder="Regex pattern" />
            <input className="nova-hub-input" value={rxSample} onChange={(e) => setRxSample(e.target.value)} placeholder="Sample text" />
            <button type="button" className="nova-hub-btn ghost" onClick={async () => {
              const res = await fetch(`${API}/api/platform/dev/regex`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pattern: rxPattern, text: rxSample }) }).then((r) => r.json())
              setRxRes(res)
            }}>Test Regex</button>
          </div>
          {rxRes && <pre className="nova-hub-doc-pre">{JSON.stringify(rxRes, null, 2).slice(0, 500)}</pre>}
        </div>

        <div className="settings-card nova-hub-card">
          <div className="nova-hub-card-top">
            <div>
              <span className="settings-card-label">GIT, SYMBOLS & HTTP</span>
              <h2>Git Review, Symbols & API Tester</h2>
            </div>
            <button type="button" className="nova-hub-btn ghost" onClick={async () => {
              const res = await fetch(`${API}/api/platform/dev/review`).then((r) => r.json())
              setGitReview(res)
            }}>Diff Review</button>
          </div>
          {gitInfo && <div className="nova-hub-item"><strong>Branch: {gitInfo.branch}</strong><small>{gitInfo.status ? `${gitInfo.status.split('\n').length} changed` : 'Clean'}</small></div>}
          {gitReview && <pre className="nova-hub-doc-pre">{`${gitReview.changed_files} files (+${gitReview.total_added} / -${gitReview.total_deleted})\n` + (gitReview.files || []).slice(0, 8).map((f) => `${f.file} (+${f.added}/-${f.deleted})`).join('\n')}</pre>}
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={symQuery} onChange={(e) => setSymQuery(e.target.value)} placeholder="Search codebase symbols..." />
            <button type="button" className="nova-hub-btn ghost" onClick={async () => {
              const res = await fetch(`${API}/api/platform/dev/symbols`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query: symQuery }) }).then((r) => r.json())
              setSymbols(res.symbols || [])
            }}>Find</button>
          </div>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={httpUrl} onChange={(e) => setHttpUrl(e.target.value)} placeholder="https://..." />
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              const res = await fetch(`${API}/api/platform/dev/http`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method: 'GET', url: httpUrl }) }).then((r) => r.json())
              setHttpRes(res)
            }}>GET</button>
          </div>
          {symbols.length > 0 && <pre className="nova-hub-doc-pre">{symbols.slice(0, 12).map((s) => `${s.symbol} — ${s.file}:${s.line}`).join('\n')}</pre>}
          {httpRes && <pre className="nova-hub-doc-pre">{JSON.stringify(httpRes, null, 2).slice(0, 700)}</pre>}
        </div>
      </div>
    )
  }

  if (activeSubTab === 'automation') {
    return (
      <div className="nova-hub-two-col">
        <div className="settings-card nova-hub-card">
          <h2>Web Watchers & Cron Jobs</h2>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={watchName} onChange={(e) => setWatchName(e.target.value)} placeholder="Watcher name" />
            <input className="nova-hub-input" value={watchUrl} onChange={(e) => setWatchUrl(e.target.value)} placeholder="https://..." />
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              await fetch(`${API}/api/platform/watchers`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: watchName, url: watchUrl }) })
              setWatchName(''); setWatchUrl(''); refresh()
            }}>Watch</button>
          </div>
          <div className="nova-hub-list">
            {watchers.map((w) => (
              <div key={w.id} className="nova-hub-item">
                <div><strong>{w.name}</strong><small>{w.url}</small></div>
                <button type="button" className="nova-hub-btn ghost" onClick={async () => { await fetch(`${API}/api/platform/watchers/${w.id}`, { method: 'DELETE' }); refresh() }}>Remove</button>
              </div>
            ))}
          </div>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={cronName} onChange={(e) => setCronName(e.target.value)} placeholder="Cron name" />
            <input className="nova-hub-input" value={cronExpr} onChange={(e) => setCronExpr(e.target.value)} placeholder="daily 09:00" />
            <input className="nova-hub-input" value={cronPrompt} onChange={(e) => setCronPrompt(e.target.value)} placeholder="Prompt..." />
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              await fetch(`${API}/api/platform/cron`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: cronName, schedule_expr: cronExpr, prompt: cronPrompt }) })
              setCronName(''); setCronPrompt(''); refresh()
            }}>Add</button>
          </div>
          {cronJobs.map((j) => <div key={j.id} className="nova-hub-item"><strong>{j.name}</strong><small>{j.schedule_expr}</small></div>)}
        </div>

        <div className="settings-card nova-hub-card">
          <div>
            <span className="settings-card-label">CONNECTORS & READER</span>
            <h2>MCP Connectors, Article Reader & Personas</h2>
          </div>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={readerUrl} onChange={(e) => setReaderUrl(e.target.value)} placeholder="Extract clean article (https://...)" />
            <button type="button" className="nova-hub-btn ghost" onClick={async () => {
              const res = await fetch(`${API}/api/platform/reader`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: readerUrl }) }).then((r) => r.json())
              setReaderOut(res)
            }}>Read</button>
            {readerOut?.ok && (
              <button type="button" className="nova-hub-btn primary" onClick={async () => {
                await fetch(`${API}/api/platform/bookmarks`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: readerOut.url, title: readerOut.title, excerpt: readerOut.text?.slice(0, 300) }) })
                flash('Saved to Bookmark Vault.')
              }}>Bookmark</button>
            )}
          </div>
          {readerOut?.ok && <pre className="nova-hub-doc-pre">{readerOut.title}\n\n{readerOut.text?.slice(0, 500)}</pre>}
          <div className="nova-hub-list">
            {mcpList.map((m) => (
              <div key={m.id} className="nova-hub-item">
                <div><strong>{m.name}</strong><small>{m.description}</small></div>
                <button type="button" className={`nova-hub-btn ${m.enabled ? 'primary' : 'ghost'}`} onClick={async () => {
                  await fetch(`${API}/api/platform/mcp/toggle`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: m.id, enabled: !m.enabled }) })
                  refresh()
                }}>{m.enabled ? 'Enabled' : 'Enable'}</button>
              </div>
            ))}
          </div>
          <div className="nova-hub-chips">
            {personas.map((p) => (
              <button key={p.id} type="button" className={`nova-hub-chip ${p.is_active ? 'active' : ''}`} onClick={async () => {
                await fetch(`${API}/api/platform/personas`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: p.id }) })
                flash(`Persona: ${p.name}`)
                refresh()
              }}>{p.name}</button>
            ))}
          </div>
        </div>
      </div>
    )
  }

  if (activeSubTab === 'security') {
    return (
      <div className="nova-hub-two-col">
        <div className="settings-card nova-hub-card">
          <h2>DPAPI Encrypted Vault & Permissions</h2>
          <div className="nova-hub-row">
            <input className="nova-hub-input" value={vKey} onChange={(e) => setVKey(e.target.value)} placeholder="Key (e.g. GEMINI_API_KEY)" />
            <input type="password" className="nova-hub-input" value={vSecret} onChange={(e) => setVSecret(e.target.value)} placeholder="Secret value" />
            <button type="button" className="nova-hub-btn primary" onClick={async () => {
              await fetch(`${API}/api/platform/vault`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key: vKey, secret: vSecret }) })
              setVKey(''); setVSecret(''); flash('Encrypted with Windows DPAPI.'); refresh()
            }}>Store</button>
          </div>
          {vaultKeys.map((k) => (
            <div key={k.key} className="nova-hub-item">
              <strong>{k.key}</strong>
              <button type="button" className="nova-hub-btn ghost" onClick={async () => { await fetch(`${API}/api/platform/vault/${encodeURIComponent(k.key)}`, { method: 'DELETE' }); refresh() }}>Delete</button>
            </div>
          ))}
          <div className="nova-hub-list">
            {perms.map((p) => (
              <div key={p.tool_name} className="nova-hub-item">
                <strong>{p.tool_name}</strong>
                <div className="nova-hub-actions">
                  {['allow', 'ask', 'block'].map((pol) => (
                    <button key={pol} type="button" className={`nova-hub-btn ${p.policy === pol ? 'primary' : 'ghost'}`} onClick={async () => {
                      await fetch(`${API}/api/platform/permissions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tool_name: p.tool_name, policy: pol }) })
                      refresh()
                    }}>{pol}</button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="settings-card nova-hub-card">
          <div className="nova-hub-card-top">
            <div>
              <span className="settings-card-label">BACKUPS & UPDATES</span>
              <h2>Backups, Updates & Audit Log</h2>
            </div>
            <div className="nova-hub-actions">
              <button type="button" className="nova-hub-btn ghost" onClick={async () => {
                const res = await fetch(`${API}/api/platform/updates`).then((r) => r.json())
                setUpdateInfo(res)
              }}>Check Updates</button>
              <button type="button" className="nova-hub-btn primary" onClick={async () => {
                const res = await fetch(`${API}/api/platform/backups`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json())
                flash(res.ok ? `Backup created: ${res.filename}` : 'Backup failed')
                refresh()
              }}>Create Backup</button>
            </div>
          </div>
          {updateInfo && (
            <div className="nova-hub-item">
              <strong>Version {updateInfo.current_version}</strong>
              <small>{updateInfo.update_available ? `Update available: ${updateInfo.latest_version}` : 'Up to date'}</small>
            </div>
          )}
          {backups.slice(0, 3).map((b) => <div key={b.filename} className="nova-hub-item"><span>{b.filename}</span><small>{b.size_kb} KB</small></div>)}
          <div className="nova-hub-list">
            {auditEvents.slice(0, 8).map((ev) => <div key={ev.id} className="nova-hub-item"><div><strong>{ev.category}: {ev.action}</strong><small>{ev.detail}</small></div></div>)}
            {telemetry.slice(0, 4).map((t) => <div key={t.id} className="nova-hub-item"><span>{t.model} ({t.agent})</span><small>{t.latency_ms}ms</small></div>)}
          </div>
        </div>
      </div>
    )
  }

  return null
}
