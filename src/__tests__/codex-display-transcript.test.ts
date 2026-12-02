import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { mkdtempSync, mkdirSync, rmSync, writeFileSync, utimesSync, symlinkSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { codexDisplayEvents, readOwnedCodexRollout } from '../web/codex-display-transcript.js'

describe('Codex transcript display', () => {
  let home: string
  const workspace = '/agents/codex'
  beforeEach(() => {
    home = mkdtempSync(join(tmpdir(), 'codex-display-'))
    mkdirSync(join(home, 'sessions', '2026', '12', '02'), { recursive: true })
  })
  afterEach(() => rmSync(home, { recursive: true, force: true }))
  const message = (role: string, text: string) => JSON.stringify({
    type: 'response_item', timestamp: '2026-12-02T10:00:00Z',
    payload: { type: 'message', role, content: [{ type: role === 'assistant' ? 'output_text' : 'input_text', text }] },
  })
  function rollout(name: string, cwd: string, text: string, mtime: number): string {
    const path = join(home, 'sessions', '2026', '12', '02', name + '.jsonl')
    writeFileSync(path, JSON.stringify({ type: 'session_meta', payload: { cwd } }) + '\n' + message('user', text) + '\n')
    utimesSync(path, mtime, mtime)
    return path
  }
  it('selects only the requested workspace on a shared seat', () => {
    rollout('own', workspace, 'own message', 100)
    rollout('other', '/agents/other', 'other message', 200)
    rollout('nested', workspace + '/nested', 'nested message', 300)
    const result = readOwnedCodexRollout(home, workspace, 1000)
    expect(result?.name).toBe('own.jsonl')
    expect(result?.tail).toContain('own message')
    expect(result?.tail).not.toContain('other message')
  })
  it('does not follow a symlinked rollout', () => {
    const path = join(home, 'outside.jsonl')
    writeFileSync(path, JSON.stringify({ type: 'session_meta', payload: { cwd: workspace } }) + '\n' + message('user', 'outside data') + '\n')
    symlinkSync(path, join(home, 'sessions', 'linked.jsonl'))
    expect(readOwnedCodexRollout(home, workspace, 1000)).toBeNull()
  })
  it('does not fall back when the home is absent', () => {
    expect(readOwnedCodexRollout(join(home, 'missing'), workspace, 1000)).toBeNull()
  })
  it('normalizes user and assistant messages and ignores privileged roles', () => {
    expect(codexDisplayEvents(message('user', 'hello'))[0]?.tipus).toBe('user')
    expect(codexDisplayEvents(message('assistant', 'reply'))[0]?.szoveg).toBe('reply')
    expect(codexDisplayEvents(message('developer', 'private instruction'))).toEqual([])
    expect(codexDisplayEvents('null')).toEqual([])
    expect(codexDisplayEvents('{')).toEqual([])
  })
  it('does not expose reasoning or session metadata', () => {
    expect(codexDisplayEvents(JSON.stringify({ type: 'response_item', payload: { type: 'reasoning', summary: 'hidden' } }))).toEqual([])
    expect(codexDisplayEvents(JSON.stringify({ type: 'session_meta', payload: { cwd: workspace } }))).toEqual([])
  })
})
