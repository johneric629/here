'use strict';
const fs = require('fs');
const path = require('path');
const babel = require('@babel/core');
const root = path.resolve(__dirname, '..');
const cache = new Map();
// In-memory TypeScript loading, with the SDK's documented .js -> .ts resolution.
function load(file) {
  file = path.resolve(file);
  if (cache.has(file)) return cache.get(file).exports;
  const mod = { exports: {} }; cache.set(file, mod);
  const code = babel.transformSync(fs.readFileSync(file, 'utf8'), {
    filename: file, babelrc: false, configFile: false,
    plugins: [require('@babel/plugin-transform-typescript'), require('@babel/plugin-transform-modules-commonjs')]
  }).code;
  function localRequire(name) {
    if (!name.startsWith('.')) return require(name);
    let target = path.resolve(path.dirname(file), name);
    if (target.endsWith('.js') && fs.existsSync(target.slice(0, -3) + '.ts')) target = target.slice(0, -3) + '.ts';
    return target.endsWith('.ts') ? load(target) : require(target);
  }
  new Function('require', 'module', 'exports', code)(localRequire, mod, mod.exports);
  return mod.exports;
}
const core = load(path.join(root, 'ts/lib/pose-journal.ts'));
const views = load(path.join(root, 'ts/lib/pose-journal-view.ts'));
const codecs = load(path.join(root, 'ts/lib/pose-journal-codec.ts'));
const { PoseJournal, PoseJournalError } = core;
const { PoseJournalView, capturePoseJournal } = views;
const { encodePoseJournal, decodePoseJournal, exportPoseMove } = codecs;
function normalized(v) {
  if (v === undefined) return '<undefined>';
  if (Array.isArray(v)) return v.map(normalized);
  if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).sort().map(k => [k, normalized(v[k])]));
  return v;
}
function errorValue(e) {
  if (e instanceof PoseJournalError) return { error: e.code, name: e.name, message: e.message, channels: e.channels };
  return { error: 'error' };
}
function result(f) { try { return f(); } catch (e) { return errorValue(e); } }
function obs(label, f) { console.log('OBS ' + label + ': ' + JSON.stringify(normalized(result(f)))); }
const head = n => Array.from({ length: 16 }, (_, i) => n + i / 4);
const pose = n => ({ head: head(n), antennas: [n + 0.125, -n - 0.25], body_yaw: n - 0.5 });
function seeded(at = 0, n = 1, options) { const j = new PoseJournal(options); j.append(at, pose(n)); return j; }
function sample(j, at, opts) { return new PoseJournalView(j).sample(at, opts); }
function move(j, opts) { return exportPoseMove(j, opts); }
const baseClip = { startMs: 0, endMs: 40, stepMs: 20 };

obs('published-limits', () => ({ channels: core.POSE_CHANNELS, frames: core.DEFAULT_MAX_FRAMES, max: core.MAX_MAX_FRAMES, age: views.DEFAULT_MAX_AGE_MS, samples: codecs.MAX_EXPORT_SAMPLES, step: codecs.DEFAULT_EXPORT_STEP_MS, description: codecs.DEFAULT_EXPORT_DESCRIPTION }));
obs('empty-checkpoint', () => { const j = new PoseJournal({ maxFrames: undefined }); return { size: j.size, snapshot: j.snapshot(), decoded: decodePoseJournal(encodePoseJournal(j)).snapshot() }; });
obs('constructor-domains', () => [null, [], { maxFrames: 0 }, { maxFrames: 10001 }, { maxFrames: 1.5 }, { maxFrames: '2' }, { maxFrames: NaN }, { maxFrame: 2 }, { [Symbol('x')]: 1 }, new (class {})()].map(x => result(() => new PoseJournal(x).snapshot())));
obs('data-object-options', () => { const opts = Object.assign(Object.create(null), { maxFrames: 2 }); const j = new PoseJournal(opts); const p = Object.assign(Object.create(null), { antennas: [0, -0], body_yaw: -0, head: head(0) }); j.append(-0, p, { reset: undefined }); const s = j.snapshot(); return { snapshot: s, negativeZeros: [s.frames[0].atMs, s.frames[0].patch.body_yaw, s.frames[0].patch.antennas[1]].map(x => Object.is(x, -0)) }; });
obs('append-ownership', () => { const j = new PoseJournal(); const p = pose(2); j.append(100, p); p.head[0] = 900; p.antennas[0] = 901; p.body_yaw = 902; const snap = j.snapshot(); snap.frames[0].patch.head[1] = 903; snap.frames[0].patch.antennas[1] = 904; snap.frames.push({}); return { pose: sample(j, 100), snapshot: j.snapshot() }; });
obs('transaction-precedence', () => { const j = seeded(10, 1, { maxFrames: 1 }); const outcomes = [
  result(() => j.append(9, { head: [1] })),
  result(() => j.append(9, {})),
  result(() => j.append(11, {})),
  result(() => j.append(10, { antennas: null })),
  result(() => j.append(10, { body_yaw: undefined })),
  result(() => j.append(10, { body_yaw: 8 }, { reset: false }))
]; return { outcomes, snapshot: j.snapshot() }; });
obs('invalid-appends-atomic', () => { const j = seeded(5); const sparse = new Array(16); sparse[0] = 1; const attempts = [
  () => j.append(-1, {}), () => j.append(5.5, {}), () => j.append(Infinity, {}), () => j.append('5', {}), () => j.append(5n, {}),
  () => j.append(6, null), () => j.append(6, []), () => j.append(6, { yaw: 1 }), () => j.append(6, { [Symbol('x')]: 1 }),
  () => j.append(6, { head: sparse }), () => j.append(6, { head: head(1).slice(1) }), () => j.append(6, { antennas: [1, Infinity] }),
  () => j.append(6, { body_yaw: NaN }), () => j.append(6, { body_yaw: '1' }), () => j.append(6, {}, { reset: 1 }),
  () => j.append(6, {}, { reset: true, extra: 1 }), () => j.append(6, {}, null)
]; return { outcomes: attempts.map(f => result(f)), snapshot: j.snapshot() }; });
obs('sticky-corrections', () => { const j = new PoseJournal({ maxFrames: 2 }); const revs = []; revs.push(j.append(10, { head: head(1), antennas: null }, { reset: true })); revs.push(j.append(10, { body_yaw: 2 }, { reset: false })); revs.push(j.append(10, {})); revs.push(j.append(20, {})); return { revs, snapshot: j.snapshot() }; });
obs('cached-repair', () => { const j = new PoseJournal({ maxFrames: 1 }); j.append(100, { head: head(3) }); const v = new PoseJournalView(j); const first = result(() => v.sample(100)); const revision = j.append(100, { antennas: [0.2, -0.4], body_yaw: 0.8 }); const repaired = v.sample(100); j.append(100, { head: null }); return { sameJournal: v.journal === j, first, revision, repaired, invalidated: result(() => v.sample(100)), snapshot: j.snapshot() }; });
obs('partial-zero-order-hold', () => { const j = seeded(10); j.append(60, { body_yaw: 7 }); j.append(90, { antennas: [3, -4] }); const v = new PoseJournalView(j); return [90, 30, 60, 59, 10].map(t => ({ t, pose: v.sample(t) })); });
obs('sample-ownership', () => { const j = seeded(); const v = new PoseJournalView(j); const a = v.sample(0), b = v.sample(0); a.head[0] = 777; a.antennas[0] = 778; j.append(0, pose(9)); return { mutated: a, held: b, current: v.sample(0), size: j.size, revision: j.revision }; });
obs('sampling-priorities', () => { const empty = new PoseJournal(); const j = new PoseJournal(); j.append(10, { body_yaw: 1 }); return [result(() => sample(empty, -1)), result(() => sample(empty, 0)), result(() => sample(j, 0)), result(() => sample(j, 1000)), result(() => sample(j, 10, { maxAge: 2 }))]; });
obs('freshness-per-channel', () => { const j = seeded(); j.append(100, { antennas: [1, 2] }); j.append(250, { body_yaw: 4 }); return [250, 251, 350, 351, 501].map(t => ({ t, value: result(() => sample(j, t)) })); });
obs('empty-patch-does-not-refresh', () => { const j = seeded(); j.append(300, {}); return { outcome: result(() => sample(j, 300)), snapshot: j.snapshot() }; });
obs('reset-and-null-sampling', () => { const j = seeded(); j.append(50, { head: null, body_yaw: null }); const v = new PoseJournalView(j); const a = result(() => v.sample(500)); j.append(60, { antennas: [2, 3] }, { reset: true }); const b = result(() => v.sample(60)); j.append(60, { head: head(5), body_yaw: 2 }); const c = v.sample(60, { maxAgeMs: 0 }); return { a, b, c, older: v.sample(0), snapshot: j.snapshot() }; });
obs('sample-option-domains', () => { const j = seeded(); const v = new PoseJournalView(j); return [null, [], { maxAgeMs: -1 }, { maxAgeMs: 0.5 }, { maxAgeMs: Infinity }, { maxAgeMs: '3' }, { [Symbol('x')]: 1 }, { maxAgeMs: undefined }, Object.create(null)].map(o => result(() => v.sample(0, o))); });
obs('instance-requirements', () => [result(() => new PoseJournalView({})), result(() => encodePoseJournal({ snapshot: () => ({}) })), result(() => decodePoseJournal({})), result(() => move({}, baseClip))]);

obs('resume-at-capacity', () => { const j = new PoseJournal({ maxFrames: 2 }); j.append(0, { head: head(1) }, { reset: true }); j.append(0, { antennas: null, body_yaw: 0.5 }); j.append(10, { antennas: [2, -2] }); const text = encodePoseJournal(j); const r = decodePoseJournal(text); const revisions = [j.append(10, { body_yaw: 9 }), r.append(10, { body_yaw: 9 })]; return { checkpoint: JSON.parse(text), revisions, live: j.snapshot(), resumed: r.snapshot(), pose: sample(r, 10), older: result(() => r.append(9, {})), full: result(() => r.append(11, {})) }; });
obs('restoration-ownership', () => { const j = seeded(); const s = j.snapshot(); const r = PoseJournal.fromSnapshot(s); s.frames[0].patch.head[0] = 600; s.frames[0].reset = true; s.revision = 45; const text = encodePoseJournal(r); r.append(0, { body_yaw: 30 }); return { source: j.snapshot(), restored: r.snapshot(), frozenText: JSON.parse(text), replay: decodePoseJournal(text).snapshot() }; });
obs('revision-exhaustion', () => { const s = seeded(10).snapshot(); s.revision = Number.MAX_SAFE_INTEGER - 1; const j = PoseJournal.fromSnapshot(s); const r = j.append(10, {}); return { r, invalid: result(() => j.append(0, { antennas: [1] })), order: result(() => j.append(0, {})), equal: result(() => j.append(10, {})), later: result(() => j.append(11, {})), snapshot: j.snapshot() }; });
obs('checkpoint-json-domain', () => ['', '{', '{"format":"reachy-pose-journal",}', 'null', '[]', '42', '"x"'].map(t => result(() => decodePoseJournal(t))));
obs('checkpoint-schema-domain', () => { const mutations = [
  s => { s.extra = 1; }, s => { delete s.version; }, s => { s.format = 'move'; }, s => { s.version = 2; },
  s => { s.maxFrames = 0; }, s => { s.maxFrames = 1.5; }, s => { s.revision = 0; }, s => { s.revision = -1; },
  s => { s.frames = {}; }, s => { s.frames.push(s.frames[0]); }, s => { s.frames[0].extra = true; },
  s => { delete s.frames[0].reset; }, s => { s.frames[0].reset = 1; }, s => { s.frames[0].atMs = -1; },
  s => { s.frames[0].patch.body_yaw = undefined; }, s => { s.frames[0].patch.head = new Array(16); },
  s => { s.frames[0].patch.extra = 0; }, s => { s[Symbol('x')] = 1; }, s => { s.frames[0].patch.antennas = [NaN, 0]; },
  s => { s.frames = []; }, s => { s.maxFrames = 1; s.frames.push({ atMs: 20, reset: false, patch: {} }); s.revision = 2; }
]; return mutations.map(m => { const s = seeded(10).snapshot(); m(s); return result(() => PoseJournal.fromSnapshot(s).snapshot()); }); });
obs('duplicate-json-properties', () => { const text = '{"format":"ignored","format":"reachy-pose-journal","version":0,"version":1,"maxFrames":2,"revision":3,"frames":[{"atMs":7,"reset":false,"patch":{"body_yaw":null,"body_yaw":2}}]}'; const j = decodePoseJournal(text); const r = j.append(7, { head: head(1), antennas: [2, 3] }); return { r, snapshot: j.snapshot(), pose: sample(j, 7) }; });

obs('on-grid-final-pose', () => { const j = seeded(); j.append(40, pose(4)); return JSON.parse(JSON.stringify(move(j, baseClip))); });
obs('off-grid-and-relative-time', () => { const j = seeded(100, 2); j.append(106, { body_yaw: 8 }); return move(j, { startMs: 100, endMs: 107, stepMs: 3, description: 'clip\nwith spaces' }); });
obs('short-span-defaults', () => { const j = seeded(100); return { short: move(j, { startMs: 100, endMs: 101, stepMs: 60000, description: '' }), defaults: move(j, { startMs: 100, endMs: 140, stepMs: undefined, maxAgeMs: undefined, description: undefined }) }; });
obs('large-logical-clock', () => { const at = Number.MAX_SAFE_INTEGER - 10; const j = seeded(at); j.append(at + 7, { body_yaw: 20 }); return move(j, { startMs: at, endMs: at + 10, stepMs: 4 }); });
obs('move-ownership', () => { const j = seeded(); const m = move(j, baseClip); const held = JSON.parse(JSON.stringify(m)); m.set_target_data[0].head[0][0] = 999; m.set_target_data[0].head[1][0] = 998; m.set_target_data[0].antennas[0] = 997; m.time[0] = 10; const afterMutation = j.snapshot(); j.append(0, pose(6)); return { m, held, afterMutation, current: sample(j, 0), targetKeys: Object.keys(m.set_target_data[0]).sort(), moveKeys: Object.keys(m).sort() }; });
obs('export-input-precedence', () => { const j = new PoseJournal(); const options = [null, {}, { startMs: 0, endMs: 0 }, { startMs: 2, endMs: 1 }, { startMs: -1, endMs: 2 }, { startMs: 0, endMs: 1.5 }, { ...baseClip, stepMs: 0 }, { ...baseClip, stepMs: 60001 }, { ...baseClip, stepMs: 1.5 }, { ...baseClip, maxAgeMs: -1 }, { ...baseClip, description: 3 }, { ...baseClip, extra: 1 }, { ...baseClip, [Symbol('x')]: 1 }, { startMs: 0, endMs: 20000, stepMs: 1, description: null }]; return options.map(o => result(() => move(j, o))); });
obs('export-capacity-precedence', () => { const j = new PoseJournal(); const b = new PoseJournal(); b.append(1, {}, { reset: true }); return [result(() => move(j, { startMs: 0, endMs: 10000, stepMs: 1 })), result(() => move(b, { startMs: 0, endMs: 19999, stepMs: 2 })), result(() => move(j, baseClip))]; });
obs('export-capacity-boundary', () => { const j = seeded(); const m = move(j, { startMs: 0, endMs: 9999, stepMs: 1, maxAgeMs: 9999 }); return { count: m.time.length, first: m.time[0], last: m.time.at(-1), lastTarget: m.set_target_data.at(-1), snapshot: j.snapshot() }; });
obs('barrier-between-grid-points', () => { const j = seeded(); j.append(7, {}, { reset: true }); return { across: result(() => move(j, { startMs: 0, endMs: 10, stepMs: 10 })), endpoint: result(() => move(j, { startMs: 0, endMs: 7, stepMs: 10 })), preceding: move(j, { startMs: 0, endMs: 6, stepMs: 10 }), baseline: result(() => move(j, { startMs: 7, endMs: 8 })) }; });
obs('barrier-before-sampling-errors', () => { const j = new PoseJournal(); j.append(10, { body_yaw: 1 }); j.append(20, pose(5), { reset: true }); return { beforeStart: result(() => move(j, { startMs: 0, endMs: 20 })), missing: result(() => move(j, { startMs: 10, endMs: 30 })), baseline: move(j, { startMs: 20, endMs: 30 }) }; });
obs('export-sampling-errors', () => { const j = seeded(10); j.append(30, { antennas: null }); return { before: result(() => move(j, { startMs: 0, endMs: 20 })), missing: result(() => move(j, { startMs: 10, endMs: 40, stepMs: 20 })), stale: result(() => move(seeded(), { startMs: 0, endMs: 251, stepMs: 250 })), firstError: result(() => move(j, { startMs: 10, endMs: 40, stepMs: 10, maxAgeMs: 5 })), snapshot: j.snapshot() }; });
obs('move-is-not-checkpoint', () => decodePoseJournal(JSON.stringify(move(seeded(), baseClip))));

function source(onSubscribe) {
  const listeners = new Map();
  const s = {
    subscriptions: 0, unsubscriptions: 0,
    addEventListener(type, fn) { if (!listeners.has(type)) listeners.set(type, new Set()); listeners.get(type).add(fn); },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    subscribePose() { s.subscriptions++; if (onSubscribe) onSubscribe(s); return false; },
    unsubscribePose() { s.unsubscriptions++; return false; },
    emit(type, detail) { for (const fn of [...(listeners.get(type) || [])]) { const ev = { type, detail }; typeof fn === 'function' ? fn(ev) : fn.handleEvent(ev); } },
    active() { return [...listeners].filter(([, set]) => set.size).map(([type, set]) => [type, set.size]).sort((a, b) => a[0].localeCompare(b[0])); }
  };
  Object.defineProperty(s, 'robotState', { get() { throw new Error('unused'); } });
  return s;
}
obs('capture-listeners-before-subscribe', () => { let external = 0; const s = source(x => x.emit('state', { ...pose(3), motor_mode: 'ignored', imu: { bad: Infinity } })); s.addEventListener('state', () => external++); const j = new PoseJournal(); const c = capturePoseJournal(s, { journal: j, now: () => 10 }); const during = { snapshot: j.snapshot(), error: c.lastError, sameJournal: c.journal === j, active: s.active() }; c.stop(); c.stop(); s.emit('state', pose(7)); return { during, after: j.snapshot(), external, subscriptions: s.subscriptions, unsubscriptions: s.unsubscriptions, active: s.active() }; });
obs('capture-partials-and-ignored-detail', () => { const s = source(); let t = 0, reads = 0; const c = capturePoseJournal(s, { now: () => { reads++; return t; } }); s.emit('state', pose(1)); t = 20; const before = reads; s.emit('state', { motor_mode: 'x', imu: null, head: undefined }); const ignoredReads = reads - before; s.emit('state', { body_yaw: 8, doa: [Infinity], face_target: {} }); t = 30; s.emit('state', { antennas: null }); const out = { ignoredReads, snapshot: c.journal.snapshot(), pose: sample(c.journal, 20), missing: result(() => sample(c.journal, 30)), error: c.lastError }; c.stop(); return out; });
obs('capture-lifecycle-collapse', () => { const s = source(); let t = 0, reads = 0; const c = capturePoseJournal(s, { now: () => { reads++; return t; } }); s.emit('state', pose(1)); const outcomes = []; for (const type of ['streaming', 'sessionReconnecting', 'sessionStopped', 'disconnected']) { const before = reads, rev = c.journal.revision; s.emit(type); s.emit(type); outcomes.push({ type, reads: reads - before, revisionDelta: c.journal.revision - rev }); t += 10; s.emit('state', { body_yaw: t }); outcomes.push({ pose: result(() => sample(c.journal, t)), error: c.lastError }); } const snapshot = c.journal.snapshot(); c.stop(); return { outcomes, snapshot }; });
obs('capture-failure-recovery', () => { const s = source(); let t = 10, broken = false; const j = new PoseJournal({ maxFrames: 2 }); const c = capturePoseJournal(s, { journal: j, now: () => { if (broken) throw new Error('clock'); return t; } }); const records = []; const record = () => records.push({ error: c.lastError ? errorValue(c.lastError) : null, snapshot: j.snapshot() }); s.emit('state', pose(1)); s.emit('state', []); record(); s.emit('streaming'); s.emit('state', { motor_mode: 'ignored' }); record(); broken = true; s.emit('state', { body_yaw: 3 }); record(); broken = false; t = 9; s.emit('state', { body_yaw: 4 }); record(); t = 20; s.emit('state', { head: [1] }); record(); s.emit('state', { antennas: [2, 3] }); record(); s.emit('state', { head: head(5), body_yaw: 6 }); record(); t = 30; s.emit('state', pose(8)); record(); t = 20; s.emit('state', { body_yaw: 9 }); record(); const finalPose = sample(j, 20); c.stop(); return { records, finalPose }; });
obs('capture-runtime-clock-domain', () => { const s = source(); let t = 0; const c = capturePoseJournal(s, { now: () => t }); const out = []; for (const value of [NaN, Infinity, -1, 0.5, '5', 5n, 10]) { t = value; s.emit('state', pose(1)); out.push({ error: c.lastError ? errorValue(c.lastError) : null, size: c.journal.size, revision: c.journal.revision }); } c.stop(); return out; });
obs('capture-setup-validation', () => { const out = []; for (const options of [null, [], { journal: {} }, { now: 3 }, { extra: 1 }, { [Symbol('x')]: 1 }]) { const s = source(); const value = result(() => { const c = capturePoseJournal(s, options); c.stop(); return c.journal.snapshot(); }); out.push({ value, active: s.active(), subscriptions: s.subscriptions, unsubscriptions: s.unsubscriptions }); } out.push(result(() => capturePoseJournal(null))); out.push(result(() => capturePoseJournal({ addEventListener() {}, removeEventListener() {}, subscribePose() {} }))); return out; });
