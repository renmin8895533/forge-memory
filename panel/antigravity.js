// The N100 stores and bills exact CLI IDs. Group only the presentation.
const prefix = 'antigravity/'
export const desktopModel = id => typeof id === 'string' && id.startsWith(prefix)
const levels = new Map([
  ['', '默认'], ['off', 'Off'], ['none', 'None'], ['minimal', 'Minimal'],
  ['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['xhigh', 'XHigh'], ['max', 'Max'],
])

function splitId(id) {
  const i = id.lastIndexOf('-'), level = id.slice(i + 1)
  return desktopModel(id) && i > prefix.length && level && levels.has(level)
    ? [id.slice(0, i), level] : [id, '']
}

export function groups(ids) {
  const entries = new Map()
  for (const key of ids) {
    if (!desktopModel(key)) continue
    const [id, tier] = splitId(key)
    if (!entries.has(id)) entries.set(id, new Map())
    entries.get(id).set(tier, key)
  }
  return Array.from(entries, ([id, source]) => {
    const variants = new Map([...levels.keys()].filter(k => source.has(k)).map(k => [k,source.get(k)]))
    return {id, label:id.slice(prefix.length), variants,
      preferred:variants.get('') || variants.get('medium') || variants.values().next().value}
  })
}

export function reviewModels(ids) {
  const models = ids.filter(key => !desktopModel(key))
  for (const {variants,preferred} of groups(ids)) {
    models.push(variants.get('high') || variants.get('xhigh') || variants.get('max') || preferred)
  }
  return models
}

export const reviewIdentity = key => splitId(key)[0].split('/').pop()

const fields = ['context','input_price','output_price','cache_price']
const syncErrors = {
  offline:'电脑端离线，已保留上次目录。请先启动连接器。',
  unsupported:'请更新并重启电脑端连接器后再同步。',
  busy:'电脑端正在处理任务，请在完成后同步。',
  failed:'未能读取官方模型列表，已保留上次目录，稍后自动重试。',
  timeout:'电脑端尚未回应，已保留上次目录。稍后会自动更新。',
}

export function desktopCatalog(ui, data) {
  const {app, e, field, input, grid, select, btn, chip, split, wrap, hint, ask, toast} = ui
  const drafts = new Map(), active = new Map()
  const pinned = new Set(Object.values(data.selected).filter(k => typeof k === 'string' && desktopModel(k)))
  let state = data, families, aliases, byName, syncing = false, generation = 0
  function load(response) {
    state = response
    families = groups(state.antigravity || [])
    byName = new Map(families.map(f=>[f.id,f]))
    aliases = new Map()
    for (const family of families)
      for (const key of family.variants.values()) aliases.set(key,family)
  }
  load(data)

  const lookup = key => aliases.get(key) || byName.get(splitId(key)[0])
  function choices(selected) {
    const current = desktopModel(selected) && lookup(selected)
    const options = families.map(f => [
      current === f ? selected : f.preferred, 'Antigravity · ' + f.label,
    ])
    if (desktopModel(selected) && !current)
      options.push([selected, 'Antigravity · '+selected.slice(prefix.length)+'（已不可用）'])
    return options
  }
  function tiers(key) {
    const family = lookup(key), tier = splitId(key)[1]
    const options = family ? [...family.variants.keys()].map(k=>[k,levels.get(k)]) : []
    if (!aliases.has(key)) options.push([tier,levels.get(tier)+'（已不可用）'])
    return options
  }
  function route(key) {
    return !aliases.has(key) ? '账号不再提供，保留原选择' :
      state.agy_online?.includes(key) ? '电脑端在线' : '等待电脑端连接'
  }
  function snapshot(root) {
    for (const form of root.querySelectorAll('[data-variant]')) {
      drafts.set(form.dataset.variant, Object.fromEntries(fields.map(k => [k,input(k,form)])))
    }
    for (const item of root.querySelectorAll('[data-family]')) {
      active.set(item.dataset.family,{open:item.open,key:item.querySelector('select')?.value})
    }
  }
  function profiles() {
    snapshot(app.querySelector('#agy-catalog'))
    const result = {}
    for (const key of aliases.keys()) {
      const profile = {}
      const old = data.settings.profiles?.[key]?.effort
      if (old && old === splitId(key)[1]) profile.effort = old
      for (const name of fields) {
        const val = drafts.get(key)?.[name]
        if (val !== undefined && val !== '') profile[name] = Number(val)
      }
      result[key] = profile
    }
    return result
  }
  function variant(key, visible) {
    const values = drafts.get(key) || data.settings.profiles?.[key] || {}
    const price = 'type="number" min="0" step="any" placeholder="未设置"'
    return '<div data-variant="'+e(key)+'"'+(visible?'':' hidden')+'>' +
      grid(field('上下文上限','context',values.context,'type="number" min="1024" max="4000000" placeholder="自动"') +
        field('输入单价 / 百万词元','input_price',values.input_price,price) +
        field('输出单价 / 百万词元','output_price',values.output_price,price) +
        field('缓存单价 / 百万词元','cache_price',values.cache_price,price)) +
      hint(key+' · 温度和输出长度由官方客户端决定') + '</div>'
  }
  function cards() {
    return families.map(({id,label,variants,preferred},i) => {
      const last = active.get(id), keys = [...variants.values()]
      const key = keys.includes(last?.key) ? last.key : keys.find(k => pinned.has(k)) || preferred
      const options = [...variants].map(([tier,alias]) => [alias,levels.get(tier)])
      return '<details class="fold agy-family" data-family="'+e(id)+'"'+(last?.open?' open':'')+'>' +
        '<summary><span>'+e(label)+'</span><small>'+e(options.length > 1 ? options.length+' 档' : options[0][1])+'</small></summary>' +
        '<div class="stack">' +
          (keys.length > 1 ? select('查看与编辑档位参数','agy-level-'+i,options,key) : '') +
          keys.map(k=>variant(k,key===k)).join('') +
        '</div></details>'
    }).join('')
  }
  function status() {
    const online = !!state.agy_online?.length
    const time = state.agy_updated && new Date(state.agy_updated * 1000)
    const today = time && time.toDateString() === new Date().toDateString()
    const timestamp = time && time.toLocaleString('zh-CN',{
      ...(today ? {} : {month:'numeric',day:'numeric'}),hour:'2-digit',minute:'2-digit',hour12:false,
    })
    return wrap(chip(online?'电脑端在线':'电脑端离线',online?'':'warn')+
      '<span class="muted">'+families.length+' 个模型 · '+aliases.size+' 个档位</span>') +
      hint(syncing ? '正在读取电脑端官方模型目录…' : state.agy_failed ? syncErrors.failed :
        (time ? '最近同步 '+timestamp+' · ' : '') +
        (!online ? '重连后自动同步' : state.agy_can_sync===false ? '请重启新版连接器' : '每 10 分钟自动同步'))
  }
  function render() {
    return '<section class="entry" id="agy-catalog">'+
      split('<b>Antigravity · 本机</b>', btn('立即同步', () => sync(true),'small','refresh')) +
      '<div class="agy-meta" role="status">'+status()+'</div>'+
      '<div class="agy-models">'+cards()+'</div>'+
      hint('在角色分工中选择模型和思考档位。写作经电脑端官方客户端执行，使用账号额度，未启用额外积分。') +
      '</section>'
  }
  async function sync(manual=false) {
    const root = app.querySelector('#agy-catalog')
    if (!root || syncing) return
    const id = ++generation, meta = root.querySelector('.agy-meta')
    if (manual) {
      syncing = true
      meta.innerHTML = status()
    }
    try {
      const next = await ask('models',{kind:'antigravity',renew:manual})
      if (id !== generation || !root.isConnected || !Array.isArray(next.antigravity)) return
      const changed = JSON.stringify(next.antigravity) !== JSON.stringify(state.antigravity)
      const onlineChanged = JSON.stringify(next.agy_online) !== JSON.stringify(state.agy_online)
      if (changed) snapshot(root)
      load(next)
      if (changed) root.querySelector('.agy-models').innerHTML = cards()
      if (changed || onlineChanged) api.onUpdate?.(changed)
      if (manual) {
        const message = syncErrors[next.sync]
        toast(message || (changed ? '已同步 '+families.length+' 个模型，原有分工已保留' : '已同步，模型目录没有变化'),!!message)
      }
    } finally {
      if (id === generation) {
        syncing = false
        if (root.isConnected) {
          const nextStatus = status()
          if (meta.innerHTML !== nextStatus) meta.innerHTML = nextStatus
        }
      }
    }
  }
  const api = {render, sync, profiles, route, choices, tiers,
    effort:key => splitId(key)[1],
    available:key => aliases.has(key),
    resolve:(key,tier) => lookup(key)?.variants.get(tier) || key,
    count:() => families.length,
  }
  return api
}
