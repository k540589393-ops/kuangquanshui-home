// The shared engine's two ES modules may be local even when its parent
// package.json is an evicted cloud file. Do not infer their format via that
// manifest. Limit the hooks to this import and these two exact URLs.
import { readFileSync, lstatSync, mkdirSync, mkdtempSync, writeFileSync, renameSync, rmSync } from 'node:fs'
import { createHash } from 'node:crypto'
import * as modules from 'node:module'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

// A reviewed, immutable pair in Application Support. Never mirror the vault,
// .env, node_modules, personal workspace or the package manifest.
const hashes = {
  'llm.js': 'b7de4a4e90bd98454e830fed9e5584e8e11a3b8d131cc0aa5c63b32279254961',
  'workbuddy-pool.js': '342fd2cf10ea56e936e09bcc5944267d3371ab584b0096c74ed8bcf52c865c30',
}
const shared = join(homedir(), 'Documents/deepseek-harness/default-workspace/persona-engine/src')
const parent = join(homedir(), 'Library/Application Support/KuangquanshuiHome')
const local = join(parent, 'engine-b7de4a4e-342fd2cf')

function readPair(dir, verify) {
  const sources = new Map()
  for (const [name, digest] of Object.entries(hashes)) {
    const path = join(dir, name)
    const stat = lstatSync(path)
    if (!stat.isFile() || stat.size > 262144 || (stat.size && stat.blocks === 0))
      throw new Error('Persona engine unavailable')
    const bytes = readFileSync(path)
    if (verify && createHash('sha256').update(bytes).digest('hex') !== digest)
      throw new Error('Persona engine integrity mismatch')
    sources.set(pathToFileURL(path).href, bytes)
  }
  return sources
}

export function installRuntime() {
  if (lstatSync(local, { throwIfNoEntry: false })) return readPair(local, true).size
  const current = readPair(shared, true)
  mkdirSync(parent, { recursive: true, mode: 0o700 })
  if (!lstatSync(parent).isDirectory()) throw new Error('Invalid runtime directory')
  const tmp = mkdtempSync(join(parent, '.engine-'))
  try {
    for (const [url, bytes] of current)
      writeFileSync(join(tmp, new URL(url).pathname.split('/').pop()), bytes, {flag:'wx', mode:0o600})
    readPair(tmp, true)
    renameSync(tmp, local)
  } finally {
    rmSync(tmp, {force:true, recursive:true})
  }
  return readPair(local, true).size
}

export async function loadPersonaEngine() {
  const installed = lstatSync(local, { throwIfNoEntry: false })
  if (installed && !installed.isDirectory()) throw new Error('Invalid runtime directory')
  const dir = installed ? local : shared
  const sources = readPair(dir, !!installed)
  const entry = pathToFileURL(join(dir, 'llm.js'))
  const pool = new URL('./workbuddy-pool.js', entry)
  if (typeof modules.registerHooks !== 'function') return import(entry)
  const hooks = modules.registerHooks({
    resolve(specifier, context, next) {
      if (specifier === entry.href && context.parentURL === import.meta.url)
        return { url: entry.href, format: 'module', shortCircuit: true }
      if (specifier === './workbuddy-pool.js' && context.parentURL === entry.href)
        return { url: pool.href, format: 'module', shortCircuit: true }
      return next(specifier, context)
    },
    load(url, context, next) {
      if (url !== entry.href && url !== pool.href) return next(url, context)
      return { source: sources.get(url), format: 'module', shortCircuit: true }
    },
  })
  try {
    return await import(entry)
  } finally {
    hooks.deregister()
  }
}
