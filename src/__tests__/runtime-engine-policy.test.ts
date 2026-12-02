import { describe, expect, it } from 'vitest'
import { parseAgentEngineConfigForLaunch, resolveRuntimeEngine, resolveRuntimeMode } from '../web/runtime-engine-policy.js'

describe('runtime engine policy', () => {
  it('preserves the legacy default', () => {
    expect(resolveRuntimeMode(undefined)).toBe('mixed')
    expect(resolveRuntimeEngine('mixed', undefined)).toBe('claude')
    expect(resolveRuntimeEngine('mixed', 'codex')).toBe('codex')
  })
  it('never downgrades Codex-only mode', () => {
    expect(resolveRuntimeMode('codex-only')).toBe('codex-only')
    expect(resolveRuntimeEngine('codex-only', undefined)).toBe('codex')
    expect(resolveRuntimeEngine('codex-only', 'codex')).toBe('codex')
    expect(() => resolveRuntimeEngine('codex-only', 'claude')).toThrow()
    expect(() => resolveRuntimeMode('typo')).toThrow()
    expect(() => resolveRuntimeEngine('codex-only', null)).toThrow()
  })
  it.each(['', '{', 'null', '[]', 'true'])('rejects malformed or non-object config: %s', raw => {
    expect(() => parseAgentEngineConfigForLaunch(raw)).toThrow('refusing to launch')
  })
  it('preserves valid configuration without mutation', () => {
    expect(parseAgentEngineConfigForLaunch('{"engine":"codex","codexConfigDir":"/srv/codex"}')).toEqual({ engine: 'codex', codexConfigDir: '/srv/codex' })
  })
})
