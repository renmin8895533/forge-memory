import { workspace } from './workspace.js'
import { studio } from './studio.js'
import { insights } from './insights.js'
const $ = (q, root = document) => root.querySelector(q)
const app = $('#app'),
  dialog = $('#modal'),
  notice = $('#notice')
const e = (x) =>
  String(x ?? '').replace(
    /[&<>"']/g,
    (k) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[k],
  )
const fmt = (n) => Number(n || 0).toLocaleString('zh-CN')
const paths = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  book: 'M12 6Q7 3 2 5V20Q7 18 12 21Q17 18 22 20V5Q17 3 12 6V21',
  search: 'M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10M15 15L21 21',
  nodes:
    'M15 5a3 3 0 1 1 -6 0a3 3 0 1 1 6 0M8 18a3 3 0 1 1 -6 0a3 3 0 1 1 6 0M22 18a3 3 0 1 1 -6 0a3 3 0 1 1 6 0M10 8L6 15M14 8L18 15M8 18H16',
  time: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7V12L15 14',
  thread: 'M6 21V6Q12 1 19 5V18L12 14L6 18M6 6V3',
  card: 'M8 5H4V21H20V5H16M8 3H16V7H8ZM8 11h8M8 15h5',
  pen: 'M5 15L17 3Q18 2 19 3L21 5Q22 6 21 7L9 19L3 21ZM15 5L19 9M13 21H21',
  settings:
    'M3 7H10M14 7H21M3 17H6M10 17H21M14 7a2 2 0 1 1-4 0a2 2 0 1 1 4 0M10 17a2 2 0 1 1-4 0a2 2 0 1 1 4 0',
  db: 'M3 6a9 3 0 1 0 18 0a9 3 0 1 0-18 0M3 6V18C3 22 21 22 21 18V6M3 12c0 4 18 4 18 0',
  upload: 'M12 16V3M6 9L12 3L18 9M3 15V21H21V15',
  out: 'M10 4H4V20H10M8 12H22M16 6L22 12L16 18',
  arrow: 'M5 12H19M13 6L19 12L13 18',
  down: 'M6 9L12 15L18 9',
  close: 'M6 6L18 18M6 18L18 6',
  menu: 'M3 6H21M3 12H21M3 18H21',
  plus: 'M12 4V20M4 12H20',
  refresh: 'M20 9A8 8 0 1 0 20 16M20 3V9H14',
  people: 'M15 8a4 4 0 1 1 -8 0a4 4 0 1 1 8 0M4 21V19c0-7 14-7 14 0V21M18 5q5 3 0 6M20 15q3 2 2 5',
  check: 'M4 12L10 18L21 6',
  left: 'M19 12H5M11 6L5 12L11 18',
  lock: 'M5 10H19V21H5ZM8 10V6a4 4 0 1 1 8 0V10M12 14V17',
  review: 'M4 3h16v18H4zM8 8h8M8 12h5M10 16l2 2 5-5',
  scroll: 'M5 3H18L21 6V20H5ZM2 6H7M2 11H7M2 16H7M11 9H17M11 14H17',
}
const ico = (k, size = 19) =>
  k
    ? '<svg aria-hidden="true" width="' +
      size +
      '" height="' +
      size +
      '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="' +
      paths[k] +
      '"/></svg>'
    : ''
const brand =
  '<div class="brand"><img src="./mark.svg" alt=""><div>Forge Memory<small>长篇创作工作台</small></div></div>'
const pages = {
  overview: ['作品总览', 'grid'],
  library: ['原著与索引', 'book'],
  reading: ['大纲与精读', 'scroll'],
  study: ['拆书与文风', 'review'],
  marks: ['书签与批注', 'thread'],
  search: ['原文检索', 'search'],
  graph: ['人物关系', 'nodes'],
  timeline: ['剧情时间线', 'time'],
  threads: ['伏笔追踪', 'thread'],
  review: ['记忆校订', 'review'],
  canon: ['全书动态记忆', 'nodes'],
  auto: ['自动创作', 'pen'],
  desk: ['DSH 创作台', 'pen'],
  writing: ['续写与盲测', 'pen'],
  models: ['模型与路由', 'settings'],
  skills: ['写作技能', 'card'],
  ops: ['任务中心', 'db'],
}
const states = {
  queued: '排队中',
  running: '进行中',
  pausing: '暂停中',
  paused: '已暂停',
  failed: '失败',
  complete: '已完成',
  cancelled: '已取消',
  pending: '等待 DSH 确认',
  accepted: 'DSH 已接收',
}
const actions = { batch: '批量续写', blind: '匿名试写', sync: '补录定稿', resume_batch: '恢复批次' }
const kinds = [
  '人物',
  '别名',
  '状态',
  '知情',
  '物资',
  '关系',
  '事件',
  '地点',
  '势力',
  '物品',
  '世界观',
  '伏笔',
  '发展',
  '回收',
]
let csrf = '',
  book = '',
  books = [],
  page = 'overview',
  status = {},
  graph,
  serial = 0,
  rev = 0,
  timer,
  center = '',
  tpage = 0,
  keyword = '',
  threadOffset = 0,
  flagOffset = 0,
  relationOffset = 0,
  threadFilter = '',
  timelineFilter = '',
  focusName = ''
let pageRead = new AbortController(), summaryCache = null
const readActions = new Set(['books','library','status','graph','timeline','jobs','reading','chapter',
  'canvas','review_queue','models','providers','recall','versions','map','card','style','desk','manuscript','runs'])
const handlers = new Map()
const bind = (fn) => {
  handlers.set(++serial, fn)
  return 'data-id="' + serial + '"'
}
const btn = (label, fn, style = '', icon = '') =>
  '<button type="button" class="' + style + '" ' + bind(fn) + '>' + ico(icon) + e(label) + '</button>'
const ib = (name, icon, fn, cls = '') =>
  '<button type="button" aria-label="' +
  e(name) +
  '" title="' +
  e(name) +
  '" class="icon ' +
  cls +
  '" ' +
  bind(fn) +
  '>' +
  ico(icon) +
  '</button>'
const chip = (s, cls = '') => '<span class="chip ' + cls + '">' + e(s) + '</span>'
const jump = (name, label, cl = 'bare small', icon = '') =>
  btn(label || pages[name][0], () => navigate(name), cl, icon)
const err = (msg) => '<div class="note warn">' + e(msg) + '</div>'
const title = (s, extra = '', icon = '') =>
  '<div class="title"><h2>' + ico(icon) + e(s) + '</h2>' + extra + '</div>'
const box = (headline, body, extra = '', icon = '') =>
  '<section class="box">' + (headline ? title(headline, extra, icon) : '') + body + '</section>'
const empty = (s, msg = '', button = '', icon = 'book') =>
  '<div class="empty">' + ico(icon) + '<strong>' + e(s) + '</strong><p>' + e(msg) + '</p>' + button + '</div>'
const opts = (values, v) =>
  values
    .map((o) => {
      let [a, b] = Array.isArray(o) ? o : [o, o]
      return (
        '<option value="' +
        e(a) +
        '" ' +
        (String(a) === String(v) ? 'selected' : '') +
        '>' +
        e(b) +
        '</option>'
      )
    })
    .join('')
const select = (label, name, values, v) =>
  '<label>' + e(label) + '<select name="' + name + '">' + opts(values, v) + '</select></label>'
const field = (label, name, value = '', attrs = '') => {
  const history=ui.insights.history(name)
  if (history) attrs += ' autocomplete="off" role="combobox" aria-haspopup="dialog" aria-expanded="false"'
  const html='<label>' + e(label) + '<input name="' + name + '" value="' + e(value) + '" ' + attrs + '></label>'
  return history?'<div class="recent-field">'+html+history+'</div>':html
}
const area = (label, name, value = '', len = 2000) =>
  '<label>' +
  e(label) +
  '<textarea name="' +
  name +
  '" maxlength="' +
  len +
  '">' +
  e(value) +
  '</textarea></label>'
const input = (name, root = dialog) => $('[name="' + name + '"]', root)?.value.trim() || ''
const num = (name, root = dialog) => Number(input(name, root))
const numberAttrs = 'type="number" min="1" max="1000000"'
const loc = (r) => (r.origin ? '原著' + studioUI.label(r.chapter) : '续作第 ' + r.chapter + ' 章')
const ref = (r) => btn(loc(r), () => reader(r), 'bare small', 'book')
const row = (body) => '<div class="entry">' + body + '</div>'
const split = (a, b = '') => '<div class="flex split">' + a + b + '</div>'
const stack = (body) => '<div class="stack">' + body + '</div>'
const wrap = (body) => '<div class="flex">' + body + '</div>'
const grid = (body) => '<div class="grid">' + body + '</div>'
const hint = (msg) => '<div class="muted">' + e(msg) + '</div>'
const note = (msg) => '<div class="note">' + e(msg) + '</div>'
const content = () => $('#view')
const modal = (label, html, wide = false) => {
  ui.release(dialog)
  dialog.innerHTML =
    '<div class="dialog-head flex split"><h2>' +
    e(label) +
    '</h2>' +
    ib('关闭', 'close', () => dialog.close()) +
    '</div><div class="dialog-body stack"><div id="feedback" role="alert"></div>' +
    html +
    '</div>'
  dialog.className = wide ? 'wide' : ''
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
}
const confirmBox = (label, text, fn) =>
  modal(
    label,
    '<p class="keep">' +
      e(text) +
      '</p>' +
      wrap(
        btn(
          '确认' + label,
          async () => {
            dialog.close()
            await fn()
          },
          'primary',
        ) + btn('取消', () => dialog.close()),
      ),
  )
function toast(msg, error = false) {
  clearTimeout(timer)
  if (dialog.open && error) {
    $('#feedback').textContent = msg
    dialog.scrollTop = 0
    return
  }
  notice.className = error ? 'error' : ''
  notice.textContent = msg
  timer = setTimeout(() => (notice.textContent = ''), error ? 8000 : 3600)
}
async function use(fn, el) {
  if (el?.dataset.busy) return
  if (el) {
    el.dataset.busy = '1'
    if (el.tagName === 'BUTTON') el.disabled = true
  }
  try {
    await fn(el)
  } catch (error) {
    if (error.name !== 'AbortError') toast(error.message, true)
  } finally {
    if (el) {
      delete el.dataset.busy
      if (el.tagName === 'BUTTON') el.disabled = false
    }
  }
}
document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-id]')
  if (el && handlers.has(+el.dataset.id)) use(handlers.get(+el.dataset.id), el)
})
document.addEventListener('keydown', (ev) => {
  if ((ev.altKey || ev.ctrlKey || ev.metaKey) && ev.key === 'k' && csrf && content() && !dialog.open) {
    ev.preventDefault()
    use(() => navigate('search'))
  }
  if (ev.key === 'Escape') $('aside')?.classList.remove('open')
  if (ev.key === 'Enter' && ev.target.matches('.node'))
    ev.target.dispatchEvent(new MouseEvent('click', { bubbles: true }))
})
async function rpc(path, data) {
  const r = await fetch('./' + path, {
    method: data ? 'POST' : 'GET',
    mode: 'same-origin',
    signal: path === 'request' && readActions.has(data?.action) ? pageRead.signal : undefined,
    cache: 'no-store',
    redirect: 'error',
    headers: { 'Content-Type': 'application/json', 'X-Forge-Panel': '1', 'X-Forge-CSRF': csrf },
    body: data ? JSON.stringify(data) : undefined,
  })
  const reply = await r.json().catch(error => {
    if (error.name === 'AbortError') throw error
    throw Error('网络中断，请刷新后检查进度')
  })
  if (r.status === 401 && path !== 'login') login()
  if (!r.ok) throw Error(reply.detail || '请求失败')
  return reply
}
const ask = async (action, args = {}) => {
  const importing = ['upload','preview','import'].includes(action)
  const selected = (importing && args.book) || book || '书库'
  const generation = rev
  const read = readActions.has(action)
  if (!read) summaryCache = null
  if (args.confirm===true && ['probe','create_task','extract','refine','workshop','serial','audition','reconcile','resume'].includes(action)){
    const result=await rpc('request',{action:'canvas',kind:'notices',book:selected,fact:{action,kind:args.kind,model:args.model,mode:args.mode,job:args.job,flow:args.fact?.flow,reviewers:args.fact?.reviewers,op:args.fact?.action,revise:args.revise,renew:args.renew}})
    if(selected!==(book||'书库'))throw Error('书库已切换')
    if(result.items.length&&!window.confirm('供应商时段提醒（北京时间）\n'+result.items.map(x=>x.alias+' · '+x.band).join('\n')+'\n后台连续任务可能跨时段，是否继续？'))throw Error('已取消本次调用')
  }
  const result = await rpc('request',{...args,action,book:selected})
  if (!read) summaryCache = null
  if (read && generation !== rev) throw new DOMException('已切换页面','AbortError')
  if (action === 'library') summaryCache = { book:selected, time:performance.now(), data:result }
  return result
}
function pageJump(current,total,move){
  const last=Math.max(1,total)
  const n=Math.max(1,Math.min(current,last))
  const goto=(p)=>{if(!Number.isInteger(p)||p<1||p>last)throw Error('请输入 1 至 '+last+' 的页码');if(p!==n)return move(p)}
  const control=(name,p,cls)=>btn(name,()=>goto(p),'small '+cls)
  return '<div class="page-jump" role="group" aria-label="页码导航">'+
    (n>1?control('首页',1,'bare')+control('上一页',n-1,'page-back'):'')+
    '<label>第 <input aria-label="跳转页码" type="number" inputmode="numeric" step="1" min="1" max="'+last+'" value="'+n+'"> / '+last+' 页</label>'+
    btn('跳转',el=>goto(el.closest('.page-jump').querySelector('input').valueAsNumber),'small go-page')+
    (n<last?control('下一页',n+1,'page-next')+control('末页',last,'bare'):'')+'</div>'
}
document.addEventListener('keydown',ev=>{
 if(ev.defaultPrevented||ev.altKey||ev.ctrlKey||ev.metaKey||ev.isComposing)return
 const own=ev.target.closest?.('.page-jump')
 if(dialog.open&&!own)return
 if(own&&ev.target.matches('input')&&ev.key==='Enter'){ev.preventDefault();own.querySelector('.go-page').click();return}
 if(ev.target.closest?.('input,textarea,select,[contenteditable=true]'))return
 const cls=['ArrowRight','PageDown'].includes(ev.key)?'.page-next':['ArrowLeft','PageUp'].includes(ev.key)?'.page-back':''
 if(cls){const action=(own||$('.page-jump',app))?.querySelector(cls);if(action){ev.preventDefault();action.click()}}
})
const taskName=j=>j.params?.task==='identity'?'全书身份复核':j.params?.task==='exercise'?'技能对照练习':j.params?.reread?'重新精读':jobNames[j.kind]||j.kind
const jobNames = {
  lens: '全书拆解',
  create: '整本创作',
  import: '导入原著',
  index: '原文向量化',
  outline: '本地大纲提炼',
  extract: '提取记忆',
  refine: '模型精读',
  workshop: '写作与修订',
  serial: '批量续写',
  audition: '匿名试写',
  reconcile: '同步定稿',
}
const ui = {
  pageJump, opts, modelControls, modelOptions, resumeAnalysis, choose:changeBook,
  $,
  app,
  dialog,
  e,
  fmt,
  btn,
  ask,
  chip,
  jump,
  split,
  wrap,
  box,
  field,
  area,
  grid,
  select,
  hint,
  note,
  err,
  stack,
  row,
  modal,
  input,
  num,
  reader,
  confirmBox,
  navigate,
  refresh,
  toast,
  states,
  jobsHtml,
  book: () => book,
  status: () => status,
  trial,
  jobs: jobNames,taskName,
  release(root) {
    root.querySelectorAll('[data-id]').forEach((el) => handlers.delete(+el.dataset.id))
  },
}
ui.insights=insights(ui)
const studioUI = studio(ui)
ui.studioUI=studioUI
const space = workspace({ ...ui, studioUI })
const trail = []
const applyTheme = (night) => {
  document.documentElement.classList.toggle('night', night)
  try {
    localStorage.setItem('forge-theme', night ? 'night' : 'day')
  } catch {}
}
try {
  applyTheme(localStorage.getItem('forge-theme') === 'night')
} catch {}
function clearBook() {
  ui.insights.dismiss()
  pageRead.abort()
  pageRead = new AbortController()
  summaryCache = null
  graph = null
  relationOffset = threadOffset = flagOffset = 0
  trail.length = 0
  space.reset()
  studioUI.reset()
}
function login() {
  clearBook()
  ++rev
  csrf = ''
  book = ''
  books = []
  graph = null
  keyword = ''
  dialog.close()
  dialog.innerHTML = ''
  handlers.clear()
  app.innerHTML =
    '<div class="login"><form class="stack">' +
    brand +
    '<div><h1>登录书库</h1>' +
    hint('使用本机生成的面板密钥访问 N100。') +
    '</div><input type="hidden" autocomplete="username" value="Forge Memory">' +
    field(
      '登录密钥',
      'code',
      '',
      'type="password" autocomplete="current-password" required maxlength="128" placeholder="输入登录密钥"',
    ) +
    '<button type="submit" class="primary">' +
    ico('lock') +
    '进入工作台</button>' +
    hint('独立于 DSH 账号。闲置 45 分钟后自动退出。') +
    '</form></div>'
  $('form').onsubmit = (ev) => {
    ev.preventDefault()
    use(async () => {
      csrf = (await rpc('login', { code: input('code', app) })).csrf
      await start()
    }, $('form button'))
  }
}
async function start() {
  if (!csrf) csrf = (await rpc('session')).csrf
  if (!csrf) return login()
  books = (await ask('books')).books
  book = books[0]?.book || ''
  await navigate(book ? 'overview' : 'library')
}
async function changeBook(next,view='overview') {
  if(view==='overview'&&books.find(b=>b.book===next)?.title)view='auto'
  clearBook()
  book = next
  cutoff = null
  groupOffset = 0
  center = ''
  tpage = 0
  keyword = ''
  threadFilter = ''
  timelineFilter = ''
  focusName = ''
  reviewKind='pending';reviewOffset=0
  if (!books.find((b) => b.book === next)) books.push({ book: next })
  await navigate(view)
}
function shell() {
  const toggle = () => $('aside').classList.toggle('open')
  const group = { overview: '书房', graph: '故事记忆', auto: '创作', models: '工作室' }
  const links = Object.entries(pages)
    .filter(([k]) => k !== 'writing')
    .map(
      ([key, [name, icon]]) =>
        (group[key] ? '<small>' + group[key] + '</small>' : '') +
        jump(key, name, (page === 'writing' ? 'desk' : page) === key ? 'active' : '', icon),
    )
    .join('')
  app.innerHTML =
    '<aside>' +
    brand +
    '<div class="bookchoice">' +
    ico('book') +
    '<span class="grow">' +
    e(book || '选择书库') +
    '</span>' +
    ico('down', 15) +
    '<select aria-label="切换书库" id="books">' +
    opts([...books.map((b) => b.title?[b.book,b.title]:b.book), ['', '＋ 新建书库']], book) +
    '</select></div><nav>' +
    links +
    '</nav><footer><div class="flex"><i class="dot"></i>N100 已连接</div>' +
    btn(
      '退出登录',
      async () => {
        await rpc('logout', {})
        login()
      },
      '',
      'out',
    ) +
    '</footer></aside><button class="veil" aria-label="收起菜单" ' +
    bind(toggle) +
    '></button><main><header>' +
    ib('菜单', 'menu', toggle, 'menu') +
    (trail.length || page !== 'overview'
      ? ib('返回上一页', 'left', () => navigate(trail.pop() || 'overview', false, true), 'back')
      : '') +
    '<h1 class="grow">' +
    pages[page][0] +
    '</h1><button aria-label="检索原文" class="quick" ' +
    bind(() => navigate('search')) +
    '>' +
    ico('search') +
    '<span class="grow">搜索原文、人物、情节</span><kbd>Ctrl K</kbd></button><span class="divider"></span>' +
    btn(
      document.documentElement.classList.contains('night') ? '日间' : '夜间',
      (el) => {
        applyTheme(!document.documentElement.classList.contains('night'))
        el.textContent = document.documentElement.classList.contains('night') ? '日间' : '夜间'
      },
      'bare small theme',
    ) +
    ib('刷新', 'refresh', () => {summaryCache = null;return navigate(page, true)}) +
    btn('导入原著', openUpload, 'primary', 'upload') +
    '</header><div id="view"><div class="loading">正在读取书库…</div></div></main>'
  const selected = $('nav .active')
  if (selected && selected.offsetTop + selected.offsetHeight > $('aside').clientHeight)
    $('aside').scrollTop = selected.offsetTop - 220
  $('#books').onchange = (ev) => {
    const value = ev.target.value
    ev.target.value = book
    use(() => (value ? changeBook(value) : openUpload()))
  }
}
function graphRequest(next) {
  if (next === 'overview') return ask('graph', {mode:'overview'})
  if (next === 'graph') return ask('graph', {
    ...cutoff, mode:'people', query:center, offset:relationOffset, limit:12,
  })
  if (next === 'threads') return ask('graph', {mode:'threads',query:threadFilter,offset:threadOffset,limit:12})
  if (next === 'review') return ask('graph', {mode:'review',offset:flagOffset,limit:10})
  return null
}
function bookSummary(next) {
  // Reuse only the small heading/progress snapshot during rapid navigation.
  // Live job controls, graph evidence and saved text are always read afresh.
  if (summaryCache?.book === book && performance.now() - summaryCache.time < 10000 &&
      !['overview','library','desk','writing'].includes(next) &&
      !summaryCache.data.jobs.some(j=>['queued','running','pausing'].includes(j.status)))
    return summaryCache.data
  return ask('library')
}
async function navigate(next, preserve = false, back = false) {
  const sameBook = book && content() && $('#books')?.value === book
  const reuse = sameBook && page === next && content().dataset.ready === 'yes'
  if (sameBook && page !== next && !back) {
    trail.push(page)
    if (trail.length > 60) trail.shift()
  }
  const id = ++rev, top = preserve ? window.scrollY : 0
  ui.insights.dismiss()
  pageRead.abort()
  pageRead = new AbortController()
  dialog.close()
  ui.release(dialog)
  dialog.innerHTML = ''
  page = next
  if (!reuse) {
    handlers.clear()
    shell()
  }
  const root = content()
  root.setAttribute('aria-busy','true')
  if (reuse) root.inert = true
  try {
    if (!book) {
      const view = next === 'auto' ? await space.auto() : box('', empty(
        '创建第一本书','选择 TXT 或 Markdown 稿件，先核对分章，再导入。',
        wrap(btn('自动开新书',()=>navigate('auto'),'primary','pen')+btn('导入原著', openUpload, '', 'upload')),
      ))
      if (id === rev) root.innerHTML = view
      return
    }
    const related = Promise.resolve(graphRequest(next)).then(data=>({data}), error=>({error}))
    const data = await bookSummary(next)
    if (id !== rev) return
    studioUI.load(data)
    status = { ...data.status, jobs: data.jobs, budget: data.budget, bridge: data.bridge }
    if (next !== 'overview') {
      const fetched = await related
      if (id !== rev) return
      if (fetched.error) throw fetched.error
      graph = fetched.data
    }
    const render = {
      overview,
      library,
      reading: studioUI.reading,
      desk: studioUI.desk,
      search,
      graph: characters,
      timeline,
      threads,
      review,
      canon:space.canon,
      writing,
      auto:space.auto,
      models: space.models,
      study: space.study,
      skills: space.skills,
      ops: space.ops,
      marks: space.marks,
    }[next]
    const result = await render()
    if (id !== rev) return
    ui.release(root)
    root.innerHTML = stack(result)
    root.dataset.ready = 'yes'
    root.removeAttribute('aria-busy')
    root.inert = false
    window.scrollTo(0, top)
    if (page === 'search') {
      $('[name=q]').focus()
      const perf = data.performance
      if (perf && perf.mode !== 'eco' && status.indexed > 0 && (!perf.model_loaded || !perf.cached)) {
        // No query or text is sent. Search still works if this optional hint fails.
        ask('canvas', {kind:'prepare_search'}).catch(() => {})
      }
      $('[name=q]').onkeydown = (ev) => {
        if (ev.key === 'Enter' && !ev.isComposing) use(doSearch)
      }
    }
    if (page === 'graph' && $('#person')) $('#person').onchange = (ev) => use(() => choose(ev.target.value))
    if (['overview','library','desk','reading','ops','auto','models'].includes(page)) watch(id)
    if (next === 'overview') {
      const memory = $('#overview-memory')
      const fetched = await related
      if (id !== rev || !memory?.isConnected) return
      memory.removeAttribute('aria-busy')
      if (fetched.error) {
        memory.innerHTML = box('故事记忆',err(fetched.error.message)+btn('重新读取',()=>navigate('overview',true),'small'))
      } else {
        graph = fetched.data
        memory.innerHTML = overviewMemory()
      }
    }
  } catch (error) {
    if (id !== rev || error.name === 'AbortError') return
    if (!reuse) root.innerHTML = box('未能读取',err(error.message)+btn('重试',()=>navigate(next,true),'small'))
    else throw error
  } finally {
    if (id === rev) {
      root.inert = false
      root.removeAttribute('aria-busy')
    }
  }
}
async function refresh(msg) {
  dialog.close()
  summaryCache = null
  books = (await ask('books')).books
  if (book && !books.some((b) => b.book === book)) books.push({ book })
  await navigate(page, true)
  if (msg) toast(msg)
}
function initials(g) {
  if (g.ordered) return g.nodes
  const score = new Map(g.nodes.map((n) => [n, 0]))
  g.edges.forEach((r) => [r.subject, r.target].forEach((n) => score.set(n, score.get(n) + 1)))
  return [...score.keys()].sort((a, b) => score.get(b) - score.get(a))
}
function network(g, who = '', offset = 0) {
  const names = initials(g)
  if (!names.length)
    return empty(
      '还没有人物记录',
      '提取记忆后，人物和关系将在这里呈现。',
      jump('ops', '管理提取任务'),
      'nodes',
    )
  const main = names.includes(who) ? who : names[0]
  const edgeList = g.edges.filter((x) => x.subject === main || x.target === main)
  const related = [...new Set(edgeList.map((x) => (x.subject === main ? x.target : x.subject)))]
  const others = related.slice(offset, offset + 8)
  let edges = '',
    nodes = ''
  const node = (name, x, y, root = false) => {
    const label = Array.from(name)
    return (
      '<g role="button" tabindex="0" class="node" aria-label="查看 ' +
      e(name) +
      '" transform="translate(' +
      x +
      ' ' +
      y +
      ')" ' +
      bind(() => choose(name)) +
      '><title>' +
      e(name) +
      '</title><circle r="' +
      (root ? 39 : 31) +
      '" fill="' +
      (root ? '#15574d' : '#fcf4df') +
      '" stroke="' +
      (root ? '#15574d' : '#dfba78') +
      '" stroke-width="1.6"/><text fill="' +
      (root ? '#fff' : '#684927') +
      '" font-size="' +
      (label.length > 3 ? 12 : 16) +
      '" font-weight="600" text-anchor="middle" y="5">' +
      e(label.length > 4 ? label.slice(0, 3).join('') + '…' : name) +
      '</text></g>'
    )
  }
  for (const [i, name] of others.entries()) {
    const t = ((i + 0.23) / others.length) * Math.PI * 2,
      dx = 185 * Math.cos(t),
      dy = 131 * Math.sin(t)
    const edge = edgeList.find((r) => r.subject === name || r.target === name)
    const label =
      edge.detail
        .match(
          /认.{0,2}为侄|如师|义儿|之妻|之弟|次子|叹服|异志|临终荐|兄妹|兄弟|结义|义弟|义兄|父子|养父|义父|母子|夫妻|师徒|主仆|君臣|敌对|同盟|盟友|部下|投奔|交战|结拜|追随|举荐|招揽|招募|救助|反目|杀害|劝说|推荐|密谋|师生/,
        )?.[0]
        ?.replace(/认.{0,2}为侄/, '叔侄') || '关联'
    edges +=
      '<g><title>' +
      e(edge.detail) +
      '</title><path d="M240 172l' +
      dx +
      ' ' +
      dy +
      '" stroke="#98afa3" stroke-width="1.6"/><text class="edge" x="' +
      (240 + dx * 0.54) +
      '" y="' +
      (177 + dy * 0.54) +
      '" font-size="13" text-anchor="middle" fill="#466758">' +
      e(label) +
      '</text></g>'
    nodes += node(name, 240 + dx, 172 + dy)
  }
  return (
    (others.length
      ? '<svg viewBox="0 0 480 344" class="network" role="group" aria-label="关系图"><ellipse cx="240" cy="172" rx="164" ry="110" fill="none" stroke="#d9e4dd" stroke-dasharray="4 6"/>' +
        edges +
        nodes +
        node(main, 240, 172, true) +
        '</svg><div class="flex legend"><span>当前人物</span><span>直接关系</span></div>'
      : empty(main, '暂无证据明确的直接关系。', '', 'people')) +
    (related.length > 8
      ? wrap(
          (offset ? btn('上一组', () => choose(main, offset - 8), 'bare') : '') +
            (offset + 8 < related.length ? btn('下一组', () => choose(main, offset + 8), 'bare') : ''),
        )
      : '')
  )
}
let groupOffset = 0
function choose(name, offset = 0) {
  relationOffset = 0
  center = name
  groupOffset = offset
  return navigate('graph')
}
function progress() {
  const s = status,
    pct = s.paragraphs ? Math.floor((s.indexed / s.paragraphs) * 100) : 0
  return (
    split('<b>原文向量索引</b>', chip(pct + '%', pct < 100 ? 'warn' : '')) +
    '<progress class="bar" value="' +
    s.indexed +
    '" max="' +
    (s.paragraphs || 1) +
    '"></progress>' +
    split(hint(fmt(s.indexed) + ' / ' + fmt(s.paragraphs) + ' 段'), hint('BGE-M3 INT8'))
  )
}
const openThreads = () => graph.threads.filter((t) => !t.resolution).sort((a, b) => a.due - b.due)
function shortThreads() {
  const ts = openThreads()
  return ts.length
    ? ts
        .slice(0, 4)
        .map(
          (t, i) =>
            '<div class="thread"><span class="num">0' +
            (i + 1) +
            '</span><div class="grow">' +
            split('<h3>' + e(t.setup.subject) + '</h3>', chip(t.status, t.overdue ? 'warn' : '')) +
            '<p>' +
            e(t.setup.detail) +
            '</p>' +
            ref(t.setup) +
            '</div></div>',
        )
        .join('')
    : empty('没有待回收的伏笔', '追踪线索会显示在这里。', '', 'thread')
}
async function overview() {
  const s = status
  const hero =
    '<section class="hero"><div class="copy"><div class="eyebrow">当前作品</div><h1>' +
    e(book) +
    '</h1><p>原著 ' +
    fmt(s.source - studioUI.offset()) +
    ' 章　·　续作 ' +
    fmt(s.latest) +
    ' 章　·　' +
    fmt(s.characters) +
    ' 字符</p>' +
    wrap(jump('auto', '自动创作', 'primary', 'pen') + (s.source||s.latest ? btn('原文阅读',()=>directory(!!s.source),'','book'):'') + jump('canon', '全书动态记忆', 'bare', 'nodes')) +
    space.focusBar(s.focus)+
    '</div></section>'
  return hero + studioUI.dashboard() +
    '<div id="overview-memory" class="stack" aria-busy="true" role="region" aria-label="故事记忆">' +
    '<div class="summary-wait" role="status">正在整理人物和伏笔…</div></div>'
}
function overviewMemory() {
  const s = status
  const tiles = [
    ['已提取记忆', s.extract_ready??s.extracted, '章', 'scroll', 'timeline'],
    ['人物档案', graph.node_count ?? graph.nodes.length, '人', 'people', 'graph'],
    ['待回收伏笔', graph.pending ?? openThreads().length, '条', 'thread', 'threads'],
    ['原文段落', s.paragraphs, '段', 'db', 'library'],
  ]
  return (
    '<div class="stats">' +
    tiles
      .map(
        ([label, n, u, i, key]) =>
          '<button class="tile" ' +
          bind(() => navigate(key)) +
          '><span class="symbol">' +
          ico(i) +
          '</span><span><small>' +
          label +
          '</small><b>' +
          fmt(n) +
          '</b><em>' +
          u +
          '</em></span></button>',
      )
      .join('') +
    '</div>' +
    '<div class="columns">' +
    stack(
      box('人物关系', network(graph), jump('graph', '查看图谱', 'bare small', 'arrow'), 'nodes') +
        box(
          '写作入口',
          wrap(
            jump('study', '拆解原著', 'small', 'book') + jump('library','管理原著与索引','small','db') + jump('review', '记忆校订', 'small', 'review'),
          ),
          '',
          'pen',
        ),
    ) +
    stack(
      box('伏笔追踪', shortThreads(), jump('threads', '查看全部', 'bare small', 'arrow'), 'thread') +
        box(
          '近期剧情',
          graph.recent
            .slice(-3)
            .reverse()
            .map((r) => row(split('<b>' + e(r.subject) + '</b>', ref(r)) + hint(r.detail)))
            .join('') || hint('导入后提取记忆即可查看剧情。'),
          jump('timeline', '时间线'),
          'time',
        ),
    ) +
    '</div>'
  )
}
function openUpload() {
  modal(
    '导入原著',
    field('书名 · 与 DSH 项目保持一致', 'book', status.source ? '' : book, 'maxlength="64"') +
      '<label>本地稿件<input type="file" id="file" accept=".txt,.md,.markdown,text/plain"></label>' +
      hint('支持 UTF-8、GB18030 和带字节序标记的 UTF-16。先预览分章，确认后才会入库。不会调用写作模型。') +
      '<div id="upload-note"></div>' +
      btn('预览分章', preview, 'primary', 'book'),
  )
}
async function preview() {
  const name = input('book'),
    file = $('#file').files[0],
    progress = $('#upload-note')
  if (!name || name.startsWith('.') || /[\\/]/.test(name) || !file) throw Error('请填写有效书名并选择稿件')
  if (!file.size || file.size > 48000000) throw Error('请上传非空稿件，文件最大 48 MB')
  const bytes = new Uint8Array(await file.arrayBuffer())
  let text
  if ((bytes[0] === 255 && bytes[1] === 254) || (bytes[0] === 254 && bytes[1] === 255))
    text = new TextDecoder(bytes[0] === 255 ? 'utf-16le' : 'utf-16be', { fatal: true }).decode(bytes)
  else
    try {
      text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
    } catch {
      text = new TextDecoder('gb18030', { fatal: true }).decode(bytes)
    }
  if (text.length > 18000000 || text.includes('\u0000')) throw Error('请检查文本编码或分册上传')
  const parts = []
  for (let i = 0; i < text.length; ) {
    let j = Math.min(text.length, i + 250000)
    if (j < text.length && /[\uD800-\uDBFF]/.test(text[j - 1])) j--
    parts.push(text.slice(i, j))
    i = j
  }
  let upload = ''
  for (const [index, part] of parts.entries()) {
    if (!dialog.open || !progress.isConnected) return
    progress.textContent = '上传分片 ' + (index + 1) + ' / ' + parts.length
    upload = (await ask('upload', { book: name, index, count: parts.length, text: part, upload })).upload
  }
  const d = await ask('preview', { book: name, upload })
  if (!dialog.open || !progress.isConnected) return
  modal(
    '确认分章',
    title(name, chip(fmt(d.chapters) + ' 章')) +
      hint(fmt(d.chars) + ' 字符 · 原著同名异版不会覆盖') +
      '<details open><summary>章节预览</summary>' +
      d.headings
        .slice(0, 8)
        .concat(d.headings.length > 8 ? d.headings.slice(-1) : [])
        .map((h) => row(split('<b>' + h.chapter + '　' + e(h.title) + '</b>', hint(fmt(h.chars) + ' 字符'))))
        .join('') +
      '</details>' +
      '<label class="check"><input type="checkbox" id="auto-index" checked>入库后用 N100 自动建立向量索引</label><label class="check"><input type="checkbox" id="auto-outline" checked>本地提炼章节大纲，无模型费用</label>' +
      btn(
        '确认导入',
        async () => {
          await ask('import', {
            book: name,
            upload,
            digest: d.digest,
            auto_index: $('#auto-index').checked,
            auto_outline: $('#auto-outline').checked,
          })
          cutoff = null
          groupOffset = 0
          center = ''
          clearBook()
          book = name
          page = 'library'
          await refresh('已提交导入任务')
        },
        'primary',
        'upload',
      ),
  )
}
function jobsHtml(jobs) {
  const control = (j, action, label, renew = false) =>
    btn(
      label,
      async () => {
        if(action==='resume'&&['extract','refine'].includes(j.kind))return resumeAnalysis(j)
        const send = async () => {
          await ask(action, { job: j.id, expected_changed: j.changed, ...(action === 'resume' ? { confirm: true, renew } : {}) })
          await refresh('已' + label)
        }
        if (action === 'resume' && !['index', 'import', 'outline', 'lens'].includes(j.kind))
          return confirmBox(
            renew ? '重新生成' : '恢复任务',
            (renew ? '将丢弃当前章的失败生成缓存，保留已定稿章节。' : '') +
              '未完成步骤可能继续把相关书稿发送给所选模型，并产生费用。',
            send,
          )
        if (action === 'cancel') return confirmBox('取消任务', '已完成的数据会保留。', send)
        await send()
      },
      'small',
    )
  return (
    jobs
      .map((j) =>
        row(
          split(
            wrap(
              '<b>' + e(taskName(j)) + '</b>' + chip(states[j.status], j.status === 'failed' ? 'bad' : ''),
            ),
            hint(fmt(j.done) + ' / ' + fmt(j.total)),
          ) +
            hint(
              studioUI.clock(j.changed) +
                (j.status === 'complete'
                  ? '　历时 ' + studioUI.span((Date.parse(j.changed) - Date.parse(j.created)) / 1000)
                  : ''),
            ) +
            (j.params?.split_calls ? hint('单章补调 '+j.params.split_calls+' 次 · '+j.params.last_split) : '') +
            (j.error ? err(j.error) : '') +
            wrap(
              (['queued', 'running'].includes(j.status) ? control(j, 'pause', '暂停') : '') +
                (['paused', 'failed'].includes(j.status)
                  ? (j.params?.gate?jump('auto','待确认 · 前往规划','small'):control(j, 'resume', '恢复')) +
                    (j.kind === 'serial' && j.status === 'failed'
                      ? control(j, 'resume', '重新生成本章', true)
                      : '') +
                    control(j, 'cancel', '取消')
                  : ''),
            ),
        ),
      )
      .join('') || hint('暂无后台任务')
  )
}
function watch(id, delay = 6000) {
  setTimeout(async () => {
    if (id !== rev) return
    if (document.hidden || dialog.open) return watch(id, 12000)
    let next = 6000
    try {
      if (page === 'models') {
        next = 30000
        return await space.modelTick()
      }
      if (page === 'auto') {
        next = $('#book-run-list')?.dataset.active ? 6000 : 20000
        return await space.autoTick()
      }
      if (page === 'ops') {
        const busy = await space.tick()
        next = busy ? 6000 : 20000
        return
      }
      const snapshot = await studioUI.update(() => id === rev)
      if (!snapshot || id !== rev || document.hidden || dialog.open) return
      const jobs = snapshot.jobs
      if (!jobs.some((j) => ['queued', 'running', 'pausing'].includes(j.status))) next = 20000
      if (status.jobs === jobs) return
      const changed = JSON.stringify(jobs) !== JSON.stringify(status.jobs)
      const previous = status
      status = { ...status, ...snapshot.status, jobs }
      if (page === 'library') {
        const progressBar = $('#progress')
        if (progressBar && (changed || previous.indexed !== status.indexed || previous.extracted !== status.extracted)) {
          ui.release(progressBar)
          progressBar.innerHTML = progress()
        }
        if (changed) {ui.release($('#jobs'));$('#jobs').innerHTML = jobsHtml(jobs)}
      } else if (page === 'overview' && changed && jobs.some(j =>
        !['running','queued','pausing'].includes(j.status) &&
        !previous.jobs.some(old => old.id === j.id && old.status === j.status))) {
        const memory = $('#overview-memory')
        if (!memory || memory.hasAttribute('aria-busy')) return
        const fresh = await graphRequest('overview')
        if (id !== rev || !memory.isConnected) return
        graph = fresh
        ui.release(memory)
        memory.innerHTML = overviewMemory()
      }
    } catch (error) {
      if (id === rev) toast(error.message, true)
    } finally {
      if (id === rev) watch(id, next)
    }
  }, delay)
}
function modelControls(defaults={},refine=false){
 return stack(grid(field('并发请求数','workers',defaults.parallel||1,'type="number" min="1" max="8" step="1"')+
  select('每次请求','pack',[[1,'单章 · 默认隔离'],[2,'合并 2 章 · 实验'],...(refine?[]:[[3,'合并 3 章 · 实验']])],defaults.pack||1))+
  hint('并发 1 至 8，Codex 官方通道同时最多 4 个。合并可能遗漏细节，检测到跨章、漏章或引文异常会拆开重试并计费。长章自动拆分。'))
}
function modelOptions(){
 const parallel=num('workers'),pack=num('pack')
 if(!Number.isInteger(parallel)||parallel<1||parallel>8||![1,2,3].includes(pack))throw Error('请检查并发数和合并章数')
 return {parallel,pack}
}
function resumeAnalysis(j){
 modal('恢复'+taskName(j),stack(modelControls(j.params||{},j.kind==='refine')+note('跳过已完成的章节，优先复用已保存的结果，未完成部分按模型计费。')+btn('继续处理',async()=>{
  const fact=modelOptions()
  await ask('resume',{job:j.id,expected_changed:j.changed,confirm:true,fact})
  dialog.close();await refresh('任务已恢复')
 },'primary')))
}
async function extract() {
  const before=book
  const [latest,routing]=await Promise.all([ask('status'),ask('models')])
  if (before!==book) return
  const pending=latest.pending_extract || status.pending_extract
  const initial=pending ? (pending.source ? 'source' : 'new') : (status.source ? 'source' : 'new')
  if(pending && !pending.source && !pending.new) return toast('当前原著和续作的正文均已提取完毕'+(latest.preface?'，卷首未计入':''))
  const setRange=(all=false)=>{
    const scope=input('origin')
    const gap=pending?.[scope]
    const offset=scope==='source'?studioUI.offset():0
    const first=gap?Math.max(1,gap.first-offset):1
    $('[name=start]',dialog).value=first
    $('[name=end]',dialog).value=all&&gap?gap.last-offset:first
    $('#gap-summary',dialog).textContent=gap?'还有 '+gap.count+' 章未提取，首个缺口为第 '+first+' 章。默认只选一章。':pending?'该来源没有未提取的正文章节。':'已提取的章节会自动跳过。'
  }
  modal(
    '提取结构化记忆',
    select(
      '来源',
      'origin',
      [
        ['source', '原著'],
        ['new', '续作'],
      ],
      initial,
    ) + '<p class="hint" id="gap-summary" aria-live="polite"></p>' +
      grid(field('起始章', 'start', 1, numberAttrs) + field('结束章', 'end', 1, numberAttrs)) +
      btn('全部未提取章节',()=>setRange(true),'bare') +
      btn(
        '选定全书范围',
        () => {
          $('[name=start]', dialog).value = 1
          $('[name=end]', dialog).value =
            input('origin') === 'source' ? status.source - studioUI.offset() : status.latest
        },
        'bare',
      ) +
      modelControls()+
      err('所选正文会发送给记忆提取模型 '+(routing.selected.EXTRACT||'（未配置）')+'。已完成章节会跳过，超长章节将拆分为多次付费请求。') +
      btn(
        '确认提取并计费',
        async () => {
          const origin = input('origin') === 'source',
            start = num('start'),
            end = num('end')
          if (
            !Number.isInteger(start) ||
            !Number.isInteger(end) ||
            start < 1 ||
            end < start ||
            end > (origin ? status.source - studioUI.offset() : status.latest)
          )
            throw Error('请选择书内的有效章号')
          if (before!==book) throw Error('已切换作品，请重新选择范围')
          if(pending && !pending[input('origin')])throw Error('该来源没有未提取章节')
          await ask('extract', {
            origin,fact:modelOptions(),
            start: origin ? studioUI.ordinal(start) : start,
            end: origin ? studioUI.ordinal(end) : end,
            confirm: true,
          })
          await refresh('已提交提取任务')
        },
        'primary',
      ),
  )
  $('[name=origin]',dialog).onchange=()=>setRange()
  setRange()
}
const sourceOpts = [
  ['all', '全部来源'],
  ['source', '原著'],
  ['new', '续作'],
]
const originValue = (v) => (v === 'all' ? null : v === 'source')
async function library() {
  const s = status,
    style = await ask('style')
  return (
    grid(
      stack(
        box(
          '原文索引',
          stack(
            '<div id="progress">' +
              progress() +
              '</div>' +
              wrap(
                btn(
                  '补建向量',
                  async () => {
                    await ask('index')
                    await refresh('已提交索引任务')
                  },
                  '',
                  'db',
                ) + jump('search', '检索原文'),
              ),
          ),
          chip('pgvector'),
          'db',
        ) +
          box(
            '自动记忆提取',
            stack(
              title(fmt(s.extract_ready??s.extracted) + ' / ' + fmt(s.extract_total??s.source+s.latest) + ' 章') +
                (s.preface?hint('正文统计，另有 '+s.preface+' 篇卷首不参与提取。'):'') +
                hint('逐章提取人物、事件、关系、状态与伏笔。找不到原文证据的条目会进入复核列表。') +
                wrap(
                  btn('选择提取范围', extract, 'primary') +
                    jump('review', '复核记忆') +
                    jump('models', '模型设置'),
                ),
            ),
            '',
            'card',
          ) +
          box(
            '原著文风',
            stack(
              split('平均句长', chip(style.sentence + ' 字')) +
                split('平均段长', chip(style.paragraph + ' 字')) +
                split('对话占比', chip(Math.round(style.dialogue * 100) + '%')) +
                hint('从全书分层取样，作为写作与审校时的参照。'),
            ),
            '',
            'pen',
          ),
      ) +
        stack(
          box(
              '后台任务',
              '<div id="jobs">' + jobsHtml(s.jobs) + '</div>',
              wrap(jump('ops','管理任务','bare small','arrow')+ib('更新任务', 'refresh', () => refresh())),
              'time',
            ),
        ),
    ) +
    box(
      '全部作品',
      books
        .map((b) =>
          row(
            split(
              btn(b.title||b.book, () => changeBook(b.book), 'bare', 'book'),
              hint(fmt(b.source) + ' 篇原著 · ' + fmt(b.latest) + ' 章续作 · ' + fmt(b.characters) + ' 字符'),
            ),
          ),
        )
        .join(''),
      btn('新建书库', openUpload, 'small', 'plus'),
    )
  )
}
function mark(str, q) {
  return q
    ? str
        .split(q)
        .map(e)
        .join('<mark>' + e(q) + '</mark>')
    : e(str)
}
let readTurn = 0
function startReading() {
  const ticket = ++readTurn, owner = rev, wasOpen = dialog.open, previous = dialog.firstElementChild
  return () => ticket === readTurn && rev === owner && wasOpen === dialog.open && previous === dialog.firstElementChild
}
async function directory(origin,chapter=1,back=null,query='') {
  const size=24, current=startReading()
  const immersive=dialog.open&&dialog.classList.contains('immersive')
  const offset=Math.floor((chapter-1)/size)*size
  const d=await ask('canvas',{kind:'directory',origin,limit:size,offset,query})
  if(!current())return
  const go=n=>reader({origin,chapter:n})
  const find=()=>{ui.insights.remember('toc-q');return directory(origin,1,back,input('toc-q'))}
  const list=d.items.map(x=>btn(x.title,()=>go(x.n),'bare small'+(back&&back.chapter===x.n&&back.origin===origin?' current':''))).join('')
  modal('原文阅读 · 目录',stack(
    wrap((status.source?btn('原著',()=>directory(true,1,back),origin?'primary small':'small'):'')+
         (status.latest?btn('续作',()=>directory(false,1,back),origin?'small':'primary small'):'')+
         (back?btn('返回本章',()=>reader(back),'bare small'):'')+chip(d.total+' 篇'))+
    grid(wrap(field('原书章号','toc-n',Math.max(1,chapter-(origin?studioUI.offset():0)),numberAttrs)+
      btn('按章跳转',()=>{const n=num('toc-n')
        if (!Number.isInteger(n)||n<1||n>(origin?status.source-studioUI.offset():status.latest))throw Error('请检查章号')
        return go(origin?studioUI.ordinal(n):n)},'small'))+
      wrap(field('查找章名','toc-q',query,'maxlength="80"')+btn('查找',find,'small')))+
    (list?'<div class="toc-list">'+list+'</div>':hint('没有匹配的章节'))+
    (d.total>size?pageJump(1+offset/size,Math.ceil(d.total/size),p=>directory(origin,1+(p-1)*size,back,query)):'')
  ),true)
  dialog.classList.toggle('immersive',immersive)
  $('[name=toc-q]',dialog).onkeydown=ev=>{if(ev.key==='Enter'&&!ev.isComposing)use(find)}
}
async function reader(r) {
  const current=startReading()
  const immersive=dialog.open&&dialog.classList.contains('immersive')
  const c = await ask('chapter', { origin: r.origin, chapter: r.chapter }),
    max = c.origin ? status.source : status.latest
  if (!current()) return
  const anchor = c.anchors?.find(a => r.anchorId ? a.id === r.anchorId : r.quote && a.quote === r.quote)
  const stale = !!r.anchorId && (!anchor || anchor.quote !== r.quote || (r.revision != null && c.revision !== r.revision))
  const spans = new Map((!stale && anchor?.status === 'unique' ? anchor.spans : []).map(s => [s.pos, s]))
  const find = stale || anchor ? null : r.quote || r.match
  function highlight(p) {
    const spot = spans.get(p.pos)
    if (!spot) return mark(p.text, find)
    const points = Array.from(p.text)
    return e(points.slice(0,spot.start).join('')) + '<mark>' +
      e(points.slice(spot.start,spot.end).join('')) + '</mark>' + e(points.slice(spot.end).join(''))
  }
  const buttons = wrap(
    (c.chapter > 1 ? btn('上一章', () => reader({ ...c, chapter: c.chapter - 1 }), 'small', 'left') : '') +
      (c.chapter < max
        ? btn('下一章', () => reader({ ...c, chapter: c.chapter + 1 }), 'small', 'arrow')
        : '') +
      btn('目录',()=>directory(c.origin,c.chapter,{chapter:c.chapter,origin:c.origin}),'small','scroll')+
      btn(immersive?'退出沉浸':'沉浸阅读', () => {
        const active=dialog.classList.toggle('immersive')
        dialog.querySelectorAll('.focus-reading').forEach(el=>el.lastChild.textContent=active?'退出沉浸':'沉浸阅读')
      }, 'small focus-reading', 'book') +
      btn('收藏本章', () => space.annotate(c, 0), 'small', 'thread') +
      btn(
        '新增记忆',
        () => edit({ origin: c.origin, chapter: c.chapter, quote: r.quote || '' }),
        'small',
        'plus',
      ),
  )
  const canUndo = c.changes?.[0]?.revision === c.revision && c.changes[0].op !== 'undo'
  const changeList = (c.changes || [])
    .map((x) =>
      hint(
        '版本 ' +
          x.revision +
          ' · ' +
          ({ remove: '移除', replace: '校订', add: '新增', undo: '撤销' }[x.op] || x.op) +
          ' · ' +
          new Date(x.created).toLocaleString('zh-CN'),
      ),
    )
    .join('')
  modal(
    loc(c) + ' · ' + book,
    buttons +
      '<details><summary>本章记忆 ' +
      c.facts.length +
      ' 条 · 历史修订 ' +
      c.revision +
      '</summary>' +
      c.facts
        .map((x, i) => fact({ ...x, origin: c.origin, chapter: c.chapter, revision: c.revision, slot: i }))
        .join('') +
      changeList +
      (canUndo
        ? btn(
            '撤销最近一次人工修改',
            () =>
              confirmBox('撤销', '仅还原该章上一次人工修订前的记忆。', async () => {
                await ask('edit', { op: 'undo', origin: c.origin, chapter: c.chapter, revision: c.revision })
                await refresh('已撤销最近一次修改')
              }),
            'small danger',
          )
        : '') +
      '</details>' +
      (stale ? hint('原文版本或引文定位已变化，请返回刷新后重查。') :
        anchor?.status === 'multiple' ? hint('有多处相同原文，未自动选择。') :
        spans.size ? hint('逐字核对 · ' + spans.size + ' 段 · 仅定位原文，事实状态不变') : '') +
      '<article class="reader">' +
      c.paragraphs
        .map(
          (p) =>
            '<p class="' +
            (spans.has(p.pos) || (!stale && (r.paragraph === p.pos || (!anchor && r.quote && p.text.includes(r.quote)))) ? 'found' : '') +
            '">' +
            highlight(p) +
            btn('批注', () => space.annotate(c, p.pos), 'bare small annotate') +
            '</p>',
        )
        .join('') +
      '</article>' +
      buttons,
    true,
  )
  dialog.classList.toggle('immersive',immersive)
  const target = $('.found', dialog) || $('mark', dialog)
  if (target) target.scrollIntoView({ block: 'center' })
}
async function search() {
  return (
    box(
      '原文检索',
      stack(
        '<div class="flex">' +
          field(
            '',
            'q',
            keyword,
            'maxlength="2000" aria-label="检索词" placeholder="如：谁捡走了渡口的旧钥匙？"',
          ).replace('<label>', '<label class="grow">') +
          btn('检索', doSearch, 'primary', 'search') +
          '</div><div class="formline">' +
          select('范围', 'origin', sourceOpts, 'all') +
          field('起始章', 'start', 1, numberAttrs) +
          field('结束章', 'end', '', numberAttrs + ' placeholder="不限"') +
          select(
            '模式',
            'hybrid',
            [
              ['yes', '混合检索'],
              ['no', '仅关键词'],
            ],
            'yes',
          ) +
          '</div>',
      ),
      chip('BM25 + BGE-M3'),
      'search',
    ) +
    '<div class="stack" id="hits">' +
    empty('从原著中寻找依据', '可以输入人名、原句或自然语言问题，点击命中段落回看原文。', '', 'search') +
    '</div>'
  )
}
async function doSearch() {
  const hits = $('#hits'),
    query = input('q', app)
  if (!query) throw Error('请输入检索词')
  ui.insights.remember('q',query)
  keyword = query
  const stamp = String(++serial)
  ui.release(hits)
  hits.dataset.idSearch = stamp
  hits.innerHTML = '<div class="loading">检索中…</div>'
  const args = {
    query,
    origin: originValue(input('origin', app)),
    start: num('start', app),
    end: num('end', app) || null,
    hybrid: input('hybrid', app) === 'yes',
    limit: 12,
  }
  if (args.origin === true) {
    args.start = studioUI.ordinal(args.start)
    if (args.end) args.end = studioUI.ordinal(args.end)
  }
  const t = performance.now()
  let result
  try {
    result = await ask('recall', args)
  } catch (error) {
    if (!hits.isConnected || hits.dataset.idSearch !== stamp) return
    hits.textContent = ''
    throw error
  }
  if (!hits.isConnected || hits.dataset.idSearch !== stamp) return
  hits.innerHTML =
    result.warnings.map(err).join('') +
    split(
      title('检索结果'),
      hint('返回 ' + result.hits.length + ' 段 · ' + Math.round(performance.now() - t) + ' ms'),
    ) +
    (result.hits
      .map(
        (r) =>
          '<button class="hit" ' +
          bind(() => reader({ ...r, match: query })) +
          '><span class="flex"><b>' +
          loc(r) +
          ' · 段落 ' +
          r.paragraph +
          '</b>' +
          Object.entries(r.ranks)
            .map(([k, v]) => chip({ bm25: '关键词', vector: '语义', exact: '原句' }[k] + ' #' + v))
            .join('') +
          '</span><span class="excerpt">' +
          mark(r.text, query) +
          '</span></button>',
      )
      .join('') || empty('没有匹配原文', '放宽章节范围或更换关键词。'))
}
function fact(r, editable = true) {
  return row(
    split(
      wrap(chip(r.kind) + '<b>' + e(r.subject) + (r.target ? ' → ' + e(r.target) : '') + '</b>'),
      wrap(ref(r) + (editable ? btn('校订', () => edit(r), 'bare small', 'pen') : '')),
    ) +
      (r.time ? hint(r.time) : '') +
      (r.context_identity ? hint('本处确认 · ' + r.context_identity + '，其他章节同名需另核') : '') +
      '<p>' +
      e(r.detail) +
      '</p>' +
      (r.quote ? '<blockquote>' + e(r.quote) + '</blockquote>' : ''),
  )
}
async function edit(r) {
  const existing = Number.isInteger(r.slot)
  const payload = {
    origin: r.origin,
    chapter: r.chapter,
    revision: r.revision,
    slot: r.slot,
    proposal: r.proposal,
  }
  const save = async (op) => {
    const kind = input('kind'),
      fact = { kind, subject: input('subject'), quote: input('quote'), detail: input('detail') }
    for (const k of ['time', 'identity', 'target_identity', 'attribute', 'value', 'target', 'entity_type'])
      if (input(k)) fact[k] = input(k)
    if (input('aliases'))
      fact.aliases = input('aliases')
        .split(/[、，,]/)
        .map((x) => x.trim())
        .filter(Boolean)
    if (input('due')) fact.due = num('due')
    await ask('edit', { ...payload, op, fact })
    await refresh('记忆已更新')
  }
  modal(
    existing ? '校订记忆' : '新增记忆',
    split(
      hint(loc(r)),
      btn('回看原文', () => reader(r), 'bare small'),
    ) +
      grid(select('分类', 'kind', kinds, r.kind || '事件') + field('对象', 'subject', r.subject)) +
      '<div class="stack" id="extra"></div>' +
      area('记忆内容', 'detail', r.detail, 300) +
      area('原文连续引句 · 必须能在本章找到', 'quote', r.quote, 300) +
      field('故事时间（可选）', 'time', r.time) +
      wrap(
        btn('核验证据并保存', () => save(existing ? 'replace' : 'add'), 'primary', 'check') +
          (existing
            ? btn(
                '移除',
                () => confirmBox('移除记忆', '只移除此条记忆，原著不变。', () => save('remove')),
                'danger',
              )
            : ''),
      ),
  )
  const extra = () => {
    const k = input('kind')
    $('#extra').innerHTML =
      (['别名', '关系'].includes(k) ? field('另一对象', 'target', r.target) : '') +
      (k === '别名'
        ? select(
            '实体类型',
            'entity_type',
            ['人物', '地点', '物品', '势力', '世界观'],
            r.entity_type || '人物',
          )
        : '') +
      (k === '人物' ? field('同一引句中的别名（用顿号分隔）', 'aliases', r.aliases?.join('、')) : '') +
      (['人物', '关系', '状态', '知情', '物资', '别名'].includes(k)
        ? field('消歧标识（如林舟·医师，可选）', 'identity', r.identity)
        : '') +
      (k === '关系' ? field('另一对象的消歧标识', 'target_identity', r.target_identity) : '') +
      (['人物', '状态', '物资'].includes(k)
        ? grid(field('属性', 'attribute', r.attribute) + field('取值', 'value', r.value))
        : '') +
      (['发展', '伏笔'].includes(k)
        ? field('预计回收章 · 原著与续作累计', 'due', r.due || '', numberAttrs)
        : '')
  }
  $('[name=kind]', dialog).onchange = extra
  extra()
}
let cutoff = null
async function characters() {
  const g = graph
  const names = initials(g),
    name = names.includes(center) ? center : names[0],
    p = g.people[name]
  if (!p)
    return empty(
      '还没有人物档案',
      '先提取记忆，或清除当前回溯范围。',
      cutoff
        ? btn('取消回溯', () => {
            cutoff = null
            relationOffset = groupOffset = 0
            return navigate('graph')
          })
        : jump('library', '提取记忆'),
    )
  const relations = g.relations || {items:g.edges.filter(x=>x.subject===name||x.target===name).flatMap(x=>x.history),total:0}
  const moveRelations = n => { relationOffset=(n-1)*12;return navigate('graph',true) }
  const entities = g.entity_counts || Object.fromEntries(Object.entries(g.entities||{}).map(([k,v])=>[k,v.length]))
  return (
    box(
      '',
      stack(
        '<div class="formline"><label>图谱中心<select id="person">' +
          opts(names, name) +
          '</select></label>' +
          select('回溯来源', 'scope', sourceOpts.slice(1), cutoff?.origin === false ? 'new' : 'source') +
          field('截至章号', 'until', cutoff?.end || '', numberAttrs + ' placeholder="最新"') +
          btn(
            '回溯',
            () => {
              relationOffset = groupOffset = 0
              cutoff = num('until', app)
                ? {
                    origin: input('scope', app) === 'source',
                    end:
                      input('scope', app) === 'source'
                        ? studioUI.ordinal(num('until', app))
                        : num('until', app),
                  }
                : null
              return navigate('graph')
            },
            'primary',
            'time',
          ) +
          (cutoff
            ? btn('最新', () => {
                cutoff = null
                relationOffset = groupOffset = 0
                return navigate('graph')
              })
            : '') +
          '</div>',
      ),
    ) +
    '<div class="columns">' +
    stack(
      box(
        '关系图谱',
        network(g, name, groupOffset),
        hint(names.length + ' 人 · ' + (g.edge_count ?? g.edges.length) + ' 条关系'),
        'nodes',
      ) +
        box(
          '关系变迁',
          (relations.items.map(x=>fact(x)).join('') || hint('当前角色暂无关系记录。')) +
            (relations.total>12 ? pageJump(1+Math.floor(relations.offset/12),Math.ceil(relations.total/12),moveRelations) : ''),
        ),
    ) +
    stack(
      box(
        name,
        stack(
          hint('别名 · ' + (p.aliases.join('、') || '未记录')) +
            Object.entries(p.states)
              .map(([k, r]) => split('<b>' + e(k) + '</b>', wrap(e(r.value) + ref(r))))
              .join('') +
            '<div class="flex">' +
            btn(
              '查看相关事件',
              () => {
                focusName = name
                timelineFilter = ''
                tpage = 0
                return navigate('timeline')
              },
              'small',
              'time',
            ) +
            '</div>',
        ),
        chip(cutoff ? '回溯状态' : '当前状态'),
        'people',
      ) +
        box(
          '人物经历',
          p.history
            .slice(-12)
            .reverse()
            .map((r) => fact(r))
            .join('') || hint('当前人物由关系记录引入。'),
        ),
    ) +
    '</div>' +
    box(
      '实体档案',
      wrap(Object.entries(entities).map(([kind,n])=>
        btn(kind+' · '+fmt(n),()=>entityPage(kind),'small','book')).join('')) ||
        hint('尚无地点、势力、物品或世界观记录。'),
    )
  )
}
async function entityPage(kind,pageNumber=1) {
  const limit = 12
  const d = await ask('graph',{...cutoff,mode:'entities',query:kind,limit,offset:(pageNumber-1)*limit})
  modal(kind+' · '+fmt(d.total),stack(
    d.items.map(x=>fact(x)).join('') +
    (d.total>limit ? pageJump(1+Math.floor(d.offset/limit),Math.ceil(d.total/limit),n=>entityPage(kind,n)) : '')
  ),true)
}
async function timeline() {
  const limit = 16
  const d = await ask('timeline', { offset: tpage * limit, kind: timelineFilter, query: focusName, limit })
  const go = (n) => {
    tpage = n
    return navigate('timeline')
  }
  return (
    box(
      '剧情时间线',
      stack(
        '<div class="formline">' +
          select('类别', 'kind', [['', '所有类别'], ...kinds], timelineFilter) +
          field('关键词', 'term', focusName, 'placeholder="人物、引文或事件"') +
          btn(
            '筛选',
            () => {
              timelineFilter = input('kind', app)
              focusName = input('term', app)
              ui.insights.remember('term',focusName)
              return go(0)
            },
            'primary',
            'search',
          ) +
          btn('清除', () => {
            timelineFilter = focusName = ''
            return go(0)
          }) +
          '</div>',
      ),
      chip(fmt(d.total) + ' 条'),
      'time',
    ) +
    box(
      '',
      (d.items.map((x) => fact(x)).join('') || empty('暂时没有匹配的剧情')) +
        pageJump(tpage+1,Math.ceil(d.total/limit),n=>go(n-1)),
    )
  )
}
function threads() {
  const tabs = ['全部', '已埋设', '发展中', '已逾期', '已回收']
  const items = graph.items ?? graph.threads.filter(t=>!threadFilter || t.status===threadFilter)
  const move = n => { threadOffset=(n-1)*12;return navigate('threads') }
  const count = (s,i) => graph.counts ? (i ? graph.counts[s]||0 : graph.all) :
    graph.threads.filter(t=>!i||t.status===s).length
  return (
    '<div class="tabs">' +
    tabs
      .map((s, i) =>
        btn(
          s + ' ' + count(s,i),
          () => {
            threadOffset = 0
            threadFilter = i ? s : ''
            return navigate('threads')
          },
          (threadFilter || '全部') === s ? 'active' : '',
        ),
      )
      .join('') +
    '</div>' +
    (items
      .map((t) =>
        box(
          t.setup.subject,
          fact(t.setup) +
            (t.developments.length
              ? '<details><summary>发展记录 · ' +
                t.developments.length +
                '</summary>' +
                t.developments.map((r) => fact(r)).join('') +
                '</details>'
              : '') +
            (t.resolution ? fact(t.resolution) : hint('预计在累计第 ' + t.due + ' 章前回收，含原著。')),
          chip(t.status, t.overdue ? 'warn' : ''),
          'thread',
        ),
      )
      .join('') || empty('尚无此类伏笔', '可在原文阅读时补录伏笔、发展与回收。')) +
    (graph.total>12 ? pageJump(1+Math.floor(graph.offset/12),Math.ceil(graph.total/12),move) : '')
  )
}
let reviewKind='pending',reviewOffset=0
async function review() {
  const limit=12, kind=reviewKind
  const move=(k,p=1)=>{reviewKind=k;reviewOffset=(p-1)*limit;return navigate('review',true)}
  const d = await ask('review_queue',{kind,offset:reviewOffset,limit})
  const count=d.counts?.[kind]??d.items.length
  if(reviewOffset>0&&!d.items.length){reviewOffset=0;return review()}
  const ignored=kind==='dismissed'
  return (
    note('仅有原文证据的记忆才会参与续写。可在章节中查看修订记录或撤销最近一次人工修改。') +
    box(
      '身份与线索',
      graph.ambiguous.map((a) => err(a.name + ' 可能是 ' + a.candidates.join('、'))).join('') +
        ((graph.items??graph.flags).map((x) => row(err(x.reason) + fact(x.fact))).join('') || hint(graph.identity_pending?'另有身份候选需要核实，请查看消歧证据。':'暂无待辨认的记忆。')) +
        (graph.total>10 ? pageJump(1+Math.floor(graph.offset/10),Math.ceil(graph.total/10),n=>{
          flagOffset=(n-1)*10;return navigate('review',true)
        }) : ''),
      wrap(chip('待消歧 '+(graph.identity_pending||0)+' 对')+btn('人物与实体消歧',()=>ui.insights.identities(),'small','people')),
      'people',
    ) +
    box(
      ignored?'已忽略引文':'待复核引文',
      wrap(btn('待复核 '+(d.counts?.pending||0),()=>move('pending'),ignored?'small':'primary small')+
        btn('已忽略 '+(d.counts?.dismissed||0),()=>move('dismissed'),ignored?'primary small':'small'))+
      (d.items
        .map((r) => {
          const value = { ...r.fact, origin: r.origin, chapter: r.chapter, proposal: r.id }
          return row(
            split(wrap(chip(r.reason, 'warn') + '<b>' + e(r.fact.subject) + '</b>'), ref(r)) +
              '<p>' +
              e(r.fact.detail) +
              '</p><blockquote>' +
              e(r.fact.quote) +
              '</blockquote>' +
              wrap(
                ignored ? btn('恢复到待复核',async()=>{
                  await ask('edit',{origin:r.origin,chapter:r.chapter,op:'restore',proposal:r.id})
                  await refresh('已恢复，可在待复核页找到')
                },'small') : btn('核对并修改', () => edit(value), 'small') +
                  btn(
                    '忽略此条',
                    async () => {
                      await ask('edit', {
                        origin: r.origin,
                        chapter: r.chapter,
                        op: 'dismiss',
                        proposal: r.id,
                      })
                      await refresh('已忽略')
                    },
                    'bare small',
                  ),
              ),
          )
        })
        .join('') || hint(ignored?'暂无已忽略引文。':'暂无待复核引文。'))+
        (count>limit?pageJump(1+reviewOffset/limit,Math.ceil(count/limit),p=>move(kind,p)):''),
      chip(count+' 条'),
      'review',
    )
  )
}
async function trial(ticket) {
  const t = await ask('ballot', { query: ticket })
  if (!t.entries) throw Error('旧版试写未存储候选正文')
  const names = t.entries.map((_, i) => '候选 ' + String.fromCharCode(65 + i))
  const body = t.entries
    .map((x, i) =>
      box(
        names[i] + ' · ' + x.title,
        (t.models ? hint(t.models[i]) : '') +
          '<p>' +
          e(x.summary) +
          '</p><details><summary>阅读全文 · ' +
          fmt(x.metrics.chars) +
          ' 字</summary><article class="reader">' +
          e(x.content) +
          '</article></details>' +
          (!t.scores && !t.models
            ? field('评分（0–100）', 'score' + i, '', 'type="number" min="0" max="100"')
            : ''),
        t.scores ? chip(t.scores[i] + ' 分' + (t.chosen === i + 1 ? ' · 优胜' : '')) : '',
      ),
    )
    .join('')
  const vote = async () => {
    const scores = t.entries.map((_, i) => input('score' + i))
    if (scores.some((x) => x === '' || !Number.isInteger(+x) || +x < 0 || +x > 100))
      throw Error('请给每个候选评分')
    const pick = num('pick') || null
    await ask('score', { scores: scores.map(Number), query: ticket, pick })
    await trial(ticket)
  }
  modal(
    '匿名试写 · 第 ' + t.chapter + ' 章',
    body +
      (!t.scores && !t.models
        ? select('同分时选择优胜者', 'pick', [['', '按最高分'], ...names.map((v, i) => [i + 1, v])], '') +
          btn('提交评分 · 不可改票', vote, 'primary')
        : wrap(
            (!t.models
              ? btn('揭晓模型', async () => {
                  await ask('reveal', { query: ticket })
                  await trial(ticket)
                })
              : '') +
              (t.chosen
                ? btn(
                    '采用优胜模型',
                    () =>
                      confirmBox('采用', '将更新本书正文模型，试写不会写入定稿。', async () => {
                        await ask('choose', { query: ticket })
                        await refresh('已采用优胜模型')
                      }),
                    'primary',
                  )
                : hint('已揭晓的候选不能重新评分。')),
          )),
    true,
  )
}
async function writing() {
  const d = await ask('runs')
  const propose = async (intent) => {
    await ask('propose', { intent })
    await refresh('已送入本机 DSH 的续写页，等待作者确认')
  }
  const send = (action) =>
    propose({
      action,
      chapter: num('chapter', app),
      count: action === 'blind' ? 1 : num('count', app),
      query: input('goal', app),
    })
  const list = d.requests
    .slice(0, 4)
    .map((r) =>
      row(
        split('<b>' + actions[r.payload.action] + '</b>', chip(states[r.status])) +
          hint(r.payload.query || '续作第 ' + r.payload.chapter + ' 章起') +
          (r.status === 'pending'
            ? btn(
                '撤回',
                async () => {
                  await ask('withdraw', { key: r.id })
                  await refresh('已撤回')
                },
                'bare small',
              )
            : ''),
      ),
    )
    .join('')
  return (
    note('这里的请求需要在 Windows 端审核。电脑关机时，可在「自动创作」直接启动 N100 任务。') +
    grid(
      stack(
        box(
          '准备续写',
          stack(
            grid(
              field('续作起始章', 'chapter', status.latest + 1, numberAttrs) +
                field('章数', 'count', 1, 'type="number" min="1" max="1000"'),
            ) +
              area('续写方向', 'goal') +
              wrap(
                btn('请求续写', () => send('batch'), 'primary', 'pen') +
                  btn('请求试写', () => send('blind')) +
                  btn('补录已存稿', () => send('sync'), 'bare'),
              ),
          ),
          jump('canon', '核对剧情'),
        ) +
          box(
            '续写批次',
            d.runs
              .map((r) =>
                row(
                  split(
                    '<b>第 ' + r.chapter + '–' + r.end + ' 章</b>',
                    chip(states[r.status], r.status === 'failed' ? 'bad' : ''),
                  ) +
                    hint(
                      '已完成 ' +
                        (r.next - r.chapter) +
                        ' / ' +
                        (r.end - r.chapter + 1) +
                        ' 章 · ' +
                        r.query.slice(0, 90),
                    ) +
                    (r.detail ? err(r.detail) : '') +
                    (r.status === 'running'
                      ? btn(
                          '暂停批次',
                          async () => {
                            await ask('halt', { run: r.run })
                            await refresh('已要求暂停')
                          },
                          'small',
                        )
                      : r.status !== 'complete'
                        ? btn('请求恢复', () => propose({ action: 'resume_batch', run: r.run }), 'small')
                        : ''),
                ),
              )
              .join('') || hint('暂无续写批次。'),
            ib('刷新续写', 'refresh', () => refresh()),
          ),
      ) +
        stack(
          box('本机确认', list || hint('暂无待处理的请求。'), '', 'check') +
            box(
              '匿名试写',
              d.trials
                .map((t) =>
                  row(
                    split(
                      btn('第 ' + t.chapter + ' 章 · ' + t.ticket.slice(0, 7), () => trial(t.ticket), 'bare'),
                      chip(t.revealed ? '已揭晓' : t.scored ? '已评分' : '待评分'),
                    ),
                  ),
                )
                .join('') || hint('每次试写保留独立票号，评分后可揭晓模型。'),
              '',
              'pen',
            ) +
            box(
              '最近定稿审校',
              d.receipts
                .map(
                  (a) =>
                    '<details><summary>第 ' +
                    a.chapter +
                    ' 章 · ' +
                    a.chars +
                    ' 字 · 原生文风分 ' +
                    a.score +
                    '</summary>' +
                    hint('修订 ' + a.revision + ' 次') +
                    Object.entries(a.observations || {})
                      .map(([k, v]) => row('<b>' + e(k) + '</b>' + e(v)))
                      .join('') +
                    [...a.warnings, ...a.style, ...a.suggestions].map(hint).join('') +
                    '</details>',
                )
                .join('') || hint('这里显示通过审核并由锻炉保存的新章节。'),
            ),
        ),
    )
  )
}
start().catch((error) => {
  login()
  toast(error.message, true)
})
