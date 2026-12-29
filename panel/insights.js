// Per-book authoring evidence, version history and local search preferences.
import {reviewIdentity, reviewModels} from './antigravity.js'
export function insights(ui) {
  const {
    app,
    dialog,
    book,
    ask,
    e,
    fmt,
    btn,
    chip,
    wrap,
    split,
    grid,
    row,
    stack,
    field,
    select,
    area,
    note,
    hint,
    err,
    modal,
    input,
    num,
    toast,
    confirmBox,
    navigate,
    reader,
    pageJump,
  } = ui
  const canvas = (kind, args) => ask('canvas', { kind, ...args })
  const write = (kind, fact, key = '') => ask('notebook', { kind, fact, key })
  const list = (xs, fn, empty = '') => (xs?.length ? xs.map(fn).join('') : empty ? hint(empty) : '')
  const fold = (name, html, open = false) =>
    '<details class="fold"' +
    (open ? ' open' : '') +
    '><summary>' +
    e(name) +
    '</summary>' +
    html +
    '</details>'
  const stats = (values, suffix = '') =>
    wrap(
      Object.entries(values || {})
        .map(([k, v]) => chip(k + ' ' + (v == null ? '—' : v + suffix)))
        .join(''),
    )
  const pages = (n, offset, size, move) =>
    n > size ? pageJump(1 + offset / size, Math.ceil(n / size), (p) => move((p - 1) * size)) : ''
  const get = (name) => input(name, dialog)
  const names = new Set([
    'q',
    'term',
    'find-outline',
    'match',
    'canon-q',
    'entity-q',
    'skill-q',
    'toc-q',
    'person-q',
  ])
  const storage = (name) => 'forge:recent:' + encodeURIComponent(book()) + ':' + name
  const recent = (name) => {
    try {
      const v = JSON.parse(localStorage.getItem(storage(name)) || '[]')
      return Array.isArray(v) ? v.filter((s) => typeof s === 'string' && s.length <= 240).slice(0, 10) : []
    } catch {
      return []
    }
  }
  function replace(name, items) {
    try {
      if (items.length) localStorage.setItem(storage(name), JSON.stringify(items))
      else localStorage.removeItem(storage(name))
    } catch {
      return false
    }
    return true
  }
  function remember(name, value) {
    if (!names.has(name)) return
    dismiss()
    const v = (value ?? input(name, dialog.open ? dialog : app)).trim()
    if (v && v.length <= 240) replace(name, [v, ...recent(name).filter((k) => k !== v)].slice(0, 10))
  }
  let active = null
  let sequence = 0
  function history(name) {
    if (!names.has(name)) return ''
    return '<div hidden class="recent recent-items" popover="manual" role="dialog" aria-label="最近搜索" id="recent-' + (++sequence) + '"></div>'
  }
  function dismiss() {
    if (!active) return
    const { field, menu } = active
    active = null
    if (menu.isConnected && menu.hidePopover) menu.hidePopover()
    menu.hidden = true
    menu.replaceChildren()
    field.setAttribute('aria-expanded', 'false')
  }
  function position() {
    if (!active) return
    const { field, menu } = active
    if (!field.isConnected || !menu.isConnected) return dismiss()
    const rect = field.getBoundingClientRect()
    const screen = window.visualViewport
    const width = screen?.width || window.innerWidth
    const left = screen?.offsetLeft || 0
    const top = screen?.offsetTop || 0
    const bottom = top + (screen?.height || window.innerHeight)
    if (rect.bottom < top || rect.top > bottom) return dismiss()
    const below = bottom - rect.bottom - 12, above = rect.top - top - 12
    const up = below < 190 && above > below
    const size = Math.min(width - 20, Math.max(260, rect.width))
    menu.style.width = size + 'px'
    menu.style.left = Math.max(left + 10, Math.min(rect.left, left + width - size - 10)) + 'px'
    menu.style.maxHeight = Math.max(60, Math.min(310, up ? above : below)) + 'px'
    menu.style.top = (up ? rect.top - 5 - menu.offsetHeight : rect.bottom + 5) + 'px'
  }
  function suggest(field, filter = '') {
    const menu = field.closest('.recent-field')?.querySelector('.recent-items')
    if (!menu) return
    if (active?.field !== field) dismiss()
    const key = filter.trim().toLowerCase()
    const items = recent(field.name).filter(s => s.toLowerCase().includes(key))
    if (!items.length) return dismiss()
    const opening = !active
    active = { field, menu, items, filter }
    menu.innerHTML =
      '<div class="recent-head">最近搜索<button type="button" data-clear>清空记录</button></div>' +
      items.map((s, i) =>
        '<div class="recent-row"><button type="button" data-pick="' + i + '" title="' + e(s) + '">' + e(s) +
        '</button><button type="button" data-forget="' + i + '" aria-label="删除记录 ' + e(s) + '">删除</button></div>'
      ).join('')
    menu.hidden = false
    if (opening && menu.showPopover) menu.showPopover()
    field.setAttribute('aria-controls', menu.id)
    field.setAttribute('aria-expanded', 'true')
    menu.scrollTop = 0
    position()
  }
  const searchBox = '.recent-field input'
  document.addEventListener('focusin', ({ target }) => {
    if (target.matches(searchBox)) {
      if (active?.field !== target) suggest(target)
    }
    else if (!active?.menu.contains(target)) dismiss()
  })
  document.addEventListener('focusout', ev => {
    if (active && !active.field.closest('.recent-field')?.contains(ev.relatedTarget)) dismiss()
  })
  document.addEventListener('pointerdown', ev => {
    if (active && !active.menu.contains(ev.target) && ev.target !== active.field) dismiss()
  })
  // Keep the input focused until a row receives its click, including on touch browsers.
  document.addEventListener('mousedown', ev => {
    if (active?.menu.contains(ev.target) && ev.target.closest('button')) ev.preventDefault()
  })
  document.addEventListener('input', ev => {
    if (ev.target.matches(searchBox) && !ev.isComposing && ev.target === document.activeElement)
      suggest(ev.target, ev.target.value)
  })
  document.addEventListener('click', ev => {
    if (ev.target.matches(searchBox)) {
      if (!active) suggest(ev.target)
      return
    }
    const button = ev.target.closest('button')
    if (!active || !button || !active.menu.contains(button)) return
    const { field, items, filter, menu } = active
    const scroll = menu.scrollTop
    if (button.hasAttribute('data-pick')) {
      field.value = items[Number(button.dataset.pick)]
      field.focus({preventScroll:true})
      field.dispatchEvent(new Event('input', {bubbles:true}))
      dismiss()
      return
    }
    const item = items[Number(button.dataset.forget)]
    if (!replace(field.name, button.hasAttribute('data-clear') ? [] : recent(field.name).filter(s => s !== item)))
      return toast('本机无法更改搜索记录', true)
    field.focus({preventScroll:true})
    suggest(field, filter)
    menu.scrollTop = scroll
  })
  document.addEventListener('keydown', ev => {
    if (ev.isComposing || ev.altKey || ev.ctrlKey || ev.metaKey) return
    if (!active && ev.target.matches(searchBox) && ['ArrowDown','ArrowUp'].includes(ev.key)) suggest(ev.target)
    if (!active || (ev.target !== active.field && !active.menu.contains(ev.target))) return
    if (ev.key === 'Escape') {
      ev.preventDefault()
      ev.stopPropagation()
      active.field.focus({preventScroll:true})
      dismiss()
    } else if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault()
      const options = [active.field, ...active.menu.querySelectorAll('[data-pick]')]
      const i = Math.max(0, options.indexOf(ev.target))
      options[(i + (ev.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length].focus()
    }
  }, true)
  document.addEventListener('scroll', ev => {
    if (active && ev.target !== active.menu) position()
  }, true)
  window.addEventListener('resize', position)
  window.visualViewport?.addEventListener('resize', position)
  window.visualViewport?.addEventListener('scroll', position)
  const types = ['人物', '地点', '势力', '物品', '能力', '事件', '世界观']
  async function identities(tab = 'pending', query = '', offset = 0, key = '') {
    const size = 8,
      owner = book()
    const data = await canvas('entity', { mode: tab, query, offset, limit: size, key })
    if (owner !== book()) return
    const go = (p = 0) => identities(tab, query, p, key)
    const rerun = () => go(offset)
    const search = () => {
      remember('entity-q')
      return identities(tab, get('entity-q'), 0, key)
    }
    const names = {
      pending: '待消歧 ' + data.pending,
      ...(data.deferred || tab === 'deferred' ? {deferred:'已延后 '+(data.deferred||0)} : {}),
      ...(data.resolved ? {reviewed: '模型已处理 ' + data.resolved} : {}),
      all: '全部候选',
      profiles: '实体档案',
      audit: '裁定与撤销',
      history: '自动记录',
    }
    const tabs = wrap(
      list(Object.entries(names), ([k, title]) =>
        btn(title, () => identities(k, query, 0, key), k === tab ? 'primary small' : 'small'),
      ),
    )
    const total =
      { profiles: data.count, audit: data.audit_count, history: data.history_count }[tab] ?? data.total
    const controls = wrap(
      field('查找称谓、证据或实体编号', 'entity-q', query, 'maxlength="80"') +
        btn('查询', search, 'small') +
        btn('重置', () => identities(tab, '', 0, key), 'bare small'),
    )
    const evidence = (xs) =>
      list(xs, (x) =>
        row(
          (!x.lane && x.pos
            ? btn(
                ui.studioUI.label(x.n) + ' · 第 ' + x.pos + ' 段',
                () => reader({ origin: true, chapter: x.n, paragraph: x.pos, quote: x.quote }),
                'bare small',
              )
            : chip('第 ' + x.n + ' 章 · ' + (x.pos || '待核'))) +
            '<blockquote>' +
            e(x.quote) +
            '</blockquote>',
        ),
      )
    const act = (op, x = {}) => {
      const undo = op === 'undo',
        assign = op === 'assign'
      const params = () => {
        const fact={op, seq:data.seq, reason:get('why')}
        if (undo) return {...fact, previous:x.seq}
        Object.assign(fact,{
          type:get('entity-type'),left:get('ename-a'),right:get('ename-b'),
          at:key ? num('at') : ui.studioUI.ordinal(num('at')),
        })
        if (assign && get('assign-end')) fact.until = key ? num('assign-end') : ui.studioUI.ordinal(num('assign-end'))
        return fact
      }
      const preview = async () => {
        const host=dialog.querySelector('[data-affected]')
        const fact=params()
        const r=await canvas('entity',{key,fact:{...fact,preview:true}})
        if (!host?.isConnected || owner!==book() || JSON.stringify(fact)!==JSON.stringify(params())) return
        const chapters=r.chapters.slice(0,12).map(n=>key ? '第'+n+'章' : ui.studioUI.label(n))
        host.textContent='当前范围内直接涉及 '+r.count+' 条记忆，含 '+r.locks+' 条锁定。'+
          (chapters.join('、')+(r.chapters.length>12?'等 '+r.chapters.length+' 章':'') || '没有直接引用')
      }
      const action = { merge: '确认同一实体', split: '分开并锁定', assign: '按章改派称谓', undo: '撤销裁定' }[
        op
      ]
      modal(
        action,
        stack(
          note(
            undo
              ? '保留裁定历史，恢复上一次有效判断。'
              : assign
                ? '仅改变指定章节的称谓指向。只限一章时，起止章填同一数字。结束章留空则持续生效。'
                : '生效章之前的叙事不改变。只调整身份关联，保留原始提取结果及引文。',
          ) +
            (undo
              ? hint(x.reason)
              : select('实体类型', 'entity-type', types, x.type || '人物') +
                grid(
                  field(assign ? '原称谓' : '称谓甲', 'ename-a', x.left || '', 'maxlength="80"') +
                    field(assign ? '新身份' : '称谓乙', 'ename-b', x.right || '', 'maxlength="80"'),
                ) +
                field(
                  key ? '生效章 · 手稿' : '生效章 · 原书章号',
                  'at',
                  Math.max(1, (x.first || 1) - (key ? 0 : ui.studioUI.offset())),
                  'type="number" min="1"',
                ) + (assign ? field('结束章（可选）','assign-end','','type="number" min="1"'):'') ) +
            area('判定依据', 'why', '', 360) +
            (undo?'':btn('预览涉及章节',preview,'small bare')+'<p data-affected aria-live="polite"></p>')+
            wrap(
              btn(
                action,
                async () => {
                  if (book() !== owner) throw Error('作品已切换')
                  const fact=params()
                  const r = await write('entity', fact, key)
                  await go(0)
                  toast('已复核 ' + r.rechecked + ' 条记忆，风险 ' + r.warnings + ' 条')
                },
                'primary',
              ) + btn('返回', rerun, 'bare'),
            ),
        ),
      )
    }
    const defer = async x => {
      if (book() !== owner) throw Error('作品已切换')
      const common={seq:data.seq,at:1}
      const fact=x.deferred
        ? {...common,op:'undo',previous:x.deferred,reason:'移回待消歧'}
        : {...common,op:'defer',decision:x.id,type:x.type,left:x.left,right:x.right,
           reason:'暂用原称谓，证据变化后再核查'}
      await write('entity',fact,key)
      await identities(x.deferred?'pending':tab,query,0,key)
      toast(x.deferred?'已恢复提醒':'已移至「已延后」，原称谓和证据均保留')
    }
    const totalPairs = data.reviewable ?? data.pending
    const unused = totalPairs - (data.previously_reviewed || 0)
    const distinct = (a,b) => a && b && a.split('/').pop() !== b.split('/').pop() && reviewIdentity(a) !== reviewIdentity(b)
    const review = async (force=false) => {
      const count=force?totalPairs:unused
      if (!count) return toast('已有可复用的复核记录，未产生模型调用')
      const models = await ask('models')
      if (book() !== owner) return
      const available = reviewModels(models.options.REVIEW)
      const previous = data.last_reviewers || []
      const first = [previous[0],models.selected.REVIEW,...available].find(x=>available.includes(x))
      const second = [previous[1],models.selected.READER,...available].find(x=>available.includes(x) && distinct(x,first))
      if (!second) throw Error('请先配置两种不同的审核模型')
      modal('全书复核', stack(
        note('复核全书 ' + count + ' 项，不限于当前搜索结果或页码。按原著时间线检索称谓、上下文和反证。两位模型独立判断，证据通过复核才会关联或分离。涉及化身、共用称谓或冲突时留待人工处理。') +
        (data.previously_reviewed ? hint(force ? '强制重查含已复核项，将再次计费。' : '自动跳过已有依据的 '+data.previously_reviewed+' 项。') : '') +
        select('审核模型一', 'judge-a', available, first) +
        select('审核模型二', 'judge-b', available, second) +
        hint('优先使用高思考强度，Antigravity 使用列出的实际档位。两路都会收到相关原文短段和章段编号。每组三项，最多补查一轮，预计 ' + (2*Math.ceil(count/3)) + ' 至 ' + (4*Math.ceil(count/3)) + ' 次请求，重试另计。可在任务中心暂停。') +
        wrap(btn('开始复核并按量计费', async () => {
          if (book() !== owner) throw Error('书库已切换')
          const reviewers = [get('judge-a'),get('judge-b')]
          if (!distinct(...reviewers)) throw Error('请选择两种不同的审核模型')
          await ask('create_task', {kind:'entity', fact:{op:'review',reviewers,count,seq:data.seq,force},confirm:true})
          dialog.close()
          await navigate('ops')
        },'primary') + btn('返回',rerun,'bare'))
      ),true)
    }
    const labels = {same:'同一主体',different:'不同主体',unsure:'无法确认'}
    const reasoning = r => fold('双模型复核' + (r.expanded ? ' · 已补查' : ''),
      hint(r.reason) +
      list(r.notes, (s,i) => hint([r.models[i],labels[r.reviews[i]] || '无法确认',s].join(' · '))) +
      (r.rounds?.length>1 ? fold('补查前后依据',list(r.rounds,(round,i)=>hint((i?'补查':'初查')+' · '+round.map(v=>(labels[v.verdict]||'待核')+' '+v.reason+' '+v.refs.map(f=>f.n+'章'+f.pos+'段').join('、')).join(' ／ ')))):'') +
      evidence(r.evidence) +
      (r.context?.length ? fold('仅供参考，不计入身份依据',evidence(r.context)) : ''))
    const display = (x) =>
      row(
        split(
          '<b>' + e(x.left) + '　·　' + e(x.right) + '</b>',
          chip(x.status + (x.locked ? ' · 锁定' : ''), x.status === '待核' ? 'warn' : ''),
        ) +
          hint([x.type, x.alias_type, x.status==='本处确认' ? '仅此处有效' : '置信 ' + Math.round(100 * x.confidence) + '%', x.reason].join(' · ')) +
          (x.group ? hint(x.group+(x.suggested_type?' · 建议核实为'+x.suggested_type+'，暂不改变原类型':'')):'') +
          (x.address_evidence?.length ? fold('称谓核实 · ' + x.address_evidence.map(v=>v.cue).join('、'), evidence(x.address_evidence)) : '') +
          (x.review ? reasoning(x.review) : '') +
          (x.against?.length ? err('反证或风险　' + x.against.map(v=>v.reason||v).join('、')) + evidence(x.against.filter(v=>v.quote)) : '') +
          (x.support?.length ? fold('独立上下文',evidence(x.support)) : '') +
          (x.shared?.length || x.features?.length
            ? hint('共同关系和特征　' + [...x.shared, ...x.features].join('、'))
            : '') +
          fold(
            '依据 · ' + x.evidence.length + ' 条',
            evidence(x.evidence) || hint('证据不足，建议暂时分开'),
          ) +
          wrap(
            btn('同一实体', () => act('merge', x), 'small') +
              btn('分开', () => act('split', x), 'small') +
              btn('分章改派', () => act('assign', x), 'bare small') +
              (x.status==='待核'?btn(x.deferred?'恢复提醒':'暂用原称谓',()=>defer(x),'bare small'):''),
          ),
      )
    const profile = (x) =>
      fold(
        x.canonical_name + ' · ' + x.type + ' · ' + x.character_id,
        hint('首次至最近出现　'+ui.studioUI.label(x.first_seen)+' — '+ui.studioUI.label(x.last_seen)) +
          hint('别名　' + (x.aliases.join('、') || '暂无')) +
          hint('关联　' + (x.relations.join('、') || '暂无')) +
          (x.current_status ? note(x.current_status) : '') +
          list(x.identity_history, (y) => hint(ui.studioUI.label(y.n)+'　'+y.change)) +
          evidence(x.evidence_refs) +
          btn(
            '按章改派',
            () => act('assign', { type: x.type, left: x.canonical_name, first: x.first_seen }),
            'small',
          ),
      )
    const grade = () => {
      modal(
        '全书人工标注评测',
        stack(
          note(
            '使用本书全部可见章节。仅计算指标，不改动记忆，不调用模型。可导入 UTF-8 JSON 数组或粘贴，单次最多一万对。',
          ) +
            hint('每项包含 left、right 和布尔值 same。type 默认人物，拆分修复样本另设 repair 为 true。') +
            '<label>载入标注文件<input type="file" accept=".json,application/json" name="gold-file"></label>' +
            area('标注数组', 'cases', '', 1500000).replace(
              '<textarea ',
              '<textarea placeholder=\'[{"left":"甲","right":"乙","same":false}]\' ',
            ) +
            wrap(
              btn(
                '计算指标',
                async () => {
                  let cases
                  try {
                    cases = JSON.parse(get('cases'))
                  } catch {
                    throw Error('请提供有效的 JSON 数组')
                  }
                  const r = await canvas('entity', { fact: { cases }, key })
                  const blob = () => {
                    const url = URL.createObjectURL(
                      new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' }),
                    )
                    const a = document.createElement('a')
                    a.href = url
                    a.download = '身份消歧评测.json'
                    a.click()
                    setTimeout(() => URL.revokeObjectURL(url), 1000)
                  }
                  modal(
                    '人工样本结果',
                    stack(
                      hint('仅代表本次标注样本，缺少分母的指标显示为 —') +
                        stats(r.metrics) +
                        stats(r.counts) +
                        wrap(btn('导出逐对结果', blob, 'small') + btn('返回消歧', rerun, 'small')),
                    ),
                    true,
                  )
                },
                'primary',
              ) + btn('返回', rerun, 'bare'),
            ),
        ),
        true,
      )
      dialog.querySelector('[name=gold-file]').onchange = async (ev) => {
        const f = ev.target.files[0]
        if (!f) return
        if (f.size > 1500000) return toast('请将文件分批至 1.5 MB 以内', true)
        dialog.querySelector('[name=cases]').value = await f.text()
      }
    }
    const results =
      tab === 'profiles'
        ? list(data.profiles, profile)
        : tab === 'audit'
          ? list(data.audit, (x) =>
              row(
                hint('#' + x.seq + ' · ' + x.created.slice(0, 16)) +
                  '<b>' +
                  e(
                    { merge: '关联', split: '分开', assign: '改派', defer:'延后', undo: '撤销', review: '模型复核' }[x.op] +
                      ' ' +
                      (x.left || '#' + x.previous) +
                      ' ' +
                      (x.right || ''),
                  ) +
                  '</b>' +
                  (x.op === "review" ? reasoning(x) : hint(x.reason)) +
                  (x.active && x.lane === key ? btn('撤销裁定', () => act('undo', x), 'small') : ''),
              ),
            )
          : tab === 'history'
            ? list(data.history, ([id, x, dt]) =>
                fold(
                  '#' + id + ' · ' + x.left + ' / ' + x.right + ' · ' + x.status,
                  hint(dt.slice(0, 16) + ' · ' + x.reason) + evidence(x.evidence),
                ),
              )
            : list(data.decisions, display)
    modal(
      key?'手稿与前文 · 实体消歧':'人物与实体消歧',
      stack(
        tabs +
          ((tab==='pending'||tab.startsWith('group-')) && data.groups ? wrap(list(Object.entries(data.groups),([k,n])=>btn(k+' '+n,()=>identities('group-'+k,query,0,key),tab==='group-'+k?'primary small':'bare small'))):'')+
          (!['audit', 'history'].includes(tab) ? controls : '') +
          wrap(
            (!key && unused ? btn('全书复核 · 新证据 '+unused,()=>review(),'primary small') : '') +
            (!key && data.previously_reviewed ? btn('强制重查全部 · 计费',()=>review(true),'bare small') : '') +
            btn('手工关联', () => act('merge'), 'small') +
              btn('指定不同身份', () => act('split'), 'small') +
              btn('全书人工评测', grade, 'bare small'),
          ) +
          (tab === 'pending' && data.previously_reviewed ? hint('已有模型意见的 ' + data.previously_reviewed + ' 项仍需人工确认。展开「双模型复核」可回读两路依据。') : '') +
          (tab==='deferred'?hint('保留原称谓，不参与批量复核。依据发生变化后会重新提醒。'):'') +
          (results || hint('当前没有符合条件的记录。')) +
          pages(total, offset, size, go),
      ),
      true,
    )
  }
  async function growth(offset = 0, query = '') {
    const size = 6,
      owner = book()
    const d = await canvas('evolution', { offset, limit: size, query })
    if (book() !== owner) return
    const rerun = () => growth(offset, query)
    const update = async (fact) => {
      if (book() !== owner) throw Error('书库已更换')
      await write('evolution', fact)
      await rerun()
      toast('已更新本书的写作技能')
    }
    const settings = () => {
      const check = (k, title) =>
        '<label class="check"><input type="checkbox" name="' +
        k +
        '" ' +
        (d.profile[k] ? 'checked' : '') +
        '>' +
        e(title) +
        '</label>'
      modal(
        '风格与进化偏好',
        stack(
          area('本书风格 · 明确偏好与例外', 'skill-style', d.profile.style || '', 1600) +
            hint('九项权重会按占比计算，取值 1 至 100。缺少可定位证据时不计该项。') +
            grid(
              list(d.dimensions, (k, i) =>
                field(k, 'weight' + i, d.weights[i], 'type="number" min="1" max="100"'),
              ),
            ) +
            check('autoTrain', '整本任务结束后自动验证一个新候选 · 额外消耗约 17 次模型调用') +
            check('autoPublish', '通过独立盲评和跨场景回归后自动在本书启用') +
            hint('默认只记录证据并生成候选，不额外启动练习。练习稿单独保存，不进入作品设定。') +
            wrap(
              btn(
                '保存偏好',
                () => {
                  const fact = {
                    op: 'profile',
                    style: get('skill-style'),
                    weights: d.dimensions.map((_, i) => num('weight' + i)),
                  }
                  for (const k of ['autoTrain', 'autoPublish'])
                    fact[k] = dialog.querySelector('[name=' + k + ']').checked
                  if (fact.autoTrain || fact.autoPublish)
                    return confirmBox(
                      '保存自动进化偏好',
                      '将按勾选项自动执行。验证会调用本书写作和评审模型并产生费用，启用仅影响后续同类场景。',
                      () => update(fact),
                    )
                  return update(fact)
                },
                'primary',
              ) + btn('返回', rerun, 'bare'),
            ),
        ),
        true,
      )
    }
    const states = {
      active: '使用中',
      testing: '验证中',
      ready: '通过验证',
      candidate: '候选',
      rejected: '未通过',
      deprecated: '已替换',
      rolled_back: '已回滚',
      superseded: '已有新候选',
    }
    const version = (v) => {
      const id = { skill_id: v.skill_id, version: v.version }
      const run = () =>
        confirmBox(
          '启动隔离对照',
          '先从案例提炼候选，再做两个目标练习和两个跨场景练习。每题写作两份并交换顺序独立盲审，约 17 次模型调用，失败重试另计。',
          async () => {
            if (book() !== owner) throw Error('书库已更换')
            await ask('create_task', { kind: 'evolution', fact: { op: 'exercise', ...id }, confirm: true })
            await navigate('ops')
          },
        )
      const change = (op) =>
        confirmBox(
          op === 'publish' ? '启用候选' : '回滚版本',
          '仅对本书后续同类场景生效，已有手稿会保留。',
          () => update({ op, ...id }),
        )
      return fold(
        v.name + ' · v' + v.version + ' · ' + (states[v.status] || v.status) +
          (v.status==='active'?' · 应用 '+(v.observed||0)+' 章 / '+(v.volumes||0)+' 卷'+(v.volumes>=2?'':' · 待跨卷验证'):''),
        hint(v.change_log) + (v.root_cause ? hint('归因　'+v.root_cause) : '') +
          note(v.instructions) +
          hint(v.exclusions) +
          (v.why ? hint(v.why) : '') +
          list(v.tests, (t) =>
            row(
              hint(
                (t.target ? '目标' : '跨场景') +
                  ' · ' +
                  t.task +
                  ' · 变化 ' +
                  Number(t.gain).toFixed(2) +
                  (t.damage ? ' · 有副作用' : '') +
                  (t.agreement ? '' : ' · 分歧'),
              ),
            ),
          ) +
          wrap(
            v.status === 'candidate'
              ? (v.trial ? hint('等待新的独立样本') : btn('隔离练习与盲评', run, 'small'))
              : v.status === 'active'
                ? btn('回滚', () => change('rollback'), 'small danger')
                : v.status === 'ready'
                  ? btn('在本书启用', () => change('publish'), 'small primary')
                  : '',
          ),
      )
    }
    const chapter = (x) =>
      fold(
        '第 ' + x.n + ' 章 · ' + x.scene + ' · ' + (x.total ?? '待核') + ' / 10 · 第 ' + x.revision + ' 稿',
        hint('任务 ' + x.job + ' · 卷 ' + x.volume + ' · 已核对 ' + x.examples.length + '/9 项') +
          list(x.skills, (s) => hint(s.layer + ' · ' + s.name + ' v' + s.version + '　' + s.reason)) +
          list(
            x.examples,
            (y) =>
              row(
                split(
                  '<b>' + e(y.dimension + ' · ' + y.score) + '</b>',
                  chip(y.kind + ' · 第 ' + y.pos + ' 段'),
                ) +
                  '<blockquote>' +
                  e(y.quote) +
                  '</blockquote>' +
                  hint(y.issue + '　' + y.cause) +
                  note(y.advice) +
                  (y.kind === '正例'
                    ? btn(
                        '提炼为本书偏好',
                        () =>
                          update({
                            op: 'example',
                            job: x.job,
                            n: x.n,
                            revision: x.revision,
                            dimension: y.dimension,
                          }),
                        'bare small',
                      )
                    : ''),
              ),
            '没有逐段校验通过的诊断。',
          ),
      )
    modal(
      '写作技能进化',
      stack(
        split(
          hint(
            '风格档案 v' +
              (d.profile.version || 0) +
              ' · 已确认 ' +
              (d.profile.examples?.length || 0) +
              ' 条写作偏好',
          ),
          btn('偏好与权重', settings, 'small', 'settings'),
        ) +
          wrap(
            field('场景、人物或评语', 'skill-q', query, 'maxlength="80"') +
              btn(
                '筛选',
                () => {
                  remember('skill-q')
                  return growth(0, get('skill-q'))
                },
                'small',
              ) +
              btn('全部', () => growth(), 'bare small'),
          ) +
          fold(
            '本书诊断 · ' + d.total + ' 份记录',
            stats(d.metrics) +
              hint('比率按百分数显示。文风按十分制评分。无样本时显示 —。') +
              hint('各卷均分') +
              stats(d.trends) +
              hint('重复问题与次数') +
              stats(d.weak, ' 次'),
            true,
          ) +
          fold(
            '候选与已启用版本 · ' + d.versions.length,
            list(d.versions, version, '同类短板在不同章节重复出现后才产生候选。'),
            !!d.versions.length,
          ) +
          fold(
            '变更日志',
            list(
              d.history,
              ([k, v, a, r, at]) =>
                row(hint(at.slice(0, 16) + ' · ' + k + ' v' + v + ' · ' + (states[a] || a)) + hint(r)),
              '暂无变更',
            ),
          ) +
          list(d.items, chapter, '开启创作审阅后，这里会列出可回溯到段落的评审证据。') +
          pages(d.total, offset, size, (p) => growth(p, query)),
      ),
      true,
    )
  }
  return { identities, growth, history, remember, dismiss }
}
