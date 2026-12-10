import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'phases/07-transformers-deep-dive/12-kv-cache-flash-attention/code'))
from window_state import WindowKVCache, CacheStateError, CacheLimitError, MAX_POSITION
from window_codec import dumps_cache, loads_cache, restore_cache, CacheFormatError
from main import WindowDecoder


def error(exc):
    if isinstance(exc, CacheFormatError):
        return {'error': 'CacheFormatError', 'code': exc.code}
    for cls in (CacheStateError, CacheLimitError, ValueError, AttributeError):
        if isinstance(exc, cls):
            return {'error': cls.__name__}
    return {'error': 'error'}


def attempt(fn):
    try:
        return fn()
    except Exception as exc:
        return error(exc)


def normalize(x):
    if isinstance(x, float):
        return format(x, '.9g')
    if isinstance(x, (list, tuple)):
        return [normalize(v) for v in x]
    if isinstance(x, dict):
        return {k: normalize(v) for k, v in x.items()}
    return x


def run(label, fn):
    result = attempt(fn)
    print('OBS ' + label + ': ' + json.dumps(normalize(result), sort_keys=True, separators=(',', ':')))


def state(c):
    return {'dims': [c.key_dim, c.value_dim], 'window': c.window, 'sinks': c.sinks,
            'origin': c.start_position, 'cursor': c.next_position, 'revision': c.revision,
            'active': c.in_transaction, 'pending': c.pending_count, 'limit': c.draft_limit,
            'size': len(c), 'rows': c.rows()}


def fill(c, count, offset=0):
    return [c.append([i + j / 4 for j in range(c.key_dim)],
                     [-i + j / 2 for j in range(c.value_dim)])
            for i in range(offset, offset + count)]


def retention(window, sinks, origin):
    c = WindowKVCache(1, 2, window=window, sinks=sinks, start_position=origin)
    trail = [state(c)]
    for i in range(9):
        p = c.append([i], [i, -i])
        trail.append({'claimed': p, 'state': state(c)})
    return trail


run('overlap-to-gap', lambda: retention(3, 2, 17))
run('tail-only', lambda: retention(1, 0, 4))
run('wide-sink-band', lambda: retention(2, 6, 9))


def copies():
    c = WindowKVCache(2, 1, window=3)
    k, v = [1, 2], [3]
    c.append(k, v)
    old = c.rows()
    k[0], v[0] = 99, 88
    c.append((4, 5), (6,))
    return {'old': old, 'state': state(c), 'types': [type(old).__name__, type(old[0]).__name__,
            type(old[0][1]).__name__, type(old[0][1][0]).__name__]}


run('defensive-vectors', copies)


def transactions():
    c = WindowKVCache(1, 1, window=3, sinks=1, start_position=10)
    fill(c, 5)
    trace = [state(c)]
    c.begin(max_draft=8)
    fill(c, 8, 20)
    trace.append(state(c))
    trace.append(attempt(lambda: c.commit(9)))
    trace.append(state(c))
    c.commit(1)
    trace.append(state(c))
    trace.append(c.append([77], [88]))
    c.begin(max_draft=5)
    fill(c, 5, 30)
    trace.append(state(c))
    c.rollback()
    trace.append(state(c))
    c.begin(max_draft=0)
    trace.append(attempt(lambda: c.append([1], [1])))
    c.commit()
    trace.append(state(c))
    c.begin()
    fill(c, 2, 40)
    c.commit()
    trace.append(state(c))
    return trace


run('accepted-prefix-recovery', transactions)


def forks():
    c = WindowKVCache(1, 1, window=3, sinks=1)
    fill(c, 4)
    c.begin(max_draft=5)
    fill(c, 2, 4)
    a = c.fork(window=2)
    b = c.fork(include_pending=True, window=2)
    initial = [state(c), state(a), state(b)]
    a.append([71], [81])
    b.append([72], [82])
    c.append([73], [83])
    c.rollback()
    return {'initial': initial, 'later': [state(c), state(a), state(b)],
            'idle-pending-fork': state(c.fork(include_pending=True))}


run('narrow-forks-and-isolation', forks)


def checkpoints():
    c = WindowKVCache(1, 1, window=3, sinks=1)
    fill(c, 6)
    text = dumps_cache(c)
    peer = loads_cache(text)
    c.begin(max_draft=5)
    fill(c, 5, 6)
    base = dumps_cache(c)
    draft = dumps_cache(c, include_pending=True)
    loaded_base, loaded_draft = loads_cache(base), loads_cache(draft)
    return {'text': text, 'peer': state(peer), 'base': base, 'draft': draft,
            'loaded': [state(loaded_base), state(loaded_draft)], 'source': state(c)}


run('tail-boundary-checkpoints', checkpoints)


def state_errors():
    c = WindowKVCache(1, 1, window=2)
    trace = []
    for fn in [lambda: c.commit(True), lambda: c.commit(-1), lambda: c.commit(0), c.rollback,
               lambda: c.begin(max_draft=False), lambda: c.begin(max_draft=1),
               lambda: c.begin(max_draft=-1), c.begin,
               lambda: c.append([True], [1]), lambda: c.append([2], [3]),
               lambda: c.append([4], [5]), lambda: c.append([4], []),
               lambda: c.commit(2), lambda: c.commit(0), c.rollback]:
        trace.append([attempt(fn), state(c)])
    return trace


run('transaction-error-precedence', state_errors)


def vector_errors():
    c = WindowKVCache(1, 1, window=1)
    bad = [None, 'x', iter([1]), [], [1, 2], [True], ['1'], [float('nan')],
           [float('inf')], [-float('inf')], [1e101], [10**400]]
    results = []
    for v in bad:
        results.append(attempt(lambda v=v: c.append(v, [0])))
    results.append(attempt(lambda: c.append([0], [False])))
    results.append(c.append([1e100], [-1e100]))
    return {'results': results, 'state': state(c)}


run('vector-domain-boundaries', vector_errors)


def constructor_errors():
    cases = [dict(key_dim=True), dict(key_dim=0), dict(key_dim=4097), dict(key_dim=1.0),
             dict(value_dim=False), dict(value_dim=-2), dict(window=True), dict(window=0),
             dict(window=2.0), dict(sinks=-1), dict(sinks=True), dict(start_position=-1),
             dict(start_position=MAX_POSITION+1), dict(start_position=False)]
    out = []
    for patch in cases:
        args = dict(key_dim=1, value_dim=1, window=2)
        args.update(patch)
        out.append(attempt(lambda args=args: state(WindowKVCache(**args))))
    out.append(state(WindowKVCache(4096, 4096, window=MAX_POSITION+2, sinks=MAX_POSITION+2)))
    return out


run('constructor-domains', constructor_errors)


def fork_errors():
    c = WindowKVCache(1, 1, window=3)
    fill(c, 4)
    c.begin()
    fill(c, 2, 4)
    out = [attempt(lambda opts=opts: state(c.fork(**opts))) for opts in
           [{'window': 4}, {'window': 0}, {'window': True}, {'window': 2.0},
            {'include_pending': 1}, {'include_pending': None}]]
    out.extend([attempt(lambda: dumps_cache(c, include_pending=1)),
                attempt(lambda: dumps_cache(None)), state(c)])
    return out


run('fork-and-export-domains', fork_errors)


def position_end():
    c = WindowKVCache(1, 1, window=2, start_position=MAX_POSITION-1)
    d = WindowDecoder(c)
    trace = [d.step([1], [2], [3]), state(c)]
    trace.append(attempt(lambda: d.decode([[1], [1]], [[2], [2]], [[3], [3]])))
    trace.append(state(c))
    trace.append(d.step([1], [4], [5]))
    trace.extend([attempt(lambda: c.append([0], [0])),
                  attempt(lambda: c.append([True], [0])), d.decode([], [], []), state(c)])
    text = dumps_cache(c)
    trace.extend([text, state(loads_cache(text))])
    return trace


run('absolute-position-exhaustion', position_end)


def readonly():
    c = WindowKVCache(1, 1, window=2)
    d = WindowDecoder(c)
    errors = [attempt(lambda name=name: setattr(c, name, 99)) for name in
              ['key_dim', 'value_dim', 'window', 'sinks', 'start_position', 'next_position',
               'revision', 'in_transaction', 'pending_count', 'draft_limit']]
    errors += [attempt(lambda name=name: setattr(d, name, None)) for name in ['cache', 'tile', 'rope_base']]
    return {'errors': errors, 'state': state(c), 'options': [d.cache is c, d.tile, d.rope_base]}


run('readonly-surface', readonly)

# Build malformed checkpoints from a public serialization, never from implementation internals.
c = WindowKVCache(1, 1, window=2, sinks=1, start_position=3)
fill(c, 5)
VALID = dumps_cache(c)


def changed(**kwargs):
    payload = json.loads(VALID)
    payload.update(kwargs)
    return json.dumps(payload)


def changed_rows(transform):
    payload = json.loads(VALID)
    transform(payload['rows'])
    return json.dumps(payload)


bad_texts = [
    ('nontext-checkpoint', b'{}'),
    ('broken-json', '{'),
    ('duplicate-root-member', VALID[:-1] + ',"window":2}'),
    ('duplicate-row-member', VALID.replace('"position":3', '"position":3,"position":3')),
    ('nonstandard-number', VALID.replace('"key":[0.0]', '"key":[NaN]')),
    ('nonobject-root', '[]'),
    ('wrong-format', changed(format='other')),
    ('boolean-version', changed(version=True)),
    ('future-version', changed(version=2)),
    ('extra-member', changed(extra=1)),
    ('boolean-window', changed(window=True)),
    ('oversize-window', changed(window=MAX_POSITION+1)),
    ('negative-sinks', changed(sinks=-1)),
    ('oversize-cursor', changed(next_position=MAX_POSITION+2)),
    ('backwards-cursor', changed(next_position=2)),
    ('nonarray-rows', changed(rows={})),
    ('missing-tail-row', changed_rows(lambda rows: rows.pop(1))),
    ('reversed-rows', changed_rows(lambda rows: rows.reverse())),
    ('duplicate-position', changed_rows(lambda rows: rows.__setitem__(1, dict(rows[0])))),
    ('outside-resident-set', changed_rows(lambda rows: rows[1].update(position=4))),
    ('extra-row-member', changed_rows(lambda rows: rows[0].update(extra=1))),
    ('wrong-vector-width', changed_rows(lambda rows: rows[0].update(key=[]))),
    ('boolean-vector-item', changed_rows(lambda rows: rows[0].update(value=[True]))),
    ('huge-vector-item', changed_rows(lambda rows: rows[0].update(value=[1e101]))),
    ('overflow-json-number', VALID.replace('"key":[0.0]', '"key":[1e999]')),
]
for label, text in bad_texts:
    run(label, lambda text=text: state(loads_cache(text)))


def integer_checkpoint():
    payload = json.loads(VALID)
    for row in payload['rows']:
        row['key'] = [int(x) for x in row['key']]
        row['value'] = [int(x) for x in row['value']]
    loaded = loads_cache(json.dumps(payload, indent=2))
    a, b = loaded.fork(), loads_cache(dumps_cache(loaded))
    a.append([7], [8])
    return {'canonical': dumps_cache(loaded), 'source': state(loaded), 'fork': state(a), 'peer': state(b)}


run('integer-normalization', integer_checkpoint)


def restores():
    target = WindowKVCache(1, 1, window=8, start_position=22)
    fill(target, 2, 50)
    alias = target
    d = WindowDecoder(target, tile=None, rope_base=32)
    out = [d.attend([1])]
    wrong = dumps_cache(WindowKVCache(2, 1, window=1))
    target.begin()
    for text in ['{', wrong, VALID]:
        out.extend([attempt(lambda text=text: restore_cache(target, text)), state(target)])
    target.rollback()
    out.extend([attempt(lambda: restore_cache(target, wrong)), state(target)])
    out.append(restore_cache(target, VALID))
    out.extend([state(alias), d.attend([1]), [d.cache is target, d.tile, d.rope_base]])
    out.append(restore_cache(target, VALID))
    out.append(state(target))
    out.append(attempt(lambda: restore_cache(None, '{')))
    return out


run('atomic-same-object-restore', restores)


def stale_rotation():
    c = WindowKVCache(2, 1, window=2)
    c.append([1, 0], [10])
    c.append([0, 1], [20])
    d = WindowDecoder(c, rope_base=10000)
    before = d.attend([1, 0])
    payload = json.loads(dumps_cache(c))
    payload['rows'][0]['key'], payload['rows'][1]['key'] = payload['rows'][1]['key'], payload['rows'][0]['key']
    restore_cache(c, json.dumps(payload))
    return {'before': before, 'after': d.attend([1, 0]),
            'fresh': WindowDecoder(c, rope_base=10000).attend([1, 0]), 'state': state(c), 'text': dumps_cache(c)}


run('same-cursor-key-replacement', stale_rotation)

Q = [[(i % 3 - 1) * .7, .2 * i - .5, .3] for i in range(12)]
K = [[.4 - i * .15, (i % 4 - 2) * .6, .1 * i] for i in range(12)]
V = [[i - 3, (i % 3) * 2 - 1] for i in range(12)]


def decoding(tile, rope):
    c = WindowKVCache(3, 2, window=3, sinks=2, start_position=19)
    d = WindowDecoder(c, tile=tile, rope_base=rope)
    empty = d.attend([0, 0, 0])
    out, ops = d.decode(Q, K, V)
    a = d.attend([.2, -.4, .7])
    a[0] = 999
    return {'empty': empty, 'outputs': out, 'ops': ops, 'attend': d.attend([.2, -.4, .7]),
            'state': state(c), 'raw-text': dumps_cache(c)}


for label, tile, rope in [('full-unrotated', None, None), ('single-row-tiles', 1, None),
                           ('uneven-tiles', 2, None), ('oversize-tiles', 30, None),
                           ('odd-rotated-full', None, 37), ('odd-rotated-tiles', 2, 37)]:
    run(label, lambda tile=tile, rope=rope: decoding(tile, rope))


def resumed():
    c = WindowKVCache(3, 2, window=3, sinks=2, start_position=19)
    d = WindowDecoder(c, tile=2, rope_base=37)
    first, ops = d.decode(Q[:5], K[:5], V[:5])
    text = dumps_cache(c)
    peer = loads_cache(text)
    pd = WindowDecoder(peer, tile=2, rope_base=37)
    second, more = pd.decode(Q[5:9], K[5:9], V[5:9])
    tail, last = pd.decode(Q[9:], K[9:], V[9:])
    original_tail, original_ops = d.decode(Q[5:], K[5:], V[5:])
    return {'outputs': first + second + tail, 'ops': ops + more + last,
            'original-tail': original_tail, 'original-ops': original_ops,
            'original': state(c), 'resumed': state(peer), 'text': dumps_cache(peer)}


run('chunked-checkpoint-resumption', resumed)


def speculative_decoding():
    c = WindowKVCache(3, 2, window=3, sinks=1, start_position=6)
    a = WindowDecoder(c, tile=2, rope_base=53)
    b = WindowDecoder(c, tile=None, rope_base=101)
    a.decode(Q[:4], K[:4], V[:4])
    out = [a.attend(Q[4]), b.attend(Q[4])]
    c.begin(max_draft=8)
    out.append(a.decode(Q[4:11], K[4:11], V[4:11]))
    out.extend([a.attend(Q[4]), b.attend(Q[4]), state(c)])
    c.commit(1)
    out.extend([a.attend(Q[4]), b.attend(Q[4]), state(c)])
    c.begin()
    a.step(Q[5], K[8], V[8])
    out.append(a.attend(Q[6]))
    c.rollback()
    out.append(a.step(Q[5], K[5], V[5]))
    out.extend([a.attend(Q[6]), b.attend(Q[6]), state(c)])
    return out


run('shared-speculative-attention', speculative_decoding)


def decoder_errors():
    c = WindowKVCache(2, 1, window=2)
    result = []
    for tile in [0, -1, True, False, 2.0, '4', [4]]:
        result.append(attempt(lambda tile=tile: WindowDecoder(c, tile=tile)))
    for base in [0, 1, 1.0, -10000., True, '10000', float('nan'), float('inf'), 1e101, 10**400, [10000.]]:
        result.append(attempt(lambda base=base: WindowDecoder(c, rope_base=base)))
    result.append(attempt(lambda: WindowDecoder(None)))
    d = WindowDecoder(c)
    result.append(attempt(lambda: d.attend([True, 1])))
    result.append(d.attend((1, 2)))
    result.append(attempt(lambda: d.step([1], [1, 2], [3])))
    result.append(attempt(lambda: d.step([1, 2], [1], [3])))
    result.append(attempt(lambda: d.step([1, 2], [1, 2], [3, 4])))
    result.append(state(c))
    return result


run('decoder-option-and-step-domains', decoder_errors)


def batch_atomicity():
    c = WindowKVCache(1, 1, window=2)
    d = WindowDecoder(c)
    d.step([1], [2], [3])
    trace = []
    cases = [(iter([[1]]), [[1]], [[1]]), ([[1]], [], [[1]]),
             ([[1], [True]], [[2], [3]], [[4], [5]]),
             ([[1], [2]], [[2], []], [[4], [5]]),
             ([[1], [2]], [[2], [3]], [[4], [float('nan')]])]
    for args in cases:
        trace.extend([attempt(lambda args=args: d.decode(*args)), state(c)])
    c.begin(max_draft=2)
    d.step([1], [1], [1])
    trace.extend([attempt(lambda: d.decode([[1], [1]], [[2], [2]], [[3], [3]])), state(c)])
    trace.extend([attempt(lambda: d.decode([[1], [1]], [[2], [2]], [[3], [True]])), state(c)])
    trace.extend([d.decode((), (), ()), state(c)])
    trace.append(d.decode(([1],), ([2],), ([3],)))
    trace.extend([attempt(lambda: d.step([1], [1], [1])), state(c)])
    c.rollback()
    trace.append(state(c))
    return trace


run('batch-preflight-and-empty-drafts', batch_atomicity)
