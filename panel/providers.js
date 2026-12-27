// All keys travel only in an authenticated write. Never retain or redisplay them.
export function providerManager(ui) {
  const {
    $,
    dialog,
    e,
    btn,
    ask,
    chip,
    split,
    wrap,
    box,
    field,
    grid,
    select,
    hint,
    stack,
    row,
    modal,
    input,
    confirmBox,
    refresh,
  } = ui
  const protocols = [
    ['openai-completions', 'Chat Completions'],
    ['openai-responses', 'Responses'],
  ]
  const levels = ['off', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max']
  const chips = (x) => wrap(x.map((t) => chip(t)).join(''))
  async function list() {
    const data = await ask('providers')
    const change = (p, op) => {
      const drop = op === 'remove'
      const title = drop ? '删除提供商' : '还原 DSH 配置'
      const detail = drop
        ? p.imported
          ? '删除 N100 上的覆盖密钥和模型设置，并从所有书库移除该提供商。DSH 源配置保留，之后可恢复。使用它的默认角色将停用。'
          : '将从所有书库移除此提供商和本机密钥，无法撤销。'
        : '将使用服务器同步的 DSH 配置，当前覆盖密钥和自定义设置会被移除。'
      confirmBox(title, '「' + p.name + '」' + detail, async () => {
        await ask('provider_edit', { key: p.id, op, fact: { version: data.revision } })
        await refresh(drop ? '已删除提供商' : '已还原 DSH 配置')
      })
    }
    const panels = data.items
      .map((p) =>
        row(
          stack(
            split(
              '<b>' + e(p.name) + '</b>',
              chip(
                p.locked ? '由登录环境管理' : p.imported ? (p.modified ? '本机覆盖' : 'DSH 导入') : '自定义',
              ),
            ) +
              hint(
                p.id +
                  ' · ' +
                  p.models.length +
                  ' 个模型 · ' +
                  (p.locked ? '授权由客户端维护' : p.local_key ? '已设独立密钥' : '沿用服务器密钥'),
              ) +
              (p.locked ? hint('官方 OAuth 登录和会话续期在 N100 上管理。') : hint(p.base + ' · ' + p.api)) +
              chips(
                p.models
                  .slice(0, 8)
                  .map((x) => x.label)
                  .concat(p.models.length > 8 ? ['另有 ' + (p.models.length - 8) + ' 个'] : []),
              ) +
              (!p.locked && data.writable
                ? wrap(
                    btn('编辑与换钥', () => edit(data, p), 'small', 'settings') +
                      (p.imported && p.modified
                        ? btn('还原 DSH 配置', () => change(p, 'undo'), 'bare small')
                        : '') +
                      btn('删除提供商', () => change(p, 'remove'), 'bare small danger'),
                  )
                : ''),
          ),
        ),
      )
      .join('')
    const removed = (data.removed || [])
      .map((p) =>
        row(
          split(
            '<b>' + e(p.name) + '</b>',
            btn('还原 DSH 配置', () => change(p, 'undo'), 'small'),
          ),
        ),
      )
      .join('')
    modal(
      '全书库提供商',
      stack(
        split(
          hint('保存提供商会重新加载本页。请先保存本书未提交的路由修改。'),
          data.writable ? btn('添加提供商', () => edit(data), 'primary small', 'plus') : chip('只读'),
        ) +
          (panels || hint('添加第一个兼容接口以开始使用。')) +
          (removed
            ? '<details class="fold"><summary>已移除的 DSH 提供商</summary>' + removed + '</details>'
            : ''),
      ),
      true,
    )
  }
  function edit(data, p) {
    let serial = 0
    const modelRow = (m) => {
      const tag = 'cm' + ++serial + '-'
      const effort = m.efforts || []
      const remove = btn(
        '移除本行',
        (el) => {
          el.closest('[data-model]').remove()
          if (items.length) paint()
        },
        'bare small',
      )
      return (
        '<div class="stack entry" data-model="' +
        tag +
        '" data-alias="' +
        e(m.alias || '') +
        '">' +
        split(hint(m.alias ? '固定路由 · ' + m.alias : '首次保存时建立固定路由'), remove) +
        grid(
          field('上游模型 ID', tag + 'model', m.model, 'maxlength="124" placeholder="model-id"') +
            field('显示名', tag + 'label', m.label, 'maxlength="124" placeholder="可选"'),
        ) +
        grid(
          field('上下文上限', tag + 'context', m.context, 'type="number" min="1024" max="4000000"') +
            field('输出上限', tag + 'output', m.output, 'type="number" min="128" max="512000"'),
        ) +
        hint('可选思考档位 · 全部留空时不限定') +
        wrap(
          levels
            .map(
              (k) =>
                '<label class="check"><input type="checkbox" value="' +
                k +
                '" ' +
                (effort.includes(k) ? 'checked' : '') +
                '>' +
                k +
                '</label>',
            )
            .join(''),
        ) +
        '</div>'
      )
    }
    let items = [],
      generation = 0,
      timer,
      busy = false,
      limit = 80
    const picked = new Set()
    const modelRows = () => Array.from(dialog.querySelectorAll('[data-model]'))
    const currentModels = () =>
      new Set(
        modelRows()
          .map((el) => input(el.dataset.model + 'model'))
          .filter(Boolean),
      )
    const matching = () => {
      const q = input('match-model').toLowerCase()
      return items.filter((x) => x.model.toLowerCase().includes(q))
    }
    const status = (t) => {
      $('#model-status', dialog).textContent = t
    }
    const counter = () => {
      $('#model-selection', dialog).textContent = '已选 ' + picked.size + ' 个'
    }
    const paint = () => {
      const matches = matching(),
        active = currentModels()
      const results = $('#model-results', dialog)
      results.innerHTML =
        matches
          .slice(0, limit)
          .map(({ model }, i) => {
            const here = active.has(model)
            return (
              '<label class="check"><input type="checkbox" data-option="' +
              i +
              '" value="' +
              e(model) +
              '" ' +
              (here ? 'disabled checked' : picked.has(model) ? 'checked' : '') +
              '><span>' +
              e(model) +
              '</span>' +
              (here ? chip('已添加') : '') +
              '</label>'
            )
          })
          .join('') || hint('没有匹配的模型')
      $('#more-models', dialog).hidden = matches.length <= limit
      counter()
    }
    const addPicked = () => {
      const active = currentModels()
      const rows = $('#provider-models', dialog)
      const add = items.filter((x) => picked.has(x.model) && !active.has(x.model))
      if (!add.length) throw Error('请先勾选要添加的模型')
      const unused = modelRows().filter(
        (el) =>
          !el.dataset.alias &&
          !input(el.dataset.model + 'model') &&
          !input(el.dataset.model + 'label') &&
          !input(el.dataset.model + 'context') &&
          !input(el.dataset.model + 'output') &&
          !el.querySelector('input:checked'),
      )
      if (add.length + modelRows().length - unused.length > 64)
        throw Error('每个提供商最多配置 64 个模型，请减少勾选数量')
      unused.forEach((el) => el.remove())
      rows.insertAdjacentHTML('beforeend', add.map(modelRow).join(''))
      picked.clear()
      paint()
      status('已加入 ' + add.length + ' 个模型，保存后生效。原有模型与设置已保留。')
    }
    const resetDiscovery = () => {
      clearTimeout(timer)
      generation++
      busy = false
      items = []
      picked.clear()
      $('#model-picker', dialog).hidden = true
      $('#model-results', dialog).replaceChildren()
      status('')
    }
    const discover = async () => {
      clearTimeout(timer)
      if (busy || !dialog.open || !secret.isConnected) return
      const api = input('provider-api'),
        base = input('provider-base')
      if (!base) {
        status('请先输入 API 根地址')
        return
      }
      if (!secret.value.trim() && (!p || p.base !== base || p.api !== api)) {
        status('请先输入该地址的 API 密钥')
        return
      }
      const seq = ++generation
      busy = true
      status('正在从供应商获取模型…')
      const fact = { version: data.revision, api, base, secret: secret.value.trim() }
      try {
        const result = await ask('provider_models', { key: p?.id || '', fact })
        if (seq !== generation || !secret.isConnected || !dialog.open) return
        items = result.models
        picked.clear()
        limit = 80
        $('#model-picker', dialog).hidden = false
        $('[name=match-model]', dialog).value = ''
        paint()
        status(
          '取回 ' +
            items.length +
            ' 个模型' +
            (result.total > items.length ? '，共 ' + result.total + ' 个' : '') +
            '。勾选需要的模型后添加。',
        )
      } catch (error) {
        if (seq === generation && secret.isConnected && dialog.open)
          status(error.message + '。仍可手动添加模型。')
      } finally {
        delete fact.secret
        if (seq === generation) busy = false
      }
    }
    const discovery = stack(
      split(
        hint('填入密钥后自动读取 /models，仅读取列表，不发送书稿。'),
        btn('获取可用模型', discover, 'small'),
      ) +
        '<div id="model-status" role="status" aria-live="polite"></div>' +
        '<div id="model-picker" hidden>' +
        field(
          '搜索可用模型',
          'match-model',
          '',
          'type="search" placeholder="输入模型名称或 ID" autocomplete="off"',
        ) +
        '<div id="model-results" role="group" aria-label="可用模型"></div>' +
        '<div id="more-models" hidden>' +
        btn(
          '显示更多',
          () => {
            limit += 80
            paint()
          },
          'bare small',
        ) +
        '</div>' +
        split(
          '<span id="model-selection"></span>',
          wrap(
            btn(
              '选中匹配项',
              () => {
                const active = currentModels()
                const found = matching().filter((x) => !active.has(x.model))
                if (new Set([...picked, ...found.map((x) => x.model), ...active]).size > 64)
                  throw Error('最多 64 个模型，请缩小搜索范围')
                found.forEach((x) => picked.add(x.model))
                paint()
              },
              'bare small',
            ) +
              btn(
                '清空',
                () => {
                  picked.clear()
                  paint()
                },
                'bare small',
              ) +
              btn('添加已选模型', addPicked, 'small primary', 'plus'),
          ),
        ) +
        '</div>',
    )
    const submit = async () => {
      if (picked.size) addPicked()
      resetDiscovery()
      const key = p?.id || input('provider-code')
      const models = Array.from(dialog.querySelectorAll('[data-model]'), (root) => {
        const q = root.dataset.model
        return {
          alias: root.dataset.alias,
          model: input(q + 'model'),
          label: input(q + 'label'),
          context: Number(input(q + 'context')) || null,
          output: Number(input(q + 'output')) || null,
          efforts: Array.from(root.querySelectorAll('input:checked'), (i) => i.value),
        }
      })
      const secret = $('#provider-secret', dialog)
      const fact = {
        name: input('provider-name'),
        api: input('provider-api'),
        base: input('provider-base'),
        secret: secret.value.trim(),
        models,
        version: data.revision,
      }
      if (!key || !fact.name || !fact.base || !models.length || models.some((x) => !x.model))
        throw Error('请填写标识、名称、根地址及模型 ID')
      if (!fact.secret && (!p || p.base !== fact.base || p.api !== fact.api))
        throw Error('新提供商或新地址、协议需要输入密钥')
      try {
        await ask('provider_edit', { key, op: p ? 'replace' : 'add', fact })
      } finally {
        secret.value = ''
        delete fact.secret
      }
      await refresh('已更新提供商 · 可在角色分工中选用')
    }
    modal(
      p ? '编辑提供商 · ' + p.name : '添加模型提供商',
      stack(
        hint('此处修改影响所有书库。只填写你信任的 HTTPS 服务，相关模型会接收所选书稿。') +
          grid(
            field(
              '固定标识',
              'provider-code',
              p?.id,
              'maxlength="48" placeholder="my-studio" ' + (p ? 'readonly' : ''),
            ) + field('提供商显示名', 'provider-name', p?.name, 'maxlength="80"'),
          ) +
          grid(
            select('接口协议', 'provider-api', protocols, p?.api) +
              field(
                'API 根地址',
                'provider-base',
                p?.base,
                'type="url" maxlength="300" placeholder="https://api.example.com/v1"',
              ),
          ) +
          '<label>API 密钥<input id="provider-secret" type="password" maxlength="4096" autocomplete="new-password" spellcheck="false" placeholder="' +
          (p ? '留空沿用，填写即替换' : '请输入新密钥') +
          '"></label>' +
          hint('使用 N100 独立密钥目录。旧密钥不会回传网页。修改地址或协议必须再次填入。') +
          discovery +
          box(
            '模型列表',
            '<div id="provider-models">' + (p ? p.models : [{}]).map(modelRow).join('') + '</div>',
            btn(
              '添加模型',
              () => {
                const rows = $('#provider-models', dialog)
                rows.insertAdjacentHTML('beforeend', modelRow({}))
                rows.lastElementChild.querySelector('input').focus()
              },
              'small',
              'plus',
            ),
          ) +
          wrap(
            btn('保存并生效', submit, 'primary', 'check') +
              btn(
                '返回列表',
                () => {
                  resetDiscovery()
                  secret.value = ''
                  return list()
                },
                'bare small',
                'left',
              ),
          ),
      ),
      true,
    )
    const secret = $('#provider-secret', dialog)
    $('#model-results', dialog).addEventListener('change', (ev) => {
      const el = ev.target
      if (!el.matches('input[data-option]') || el.disabled) return
      if (el.checked) picked.add(el.value)
      else picked.delete(el.value)
      counter()
    })
    $('[name=match-model]', dialog).addEventListener('input', () => {
      limit = 80
      paint()
    })
    $('#provider-models', dialog).addEventListener('change', () => {
      if (items.length) paint()
    })
    let lastBase = input('provider-base')
    const updateEndpoint = () => {
      resetDiscovery()
      if (secret.value && lastBase) {
        secret.value = ''
        status('接口地址或协议已更改，请重新输入密钥。')
      }
      lastBase = input('provider-base')
    }
    $('[name=provider-base]', dialog).addEventListener('input', updateEndpoint)
    $('[name=provider-api]', dialog).addEventListener('change', updateEndpoint)
    secret.addEventListener('input', (ev) => {
      resetDiscovery()
      if (
        secret.value.trim().length >= 4 &&
        (ev.inputType === 'insertFromPaste' || !ev.inputType || ev.data?.length > 1)
      )
        timer = setTimeout(discover, 450)
    })
    secret.addEventListener('change', () => {
      if (secret.value.trim() && !items.length && !busy) {
        clearTimeout(timer)
        timer = setTimeout(discover, 160)
      }
    })
    dialog.addEventListener(
      'close',
      () => {
        generation++
        clearTimeout(timer)
        secret.value = ''
      },
      { once: true },
    )
  }
  return list
}
