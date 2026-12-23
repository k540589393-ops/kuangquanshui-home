// Generic JSON-mode + optional multimodal Vision bridge to the existing persona-engine LLM without exporting credentials.
// Reads {"system": "...", "user": "...", "images": [{"path"|"base64", "label"}]} from stdin,
// writes {"ok": true, "data": ..., "raw": "...", "vision_used": bool, "images_sent": [...]} to stdout.
// On failure, emits sanitized structured JSON diagnostics on stderr without leaking keys, tokens, paths, or private chat.
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { resolve, extname } from 'node:path'
import { loadPersonaEngine } from './persona_engine.mjs'

function sanitizeErrorSummary(raw) {
  let s = String(raw || '').replace(/\s+/g, ' ').trim()
  s = s.replace(/(?:Bearer|token|api[_-]?key|password|secret|cookie|authorization)\s*[:=]?\s*[^\s,;'"`]+/gi, '[REDACTED]')
  s = s.replace(/sk-[A-Za-z0-9_-]{8,}/g, '[REDACTED]')
  s = s.replace(/file:\/\/\/[^\s:'"`]+/g, '[PATH]')
  s = s.replace(/\/Users\/[^\s:'"`]+/g, '[PATH]')
  return s.slice(0, 220)
}

function extractRetryAfterSeconds(err, combined) {
  const raw = err?.retryAfter ?? err?.retry_after ?? err?.cause?.retryAfter ?? err?.cause?.retry_after
  if (raw !== undefined && raw !== null && raw !== '') {
    const n = Number(raw)
    if (Number.isFinite(n) && n > 0) return n
    const parsedDate = Date.parse(String(raw))
    if (Number.isFinite(parsedDate)) {
      const diff = (parsedDate - Date.now()) / 1000
      if (diff > 0) return Math.ceil(diff)
    }
  }
  const m = combined.match(/retry[_ -]?after\s*[:=]?\s*(\d+(?:\.\d+)?)/i) || combined.match(/(\d+)\s*(?:秒后|秒再试|s\s+later)/i)
  if (m) {
    const n = Number(m[1])
    if (Number.isFinite(n) && n > 0) return n
  }
  return null
}

function classifyError(err) {
  const msg = String(err?.message || err || '')
  const code = String(err?.code || err?.cause?.code || '')
  const name = String(err?.name || '')
  const combined = `${name} ${code} ${msg}`
  const statusMatch = combined.match(/\bHTTP\s+(\d{3})\b/i) || combined.match(/\bstatus\s*[:=]?\s*(\d{3})\b/i)
  const httpStatus = statusMatch ? Number(statusMatch[1]) : (Number(err?.status) || 0)
  const retryAfterSeconds = extractRetryAfterSeconds(err, combined)

  let category = 'unknown_error'
  let retryable = false

  if (code === 'EAGAIN' || err?.errno === -11 || /Unknown system error -11.*read|Persona engine unavailable/i.test(combined)) {
    category = 'service_unavailable'
  } else if (/冷却|cooldown|账号均在冷却/i.test(combined)) {
    category = 'account_cooldown'
    retryable = false
  } else if (httpStatus === 401 || httpStatus === 403 || /\b(401|403|unauthorized|forbidden)\b/i.test(combined)) {
    category = 'auth_error'
    retryable = false
  } else if (/找不到.*登录态|登录态不可用|未设置\s*LLM_API_KEY|invalid.?cred|not.?logged.?in|auth.?unavailable/i.test(combined)) {
    category = 'auth_unavailable'
    retryable = false
  } else if (httpStatus === 402 || /\b(402|payment required|insufficient.?balance|quota.?exhausted)\b/i.test(combined)) {
    category = 'quota_exhausted'
    retryable = false
  } else if (httpStatus === 429 || /\b(429|rate.?limit|too many requests|quota)\b/i.test(combined)) {
    category = 'rate_limited'
    // Respect server retry_after > 5s across heartbeats instead of retrying immediately in-turn
    retryable = !(retryAfterSeconds && retryAfterSeconds > 5)
  } else if (httpStatus >= 500 && httpStatus < 600) {
    category = 'upstream_server_error'
    retryable = !(retryAfterSeconds && retryAfterSeconds > 5)
  } else if (/共享账号选择服务不可用|自动切换配置无效|service.?unavailable/i.test(combined)) {
    category = 'service_unavailable'
    retryable = false
  } else if (name === 'AbortError' || /\b(timeout|timed out|ETIMEDOUT|UND_ERR_HEADERS_TIMEOUT|UND_ERR_CONNECT_TIMEOUT)\b/i.test(combined)) {
    category = 'timeout'
    retryable = true
  } else if (/\b(ECONNREFUSED|ECONNRESET|ENOTFOUND|EAI_AGAIN|EHOSTUNREACH|fetch failed|network|socket hang up)\b/i.test(combined)) {
    category = 'network_error'
    retryable = true
  } else if (name === 'SyntaxError' || /\b(valid JSON|JSON|Unexpected token|Unexpected end)\b/i.test(combined)) {
    category = 'format_error'
    retryable = true
  } else if (/\bDisallowed image path\b/i.test(combined)) {
    category = 'policy_rejected'
    retryable = false
  } else if (code === 'ERR_MODULE_NOT_FOUND' || code === 'ENOENT' || /\bCannot find module\b/i.test(combined)) {
    category = 'config_error'
    retryable = false
  }

  return {
    ok: false,
    error_category: category,
    http_status: httpStatus || null,
    retryable,
    retry_after_seconds: retryAfterSeconds,
    summary: sanitizeErrorSummary(msg || name || 'LLM call failed'),
  }
}

function isAllowedImagePath(absPath) {
  const norm = absPath.replace(/\\/g, '/')
  const ext = extname(norm).toLowerCase()
  if (!['.png', '.jpg', '.jpeg', '.webp'].includes(ext)) return false
  // Strictly restrict to project/workspace preview captures or work artifacts (never desktop/chat/private dirs)
  return (
    norm.includes('/preview_world/') ||
    norm.includes('/data/works/') ||
    norm.includes('/captures/')
  )
}

try {
  let rawIn = ''
  for await (const chunk of process.stdin) rawIn += chunk
  const req = JSON.parse(rawIn)

  const engine = await loadPersonaEngine()

  const textUser = typeof req.user === 'string' ? req.user : JSON.stringify(req.user ?? {})
  const reqImages = Array.isArray(req.images) ? req.images : []
  const imagesSent = []
  let userContent = textUser

  if (reqImages.length > 0) {
    const parts = [{ type: 'text', text: textUser }]
    for (const item of reqImages.slice(0, 4)) {
      let buf = null
      let mime = 'image/png'
      if (item && typeof item.base64 === 'string' && item.base64.length > 0) {
        buf = Buffer.from(item.base64, 'base64')
        if (item.mime) mime = String(item.mime)
      } else if (item && typeof item.path === 'string' && item.path.length > 0) {
        const abs = resolve(item.path)
        if (!isAllowedImagePath(abs)) {
          throw new Error(`Disallowed image path outside preview/works scope: ${abs}`)
        }
        buf = readFileSync(abs)
        const ext = extname(abs).toLowerCase()
        mime = ext === '.jpg' || ext === '.jpeg' ? 'image/jpeg' : ext === '.webp' ? 'image/webp' : 'image/png'
      }
      if (buf && buf.length > 0) {
        const sha = createHash('sha256').update(buf).digest('hex').slice(0, 16)
        imagesSent.push({ label: String(item.label || 'image'), sha256: sha, bytes: buf.length })
        parts.push({
          type: 'image_url',
          image_url: { url: `data:${mime};base64,${buf.toString('base64')}` },
        })
      }
    }
    if (imagesSent.length > 0) {
      userContent = parts
    }
  }

  const payload = {
    system: String(req.system || ''),
    user: userContent,
  }
  const text = req.studio_global === true
    ? await (await import('./workbuddy_global.mjs')).throughGlobal(engine, payload, req.studio_model)
    : await engine.callModel(payload)

  const cleaned = String(text || '').trim()
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/```\s*$/i, '')
    .trim()

  let parsed = null
  try {
    parsed = JSON.parse(cleaned)
  } catch {
    const start = cleaned.indexOf('{')
    const end = cleaned.lastIndexOf('}')
    if (start !== -1 && end > start) {
      parsed = JSON.parse(cleaned.slice(start, end + 1))
    } else {
      throw new Error('Model did not return valid JSON')
    }
  }

  process.stdout.write(JSON.stringify({
    ok: true,
    data: parsed,
    raw: cleaned,
    vision_used: imagesSent.length > 0,
    images_sent: imagesSent,
  }))
} catch (err) {
  const diag = classifyError(err)
  process.stderr.write(JSON.stringify(diag) + '\n')
  process.exit(1)
}
