// Loaded only for a workspace Node script. Calls are explicit so imports alone never count.
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'

const config = JSON.parse(process.env.KQS_TOOL_TRACE)
delete process.env.KQS_TOOL_TRACE
const trace = { loaded: {}, called: {}, call_sigs: {} }
const hash = value => createHash('sha256').update(value).digest('hex')
function canonical(value, depth = 0) {
  if (depth > 6) throw Error('nested input')
  if (value === null || ['string', 'boolean'].includes(typeof value)) return value
  if (typeof value === 'number' && Number.isFinite(value) && !Object.is(value, -0)) return value
  if (Array.isArray(value)) return ['array', ...Array.from(value, x => canonical(x, depth + 1))]
  if (typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype) {
    return ['record', ...Object.keys(value).sort().map(k => [k, canonical(value[k], depth + 1)])]
  }
  throw Error('unrecorded input')
}
Object.defineProperty(globalThis, 'callTool', { value: async (id, name, ...args) => {
  const entry = config.tools.find(t => t.id === id)
  if (!entry || hash(readFileSync(entry.path)).slice(0, 16) !== entry.sha) throw Error('unknown tool version')
  const mod = await import(pathToFileURL(entry.path).href)
  const owner = Object.hasOwn(mod, name) ? mod : mod.default
  if (!owner || !Object.hasOwn(owner, name) || typeof owner[name] !== 'function') throw Error('missing export')
  let signature
  try { signature = hash(JSON.stringify([name, canonical(args)])) } catch {}
  const result = await owner[name](...args)
  trace.loaded[id] = entry.path
  trace.called[entry.path] = (trace.called[entry.path] || 0) + 1
  const calls = trace.call_sigs[entry.path] ??= []
  if (signature && calls.length < 32) calls.push(signature)
  return result
}})
process.on('exit', () => writeFileSync(config.trace, JSON.stringify(trace), { flag: 'wx' }))
