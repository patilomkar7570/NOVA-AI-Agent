export function extractPreviewHtml(messages = [], overrideHtml = '') {
  if (overrideHtml && overrideHtml.trim()) return overrideHtml

  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i]
    if (!msg || msg.role === 'user') continue
    const text = String(msg.content || '')
    const htmlMatch = text.match(/```(?:html|htm|svg)\n([\s\S]*?)```/i)
    const cssMatch = text.match(/```css\n([\s\S]*?)```/i)
    const jsMatch = text.match(/```(?:js|javascript)\n([\s\S]*?)```/i)
    if (htmlMatch) {
      const rawHtml = htmlMatch[1]
      if (/<html[\s>]/i.test(rawHtml)) return rawHtml
      return `<!doctype html><html><head><meta charset="utf-8"><style>body{font-family:system-ui,sans-serif;margin:16px;}${cssMatch ? cssMatch[1] : ''}</style></head><body>${rawHtml}${jsMatch ? `<script>${jsMatch[1]}</script>` : ''}</body></html>`
    }
  }

  return ''
}
