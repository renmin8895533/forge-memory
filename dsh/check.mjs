import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'
const dir = await mkdtemp(resolve(tmpdir(), 'forge-test-'))
const url = pathToFileURL(resolve(process.argv[2], 'lib/mcp-standalone.js'))
const { buildStandaloneTools } = await import(url)
try {
  const { call, tools } = await buildStandaloneTools(dir)
  assert(tools.some((t) => t.name === 'novel_memory'))
  const [book, query, expected] = process.argv.slice(3)
  assert(book && query && Number.isInteger(Number(expected)), '请提供书名、检索问题和预期章号')
  const { registerNovelSkill } = await import(
    pathToFileURL(resolve(process.argv[2], 'lib/skill-registration.js'))
  )
  const skills = []
  assert(registerNovelSkill({ skills: { register: (def) => skills.push(def.name) } }))
  assert.deepEqual(skills, [
    'novel',
    'forge-continuity',
    'forge-review',
    'forge-deconstruct',
    'forge-style',
    'forge-character',
    'forge-world',
    'forge-plot',
    'forge-suspense',
    'forge-combat',
    'forge-rewrite',
    'forge-humanize',
    'forge-reader',
    'forge-evaluate',
    'forge-learn',
  ])
  console.log('skills', skills.join(', '))
  await call('novel_project', { action: 'init', book })
  await assert.rejects(
    call('novel_memory', { action: 'batch', book, chapter: 1, count: 2, query: '入城' }),
    /细纲未批准/,
  )
  const card = JSON.parse((await call('novel_memory', { book, action: 'card' })).result)
  assert.equal(card.next, 1)
  const result = JSON.parse(
    (await call('novel_memory', { action: 'recall', book, query })).result,
  )
  assert.equal(result.hits[0].chapter, Number(expected))
  const scan = await call('novel_noai_scan', { text: result.hits[0].text })
  assert(Number.isFinite(scan.score))
  console.log('native recall + scan OK', scan.score)
  await assert.rejects(
    call('novel_write_chapter', { book, chapter: 1, title: '试章', content: '风起。', summary: '起风了。' }),
    (e) => {
      console.log('gate:', e.message.slice(0, 80))
      return !e.message.includes('undefined') && !e.message.includes('INVALID_TOOL_OUTPUT')
    },
  )
  assert.equal(JSON.parse((await call('novel_memory', { action: 'status', book })).result).latest, 0)
} finally {
  await rm(dir, { recursive: true, force: true })
}
