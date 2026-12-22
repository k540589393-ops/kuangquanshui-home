// The shared engine's two ES modules may be local even when its parent
// package.json is an evicted cloud file. Do not infer their format via that
// manifest. Limit the hooks to this import and these two exact URLs.
import { readFileSync } from 'node:fs'
import * as modules from 'node:module'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

export async function loadPersonaEngine() {
  const entry = pathToFileURL(join(homedir(), 'Documents/deepseek-harness/default-workspace/persona-engine/src/llm.js'))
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
      return { source: readFileSync(new URL(url)), format: 'module', shortCircuit: true }
    },
  })
  try {
    return await import(entry)
  } finally {
    hooks.deregister()
  }
}
