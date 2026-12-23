// A single invocation lives inside the existing short-lived Node bridge.
// No persistent listener, shared credentials, alternate region or arbitrary upstream.
import { createServer } from 'node:http'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { homedir } from 'node:os'
import { join } from 'node:path'

const FREE = 'deepseek-v4.1-flash'
const PAID = 'deepseek-v4.1-flash-sg'
const ENDPOINT = 'https://www.workbuddy.ai/v2/chat/completions'

export async function throughGlobal(engine, payload, modelId = FREE) {
  if (modelId !== FREE && modelId !== PAID) throw new Error('Invalid WorkBuddy model')
  const key = randomUUID()
  let used = false
  let upstream = false
  let failure
  const server = createServer(async (req, res) => {
    const deny = () => { res.writeHead(403); res.end() }
    if (used || req.method !== 'POST' || req.url !== '/v1/chat/completions' ||
        req.headers.authorization !== 'Bearer ' + key) return deny()
    used = true
    try {
      let body = ''
      req.setEncoding('utf8')
      for await (const chunk of req) body += chunk
      const { model, messages } = JSON.parse(body)
      if (model !== modelId || messages.length !== 2 ||
          messages[0].role !== 'system' || messages[1].role !== 'user') return deny()
      const content = await engine.callWorkBuddy({
        system: messages[0].content, user: messages[1].content,
      }, {
        home: join(homedir(), '.dsh'),
        fetch: async (url, init) => {
          if (upstream || url !== ENDPOINT || JSON.parse(init.body).model !== modelId)
            throw new Error('WorkBuddy route mismatch')
          upstream = true
          const reply = await fetch(url, { ...init, redirect: 'error' })
          if (!reply.ok) {
            const err = new Error('WorkBuddy HTTP ' + reply.status)
            err.retryAfter = reply.headers.get('retry-after')
            await reply.body?.cancel()
            throw err
          }
          return reply
        },
      })
      if (!upstream || !content?.trim()) throw new Error('WorkBuddy service unavailable')
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ choices: [{ message: { role: 'assistant', content } }] }))
    } catch (error) {
      failure = error
      res.writeHead(502)
      res.end()
    }
  })
  const options = {
    PERSONA_PROVIDER: 'http', WORKBUDDY_REGION: 'global', WORKBUDDY_MODEL: modelId,
    LLM_API_KEY: key, LLM_MODEL: modelId,
  }
  const saved = { ...process.env }
  try {
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    options.LLM_BASE_URL = 'http://127.0.0.1:' + server.address().port + '/v1'
    Object.assign(process.env, options)
    const text = await engine.callModel(payload)
    if (!used || !upstream) throw new Error('WorkBuddy route mismatch')
    return text
  } catch (err) {
    throw failure || err
  } finally {
    server.close()
    server.closeAllConnections()
    for (const k of Object.keys(options)) {
      if (saved[k] === undefined) delete process.env[k]
      else process.env[k] = saved[k]
    }
  }
}
