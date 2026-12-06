import { useEffect, useId, useState } from 'react'
import './InteractiveBlocks.css'

let _mermaidInitializedTheme = null
let _mermaidPromise = null

async function getMermaid(dark) {
  if (!_mermaidPromise) {
    _mermaidPromise = import('mermaid').then((m) => m.default || m)
  }
  const mermaid = await _mermaidPromise
  const theme = dark ? 'dark' : 'default'
  if (_mermaidInitializedTheme !== theme) {
    mermaid.initialize({
      startOnLoad: false,
      theme,
      securityLevel: 'strict',
      fontFamily: 'inherit',
    })
    _mermaidInitializedTheme = theme
  }
  return mermaid
}

export function MermaidBlock({ code, dark = false }) {
  const uid = useId().replace(/:/g, '_')
  const [svg, setSvg] = useState('')
  const [err, setErr] = useState('')
  const [expanded, setExpanded] = useState(false)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let active = true
    const renderId = `nova_mmd_${uid}_${Date.now()}`
    getMermaid(dark)
      .then((mermaid) => mermaid.render(renderId, String(code || '').trim()))
      .then((res) => {
        if (active) {
          setSvg(res.svg || '')
          setErr('')
        }
      })
      .catch((e) => {
        try {
          document.getElementById(`d${renderId}`)?.remove()
          document.getElementById(renderId)?.remove()
        } catch {
          // ignore DOM cleanup errors
        }
        if (active) setErr(String(e?.message || e || 'Invalid diagram'))
      })
    return () => {
      active = false
    }
  }, [code, dark, uid])

  const handleCopy = () => {
    navigator.clipboard?.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className={`nova-interactive-card ${expanded ? 'is-expanded' : ''}`}>
      <div className="nova-interactive-head">
        <span className="nova-interactive-badge">Interactive Diagram</span>
        <div className="nova-interactive-actions">
          <button type="button" onClick={handleCopy}>{copied ? 'Copied' : 'Copy'}</button>
          <button type="button" onClick={() => setExpanded((v) => !v)}>{expanded ? 'Shrink' : 'Expand'}</button>
        </div>
      </div>
      {err ? (
        <pre className="nova-interactive-fallback">{code}</pre>
      ) : svg ? (
        <div className="nova-mermaid-viewport" dangerouslySetInnerHTML={{ __html: svg }} />
      ) : (
        <div className="nova-interactive-loading">Rendering diagram…</div>
      )}
    </div>
  )
}

const PIE_COLORS = ['#a68b64', '#58776c', '#386f9f', '#7055a5', '#a95770', '#247e7b']

export function ChartBlock({ rawSpec, rawJson }) {
  const [hoverIdx, setHoverIdx] = useState(-1)
  const sourceText = String(rawSpec ?? rawJson ?? '').trim()
  let spec
  try {
    spec = JSON.parse(sourceText)
  } catch {
    return <pre className="nova-interactive-fallback">{sourceText}</pre>
  }

  let items = []
  if (Array.isArray(spec?.data)) {
    items = spec.data
  } else if (Array.isArray(spec?.labels) && Array.isArray(spec?.values)) {
    items = spec.labels.map((label, idx) => ({
      label: String(label ?? idx + 1),
      value: Number(spec.values[idx]) || 0,
    }))
  }
  if (!items.length) return <pre className="nova-interactive-fallback">{sourceText}</pre>

  const chartType = String(spec.type || 'bar').toLowerCase()
  const maxVal = Math.max(...items.map((d) => Number(d.value) || 0), 1)
  const totalVal = Math.max(items.reduce((acc, d) => acc + Math.max(0, Number(d.value) || 0), 0), 1)
  const title = spec.title || 'Interactive Data Chart'
  const w = 520
  const h = 230
  const padL = 44
  const padB = 34
  const padT = 18
  const plotW = w - padL - 20
  const plotH = h - padT - padB

  const renderPie = () => {
    const cx = 135
    const cy = 115
    const r = 82
    let startAngle = -Math.PI / 2
    return (
      <g>
        {items.map((item, i) => {
          const val = Math.max(0, Number(item.value) || 0)
          const slice = (val / totalVal) * Math.PI * 2
          const endAngle = startAngle + slice
          const largeArc = slice > Math.PI ? 1 : 0
          const x1 = cx + r * Math.cos(startAngle)
          const y1 = cy + r * Math.sin(startAngle)
          const x2 = cx + r * Math.cos(endAngle)
          const y2 = cy + r * Math.sin(endAngle)
          const pathData = slice >= Math.PI * 1.999
            ? `M ${cx} ${cy - r} A ${r} ${r} 0 1 1 ${cx - 0.01} ${cy - r} Z`
            : `M ${cx} ${cy} L ${x1} ${y1} A ${r} ${r} 0 ${largeArc} 1 ${x2} ${y2} Z`
          startAngle = endAngle
          const color = PIE_COLORS[i % PIE_COLORS.length]
          return (
            <path
              key={i}
              d={pathData}
              fill={color}
              opacity={hoverIdx === -1 || hoverIdx === i ? 0.92 : 0.45}
              onMouseEnter={() => setHoverIdx(i)}
              onMouseLeave={() => setHoverIdx(-1)}
            />
          )
        })}
        {items.slice(0, 7).map((item, i) => (
          <g key={`leg-${i}`} transform={`translate(250, ${32 + i * 24})`} onMouseEnter={() => setHoverIdx(i)} onMouseLeave={() => setHoverIdx(-1)}>
            <rect width="12" height="12" rx="3" fill={PIE_COLORS[i % PIE_COLORS.length]} />
            <text x="18" y="10" className="nova-chart-label" textAnchor="start">
              {String(item.label || i + 1).slice(0, 18)} ({Math.round(((Number(item.value) || 0) / totalVal) * 100)}%)
            </text>
          </g>
        ))}
      </g>
    )
  }

  return (
    <div className="nova-interactive-card">
      <div className="nova-interactive-head">
        <span className="nova-interactive-badge">{title}</span>
        {hoverIdx >= 0 && items[hoverIdx] && (
          <span className="nova-chart-tooltip">{items[hoverIdx].label}: <strong>{items[hoverIdx].value}</strong></span>
        )}
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} className="nova-chart-svg" role="img" aria-label={title}>
        {chartType === 'pie' ? (
          renderPie()
        ) : (
          <>
            <line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke="currentColor" strokeOpacity="0.22" />
            <line x1={padL} y1={padT + plotH} x2={w - 14} y2={padT + plotH} stroke="currentColor" strokeOpacity="0.22" />
            {chartType === 'line' && (
              <polyline
                fill="none"
                stroke="var(--nova-accent-primary, #a68b64)"
                strokeWidth="2.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                points={items.map((item, i) => {
                  const x = padL + (items.length === 1 ? plotW / 2 : (i / (items.length - 1)) * (plotW - 20) + 10)
                  const y = padT + plotH - ((Number(item.value) || 0) / maxVal) * (plotH - 12)
                  return `${x},${y}`
                }).join(' ')}
              />
            )}
            {items.map((item, i) => {
              const val = Number(item.value) || 0
              const slotW = plotW / items.length
              const barW = Math.min(46, slotW * 0.62)
              const x = padL + i * slotW + (slotW - barW) / 2
              const barH = Math.max(3, (val / maxVal) * (plotH - 12))
              const y = padT + plotH - barH
              const active = hoverIdx === i
              return (
                <g key={i} onMouseEnter={() => setHoverIdx(i)} onMouseLeave={() => setHoverIdx(-1)}>
                  {chartType === 'line' ? (
                    <circle cx={padL + (items.length === 1 ? plotW / 2 : (i / (items.length - 1)) * (plotW - 20) + 10)} cy={y} r={active ? 6 : 4.2} fill="var(--nova-accent-primary, #a68b64)" />
                  ) : (
                    <rect x={x} y={y} width={barW} height={barH} rx="6" className={`nova-chart-bar ${active ? 'is-hover' : ''}`} />
                  )}
                  <text x={x + barW / 2} y={padT + plotH + 16} textAnchor="middle" className="nova-chart-label">
                    {String(item.label || i + 1).slice(0, 10)}
                  </text>
                </g>
              )
            })}
          </>
        )}
      </svg>
    </div>
  )
}

export function FencedCodeBlock({ lang, code, onOpenPreview }) {
  const [copied, setCopied] = useState(false)
  const isHtml = /^(html|htm|svg)$/i.test(lang || '')

  return (
    <div className="nova-code-card">
      <div className="nova-code-head">
        <span>{(lang || 'code').toUpperCase()}</span>
        <div className="nova-interactive-actions">
          {isHtml && onOpenPreview && (
            <button type="button" className="is-accent" onClick={() => onOpenPreview(code)}>Live Preview</button>
          )}
          <button
            type="button"
            onClick={() => {
              navigator.clipboard?.writeText(code)
              setCopied(true)
              setTimeout(() => setCopied(false), 1800)
            }}
          >
            {copied ? 'Copied' : 'Copy'}
          </button>
        </div>
      </div>
      <pre className="nova-code-pre"><code>{code}</code></pre>
    </div>
  )
}
