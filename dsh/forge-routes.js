// Invoked only after the upstream Host/Origin, fence and DSH admission checks.
import { assertBookName } from './fsio.js'
import { remote } from './forge-connection.js'

const direct = new Set([
  'books',
  'canvas',
  'notebook',
  'create_task',
  'status',
  'reading',
  'map',
  'outline',
  'desk',
  'library',
  'versions',
  'manuscript',
  'models',
  'configure',
  'probe',
  'upload',
  'preview',
  'import',
  'index',
  'extract',
  'jobs',
  'pause',
  'resume',
  'cancel',
  'recall',
  'chapter',
  'graph',
  'style',
  'timeline',
  'review_queue',
  'card',
  'rule',
  'archive_rule',
  'withdraw',
  'edit',
  'runs',
  'halt',
  'score',
  'ballot',
  'choose',
  'reveal',
])
const native = new Set(['batch', 'resume_batch', 'blind', 'sync'])

export async function handleMemory(req, res, segments, api) {
  if (segments.length !== 1 || segments[0] !== 'memory') return false
  const { writeJson, readJsonBody, fail, locateBook, requestSession } = api
  if (req.method !== 'POST') {
    fail(res, 405, 'METHOD', '记忆面板仅使用 POST')
    return true
  }
  try {
    const body = await readJsonBody(req)
    const session = requestSession(req, body)
    const { session: ignored, ...payload } = body
    const { action } = payload
    const book = (payload.book = assertBookName(payload.book))
    let value
    if (action === 'create_task') {
      if (payload.confirm !== true) throw Error('请先明确确认模型调用')
      delete payload.confirm
    }
    if (direct.has(action)) {
      value = await remote(payload)
    } else if (native.has(action) || action === 'accept') {
      if (!api.validSessionId(session)) throw Error('请从有效的 DSH 会话进行操作')
      const found = await locateBook(book, { session })
      if (!found) throw Error('当前工作区没有同名锻炉项目，请先在锻炉中创建并批准细纲')
      if (session && !found.sessionOwned) throw Error('请先在锻炉中把该项目归属到当前会话，再进行写入')
      if (!session) throw Error('请在已关联项目的 DSH 会话内操作')
      const exec = {
        agent: { session: { header: { cwd: found.root, id: session } } },
        signal: new AbortController().signal,
      }
      const args =
        action === 'accept' ? (await remote({ action: 'accept', book, key: payload.key })).payload : payload
      if (!native.has(args.action)) throw Error('不支持的锻炉动作')
      const output = await api.forgeMemory.execute({ ...args, book }, exec)
      value = JSON.parse(output.result)
    } else {
      throw Error('未开放的面板动作')
    }
    writeJson(res, 200, { ok: true, value })
  } catch (e) {
    fail(res, 422, 'FORGE_MEMORY', String(e.message || '操作失败').slice(0, 800))
  }
  return true
}
