// Privileged operations are a small, explicit subset of the pinned native tools.
// No caller-supplied tool names, paths, URLs, output destinations or force flags.
import { createHash } from 'node:crypto'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const base = resolve(process.env.FORGE_PLUGIN || '/app/forge-plugin', 'lib')
const load = (p) => import(pathToFileURL(join(base, p + '.js')))
const { buildStandaloneTools, createNodeFsBackend } = await load('mcp-standalone')
const { createServerFsio, assertBookName } = await load('fsio')
const { pathsFor } = await load('store')
const { requireBook } = await load('tools/common')
const { breakerState } = await load('circuit-breaker')
const { approveOutline } = await load('outline-approve')
const root = process.env.FORGE_PROJECTS || '/work'
const { call } = await buildStandaloneTools(root)
const io = createServerFsio({ fs: createNodeFsBackend(root) }, root)

async function operate(data) {
  const { op, chapter = 1, text = '', query = '', stamp = '', count = 1, run = '' } = data
  if (op === 'scan') {
    const report = await call('novel_noai_scan', { text })
    if (!Number.isFinite(report.score)) throw Error('原生扫描未返回有效结果')
    return { score: report.score }
  }
  const book = assertBookName(data.book)
  const p = pathsFor(book)
  const receipts = book + '/大纲/forge-approval.json'
  const digest = (...parts) => createHash('sha256').update(JSON.stringify(parts)).digest('hex')
  async function desk() {
    const novel = await io.readJson(p.meta)
    if (!novel) return { exists: false, chapter }
    const plan = (await io.readText(p.bookOutline)) || ''
    const outline = (await io.readText(p.chapterOutline(chapter))) || ''
    const flags = Object.keys(novel.approvals?.outline || {})
      .filter((n) => novel.approvals.outline[n] === true)
      .map(Number)
      .sort((a, b) => a - b)
    const saved = Object.keys(novel.chapters || {})
      .map(Number)
      .sort((a, b) => a - b)
    const checks = (await io.readJson(receipts)) || {}
    const approved = []
    for (const n of flags) {
      if (saved.includes(n)) {
        approved.push(n)
        continue
      }
      const text = n === chapter ? outline : await io.readText(p.chapterOutline(n))
      if (text && checks[n] === digest(plan, text) && !breakerState(novel, n).tripped) approved.push(n)
    }
    const blocked = breakerState(novel, chapter).tripped
    const stamp = createHash('sha256')
      .update(JSON.stringify([book, chapter, plan, outline, approved, saved, blocked]))
      .digest('hex')
    return {
      exists: true,
      chapter,
      plan,
      outline,
      approved,
      blocked,
      saved,
      stamp,
      genre: novel.genre || '',
      logline: novel.logline || '',
    }
  }
  if (op === 'desk') return desk()
  if (op === 'init') {
    if (!(await desk()).exists)
      await call('novel_project', {
        action: 'init',
        book,
        genre: data.genre || undefined,
        logline: query || undefined,
      })
    return desk()
  }
  if (op === 'batch' || op === 'resume_batch' || op === 'sync' || op === 'blind') {
    if (op !== 'sync') {
      const state = await desk()
      if (!state.saved?.includes(chapter) && !state.approved?.includes(chapter))
        throw Error('第 ' + chapter + ' 章批准版本过期或连续退稿，请核对、更新细纲并重新批准')
    }
    const args = { book, action: op, chapter, count, query, run, renew: data.renew === true }
    return JSON.parse((await call('novel_memory', args)).result)
  }
  const state = await desk()
  if (!state.exists) throw Error('请先创建 N100 写作项目')
  if (op === 'brief') {
    const b = await call('novel_briefing', { book, chapter })
    return { brief: b.rendered, basis: b.basis?.digest }
  }
  if (stamp !== state.stamp) throw Error('细纲、批准状态或正文有变化，请刷新核对')
  if (op !== 'save_book' && state.saved.includes(chapter)) throw Error('已有定稿，禁止覆盖')
  if (op === 'save_book' || op === 'save_chapter') {
    if (!text.trim()) throw Error('大纲或细纲不能为空')
    if (op === 'save_chapter') {
      if (!state.plan.trim()) throw Error('请先保存全书大纲')
      await call('novel_outline', { action: 'align', book, chapter })
    }
    await call('novel_outline', { action: op, book, chapter, outline: text })
  } else if (op === 'approve') {
    if (!state.outline.trim() || !state.plan.trim()) throw Error('请先核对全书大纲与本章细纲')
    const { novel } = await requireBook(io, book)
    await approveOutline({ io, p, book, novel, chapter, via: 'panel' })
    if (breakerState(novel, chapter).tripped) throw Error('请实质修改细纲后再批准')
    const checks = (await io.readJson(receipts)) || {}
    checks[chapter] = digest(state.plan, state.outline)
    await io.writeJson(receipts, checks)
  } else throw Error('不支持的服务器操作')
  return desk()
}

try {
  const input = JSON.parse(
    await (async () => {
      let text = ''
      process.stdin.setEncoding('utf8')
      for await (const chunk of process.stdin) text += chunk
      return text
    })(),
  )
  process.stdout.write(JSON.stringify({ value: await operate(input) }))
} catch (e) {
  const msg = String(e.message || '')
  const safe = /(?:ENOENT|EACCES|ENOSPC|EROFS|node:|Bearer |\/app\/|\/work\/|https?:|\.env|api_key)/i.test(
    msg,
  )
  process.stdout.write(
    JSON.stringify({ error: safe ? '请检查服务器项目目录、权限与插件版本' : msg.slice(0, 540) }),
  )
}
