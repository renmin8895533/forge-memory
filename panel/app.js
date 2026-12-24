import { studio } from './studio.js'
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
  search: ['原文检索', 'search'],
  graph: ['人物关系', 'nodes'],
  timeline: ['剧情时间线', 'time'],
  threads: ['伏笔追踪', 'thread'],
  review: ['记忆校订', 'review'],
  card: ['续写状态卡', 'card'],
  desk: ['N100 创作台', 'pen'],
  workshop: ['改写工坊', 'review'],
  writing: ['续写与盲测', 'pen'],
  models: ['模型设置', 'settings'],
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
  threadFilter = '',
  timelineFilter = '',
  focusName = ''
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
const field = (label, name, value = '', attrs = '') =>
  '<label>' + e(label) + '<input name="' + name + '" value="' + e(value) + '" ' + attrs + '></label>'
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
    toast(error.message, true)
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
    cache: 'no-store',
    redirect: 'error',
    headers: { 'Content-Type': 'application/json', 'X-Forge-Panel': '1', 'X-Forge-CSRF': csrf },
    body: data ? JSON.stringify(data) : undefined,
  })
  const reply = await r.json().catch(() => ({ detail: '网络中断，请刷新后检查进度' }))
  if (r.status === 401 && path !== 'login') login()
  if (!r.ok) throw Error(reply.detail || '请求失败')
  return reply
}
const ask = (action, args = {}) => rpc('request', { ...args, action, book: book || '书库' })
const jobNames = {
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
const studioUI = studio({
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
  jobs: jobNames,
})
function login() {
  studioUI.reset()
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
async function changeBook(next) {
  studioUI.reset()
  book = next
  cutoff = null
  groupOffset = 0
  center = ''
  tpage = 0
  keyword = ''
  threadFilter = ''
  timelineFilter = ''
  focusName = ''
  if (!books.find((b) => b.book === next)) books.push({ book: next })
  await navigate('overview')
}
function shell() {
  const toggle = () => $('aside').classList.toggle('open')
  const group = { overview: '作品', graph: '故事记忆', card: '创作' }
  const links = Object.entries(pages)
    .map(
      ([key, [name, icon]]) =>
        (group[key] ? '<small>' + group[key] + '</small>' : '') +
        jump(key, name, page === key ? 'active' : '', icon),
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
    opts([...books.map((b) => b.book), ['', '＋ 新建书库']], book) +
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
    '<h1 class="grow">' +
    pages[page][0] +
    '</h1><button aria-label="检索原文" class="quick" ' +
    bind(() => navigate('search')) +
    '>' +
    ico('search') +
    '<span class="grow">搜索原文、人物、情节</span><kbd>Ctrl K</kbd></button><span class="divider"></span>' +
    ib('刷新', 'refresh', () => navigate(page, true)) +
    btn('导入原著', openUpload, 'primary', 'upload') +
    '</header><div id="view"><div class="loading">正在读取书库…</div></div></main>'
  $('#books').onchange = (ev) => {
    const value = ev.target.value
    ev.target.value = book
    use(() => (value ? changeBook(value) : openUpload()))
  }
}
async function navigate(next, preserve = false) {
  const id = ++rev,
    top = preserve ? window.scrollY : 0
  dialog.close()
  dialog.innerHTML = ''
  handlers.clear()
  page = next
  shell()
  if (!book) {
    content().innerHTML = box(
      '',
      empty(
        '创建第一本书',
        '选择 TXT 或 Markdown 稿件，先核对分章，再导入。',
        btn('导入原著', openUpload, 'primary', 'upload'),
      ),
    )
    return
  }
  const [data, g] = await Promise.all([
    ask('library'),
    next === 'overview' || next === 'graph' || next === 'threads' || next === 'review' ? ask('graph') : null,
  ])
  if (id !== rev) return
  studioUI.load(data)
  status = { ...data.status, jobs: data.jobs, budget: data.budget, bridge: data.bridge }
  graph = g
  const render = {
    overview,
    library,
    reading: studioUI.reading,
    workshop: studioUI.workshop,
    desk: studioUI.desk,
    search,
    graph: characters,
    timeline,
    threads,
    review,
    card,
    writing,
    models,
  }[next]
  const result = await render()
  if (id !== rev) return
  content().innerHTML = stack(result)
  window.scrollTo(0, top)
  if (page === 'search') {
    $('[name=q]').focus()
    $('[name=q]').onkeydown = (ev) => {
      if (ev.key === 'Enter') use(doSearch)
    }
  }
  if (page === 'graph' && $('#person')) $('#person').onchange = (ev) => use(() => choose(ev.target.value))
  if (['overview', 'library', 'desk', 'workshop', 'reading'].includes(page)) watch(id)
}
async function refresh(msg) {
  dialog.close()
  books = (await ask('books')).books
  if (book && !books.some((b) => b.book === book)) books.push({ book })
  await navigate(page, true)
  if (msg) toast(msg)
}
function initials(g) {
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
      jump('library', '管理提取任务'),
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
  const total = s.source + s.latest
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
    wrap(jump('desk', '继续创作', 'primary', 'pen') + jump('card', '续写状态卡', '', 'card')) +
    '</div></section>'
  const tiles = [
    ['已提取记忆', s.extracted, '章', 'scroll', 'timeline'],
    ['人物档案', graph.nodes.length, '人', 'people', 'graph'],
    ['待回收伏笔', openThreads().length, '条', 'thread', 'threads'],
    ['原文段落', s.paragraphs, '段', 'db', 'library'],
  ]
  return (
    hero +
    studioUI.dashboard() +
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
          '记忆进度',
          stack(
            progress() +
              split(
                hint('结构化记忆覆盖 ' + s.extracted + ' / ' + total + ' 章'),
                jump('library', '管理任务'),
              ),
          ),
          chip(
            s.remaining ? '索引进行中' : s.paragraphs ? '索引完整' : '等待导入',
            s.remaining ? 'warn' : '',
          ),
          'db',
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
  const labels = jobNames
  const control = (j, action, label, renew = false) =>
    btn(
      label,
      async () => {
        const send = async () => {
          await ask(action, { job: j.id, ...(action === 'resume' ? { confirm: true, renew } : {}) })
          await refresh('已' + label)
        }
        if (action === 'resume' && !['index', 'import', 'outline'].includes(j.kind))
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
              '<b>' + labels[j.kind] + '</b>' + chip(states[j.status], j.status === 'failed' ? 'bad' : ''),
            ),
            hint(fmt(j.done) + ' / ' + fmt(j.total)),
          ) +
            hint(
              studioUI.clock(j.changed) +
                (j.status === 'complete'
                  ? '　历时 ' + studioUI.span((Date.parse(j.changed) - Date.parse(j.created)) / 1000)
                  : ''),
            ) +
            (j.error ? err(j.error) : '') +
            wrap(
              (['queued', 'running'].includes(j.status) ? control(j, 'pause', '暂停') : '') +
                (['paused', 'failed'].includes(j.status)
                  ? control(j, 'resume', '恢复') +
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
function watch(id) {
  setTimeout(async () => {
    if (id !== rev) return
    try {
      await studioUI.update(() => id === rev)
      if (id !== rev || document.hidden || dialog.open) return
      if (page === 'library') {
        const latest = await ask('status')
        if (id !== rev) return
        const changed = JSON.stringify(latest.jobs) !== JSON.stringify(status.jobs.slice(0, 5))
        status = { ...latest, jobs: status.jobs }
        $('#progress').innerHTML = progress()
        if (changed) {
          const updated = await ask('jobs')
          if (id !== rev) return
          status.jobs = updated.jobs
          $('#jobs').innerHTML = jobsHtml(status.jobs)
        }
      }
    } catch (error) {
      if (id === rev) toast(error.message, true)
    } finally {
      if (id === rev) watch(id)
    }
  }, 6000)
}
function extract() {
  modal(
    '提取结构化记忆',
    select(
      '来源',
      'origin',
      [
        ['source', '原著'],
        ['new', '续作'],
      ],
      status.source ? 'source' : 'new',
    ) +
      grid(field('起始章', 'start', 1, numberAttrs) + field('结束章', 'end', 1, numberAttrs)) +
      btn(
        '选定全书范围',
        () => {
          $('[name=start]', dialog).value = 1
          $('[name=end]', dialog).value =
            input('origin') === 'source' ? status.source - studioUI.offset() : status.latest
        },
        'bare',
      ) +
      err('所选正文会发送到当前提取模型。已完成章节会跳过，超长章节将拆分为多次付费请求。') +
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
          await ask('extract', {
            origin,
            start: origin ? studioUI.ordinal(start) : start,
            end: origin ? studioUI.ordinal(end) : end,
            confirm: true,
          })
          await refresh('已提交提取任务')
        },
        'primary',
      ),
  )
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
    studioUI.dashboard() +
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
              title(fmt(s.extracted) + ' / ' + fmt(s.source + s.latest) + ' 章') +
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
            '章节阅读',
            stack(
              grid(
                select('来源', 'part', sourceOpts.slice(1), s.source ? 'source' : 'new') +
                  field('章号', 'chapter', 1, numberAttrs),
              ) +
                wrap(
                  btn(
                    '打开原文',
                    () =>
                      reader({
                        chapter:
                          input('part', app) === 'source'
                            ? studioUI.ordinal(num('chapter', app))
                            : num('chapter', app),
                        origin: input('part', app) === 'source',
                      }),
                    'primary',
                    'book',
                  ) +
                    (s.source ? ref({ origin: true, chapter: s.source }) : '') +
                    (s.latest ? ref({ origin: false, chapter: s.latest }) : ''),
                ),
            ),
            hint(s.source - studioUI.offset() + ' 章原著 · ' + s.latest + ' 章续作'),
            'scroll',
          ) +
            box(
              '后台任务',
              '<div id="jobs">' + jobsHtml(s.jobs) + '</div>',
              ib('更新任务', 'refresh', () => refresh()),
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
              btn(b.book, () => changeBook(b.book), 'bare', 'book'),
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
async function reader(r) {
  const c = await ask('chapter', { origin: r.origin, chapter: r.chapter }),
    max = c.origin ? status.source : status.latest
  const find = r.quote || r.match
  const buttons = wrap(
    (c.chapter > 1 ? btn('上一章', () => reader({ ...c, chapter: c.chapter - 1 }), 'small', 'left') : '') +
      (c.chapter < max
        ? btn('下一章', () => reader({ ...c, chapter: c.chapter + 1 }), 'small', 'arrow')
        : '') +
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
      '<article class="reader">' +
      c.paragraphs
        .map(
          (p) =>
            '<p class="' +
            (r.paragraph === p.pos || (r.quote && p.text.includes(r.quote)) ? 'found' : '') +
            '">' +
            mark(p.text, find) +
            '</p>',
        )
        .join('') +
      '</article>' +
      buttons,
    true,
  )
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
            'maxlength="2000" aria-label="检索词" placeholder="如：是谁在华容道放走了曹操？"',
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
  keyword = query
  const stamp = String(++serial)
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
  const g = cutoff ? await ask('graph', cutoff) : graph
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
            return navigate('graph')
          })
        : jump('library', '提取记忆'),
    )
  const relations = g.edges.filter((x) => x.subject === name || x.target === name)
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
        hint(names.length + ' 人 · ' + g.edges.length + ' 条关系'),
        'nodes',
      ) +
        box(
          '关系变迁',
          relations.map((edge) => edge.history.map((x) => fact(x)).join('')).join('') ||
            hint('当前角色暂无关系记录。'),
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
      Object.entries(g.entities)
        .map(
          ([kind, rs]) =>
            '<details><summary>' +
            e(kind) +
            ' · ' +
            rs.length +
            '</summary>' +
            rs.map((x) => fact(x)).join('') +
            '</details>',
        )
        .join('') || hint('尚无地点、势力、物品或世界观记录。'),
    )
  )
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
        split(
          hint('第 ' + (tpage + 1) + ' / ' + Math.max(1, Math.ceil(d.total / limit)) + ' 页'),
          wrap(
            (tpage ? btn('上一页', () => go(tpage - 1)) : '') +
              ((tpage + 1) * limit < d.total ? btn('下一页', () => go(tpage + 1)) : ''),
          ),
        ),
    )
  )
}
function threads() {
  const tabs = ['全部', '已埋设', '发展中', '已逾期', '已回收']
  const items = graph.threads.filter((t) => !threadFilter || t.status === threadFilter)
  return (
    '<div class="tabs">' +
    tabs
      .map((s, i) =>
        btn(
          s + ' ' + graph.threads.filter((t) => !i || t.status === s).length,
          () => {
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
      .join('') || empty('尚无此类伏笔', '可在章节阅读时补录伏笔、发展与回收。'))
  )
}
async function review() {
  const d = await ask('review_queue')
  return (
    note('仅有原文证据的记忆才会参与续写。可在章节中查看修订记录或撤销最近一次人工修改。') +
    box(
      '身份与线索',
      graph.ambiguous.map((a) => err(a.name + ' 可能是 ' + a.candidates.join('、'))).join('') +
        (graph.flags.map((x) => row(err(x.reason) + fact(x.fact))).join('') || hint('暂无待辨认的记忆。')),
      chip(graph.flags.length + ' 条'),
      'people',
    ) +
    box(
      '待复核引文',
      d.items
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
                btn('核对并修改', () => edit(value), 'small') +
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
        .join('') || hint('暂无不符合引用要求的条目。'),
      chip(d.items.length + ' 条'),
      'review',
    )
  )
}
function ruleEditor() {
  modal(
    '添加作者约束',
    select(
      '类型',
      'kind',
      ['长期约束', '作者真相', '角色知情', '剧情承诺', '物资限制', '禁用表达'],
      '长期约束',
    ) +
      field('对象或简称', 'subject', '', 'maxlength="80"') +
      area('对后续写作的要求', 'detail', '', 400) +
      grid(
        field('生效章（续作）', 'start', status.latest + 1, numberAttrs) +
          field('截止章或可揭晓章', 'due', '', numberAttrs),
      ) +
      field('禁止出现的准确短语（可选）', 'phrase', '', 'maxlength="80"') +
      hint('“作者真相”在指定章前保密。只有作者真相与禁用表达支持逐字拦截。设定将参与规划和审稿。') +
      btn(
        '确认保存',
        async () => {
          const rule = {
            kind: input('kind'),
            start: num('start'),
            due: num('due') || null,
            subject: input('subject'),
            detail: input('detail'),
            phrase: input('phrase'),
          }
          await ask('rule', { rule })
          await refresh('作者约束已保存')
        },
        'primary',
      ),
  )
}
async function card() {
  const c = await ask('card')
  return (
    (c.unknown
      ? err('还有 ' + c.unknown + ' 章尚未提取结构化记忆。人物知情和伏笔状态仅反映已校订、已提取的部分。')
      : '') +
    '<div class="columns">' +
    stack(
      box(
        '续作第 ' + c.next + ' 章',
        c.last
          ? stack(
              split(hint('承接上一章结尾'), ref(c.last)) + '<blockquote>' + e(c.last.tail) + '</blockquote>',
            )
          : hint('导入原著后在这里查看最后一章的结尾。'),
        jump('writing', '准备续写', 'primary small', 'pen'),
      ) +
        box(
          '作者约束与承诺',
          c.active
            .map((r) =>
              row(
                split(
                  wrap(chip(r.kind) + '<b>' + e(r.subject) + '</b>'),
                  chip(r.status, r.status === '已逾期' ? 'warn' : ''),
                ) +
                  '<p>' +
                  e(r.detail) +
                  '</p>' +
                  split(
                    hint(
                      '续作第 ' +
                        r.start +
                        ' 章起' +
                        (r.due ? ' · 第 ' + r.due + ' 章' + (r.kind === '作者真相' ? '可揭晓' : '到期') : ''),
                    ),
                    btn(
                      '归档',
                      () =>
                        confirmBox('归档', '归档后本条约束不再参与写作。', async () => {
                          await ask('archive_rule', { key: r.id })
                          await refresh('已归档')
                        }),
                      'bare small',
                    ),
                  ),
              ),
            )
            .join('') || hint('这里可设定不得改变的事实、角色知情边界、物资限制和待兑现的承诺。'),
          btn('添加约束', ruleEditor, 'small', 'plus'),
          'lock',
        ) +
        box(
          '人物状态与知情',
          c.people
            .map(
              (p) =>
                '<details><summary>' +
                e(p.name) +
                '</summary>' +
                [...Object.values(p.states), ...p.changes].map((r) => fact(r)).join('') +
                '</details>',
            )
            .join('') || hint('尚未记录人物状态。'),
        ),
    ) +
    stack(
      box(
        '待回收线索',
        c.threads
          .map((t) =>
            row(
              split('<b>' + e(t.name) + '</b>', chip(t.status)) +
                hint('预计累计第 ' + t.due + ' 章') +
                ref(t.latest),
            ),
          )
          .join('') || hint('暂无未结线索'),
        jump('threads', '全部'),
        'thread',
      ) +
        box(
          '八项审读',
          wrap(c.review_axes.map((s) => chip(s)).join('')) +
            hint('审稿模型按证据给出意见，不自动代替作者批准。'),
        ) +
        box(
          '近期剧情',
          c.recent
            .slice(-4)
            .reverse()
            .map((r) => fact(r, false))
            .join('') || hint('暂无剧情记录'),
        ),
    ) +
    '</div>'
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
    note('此处为 Windows 锻炉收件箱，须在电脑端审核。电脑关机时请用「N100 创作台」直接执行任务。') +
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
          jump('card', '查看状态卡'),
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
async function models() {
  const d = await ask('models'),
    b = d.budget
  const roles = { EXTRACT: '自动提取', PLAN: '剧情规划', WRITE: '正文续写', REVIEW: '逐章审稿' }
  const probe = (role) => {
    const model = input(role, app)
    if (!model) throw Error('请先选择模型')
    confirmBox('测试连接', '向 ' + model + ' 发送一次付费连接测试，不包含书稿。', async () => {
      const result = await ask('probe', { role, model, confirm: true })
      await refresh('连接正常 · ' + result.elapsed_ms + ' ms')
    })
  }
  const save = async () => {
    const routes = Object.fromEntries(Object.keys(roles).map((k) => [k, input(k, app)]))
    routes.CANDIDATES = Array.from(document.querySelectorAll('input[name=writer]:checked'), (x) => x.value)
    if (routes.CANDIDATES.length === 1 || routes.CANDIDATES.length > 5)
      throw Error('试写请选择 2 至 5 个不同模型，或清空以停用')
    await ask('configure', { routes })
    await refresh('本书设置已保存')
  }
  return (
    split(
      hint('仅可选用允许的通道。密钥留在 DSH 或服务端。'),
      chip('累计请求 ' + b.used + (b.limit === null ? '' : ' / ' + b.limit) + ' 次'),
    ) +
    grid(
      Object.entries(roles)
        .map(([key, label]) =>
          box(
            label,
            stack(
              select('模型通道', key, [['', '停用'], ...d.options[key]], d.selected[key]) +
                wrap(
                  btn('测试连接', () => probe(key), 'small'),
                  '',
                ),
            ),
            d.selected[key]
              ? chip(
                  d.server?.includes(d.selected[key])
                    ? 'N100 直连'
                    : d.bridge.includes(d.selected[key])
                      ? d.online.includes(d.selected[key])
                        ? 'DSH 在线'
                        : '等待 DSH'
                      : '服务端',
                )
              : '',
          ),
        )
        .join(''),
    ) +
    box(
      '盲测候选',
      d.options.WRITE.map(
        (m) =>
          '<label class="check"><input type="checkbox" name="writer" value="' +
          e(m) +
          '" ' +
          (d.selected.CANDIDATES.includes(m) ? 'checked' : '') +
          '>' +
          e(m) +
          '</label>',
      ).join('') || hint('尚未启用模型。'),
      hint('选 2–5 个'),
    ) +
    wrap(btn('保存本书模型', save, 'primary', 'check') + hint('连接测试单独计费，保存设置不会调用模型。'))
  )
}
start().catch((error) => {
  login()
  toast(error.message, true)
})
