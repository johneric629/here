'use strict'
const autoprefixer = require('..')
const postcss = require('postcss')

function emit(label, value) {
  console.log('OBS ' + label + ': ' + JSON.stringify(value, (_, v) => typeof v === 'bigint' ? v.toString() : v))
}
function caught(e) {
  return { error: e instanceof TypeError ? 'TypeError' : 'error', cause: e.cause && e.cause.code || null }
}
function plugin(policy, extra = {}) {
  return autoprefixer({ overrideBrowserslist: [], remove: false, imageSetFallback: policy, ...extra })
}
function summary(result) {
  let declarations = []
  postcss.parse(result.css).walkDecls(d => {
    declarations.push([d.prop, d.value, Boolean(d.important), d.raws.before || ''])
  })
  return { css: result.css, declarations, warnings: result.warnings().map(w => ({ prop: w.node && w.node.prop || null, value: w.node && w.node.value || null })) }
}
async function run(css, policy, extra = {}) {
  return postcss([plugin(policy, extra)]).process(css, { from: undefined })
}
// Observe only the documented error category of the resolver. Successful
// selections are observed through the public plugin's serialized CSS, so this
// probe does not depend on any alternate resolver result representation.
async function resolve(label, value, options) {
  try {
    let result = autoprefixer.imageSetFallback(value, options)
    if (result.error) {
      let code = result.error.code
      emit(label, { error: code === 'E_SYNTAX' || code === 'E_LIMIT' ? code : 'error' })
    } else {
      let output = await run('a{background-image:' + value + '}', options === undefined ? true : options)
      emit(label, { error: null, produced: summary(output) })
    }
  } catch (e) { emit(label, caught(e)) }
}
function construct(label, policy) {
  try {
    let p = plugin(policy, { add: false })
    emit(label, { constructed: Boolean(p) })
  } catch (e) { emit(label, caught(e)) }
}
async function processCase(label, css, policy, extra = {}, repeat = false) {
  try {
    let p = plugin(policy, extra)
    let first = await postcss([p]).process(css, { from: undefined })
    if (repeat) {
      let second = await postcss([p]).process(first.css, { from: undefined })
      emit(label, { first: summary(first), replay: summary(second) })
    } else emit(label, summary(first))
  } catch (_) { emit(label, { error: 'error' }) }
}
async function main() {
  for (let [label, value, options] of [
    ['default-choice', 'image-set("one.png" 1x, "two.png" 2x)'],
    ['implicit-density', 'image-set("default.png", "half.png" .5dppx)', { target: '96dpi' }],
    ['ceiling-interior', 'image-set("four.png" 4x, "one.png" 1x, "two.png" 2x)', { target: '1.5x' }],
    ['floor-interior', 'image-set("four.png" 4x, "one.png" 1x, "two.png" 2x)', { target: '1.5x', mode: 'floor' }],
    ['ceiling-above-all', 'image-set("two.png" 2x, "four.png" 4x, "one.png" 1x)', { target: '9x' }],
    ['floor-below-all', 'image-set("two.png" 2x, "four.png" 4x, "one.png" 1x)', { target: '.1x', mode: 'floor' }],
    ['nearest-interior', 'image-set("four.png" 4x, "one.png" 1x, "two.png" 2x)', { target: '1.8x', mode: 'nearest' }],
    ['equal-source-order', 'image-set("first.png" 96dpi, "second.png" 1x, "third.png" 1dppx)'],
    ['large-exact-ceiling', 'image-set("low.png" 9007199254740992x, "high.png" 9007199254740994x)', { target: '9007199254740993x', mode: 'ceiling' }],
    ['large-exact-floor', 'image-set("high.png" 9007199254740994x, "low.png" 9007199254740992x)', { target: '9007199254740993x', mode: 'floor' }],
    ['decimal-exact-nearest', 'image-set("almost.png" 37.7952755905511811dpcm, "exact.png" 1x)', { target: '1x', mode: 'nearest' }],
    ['mixed-unit-equality', 'image-set("metric.png" 1dpcm, "dots.png" 2.54dpi, "normal.png" 96dpi)', { target: '1dpcm' }],
    ['metric-conversion', 'image-set("metric.png" 2.54dpcm, "dots.png" 96dpi)', { target: '.07x', mode: 'floor' }],
    ['scientific-conversion', 'image-set("dots.png" +.5e2DPI, "other.png" 1x)', { target: '.6x', mode: 'floor' }],
    ['trailing-decimal', 'image-set("dots.png" 12.dppx)', { target: '1E+3X' }],
    ['tiny-density', 'image-set("tiny.png" 1e-3x)', { target: '1e-3x' }],
    ['mantissa-at-boundary', 'image-set("tiny.png" 0.' + '0'.repeat(126) + '1x)'],
    ['mantissa-over-boundary', 'image-set("huge.png" ' + '1'.repeat(129) + 'x)'],
    ['leading-zero-limit', 'image-set("tiny.png" ' + '0'.repeat(128) + '1x)'],
    ['positive-exponent-boundary', 'image-set("huge.png" 1e1000x)'],
    ['negative-exponent-boundary', 'image-set("tiny.png" 1e-1000x)'],
    ['padded-exponent', 'image-set("huge.png" 1e' + '0'.repeat(64) + '1000x)'],
    ['exponent-over-boundary', 'image-set("huge.png" 1e1001x)'],
    ['negative-exponent-over', 'image-set("tiny.png" 1e-1001x)'],
    ['zero-after-limit', 'image-set("zero.png" 0e1001x)'],
    ['zero-density', 'image-set("zero.png" +0.00x)'],
    ['negative-density', 'image-set("negative.png" -1x)'],
    ['wrong-density-unit', 'image-set("wrong.png" 1px)'],
    ['split-density', 'image-set("wrong.png" 1 x)'],
    ['extra-density-suffix', 'image-set("wrong.png" 1x2)'],
    ['typed-filter', 'image-set("first.png" 1x type("image/png"), "second.avif" type("IMAGE/AVIF") 2x)', { types: ['IMAGE/AVIF'] }],
    ['hint-over-extension', 'image-set("first.png" type("image/avif"), "second.avif" type("image/png"))', { types: ['image/png'] }],
    ['empty-type-list', 'image-set("a.png" type("image/png"), "b.avif" 2x type("image/avif"))', { types: [] }],
    ['no-eligible-type', 'image-set("a.avif" type("image/avif"))', { types: ['image/png'] }],
    ['invalid-hint-wildcard', 'image-set("a.png" type("image/*"))'],
    ['invalid-hint-parameter', 'image-set("a.png" type("image/png;charset=utf-8"))'],
    ['unquoted-hint', 'image-set("a.png" type(image/png))'],
    ['duplicate-hint', 'image-set("a.png" type("image/png") type("image/png"))'],
    ['duplicate-density', 'image-set("a.png" 1x 2x)'],
    ['trailing-comma', 'image-set("a.png" 1x,)'],
    ['empty-candidate', 'image-set(,"a.png" 1x)'],
    ['missing-image', 'image-set(2x type("image/png"))'],
    ['gradient-image', 'image-set(linear-gradient(red,blue) 1x)'],
    ['nested-candidate', 'image-set(image-set("a.png" 1x) 2x)'],
    ['extra-component', 'image-set("a.png" 1x red)'],
    ['single-quote-copy', "image-set('a,b.png' 1x, 'other.png' 2x)"],
    ['bare-url-copy', 'image-set(url(a.png?x=y) 1x, url(b.png) 2x)'],
    ['quoted-url-copy', 'image-set(url( "a b.png" ) 1x)'],
    ['escaped-reference', String.raw`image-set("a\20 b.png" 1x, "c.png" 2x)`]
  ]) await resolve(label, value, options)

  for (let [label, policy] of [
    ['flag-null', null], ['flag-string', '2x'], ['flag-number', 1],
    ['flag-array', []], ['flag-function', () => {}],
    ['flag-instance', new (class Policy {})()],
    ['unknown-policy-key', { surprise: true }],
    ['null-target', { target: null }], ['numeric-target', { target: 2 }],
    ['spaced-target', { target: ' 1x' }], ['zero-target', { target: '0x' }],
    ['limited-target', { target: '1e1001x' }],
    ['null-types', { types: null }], ['string-types', { types: 'image/png' }],
    ['duplicate-types', { types: ['IMAGE/PNG', 'image/png'] }],
    ['spaced-types', { types: [' image/png'] }],
    ['wildcard-types', { types: ['image/*'] }],
    ['escaped-types', { types: [String.raw`image/p\6eg`] }],
    ['too-many-types', { types: Array.from({ length: 65 }, (_, i) => 'image/t' + i) }],
    ['invalid-mode', { mode: 'closest' }], ['null-mode', { mode: null }],
    ['invalid-error-mode', { onError: 'silent' }], ['null-error-mode', { onError: null }],
    ['undefined-fields', { target: undefined, types: undefined, mode: undefined, onError: undefined }],
    ['null-prototype-policy', Object.assign(Object.create(null), { target: '2x' })],
    ['maximum-types', { types: Array.from({ length: 64 }, (_, i) => 'image/t' + i) }],
    ['flag-true', true], ['flag-false', false], ['flag-undefined', undefined]
  ]) construct(label, policy)
  let ignoredKeys = { target: '1x', [Symbol('ignored')]: 1 }
  Object.defineProperty(ignoredKeys, 'hidden', { value: true })
  construct('nonenumerable-options', ignoredKeys)
  await resolve('resolver-boolean-true', 'image-set("a.png")', true)
  await resolve('resolver-boolean-false', 'image-set("a.png")', false)
  await resolve('resolver-null-policy', 'image-set("a.png")', null)
  await resolve('resolver-number-value', 1)
  await resolve('resolver-null-value', null)
  await resolve('resolver-object-value', {})

  let frozenTypes = Object.freeze(['IMAGE/AVIF', 'image/png'])
  let frozenPolicy = Object.freeze({ types: frozenTypes })
  construct('frozen-construction', frozenPolicy)
  await resolve('frozen-resolution', 'image-set("a.avif" type("image/avif"))', frozenPolicy)
  emit('frozen-input-after', { types: frozenTypes, policy: frozenPolicy })

  const basic = 'a{background-image:image-set("one.png" 1x,"two.png" 2x)}'
  await processCase('feature-absent', basic, undefined)
  await processCase('feature-disabled', basic, false)
  await processCase('feature-default', basic, true)
  await processCase('feature-target', basic, { target: '2x' })
  await processCase('nested-important-format', '@media screen {\n  a {\n    background: image-set("one.png" 1x, "two.png" 2x) center / cover no-repeat !important;\n  }\n}', { target: '2x' })
  await processCase('multiple-set-transaction', 'a{background:image-set("a.png" 1x,"b.png" 2x) left,image-set("c.png" 1x,"d.png" 2x) right}', { target: '2x' })
  const recovery = 'a{background-image:image-set("good.png" 1x);background:image-set("a.png" 1x),image-set(linear-gradient(red,blue) 2x);background-image:image-set("last.png" 1x)}b{background:image-set("next.png" 1x)}'
  await processCase('syntax-recovery-warn', recovery, {})
  await processCase('syntax-recovery-ignore', recovery, { onError: 'ignore' })
  await processCase('syntax-recovery-throw', recovery, { onError: 'throw' })
  await processCase('mime-transaction-recovery', 'a{background-image:image-set("ok.png" 1x type("image/png")),image-set("only.avif" 1x type("image/avif"));background:image-set("next.png" type("image/png"))}', { types: ['image/png'] })
  await processCase('add-disabled-malformed', recovery, { onError: 'throw' }, { add: false })
  await processCase('ordinary-prefix-integration', 'a{background-image:image-set("a.png" 1x,"b.png" 2x);display:flex}', { target: '2x' }, { overrideBrowserslist: ['Safari 8'], cascade: false })
  await processCase('serialized-replay', basic, { target: '2x' }, {}, true)
  await processCase('handwritten-fallback', 'a{background-image:url("two.png");/* retained */background-image:image-set("one.png" 1x,"two.png" 2x)}', { target: '2x' }, {}, true)
  await processCase('prototype-safe-url', 'a{background-image:image-set("__proto__" 1x);background:image-set("constructor" 1x)}', true, {}, true)

  try {
    let policy = { target: '2x', types: ['IMAGE/PNG'], mode: 'ceiling' }
    let options = { overrideBrowserslist: [], remove: false, imageSetFallback: policy }
    let original = autoprefixer(options)
    policy.target = '1x'
    policy.types[0] = 'image/avif'
    policy.mode = 'floor'
    options.imageSetFallback = false
    let css = 'a{background-image:image-set("one.png" 1x type("image/png"),"two.png" 2x type("image/png"),"other.avif" 3x type("image/avif"))}'
    let first = await postcss([original]).process(css, { from: undefined })
    let second = await postcss([original]).process(css, { from: undefined })
    emit('snapshot-and-repeat', { first: summary(first), second: summary(second), caller: policy })
  } catch (e) { emit('snapshot-and-repeat', caught(e)) }
  try {
    let result = await postcss([plugin({ target: '2x' }), plugin({ target: '2x' })]).process(basic, { from: undefined })
    emit('chained-identical-policies', summary(result))
  } catch (_) { emit('chained-identical-policies', { error: 'error' }) }
  try {
    let results = []
    for (let policy of [{ target: '1x' }, { target: '2x' }, { target: '1x' }]) results.push(summary(await run(basic, policy)))
    emit('independent-policy-cache', results)
  } catch (_) { emit('independent-policy-cache', { error: 'error' }) }
}
main().catch(() => emit('driver-exception', { error: 'error' }))
