// Lightweight client-side preview of NOVA's zero-LLM open-target router.
// Mirrors nova_agents/planner.py (_resolve_open_route) for instant UI feedback.

const DESKTOP_APPS = new Set([
  'notepad', 'calculator', 'calc', 'explorer', 'desktop', 'window', 'note', 'notes',
  'discord', 'whatsapp', 'spotify', 'slack', 'telegram', 'word', 'winword', 'excel',
  'powerpoint', 'ppt', 'powerpnt', 'paint', 'mspaint', 'settings', 'terminal', 'vlc',
  'voicebox', 'blender', 'photoshop', 'teams', 'zoom', 'onenote', 'wordpad',
  'obsidian', 'obs', 'steam', 'firefox', 'vscode', 'vs code',
]);

const WEB_SITES = new Set([
  'youtube', 'yt', 'you tube', 'google', 'gmail', 'github', 'reddit', 'instagram',
  'insta', 'facebook', 'fb', 'twitter', 'x', 'wikipedia', 'wiki', 'netflix', 'twitch',
  'amazon', 'flipkart', 'chatgpt', 'linkedin', 'stackoverflow', 'duckduckgo', 'bing',
  'yahoo', 'google maps', 'google drive', 'google docs', 'google sheets',
]);

const OPEN_RE = /^(?:(?:hey|hi|hello)\s+nova[,!\s]+)?(?:please\s+)?(?:open|launch|start|visit|go\s+to|navigate\s+to|browse(?:\s+to)?)\s+(.+)$/i;
const WEB_MOD_RE = /\b(?:in|on|via|using)\s+(?:the\s+)?(?:browser|web|chrome|brave|edge|firefox)\b|\b(?:website|web\s+site|homepage|home\s+page|url)\b/i;
const DESKTOP_MOD_RE = /\b(?:in|on|as|via|using)\s+(?:the\s+)?(?:app|application|desktop|desktop\s+app|program)\b|\b(?:app|application|desktop\s+app|program)\s*$/i;
const DOMAIN_RE = /^(?:https?:\/\/)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:\/.*)?$/i;

export function previewOpenRoute(text) {
  const clean = String(text || '').trim().replace(/[.!?]+$/, '').trim();
  const match = OPEN_RE.exec(clean);
  if (!match) return null;

  const rawTarget = match[1].trim();
  const hasWebMod = WEB_MOD_RE.test(clean);
  const hasDesktopMod = DESKTOP_MOD_RE.test(clean);

  const entity = rawTarget
    .replace(WEB_MOD_RE, '')
    .replace(DESKTOP_MOD_RE, '')
    .replace(/^the\s+/i, '')
    .replace(/\s+(?:website|web\s+site|site|homepage|home\s+page|url|app|application|program)$/i, '')
    .trim()
    .toLowerCase();

  if (!entity) return null;

  if (/^https?:\/\//i.test(rawTarget) || DOMAIN_RE.test(entity) || DOMAIN_RE.test(rawTarget)) {
    return { target: 'browser', label: 'Browser', icon: '🌐' };
  }
  if (hasWebMod && !hasDesktopMod) {
    return { target: 'browser', label: 'Browser', icon: '🌐' };
  }
  if (hasDesktopMod && !hasWebMod) {
    return { target: 'computer', label: 'Desktop', icon: '🖥️' };
  }
  if (DESKTOP_APPS.has(entity)) {
    return { target: 'computer', label: 'Desktop', icon: '🖥️' };
  }
  if (WEB_SITES.has(entity)) {
    return { target: 'browser', label: 'Browser', icon: '🌐' };
  }
  return null;
}
