// Run with Node 22.18+ using node --test test_antigravity.mjs. No account required.
import assert from 'node:assert/strict'
import test from 'node:test'
import {desktopCatalog, groups, reviewModels, reviewIdentity} from './panel/antigravity.js'

const a = 'antigravity/gemini-example'
const b = 'antigravity/other-model'
const tiers = ['high','xhigh','medium','low']
const choices = [a,b].flatMap(model => tiers.map(t => model+'-'+t))
const form = (ids) => desktopCatalog({}, {antigravity:ids,selected:{},settings:{}})

test('two families, eight distinct IDs retained', () => {
  const result = groups([...choices, choices[0], 'other/gemini-example-high'])
  assert.equal(result.length,2)
  assert.deepEqual([...result[0].variants.keys()],['low','medium','high','xhigh'])
  const view = form(choices)
  for (const id of choices) {
    const options = view.choices(id)
    assert.equal(options.length,2)
    assert.equal(options.filter(([value])=>value===id).length,1)
    for (const [tier] of view.tiers(id)) assert.equal(view.resolve(id,tier),id.slice(0,id.lastIndexOf('-')+1)+tier)
  }
})

test('bare ID and effort suffixes stay selectable without merging distinct names', () => {
  const view = form([a, a+'-high',a+'-high-preview',b])
  assert.equal(view.count(),3)
  assert.equal(view.resolve(a+'-high',''),a)
  assert.equal(view.resolve(a,'high'),a+'-high')
  assert.deepEqual(view.tiers(b),[['','默认']])
  assert.equal(view.choices()[0][0],a)
})

test('a discontinued level is explicit and remains pinned until changed', () => {
  const view = form([a+'-medium'])
  const gone = a+'-high'
  assert.equal(view.choices(gone).length,1)
  assert.equal(view.choices(gone)[0][0],gone)
  assert.match(view.tiers(gone)[1][1],/不可用/)
  assert.equal(view.resolve(gone,'high'),gone)
  assert.equal(view.resolve(gone,'medium'),a+'-medium')
  assert.equal(view.available(gone),false)
  assert.match(view.choices(b)[1][1],/不可用/)
})

test('two efforts of one model cannot be independent reviewers', () => {
  assert.deepEqual(reviewModels(['writer/real',...choices]),['writer/real',a+'-high',b+'-high'])
  assert.equal(reviewIdentity(a+'-high'),reviewIdentity(a+'-low'))
  assert.notEqual(reviewIdentity(a+'-high'),reviewIdentity(b+'-high'))
})
