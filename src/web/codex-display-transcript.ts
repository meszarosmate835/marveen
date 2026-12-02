import { closeSync, constants, fstatSync, lstatSync, openSync, readdirSync, readSync } from 'node:fs'
import { basename, isAbsolute, join, resolve } from 'node:path'
import type { TranscriptEvent } from './agent-transcript.js'

type Rollout = { path: string; name: string; tail: string }
const MAX_META_BYTES = 64 * 1024

function withinWorkspace(cwd: unknown, workspace: string): boolean {
  if (typeof cwd !== 'string' || !isAbsolute(cwd)) return false
  // Exact workspace ownership, not prefix matching. A nested ad-hoc checkout
  // is not sufficient proof that its transcript belongs to the requested agent.
  return resolve(cwd) === resolve(workspace)
}

/** Read the newest owned rollout, verifying metadata and tail from the SAME
 * descriptor. Never fall back to ~/.codex or follow symlinked entries.
 * The configured home must be controlled by the dashboard operator.
 */
export function readOwnedCodexRollout(home: string, workspace: string, tailBytes: number): Rollout | null {
  if (!isAbsolute(home) || !isAbsolute(workspace) || !Number.isFinite(tailBytes) || tailBytes <= 0) return null
  const root = join(home, 'sessions')
  try { if (!lstatSync(root).isDirectory()) return null } catch { return null }
  const candidates: Array<{ path: string; mtime: number }> = []
  function walk(dir: string, depth: number): void {
    try {
      for (const ent of readdirSync(dir, { withFileTypes: true })) {
        const path = join(dir, ent.name)
        if (ent.isDirectory() && depth > 0) walk(path, depth - 1)
        else if (ent.isFile() && ent.name.endsWith('.jsonl')) {
          try {
            const st = lstatSync(path)
            if (st.isFile()) candidates.push({ path, mtime: st.mtimeMs })
          } catch { /* disappeared */ }
        }
      }
    } catch { /* unavailable directory */ }
  }
  walk(root, 3)
  candidates.sort((a, b) => b.mtime - a.mtime)
  for (const candidate of candidates) {
    let fd: number | undefined
    try {
      // O_NONBLOCK also avoids blocking if a regular file is replaced by a FIFO.
      fd = openSync(candidate.path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
      const st = fstatSync(fd)
      if (!st.isFile()) continue
      const meta = Buffer.alloc(Math.min(st.size, MAX_META_BYTES))
      const read = readSync(fd, meta, 0, meta.length, 0)
      const newline = meta.subarray(0, read).indexOf(10)
      if (newline < 0) continue
      const entry = JSON.parse(meta.toString('utf8', 0, newline))
      if (entry?.type !== 'session_meta' || !withinWorkspace(entry.payload?.cwd, workspace)) continue
      const size = Math.min(st.size, Math.floor(tailBytes), 400_000)
      const start = st.size - size
      const buf = Buffer.alloc(size)
      const count = readSync(fd, buf, 0, size, start)
      let tail = buf.toString('utf8', 0, count)
      if (start > 0) {
        const firstNewline = tail.indexOf('\n')
        tail = firstNewline < 0 ? '' : tail.slice(firstNewline + 1)
      }
      return { path: candidate.path, name: basename(candidate.path), tail }
    } catch { /* invalid or unavailable rollout */ }
    finally { if (fd !== undefined) closeSync(fd) }
  }
  return null
}

/** Only display documented message/tool response items. Skip metadata,
 * developer/system prompts and reasoning payloads. Caller applies its
 * existing credential redaction and authorization gates.
 */
export function codexDisplayEvents(line: string): TranscriptEvent[] {
  let entry: any
  try { entry = JSON.parse(line) } catch { return [] }
  if (entry?.type !== 'response_item' || !entry.payload || typeof entry.payload !== 'object') return []
  const p = entry.payload
  const ts = typeof entry.timestamp === 'string' ? entry.timestamp : null
  if (p.type === 'message' && (p.role === 'user' || p.role === 'assistant') && Array.isArray(p.content)) {
    const tipus = p.role === 'user' ? 'user' : 'text'
    return p.content.flatMap((block: any): TranscriptEvent[] =>
      (block?.type === 'input_text' || block?.type === 'output_text') && typeof block.text === 'string' && block.text.trim()
        ? [{ ts, tipus, nev: null, szoveg: block.text }] : [])
  }
  if (p.type === 'function_call' && typeof p.arguments === 'string' && p.arguments.trim()) {
    return [{ ts, tipus: 'tool_use', nev: typeof p.name === 'string' ? p.name : null, szoveg: p.arguments }]
  }
  if (p.type === 'function_call_output' && typeof p.output === 'string' && p.output.trim()) {
    return [{ ts, tipus: 'tool_result', nev: null, szoveg: p.output }]
  }
  return []
}
