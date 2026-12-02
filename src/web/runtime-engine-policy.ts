// Strict parsing for process launch, separate from forgiving UI/status readers.
// Never include JSON parser excerpts: agent configs can contain credentials.
export function parseAgentEngineConfigForLaunch(raw: string): Record<string, unknown> {
  let parsed: unknown
  try { parsed = JSON.parse(raw) }
  catch { throw new Error('Invalid agent engine configuration; refusing to launch') }
  if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('Invalid agent engine configuration; refusing to launch')
  }
  return parsed as Record<string, unknown>
}

export type RuntimeMode = 'mixed' | 'codex-only'

/** Reserved for the standalone runtime rollout. No implicit downgrade. */
export function resolveRuntimeMode(value: unknown): RuntimeMode {
  if (value === undefined || value === '' || value === 'mixed') return 'mixed'
  if (value === 'codex-only') return 'codex-only'
  throw new Error('MARVEEN_RUNTIME must be mixed or codex-only')
}

export function resolveRuntimeEngine(mode: RuntimeMode, engine: unknown): 'claude' | 'codex' {
  if (mode === 'codex-only') {
    if (engine === undefined || engine === '' || engine === 'codex') return 'codex'
    throw new Error('Codex-only runtime refuses non-Codex engines')
  }
  if (engine === undefined || engine === '' || engine === 'claude') return 'claude'
  if (engine === 'codex') return 'codex'
  throw new Error('engine must be claude or codex')
}
