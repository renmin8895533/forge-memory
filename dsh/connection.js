// Node side only. Nothing secret is sent to the sidebar or to a model.
import { spawn } from 'node:child_process'
import { request as httpRequest } from 'node:http'
import { request as httpsRequest } from 'node:https'
import { readFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import { createEngine } from './engine.js'

let connecting, tunnel, sshToken

async function config() {
  const path = process.env.FORGE_CONNECTION || join(homedir(), '.forge-memory', 'connection.json')
  try {
    return JSON.parse(await readFile(path, 'utf8'))
  } catch (error) {
    if (error.code === 'ENOENT') return {}
    throw Error('无法读取 Forge Memory 本机连接配置，请核对 JSON')
  }
}

function port(n) {
  if (!Number.isInteger(n) || n < 1 || n > 65535) throw Error('连接端口无效')
  return n
}

async function openTunnel(s) {
  if (tunnel && tunnel.exitCode === null && !tunnel.killed && sshToken) return
  if (!/^[a-z0-9_][a-z0-9_-]*@[a-z0-9][a-z0-9.-]*$/i.test(s.target)) throw Error('SSH 目标应为 user@host')
  const args = [
    '-p',
    String(port(s.port || 22)),
    '-o',
    'BatchMode=yes',
    '-o',
    'StrictHostKeyChecking=yes',
    '-o',
    'ConnectTimeout=8',
    '-o',
    'ServerAliveInterval=20',
    '-o',
    'ServerAliveCountMax=3',
    '-o',
    'ExitOnForwardFailure=yes',
  ]
  if (s.identity) args.push('-i', s.identity)
  const forward = '127.0.0.1:' + port(s.localPort || 18766) + ':127.0.0.1:' + port(s.remotePort || 8765)
  // ExitOnForwardFailure makes SSH establish its listener before the remote
  // command runs. EOF on the parent pipe closes cat and the tunnel together.
  const child = spawn(
    'ssh',
    [
      ...args,
      '-T',
      '-L',
      forward,
      s.target,
      "cd /opt/forge-memory && sed -n 's/^FORGE_TOKEN=//p' .env && cat >/dev/null",
    ],
    { windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] },
  )
  tunnel = child
  const onExit = () => {
    if (tunnel === child) {
      tunnel = undefined
      sshToken = undefined
    }
  }
  child.once('error', onExit)
  child.once('exit', onExit)
  sshToken = await new Promise((resolve, reject) => {
    let data = ''
    const fail = () => {
      clearTimeout(timer)
      child.kill()
      reject(Error('SSH 连接失败，请检查密钥、主机指纹、本地端口与服务器权限'))
    }
    const timer = setTimeout(fail, 12000)
    child.once('error', fail)
    child.once('exit', fail)
    child.stdout.on('data', (buf) => {
      data += buf.toString()
      if (data.length > 512) return fail()
      if (!data.includes('\n')) return
      if (!/^[a-z0-9._~-]{32,256}$/i.test(data.trim())) return fail()
      clearTimeout(timer)
      child.removeListener('exit', fail)
      child.removeListener('error', fail)
      // Let one-shot CLI checks exit without leaving an orphaned tunnel.
      child.unref()
      child.stdin.unref?.()
      child.stdout.unref?.()
      resolve(data.trim())
    })
  })
}

function closeTunnel() {
  const p = tunnel
  tunnel = undefined
  sshToken = undefined
  if (p && !p.killed) p.kill()
}

process.once('exit', closeTunnel)

async function destination() {
  if (process.env.FORGE_TOKEN) {
    const url = new URL(process.env.FORGE_URL || 'http://127.0.0.1:8765/memory')
    if (
      url.username ||
      url.password ||
      (url.protocol !== 'https:' &&
        !(url.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)))
    )
      throw Error('仅允许 HTTPS 或本机 SSH 转发')
    return { url, token: process.env.FORGE_TOKEN }
  }
  const s = (await config()).ssh
  if (!s) throw Error('请先配置 Forge Memory 的本机 SSH 连接')
  if (!connecting)
    connecting = openTunnel(s).finally(() => {
      connecting = undefined
    })
  await connecting
  return { url: new URL('http://127.0.0.1:' + port(s.localPort || 18766) + '/memory'), token: sshToken }
}

export async function remote(payload, signal, path = '') {
  const { url, token } = await destination()
  if (!token || token.length < 32) throw Error('缺少 FORGE_TOKEN')
  if (path) url.pathname = url.pathname.replace(/\/memory\/?$/, path)
  // A plan, several rewrites and the corresponding reviews can exceed the
  // 300s headers timeout of Node's fetch even with an AbortSignal. Use the
  // built-in clients with our own whole-request deadline, never follow redirects.
  const timeout = AbortSignal.timeout(path ? 30000 : 2700000)
  const body = Buffer.from(JSON.stringify(payload))
  const send = url.protocol === 'https:' ? httpsRequest : httpRequest
  return new Promise((resolve, reject) => {
    const req = send(
      url,
      {
        method: 'POST',
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer ' + token,
          'Content-Length': body.length,
        },
      },
      (res) => {
        const chunks = []
        let size = 0
        res.on('data', (chunk) => {
          size += chunk.length
          if (size > 48 * 1024 * 1024) {
            reject(Error('响应过大，请缩小读取范围'))
            res.destroy()
            return
          }
          chunks.push(chunk)
        })
        res.on('error', () => reject(Error('记忆服务响应中断，已保存的阶段可以恢复')))
        res.on('end', () => {
          let result
          try {
            result = JSON.parse(Buffer.concat(chunks).toString('utf8'))
          } catch {}
          if (res.statusCode < 200 || res.statusCode >= 300) {
            const reason = typeof result?.detail === 'string' ? result.detail.slice(0, 600) : '请检查服务状态'
            reject(Error('记忆服务 ' + res.statusCode + ' · ' + reason))
          } else if (!result) reject(Error('记忆服务响应无效'))
          else resolve(result)
        })
      },
    )
    req.on('error', (e) =>
      reject(
        Error(
          timeout.aborted
            ? '记忆服务响应超时，请检查进度后恢复'
            : signal?.aborted
              ? '已取消请求'
              : '记忆服务连接中断 · ' + (e.code || 'network'),
        ),
      ),
    )
    req.end(body)
  })
}

function directLlm(ctx) {
  try {
    if (ctx.llm?.stream) return ctx.llm
  } catch {}
  try {
    return ctx.get?.('llm')
  } catch {
    return null
  }
}

export async function hostChat(llm, task, signal, effort) {
  const cut = task.model.indexOf('/')
  if (cut < 1 || cut === task.model.length - 1 || !llm?.stream) throw Error('offline')
  const route = { provider: task.model.slice(0, cut), model: task.model.slice(cut + 1) }
  // Pass only the model service. The engine cannot fall back to a tool-using agent.
  const level = task.effort || effort
  const adapter = {
    stream: (options) =>
      llm.stream({
        ...options,
        ...(level ? { reasoningEffort: level } : {}),
        ...(task.temperature != null ? { temperature: task.temperature } : {}),
      }),
  }
  const engine = createEngine({
    ctx: { llm: adapter },
    config: { engine: { channels: { draft: route }, retries: 0 } },
  })
  const r = await engine.run('draft', {
    system: task.system,
    prompt: task.prompt,
    signal,
    retries: 0,
    maxTokens: Math.min(task.max_tokens, 512000),
    timeoutMs: 225000,
  })
  if (!r.ok) {
    const code = r.error?.code || ''
    if (/TIMEOUT/.test(code)) throw Error('timeout')
    if (/TRUNCATED/.test(code)) throw Error('truncated')
    if (/RATE_LIMIT|SERVER_ERROR|PROVIDER_UNAVAILABLE/.test(code)) throw Error('busy')
    if (/NETWORK/.test(code)) throw Error('network')
    if (/QUOTA/.test(code)) throw Error('quota')
    if (/EMPTY/.test(code)) throw Error('empty')
    throw Error('refused')
  }
  return r.text
}

export async function bridgeLoop(models, signal, call, generate) {
  const worker = randomUUID()
  while (!signal.aborted) {
    try {
      const task = await call({ worker, models }, signal, '/bridge/claim')
      if (task.disabled) await delay(15000, undefined, { signal })
      if (!task.id) continue
      let answer = '',
        error = ''
      try {
        if (!models.includes(task.model)) throw Error('refused')
        answer = await generate(task, signal)
      } catch (e) {
        error = [
          'timeout',
          'busy',
          'invalid',
          'offline',
          'refused',
          'truncated',
          'network',
          'quota',
          'empty',
        ].includes(e.message)
          ? e.message
          : 'failed'
      }
      await call({ worker, id: task.id, answer, error }, signal, '/bridge/reply')
    } catch {
      if (!signal.aborted) await delay(4000, undefined, { signal }).catch(() => {})
    }
  }
}

export function registerBridge(ctx) {
  if (typeof ctx.get !== 'function') return
  ctx.effect(() => {
    const ac = new AbortController()
    const run = async () => {
      const { models, reasoningEfforts = {} } = await config()
      if (!Array.isArray(models) || !models.length) return
      while (!ac.signal.aborted && !directLlm(ctx)?.stream)
        await delay(2500, undefined, { signal: ac.signal })
      if (!ac.signal.aborted)
        await bridgeLoop(models, ac.signal, remote, (task, signal) =>
          hostChat(directLlm(ctx), task, signal, reasoningEfforts[task.model]),
        )
    }
    run().catch(() => {
      if (!ac.signal.aborted) ctx.logger?.warn?.('Forge Memory 模型连接未启动')
    })
    return () => {
      ac.abort()
      closeTunnel()
    }
  }, 'forge-memory: DSH 模型通道')
}
