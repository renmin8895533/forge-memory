// Authenticated workbench. Route credentials are never written to browser storage.
import {production} from './production.js'
import {desktopCatalog, desktopModel as google} from './antigravity.js'
import {providerManager} from './providers.js'
export function workspace(ui) {
  const manageProviders=providerManager(ui)
  const prod=production(ui)
  const {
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
    book,
    status,
    studioUI,
  } = ui
  const { ordinal, label, offset } = studioUI
  const get = (k) => input(k, app),
    number = (k) => num(k, app)
  const canvas = (kind, args = {}) => ask('canvas', { kind, ...args })
  const write = (kind, args = {}) => ask('notebook', { kind, ...args })
  const many = (v, fn, empty = '') => (v.length ? v.map(fn).join('') : empty ? hint(empty) : '')
  const folds = (name, body, open = false) =>
    '<details class="fold"' +
    (open ? ' open' : '') +
    '><summary>' +
    e(name) +
    '</summary>' +
    body +
    '</details>'
  const prose = (t) => '<div class="prose">' + e(t) + '</div>'
  const tri = (html) => '<div class="three">' + html + '</div>'
  const nums = 'type="number" min="1" step="1"'
  const roles = {
    EXTRACT: '记忆提取',
    REFINE: '模型精读',
    PLAN: '剧情规划',
    WRITE: '正文创作',
    REVIEW: '逻辑审稿',
    STYLE: '文风校准',
    READER: '读者评审',
    REVISE: '文字精修',
    CHIEF: '主编终审',
  }
  let filters={}, costOffset=0, queueVersion=null
  function reset(){modelForm=null;filters={};costOffset=0;queueVersion=null;prod.reset()}
  function task(kind, body, warning, finish) {
    const target = book()
    confirmBox('提交模型任务', warning + ' 将发送所需素材并消耗模型额度。', async () => {
      if (target !== book()) throw Error('书库已更换')
      await ask('create_task', { kind, ...body, confirm: true })
      if (finish) return finish()
      await navigate('ops')
      toast('任务已排队，完成后返回查看')
    })
  }
  async function download(key = '') {
    const x = await canvas('epub', { key })
    const url = URL.createObjectURL(
      new Blob([Uint8Array.from(atob(x.data), (c) => c.charCodeAt(0))], { type: 'application/epub+zip' }),
    )
    const a = document.createElement('a')
    a.href = url
    a.download = x.name.replace(/[\\/:*?"<>|]/g, '_') + '.epub'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 30000)
  }
  let modelForm = null
  const fallbackRole = {REFINE:'EXTRACT',STYLE:'REVIEW',READER:'REVIEW',CHIEF:'REVIEW',REVISE:'WRITE'}
  const inherit = k => fallbackRole[k] ? '跟随'+roles[fallbackRole[k]] : '停用此角色'
  function routeBox(name,body,tools) {
    const pref='forge:fold:'+book()+':'+name
    let open=true
    try { open=localStorage.getItem(pref)!=='closed' } catch {}
    return '<details class="box routes" data-pref="'+e(pref)+'" '+(open?'open':'')+'><summary>'+e(name)+'</summary>'+wrap(tools)+body+'</details>'
  }
  app.addEventListener('toggle',({target})=>{
    if(target.matches?.('details.routes[data-pref]')) {
      try {localStorage.setItem(target.dataset.pref,target.open?'open':'closed')} catch {}
    }
  },true)
  app.addEventListener('change', ({target}) => {
    if (!modelForm || !target.matches?.('details.routes select')) return
    const item = target.closest('.agy-family')
    if (item) {
      for (const form of item.querySelectorAll('[data-variant]'))
        form.hidden = form.dataset.variant !== target.value
    } else if (Object.hasOwn(roles,target.name)) {
      modelForm.change(target.name, true)
    } else if (target.name.startsWith('effort-') && Object.hasOwn(roles,target.name.slice(7))) {
      modelForm.change(target.name.slice(7), false)
    }
  })
  async function models() {
    const d = await ask('models'), s = d.settings, c = d.catalog
    const desktop = desktopCatalog(ui,d)
    const names = Object.keys(c).filter(k => !google(k))
    const labelFor = k => google(k) ? 'Antigravity · '+k.split('/').pop() :
      [c[k]?.display, c[k]?.label || k].filter(Boolean).join(' · ')
    const options = keys => keys.map(k => [k,labelFor(k)])
    const route = k =>
      google(k) ? desktop.route(k) :
      d.official?.includes(k) ? (d.official_online?'N100 · 官方 OAuth':'N100 · CLI 离线') : d.server.includes(k)
        ? 'N100 直连'
        : d.bridge.includes(k)
          ? d.online.includes(k)
            ? 'DSH 在线'
            : '需 DSH 在线'
          : '服务端'
    const roleOptions = (role,key) => [
      ['',inherit(role)], ...options((d.options[role] || d.options[fallbackRole[role]] || []).filter(k=>!google(k))),
      ...desktop.choices(key),
    ]
    function levels(key) {
      if (google(key)) return desktop.tiers(key)
      const available = c[key]?.efforts
      return [['',key ? '使用模型思考档位 · '+(s.profiles?.[key]?.effort||'供应商默认') : '随所选通道生效'],
        ...(available?.length?available:['off','none','minimal','low','medium','high','xhigh','max'])]
    }
    const selectedTier = (role,key) => google(key) ? desktop.effort(key) :
      key && s.role_efforts?.[role]?.model===key ? s.role_efforts[role].effort : ''
    function change(role, reset) {
      const picker = app.querySelector('[name="'+role+'"]')
      const tier = app.querySelector('[name="effort-'+role+'"]')
      if (!picker || !tier) return
      const model = picker.value
      if (reset) tier.innerHTML = ui.opts(levels(model),selectedTier(role,model))
      // Keep the selected value equal to the exact CLI ID for save and test.
      if (google(model)) {
        const exact = desktop.resolve(model,tier.value)
        picker.selectedOptions[0].value = exact
        if (model !== exact && !desktop.available(model))
          tier.innerHTML = ui.opts(levels(exact),desktop.effort(exact))
      }
      app.querySelector('[data-route="'+role+'"]').textContent = picker.value ? route(picker.value) : inherit(role)
    }
    desktop.onUpdate = changed => {
      for (const role of Object.keys(roles)) {
        const picker = app.querySelector('[name="'+role+'"]')
        const key = picker.value
        if (changed) picker.innerHTML = ui.opts(roleOptions(role,key),key)
        change(role,changed && google(key))
      }
      app.querySelector('#model-count').textContent = (names.length + desktop.count())+' 个模型'
    }
    modelForm = {change,desktop}
    function probe(role) {
      const model = get(role) || (fallbackRole[role] && get(fallbackRole[role]))
      if (!model) throw Error('请先选择模型')
      if (google(model) && !desktop.available(model)) throw Error('当前账号已无此档位，请重新选择')
      confirmBox(
        '测试连接',
        (google(model) ? '通过电脑上的 Antigravity 官方客户端测试，消耗 Google 账号额度。' : '') +
          '使用已保存的参数测试 ' + labelFor(model) + '，会产生一次模型请求，不发送书稿。',
        async () => {
          const result = await ask('probe', { role, model, confirm: true })
          toast('连接正常 · ' + result.elapsed_ms + ' ms')
        },
      )
    }
    const save = async () => {
      const routes = Object.fromEntries(Object.keys(roles).map((k) => [k, get(k)]))
      for (const [role, key] of Object.entries(routes)) {
        if (google(key) && !desktop.available(key)) {
          if (key !== d.selected[role]) throw Error(roles[role]+'的档位已不可用，请重新选择')
          delete routes[role]
        }
      }
      const profiles = desktop.profiles(),
        fallback = {}
      names.forEach((k, i) => {
        profiles[k] = {}
        for (const p of ['effort', 'context', 'output', 'temperature', 'input_price', 'output_price','cache_price']) {
          const val = get(p + i)
          if (val !== '') profiles[k][p] = p === 'effort' ? val : Number(val)
        }
        const other = get('fallback' + i)
        if (other) fallback[k] = other
      })
      await ask('configure', {
        routes,
        fact: {
          profiles,
          role_efforts:Object.fromEntries(Object.entries(routes).filter(([k,model])=>model && get('effort-'+k))
            .map(([k,model])=>[k,{model,effort:get('effort-'+k)}])),
          memory_mode:get('memory-mode'),cache_prefix:get('prefix-mode')==='on',
          fallback,
          daily: number('daily'),
          daily_cost: number('daily_cost'),
          genre: get('genre'),
        },
      })
      await refresh('已保存本书模型、参数和预算')
    }
    const providers = Object.groupBy
      ? Object.groupBy(names, (k) => c[k].display || '已有通道')
      : names.reduce((a, k) => {
          ;(a[c[k].display || '已有通道'] ??= []).push(k)
          return a
        }, Object.create(null))
    const price = 'type="number" min="0" step="any"'
    const params = (k) => {
      const i = names.indexOf(k),
        v = c[k],
        p = s.profiles?.[k] || {}
      const efforts = v.efforts?.length
        ? v.efforts
        : ['off', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max']
      return folds(
        (v.label || k) + '　·　' + route(k),
        stack(
          hint(k + '　' + (v.protocol || '')) +
            tri(
              select('思考强度', 'effort' + i, [['', '供应商默认档位'], ...efforts], p.effort) +
                field(
                  '上下文上限',
                  'context' + i,
                  p.context,
                  'type="number" min="1024" placeholder="' + (v.context || '自动') + '"',
                ) +
                field(
                  '输出上限',
                  'output' + i,
                  p.output,
                  'type="number" min="128" placeholder="' + (v.output || '自动') + '"',
                ),
            ) +
            tri(
              field('温度 0–2', 'temperature' + i, p.temperature, price + ' max="2"') +
                field('输入单价 / 百万词元', 'input_price' + i, p.input_price, price) +
                field('输出单价 / 百万词元', 'output_price' + i, p.output_price, price) +
                field('缓存命中单价 / 百万词元（可选）','cache_price'+i,p.cache_price,price),
            ) +
            select(
              '临时故障时切换至',
              'fallback' + i,
              [['', '不切换'], ...options(names.filter((x) => x !== k))],
              s.fallback?.[k],
            ),
        ),
      )
    }
    return (
      '<div class="savebar">' +
      split(hint('本书独立设置 · 密钥保留在服务端或 DSH'), btn('保存全部设置', save, 'primary', 'check')) +
      '</div>' +
      box('上下文与用量',grid(select('前文记忆','memory-mode',[['auto','自动 · 根据剧情切换按需与全书'],['compact','固定按需 · 策划详读，正文精选'],['excerpt','只用原文摘录'],['memory','全书记忆与精读']],s.memory_mode||'auto')+
         select('输入缓存','prefix-mode',[['on','优先复用固定前缀'],['off','保持原顺序']],s.cache_prefix===false?'off':'on'))+
         hint('自动模式平时精选事实和原段，遇到人物回归、伏笔兑现或复杂转折时扩大检索。全书模式也只送入与本章相关的历史。各模式均核对人物、伏笔和设定。'),
         btn('峰谷提醒与缓存',prod.policyPanel,'small','time'))+
      routeBox(
        '模型提供商',
        hint(
          '官方 OAuth 通道在 N100 上使用已登录的 Codex CLI，支持思考强度和本地上下文限制。CLI 自行控制温度、输出长度。其他通道参数依接口能力生效。',
        ) +
          desktop.render() +
          many(
            Object.entries(providers),
            ([name, keys]) =>
              row(split('<b>' + e(name) + '</b>', chip(keys.length + ' 个模型')) + many(keys, params)),
            desktop.count() ? '' : '尚未同步模型',
          ),
        wrap('<span class="chip" id="model-count">'+(names.length+desktop.count())+' 个模型</span>'+btn('管理提供商与密钥',manageProviders,'small','settings')),
        'db',
      ) +
      routeBox(
        '角色分工',
        grid(
          many(Object.entries(roles), ([k, name]) =>
            stack(
              select(name, k, roleOptions(k,d.selected[k]), d.selected[k]) +
              select('角色思考档位','effort-'+k,levels(d.selected[k]),selectedTier(k,d.selected[k]))+
                split(
                  '<span class="muted" data-route="'+k+'">'+e(d.selected[k] ? route(d.selected[k]) : inherit(k))+'</span>',
                  btn('测试连接', () => probe(k), 'bare small'),
                ),
            ),
          ),
        ),
        hint('角色档位优先于模型档位。跟随模式使用对应角色的模型，模型精读未单独设置时也跟随记忆提取的思考档位。测试单独计费。'),
        'people',
      ) +
      box(
        '预算与偏好',
        stack(
          tri(
            field('作品类型', 'genre', s.genre, 'maxlength="36"') +
              field('每日请求上限', 'daily', s.daily || 0, 'type="number" min="0"') +
              field('每日费用阈值', 'daily_cost', s.daily_cost || 0, price),
          ) +
            hint(
              '每日按北京时间重置。0 关闭本书限制。请按统一币种填写单价，费用根据接口用量估算。全局请求上限始终生效。',
            ),
        ),
        chip('全局已用 ' + d.budget.used + (d.budget.limit == null ? '' : ' / ' + d.budget.limit)),
      )
    )
  }
  function cite(v) {
    return row(
      btn(
        label(v.n) + ' · 段 ' + v.pos,
        () => reader({ chapter: v.n, origin: true, paragraph: v.pos, quote: v.quote }),
        'bare small',
        'book',
      ) + prose(v.quote),
    )
  }
  async function study() {
    const x = await canvas('study', { limit: 12, ...filters })
    const pairs = (a) =>
      a
        .slice(0, 5)
        .map(([k, v]) => k + ' ' + v)
        .join(' · ')
    const move = async (n) => {
      filters.offset = n
      await navigate('study', true)
    }
    const filter = async () => {
      const start = number('from'),
        end = number('until')
      if (end && end < start) throw Error('终章须大于或等于起章')
      ui.insights.remember('match')
      filters = {
        query: get('scene'),
        text: get('match'),
        start: start ? ordinal(start) : 1,
        end: end ? ordinal(end) : null,
        offset: 0,
      }
      await navigate('study', true)
    }
    const pos = filters.offset || 0
    return (
      box(
        '原文场景库',
        stack(
          grid(
            select('场景与设定', 'scene', x.scenes, filters.query || '交锋') +
              field('词句或章名', 'match', filters.text, 'maxlength="80"'),
          ) +
            grid(
              field('起章 · 可空', 'from', filters.start > offset() ? filters.start - offset() : '', nums) +
                field('终章 · 可空', 'until', filters.end ? filters.end - offset() : '', nums),
            ) +
            wrap(
              btn('查找例段', filter, 'primary small', 'search') +
                btn(
                  '清空条件',
                  () => {
                    filters = {}
                    return navigate('study')
                  },
                  'bare small',
                ) +
                btn(
                  '补全拆解',
                  async () => {
                    await write('schedule', { mode: 'lens', index: 1 })
                    await navigate('ops')
                  },
                  'small',
                  'refresh',
                ) +
                jump('reading', '精读地图'),
            ),
        ),
        chip('范围内已拆 ' + x.done + ' 章'),
        'book',
      ) +
      (x.done
        ? box(
            '三个时期的写法',
            tri(
              many(x.phases, (p) =>
                row(
                  stack(
                    '<b>' +
                      e(label(p.first) + ' — ' + label(p.last)) +
                      '</b>' +
                      hint(
                        '句均 ' +
                          p.style.average +
                          ' 字 · 短句 ' +
                          p.style.short_pct +
                          '% · 对白 ' +
                          p.style.dialogue_pct +
                          '%',
                      ) +
                      hint('视角线索　' + pairs(p.pov)) +
                      hint('场景　' + pairs(p.counts)) +
                      hint('常用词　' + pairs(p.words)) +
                      hint('段首　' + pairs(p.leads)) +
                      hint('收尾　' + pairs(p.endings)),
                  ),
                ),
              ),
            ),
            hint('本地统计 · 线索需核对'),
          ) +
          grid(
            stack(
              box('匹配例段', many(x.samples, cite, '该条件下没有例段。'), chip(x.count + ' 处'), 'search') +
                ui.pageJump(1+Math.floor(pos/12),Math.ceil(Math.max(x.count,x.cause_count)/12),p=>move((p-1)*12)),
            ) +
              stack(
                box(
                  '因果线索',
                  many(x.causes.slice(0, 12), cite, '暂无因果标记。'),
                  hint(x.cause_count + ' 条 · 按原文顺序'),
                  'thread',
                ) +
                  box(
                    '待核实的伏笔',
                    many(
                      x.inferences,
                      (t) => folds(t.term + ' · ' + t.confidence, many(t.evidence, cite)),
                      '缺少跨章重复证据。',
                    ),
                  ),
              ),
          ) +
          grid(
            box(
              '阶段与转折',
              many(x.arcs, (a) =>
                folds(
                  label(a.start) + ' — ' + label(a.end),
                  hint(a.tags.join(' · ')) +
                    prose(a.hint) +
                    btn(
                      '查看峰值 · ' + label(a.peak),
                      () => reader({ origin: true, chapter: a.peak }),
                      'bare small',
                    ),
                ),
              ),
            ) +
              box(
                '人物轨迹',
                many(
                  x.people,
                  (p) =>
                    folds(
                      p.name + ' · ' + label(p.first) + ' 至 ' + label(p.last),
                      many(p.events, (v) =>
                        row(btn(label(v.chapter), () => reader(v), 'bare small') + hint(v.detail)),
                      ),
                    ),
                  '提取并校订原著记忆后会显示人物状态。',
                ),
                jump('graph', '人物图谱'),
              ),
          )
        : note('可先补全本地拆解，或调整章节范围。'))
    )
  }

  async function annotate(c, pos) {
    const data = { origin: c.origin, chapter: c.chapter, offset: pos }
    const existing = (await canvas('marks')).items.find(
      (x) => x.origin === c.origin && x.n === c.chapter && x.pos === pos,
    )
    modal(
      pos ? '批注 · 段 ' + pos : '收藏本章',
      stack(
        area('笔记 · 可以留空', 'annotation', existing?.note, 900) +
          wrap(
            btn(
              '保存',
              async () => {
                await write('mark', { ...data, text: input('annotation') })
                if ($('#bookmarks')) await refresh('已更新书签')
                else {
                  await reader({ ...c, paragraph: pos })
                  toast('已保存书签')
                }
              },
              'primary',
              'check',
            ) + btn('返回阅读', () => reader({ ...c, paragraph: pos }), 'bare small'),
          ),
      ),
    )
  }
  async function marks() {
    const x = await canvas('marks')
    return box(
      '我的书签 · ' + x.items.length,
      '<div id="bookmarks">' +
        many(
          x.items,
          (v) => {
            const data = { origin: v.origin, chapter: v.n }
            return row(
              split(
                btn(
                  (v.origin ? label(v.n) : '续写 ' + v.n) + (v.pos ? ' · 段 ' + v.pos : ''),
                  () => reader({ ...data, paragraph: v.pos }),
                  'bare small',
                  'book',
                ),
                wrap(
                  btn('编辑', () => annotate(data, v.pos), 'bare small') +
                    btn(
                      '移除',
                      () =>
                        confirmBox('移除书签', '将同时删除此处批注。', async () => {
                          await write('mark', { ...data, offset: v.pos, op: 'remove' })
                          await refresh('已移除')
                        }),
                      'bare small',
                    ),
                ),
              ) + prose(v.note),
            )
          },
          '从原文阅读器收藏章节或批注段落。',
        ) +
        '</div>',
      btn('原著 EPUB', () => download(), 'small', 'out'),
      'thread',
    )
  }
  async function skills() {
    const x = await canvas('skills')
    return box(
      '写作技能库',
      hint('展开查看具体工作方法。这里控制整台服务器的自动创作选项。DSH 和 Codex 各自管理本机技能。') +
        grid(
          many(x.items, (v) =>
            row(
              split(
                '<b>' + e(v.name) + '</b>',
                btn(
                  v.enabled ? '已启用 · 停用' : '启用',
                  async () => {
                    await write('disabled', { key: v.name, op: v.enabled ? 'remove' : 'add' })
                    await refresh('已更新写作技能')
                  },
                  v.enabled ? 'bare small' : 'small',
                ),
              ) +
                hint(v.description) +
                folds('查看步骤', prose(v.body)),
            ),
          ),
        ),
      wrap(chip(x.items.filter((x) => x.enabled).length + ' 项已启用')+btn('写作技能进化',()=>ui.insights.growth(),'primary small')),
      'card',
    )
  }
  function elapsed(n) {
    const s=Math.floor(n||0)
    return (s>=3600?Math.floor(s/3600)+' 小时 ':'')+(s>=60?Math.floor(s%3600/60)+' 分 ':'')+s%60+' 秒'
  }
  function queues(d) {
    return many(
      d.queue,
      (j) =>
        row(
          split(
            wrap(
              '<b>' +
                e(j.book) +
                '</b>' +
                e(ui.taskName(j)) +
                chip(states[j.status] || j.status, j.status === 'failed' ? 'bad' : ''),
            ),
            hint(fmt(j.done) + ' / ' + fmt(j.total)),
          ) +
            (j.elapsed_seconds!=null ? hint('耗时 '+elapsed(j.elapsed_seconds)+' · 含等待') : '') +
            (j.due
              ? hint('预约 ' + new Date(j.due).toLocaleString('zh-CN') + ' · 优先级 ' + j.priority)
              : '') +
            (j.params?.split_calls ? hint('单章补调 '+j.params.split_calls+' 次 · '+j.params.last_split) : '') +
            (j.error ? err(j.error) : '') +
            (j.book === book()
              ? wrap(
                  (['queued', 'running'].includes(j.status)
                    ? btn(
                        '暂停',
                        async () => {
                          await ask('pause', { job: j.id, expected_changed: j.changed })
                          await refresh('已请求暂停')
                        },
                        'small',
                      )
                    : '') +
                    (['failed', 'paused'].includes(j.status)
                      ? btn(
                          j.params?.gate?'查看待审规划':'恢复',
                          () => j.params?.gate?navigate('auto'):['extract','refine'].includes(j.kind)? ui.resumeAnalysis(j):
                            confirmBox('恢复任务', '将继续未完成步骤，模型任务可能产生费用。', async () => {
                              await ask('resume', { job: j.id, expected_changed: j.changed, confirm: true })
                              await refresh('已恢复')
                            }),
                          'small',
                        ) +
                        btn(
                          '取消',
                          () =>
                            confirmBox('取消任务', '保留已完成结果。', async () => {
                              await ask('cancel', { job: j.id, expected_changed: j.changed })
                              await refresh('已取消')
                            }),
                          'small',
                        )
                      : '') +
                    (j.kind === 'lens' ? jump('study', '查看拆解') : ''),
                )
              : ''),
        ),
      '队列为空。',
    )
  }
  async function ops() {
    const d = await canvas('ops',{offset:costOffset})
    queueVersion = JSON.stringify(d.queue)
    const set = async (kind, index = 0) => {
      await write(kind, { index })
      await refresh(kind === 'snapshot' ? '已提交快照' : '已保存')
    }
    const schedule = async () => {
      const query = get('when')
      const r = await write('schedule', {
        mode: get('type'),
        query: query ? new Date(query).toISOString() : '',
        index: number('prio'),
      })
      await refresh(r.total === 0 ? '已是最新，无需重新计算' : '已加入队列')
    }
    return (
      box(
        'N100 · 运行概况',
        wrap(
          chip('负载 ' + (d.load ?? '—')) +
            chip('内存 ' + (d.memory ?? '—') + ' MiB') +
            chip('向量线程 ' + d.threads) +
            chip('本书今日编辑 ' + fmt(d.daily) + ' 字') +
            chip('全局请求 ' + d.budget.used + ' / ' + (d.budget.limit ?? '不限')),
        ),
        jump('models', '预算设置'),
        'db',
      ) +
      '<div class="columns">' +
      box(
        '近期任务',
        '<div id="ops-list">' + queues(d) + '</div>',
        hint('跨书查看 · 切到对应书库管理'),
        'time',
      ) +
      stack(
        box(
          '安排本书任务',
          stack(
            grid(
              select('类型', 'type', [
                ['lens', '全书拆解'],
                ['outline', '本地摘纲'],
                ['index', '向量化'],
              ]) + select('优先级', 'prio', [0, 1, 2, 3, 4, 5], 1),
            ) +
              field('预约时间 · 当前设备时区，留空立即运行', 'when', '', 'type="datetime-local"') +
              btn('安排任务', schedule, 'primary', 'plus') +
              hint('同一本书每次安排一项。两路并发分别用于本地计算和模型请求。') +
              split(
                select('全局并发上限', 'workers', [1, 2], d.limit),
                btn('应用', () => set('limit', number('workers')), 'small'),
              ),
          ),
        ) +
          box(
            '增量快照',
            stack(
              hint('数据库与创作项目 · 保留本机副本，模型密钥独立管理。') +
                (d.backup
                  ? stack(
                      select(
                        '每日执行 · 北京时间',
                        'hour',
                        [
                          [0, '关闭'],
                          ...Array.from({ length: 24 }, (_, i) => [
                            i + 1,
                            String(i).padStart(2, '0') + ':00',
                          ]),
                        ],
                        d.schedules + 1,
                      ) +
                        wrap(
                          btn('保存时间', () => set('backup', number('hour')), 'small') +
                            btn('立即快照', () => set('snapshot'), 'small', 'db'),
                        ) +
                        hint('最近状态　' + (d.state || '尚未执行')) +
                        many(d.snapshots, (k) => hint(k)),
                    )
                  : hint('尚未挂载快照目录')) +
                hint(
                  '异地副本 ' +
                    (d.mirror ? '已配置' : '未配置') +
                    ' · 事件通知 ' +
                    (d.notify ? '已配置' : '未配置'),
                ),
            ),
          ),
      ) +
      '</div>' +
      box(
        '模型用量 · '+(d.cost_total??d.costs.length)+' 组',
        wrap(btn('本书请求与对账',()=>receipts(0),'small')+hint('估算仅按已配置单价统计。实付以手动核对的账单为准。'))+
        '<div id="cost-list">'+costRows(d)+'</div>',
      )
    )
  }
  async function receipts(start) {
    const owner=book(), size=8
    const d=await canvas('receipts',{offset:start,limit:size})
    if (owner!==book()) return
    const save = async (x,settlement,paid) => {
      if(owner!==book()) throw Error('作品已更换')
      await ask('notebook',{kind:'receipts',fact:{id:x.id,checked:x.checked,settlement,paid,confirm:settlement==='release'}})
      await receipts(start)
    }
    const edit=x=>modal('核对请求 #'+x.id,stack(
      hint('按同一账单币种核对。订阅与未扣款单列。核对不会触发模型。')+
      field('账单实付','paid',x.paid??'','type="number" min="0" step="any"')+
      wrap(btn('记录实付',()=>{if(!input('paid'))throw Error('请填写账单金额');return save(x,'paid',Number(input('paid')))},'primary')+
        btn('订阅',()=>save(x,'subscription'),'small') + btn('确认未扣款',()=>save(x,'unbilled'),'small')+
        btn('返回',()=>receipts(start),'bare'))),true)
    modal('本书请求与对账',stack(many(d.items,x=>row(
      split('<b>'+e('#'+x.id+' · '+x.role+' · '+x.model)+'</b>',chip(x.unresolved?'结果未知':({ok:'成功',failed:'失败',started:'待回执',unknown:'已允许重试'}[x.outcome]||x.outcome)))+
      hint([x.started.slice(0,19),x.purpose,x.chapter&&label(x.chapter),x.version&&'提示 '+x.version,x.prefix&&'系统前缀 '+x.prefix+' 字',x.attempt&&'第 '+x.attempt+' 次',x.job&&'任务 '+x.job.slice(0,8)].filter(Boolean).join(' · '))+
      hint([x.input==null?'无输入量':x.hits==null?'缓存未报告':'缓存 '+x.hits+' / '+x.input,x.estimated==null?'未定价':'估算 '+x.estimated,({paid:'实付 '+x.paid,subscription:'订阅',unbilled:'确认未扣款'}[x.settlement]||'未核账')].join(' · '))+
      wrap(btn('核对账单',()=>edit(x),'small')+(x.unresolved?btn('解除重试保护',()=>confirmBox('允许重试','请先核查供应商账单和上次产物。再次恢复任务可能重复计费。',()=>save(x,'release')),'small danger'):''))),
      '本书尚无请求。')+(d.total>size?ui.pageJump(1+Math.floor(start/size),Math.ceil(d.total/size),p=>receipts((p-1)*size)):'')),true)
  }
  function costRows(d) {
    const size=d.cost_limit||10
    const turn=async p=>{
      const el=$('#cost-list')
      const key=book(),token=++costToken
      const next=await canvas('ops',{offset:(p-1)*size})
      if (!el?.isConnected || key!==book() || token!==costToken) return
      costOffset=next.cost_offset||0
      ui.release(el)
      el.innerHTML=costRows(next)
      el.scrollIntoView?.({block:'start'})
    }
    return many(
          d.costs,
          (r) =>
            row(
              split(
                '<b>' + e(r.book + ' · ' + (r.n ? label(r.n) : '未分章') + ' · ' + r.model) + '</b>',
                chip(fmt(r.count) + ' 次 / ' + fmt(r.errors) + ' 失败'),
              ) +
                hint(
                  fmt(r.tokens) +
                    ' 词元 · '+[r.day,r.role,r.version].filter(Boolean).join(' · ')+
                    (r.amount==null?' · 未定价':' · '+(r.unknown?'部分':'')+'估算 '+Number(r.amount).toFixed(5))+
                    (r.paid!=null?' · 已核实付 '+r.paid:'')+(r.subscription?' · 订阅 '+r.subscription+' 次':'')+
                    (r.unsettled?' · 结果未知 '+r.unsettled+' 次':'')+
                    (r.cache_input?' · 缓存命中 '+(100*r.cache_hits/r.cache_input).toFixed(1)+'%':r.no_input===r.count?' · 无输入量':r.reported?' · 无有效分母':' · 缓存未报告') +
                    ' · 上报 '+(r.reported||0)+'/'+r.count +
                    (r.unknown ? ' · ' + r.unknown + ' 次用量或价格缺失' : ''),
                ),
            ),
          '暂无请求记录。',
        ) + (d.cost_total>size?ui.pageJump(1+Math.floor(d.cost_offset/size),Math.ceil(d.cost_total/size),turn):'')
  }
  let costToken=0
  async function tick() {
    const el = $('#ops-list')
    if (!el || document.hidden || dialog.open || el.contains(document.activeElement)) return
    const data = await canvas('ops',{mode:'queue'})
    const version = JSON.stringify(data.queue)
    if (version !== queueVersion && el.isConnected && !dialog.open && !el.contains(document.activeElement)) {
      ui.release(el)
      el.innerHTML = queues(data)
      queueVersion = version
    }
    return data.queue.some(j => ['running','queued','pausing'].includes(j.status))
  }
  return { modelTick:()=>modelForm?.desktop.sync(), focusBar:prod.focusBar, auto:prod.auto,autoTick:prod.tick, models, canon:prod.canon, study, skills, ops, marks, annotate, reset, tick }
}
