import sys
import types
import json
import copy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Use the offline package bootstrap from the runner conventions.  Only
# documented public modules are imported below.
n = types.ModuleType('nltk')
n.__path__ = [str(ROOT / 'nltk')]
sys.modules['nltk'] = n
s = types.ModuleType('nltk.stem')
s.__path__ = [str(ROOT / 'nltk' / 'stem')]
sys.modules['nltk.stem'] = s
n.stem = s
from nltk.stem.routing import StemError, StemRouter
from nltk.stem.ledger import StemLedger
from nltk.stem.stream import StemStream
from nltk.stem.api import StemmerI


def attempt(fn):
    try:
        return fn()
    except StemError as e:
        return {'error': e.code}
    except TypeError:
        return {'error': 'TypeError'}
    except Exception:
        return {'error': 'error'}


def obs(label, fn):
    value = attempt(fn)
    print('OBS ' + label + ': ' + json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False))


def router():
    return StemRouter({'en': {'algorithm': 'porter'}, 'de': {'algorithm': 'cistem', 'casefold': True}}, default='en')


def ledger(window=4):
    return StemLedger(router(), replay_window=window)


def stream(limit=256):
    return StemStream(ledger(), max_line_bytes=limit)


def wire(record):
    return json.dumps(record, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def framing(st):
    return {k: v for k, v in st.snapshot().items() if k != 'ledger'}


def error_object():
    e = StemError('custom', 'a\nb')
    return [isinstance(e, ValueError), e.code, e.message, str(e)]

obs('error-properties', error_object)
obs('error-code-type', lambda: StemError(3, 'x'))
obs('error-message-type', lambda: StemError('input', None))
obs('stemmer-interface', lambda: isinstance(router(), StemmerI))


def alias_routes():
    return StemRouter({'EN': {'algorithm': 'porter'}, 'EN_US': {'algorithm': 'regexp', 'options': {'pattern': 's$'}}}, aliases={'EN_GB': 'EN_US', 'en-au': 'en-gb'}, default='en-au')

obs('intermediate-alias', lambda: alias_routes().analyze('skies', 'EN_GB-x'))
obs('alias-chain-default', lambda: [alias_routes().analyze('skies'), alias_routes().resolve('EN_AU-x-y'), alias_routes().resolve('en-us-x'), alias_routes().resolve('en-zz')])
obs('explicit-miss-no-default', lambda: alias_routes().analyze('running', 'fr'))
obs('null-without-default', lambda: StemRouter({'en': {'algorithm': 'porter'}}).resolve())
obs('identity-untransformed', lambda: StemRouter({'en': {'algorithm': 'porter', 'casefold': True}}, unknown='identity').analyze('Ａ\u0301BC', 'FR_ca'))
obs('identity-null', lambda: StemRouter({'en': {'algorithm': 'porter'}}, unknown='identity').analyze('Running'))

for label, value in [('short', 'e'), ('digit-first', 'e1'), ('empty-segment', 'en--us'), ('space', 'en '), ('nonascii', 'éé'), ('long-segment', 'en-abcdefghi'), ('surrogate', '\ud800'), ('nonstring', 12), ('overlong', 'en' + '-abcdefg' * 8)]:
    obs('request-' + label, lambda value=value: router().resolve(value))
obs('request-grammar-edge', lambda: StemRouter({'abcdefgh': {'algorithm': 'porter'}}).analyze('ponies', 'ABCDEFGH_01234567_A'))
obs('token-surrogate', lambda: router().analyze('\udfff'))
obs('token-type', lambda: router().analyze(b'word'))


def policy():
    r = StemRouter({'re': {'algorithm': 'regexp', 'normalization': 'NFKC', 'casefold': True, 'stopwords': ['STRASSE', 'STRASSE', 'CAFÉ'], 'exceptions': {'strasse': 'not-used', 'ＦＯＯ': 'MiXeD\n', 'foo': 'MiXeD\n'}, 'options': {'pattern': 's$'}}}, default='re')
    return [r.configuration(), [r.analyze(t) for t in ['Straße', 'cafe\u0301', 'Ｆｏｏ', 'CATS', '']], StemRouter.from_config(r.configuration()).configuration()]
obs('normalization-policy', policy)
for label, norm in [('canonical', 'NFC'), ('compatibility', 'NFKC'), ('untouched', 'none')]:
    obs('unicode-' + label, lambda norm=norm: StemRouter({'re': {'algorithm': 'regexp', 'normalization': norm, 'options': {'pattern': 's$'}}}, default='re').analyze('ＦＯＯcafe\u0301s'))

for label, spec, words in [
    ('porter-classic', {'algorithm': 'porter', 'options': {'mode': 'ORIGINAL_ALGORITHM', 'to_lowercase': False}}, ['skies', 'dying', 'generously', 'RUNNING', '']),
    ('porter-martin', {'algorithm': 'porter', 'options': {'mode': 'MARTIN_EXTENSIONS'}}, ['skies', 'dying', 'ties', 'inning']),
    ('porter-extended', {'algorithm': 'porter'}, ['skies', 'dying', 'ties', 'inning']),
    ('german-sensitive', {'algorithm': 'cistem'}, ['Schränke', 'Caches', 'Sängerinnen', '', 'A']),
    ('german-insensitive', {'algorithm': 'cistem', 'options': {'case_insensitive': True}}, ['Schränke', 'Caches', 'Sängerinnen', '', 'A']),
    ('lancaster-prefix', {'algorithm': 'lancaster', 'options': {'strip_prefix_flag': True}}, ['kilometer', 'maximum', 'provision', 'running', '']),
    ('lancaster-plain', {'algorithm': 'lancaster'}, ['kilometer', 'maximum', 'provision', 'running', '']),
    ('regexp-minimum', {'algorithm': 'regexp', 'options': {'pattern': 'ing$|s$', 'min': 4}}, ['is', 'dogs', 'sing', 'running', 's'])
]:
    def backend_case(spec=spec, words=words):
        r = StemRouter({'xx': spec}, default='xx')
        return [r.configuration(), [attempt(lambda t=t: r.analyze(t)) for t in words]]
    obs('adapter-' + label, backend_case)

bad_configs = [
    ('empty-routes', {'routes': {}}),
    ('duplicate-routes', {'routes': {'EN_us': {'algorithm': 'porter'}, 'en-US': {'algorithm': 'cistem'}}}),
    ('overlap', {'routes': {'en': {'algorithm': 'porter'}}, 'aliases': {'EN': 'en'}}),
    ('cycle', {'routes': {'en': {'algorithm': 'porter'}}, 'aliases': {'aa': 'bb', 'bb': 'aa'}}),
    ('alias-not-exact', {'routes': {'en': {'algorithm': 'porter'}}, 'aliases': {'aa': 'en-us'}}),
    ('default-not-exact', {'routes': {'en': {'algorithm': 'porter'}}, 'default': 'en-us'}),
    ('unknown-mode', {'routes': {'en': {'algorithm': 'porter'}}, 'unknown': 'fallback'}),
    ('extra-key', {'routes': {'en': {'algorithm': 'porter'}}, 'extra': None}),
    ('missing-routes', {'default': 'en'})
]
for label, config in bad_configs:
    obs('config-' + label, lambda config=config: StemRouter.from_config(config).configuration())
for label, spec in [
    ('missing-algorithm', {}), ('unknown-algorithm', {'algorithm': 'snowball'}),
    ('extra-policy', {'algorithm': 'porter', 'extra': 1}),
    ('bool-policy', {'algorithm': 'porter', 'casefold': 1}),
    ('normalization', {'algorithm': 'porter', 'normalization': 'NFD'}),
    ('stopword-type', {'algorithm': 'porter', 'stopwords': ('the',)}),
    ('exception-collision', {'algorithm': 'porter', 'casefold': True, 'exceptions': {'SS': 'a', 'ß': 'b'}}),
    ('replacement-surrogate', {'algorithm': 'porter', 'exceptions': {'a': '\ud800'}}),
    ('option-foreign', {'algorithm': 'cistem', 'options': {'mode': 'NLTK_EXTENSIONS'}}),
    ('option-bool', {'algorithm': 'porter', 'options': {'to_lowercase': 0}}),
    ('pattern-missing', {'algorithm': 'regexp'}),
    ('pattern-invalid', {'algorithm': 'regexp', 'options': {'pattern': '['}}),
    ('minimum-bool', {'algorithm': 'regexp', 'options': {'pattern': '', 'min': True}}),
    ('minimum-negative', {'algorithm': 'regexp', 'options': {'pattern': '', 'min': -1}})
]:
    obs('spec-' + label, lambda spec=spec: StemRouter({'en': spec}).configuration())


def config_isolation():
    spec = {'algorithm': 'regexp', 'exceptions': {'dogs': 'canine'}, 'stopwords': ['cats'], 'options': {'pattern': 's$'}}
    r = StemRouter({'re': spec}, default='re')
    spec['exceptions']['dogs'] = 'changed'
    c = r.configuration()
    rebuilt = StemRouter.from_config(c)
    c['routes']['re']['options']['pattern'] = '.*'
    c['routes']['re']['stopwords'].append('dogs')
    return [r.analyze('dogs'), rebuilt.analyze('dogs'), r.configuration()]
obs('configuration-isolation', config_isolation)


def bounded():
    l = ledger(2)
    a = {'id': 'a', 'token': 'running'}
    b = {'id': 'b', 'token': 'ponies'}
    actions = [a, b, a, dict(a, token='other'), {'id': 'bad', 'token': 'x', 'language': 'zz'}, {'id': 'c', 'token': 'skies'}, dict(a, token='new'), b]
    events = [attempt(lambda rec=rec: l.apply(rec)) for rec in actions]
    return [events, l.snapshot()]
obs('bounded-replay-order', bounded)


def identities():
    l = ledger(16)
    actions = [
        {'id': 'defaults', 'token': 'running'},
        {'id': 'defaults', 'token': 'running', 'language': None, 'meta': {}},
        {'id': 'language', 'token': 'skies', 'language': 'EN_us'},
        {'id': 'language', 'token': 'skies', 'language': 'en-US'},
        {'id': 'language', 'token': 'skies', 'language': 'en'},
        {'id': 'number', 'token': 'x', 'meta': {'n': 1}},
        {'id': 'number', 'token': 'x', 'meta': {'n': 1.0}},
        {'id': 'number', 'token': 'x', 'meta': {'n': True}},
        {'id': 'keys', 'token': 'x', 'meta': {'a': [None, {'z': False, 'b': 'v'}], 'b': 2}},
        {'meta': {'b': 2, 'a': [None, {'b': 'v', 'z': False}]}, 'token': 'x', 'id': 'keys'}
    ]
    return [attempt(lambda rec=rec: l.apply(rec)) for rec in actions]
obs('canonical-identities', identities)


def isolation():
    l = ledger()
    record = {'id': 'a', 'token': 'running', 'meta': {'tags': ['original'], 'nested': {'list': [1]}}}
    original = copy.deepcopy(record)
    event = l.apply(record)
    saved = l.snapshot()
    record['meta']['tags'].append('input-edit')
    event['meta']['tags'].append('event-edit')
    event['result']['stem'] = 'event-edit'
    saved['receipts'][0]['record']['meta']['nested']['list'].append(2)
    saved['receipts'][0]['result']['token'] = 'snapshot-edit'
    clean = l.snapshot()
    restored = StemLedger.from_snapshot(json.loads(json.dumps(clean)))
    clean['receipts'][0]['record']['meta']['tags'].append('restore-edit')
    replay = restored.apply(original)
    another = restored.apply(original)
    replay['meta']['tags'].append('replay-edit')
    return [l.apply(original), another, restored.snapshot()]
obs('receipt-isolation', isolation)

for label, rec in [
    ('not-mapping', []), ('missing-token', {'id': 'a'}), ('missing-id', {'token': 'x'}),
    ('empty-id', {'id': '', 'token': 'x'}), ('long-id', {'id': 'a' * 129, 'token': 'x'}),
    ('surrogate-id', {'id': '\ud800', 'token': 'x'}), ('unknown-key', {'id': 'a', 'token': 'x', 'x': 0}),
    ('meta-list', {'id': 'a', 'token': 'x', 'meta': []}),
    ('meta-large-int', {'id': 'a', 'token': 'x', 'meta': {'x': 9007199254740992}}),
    ('meta-infinite', {'id': 'a', 'token': 'x', 'meta': {'x': float('inf')}}),
    ('meta-nan', {'id': 'a', 'token': 'x', 'meta': {'x': float('nan')}}),
    ('meta-key', {'id': 'a', 'token': 'x', 'meta': {1: 'x'}}),
    ('meta-tuple', {'id': 'a', 'token': 'x', 'meta': {'x': (1,)}}),
    ('meta-surrogate', {'id': 'a', 'token': 'x', 'meta': {'x': '\ud800'}})
]:
    obs('record-' + label, lambda rec=rec: ledger().apply(rec))
obs('record-boundaries', lambda: ledger().apply({'id': '😀' * 128, 'token': '', 'meta': {'lo': -9007199254740991, 'hi': 9007199254740991}}))


def depth_case(depth):
    value = []
    for _ in range(depth - 1):
        value = [value]
    l = ledger()
    result = attempt(lambda: l.apply({'id': 'd', 'token': 'cats', 'meta': {'tree': value}}))
    return {'outcome': result, 'next': l.snapshot()['next_sequence']}
obs('metadata-depth-boundary', lambda: depth_case(32))
obs('metadata-depth-over', lambda: depth_case(33))

def cyclic_meta():
    meta = {}
    meta['self'] = meta
    return ledger().apply({'id': 'a', 'token': 'x', 'meta': meta})
obs('metadata-cycle', cyclic_meta)

for label, window in [('boolean', True), ('zero', 0), ('too-large', 4097), ('fraction', 2.0)]:
    obs('window-' + label, lambda window=window: StemLedger(router(), replay_window=window).snapshot())


def ledger_checkpoint(change):
    l = ledger(2)
    for identifier in ['a', 'b', 'c']:
        l.apply({'id': identifier, 'token': 'skies', 'language': 'en', 'meta': {'tags': [identifier]}})
    cp = l.snapshot()
    change(cp)
    return StemLedger.from_snapshot(cp).snapshot()

obs('ledger-roundtrip', lambda: ledger_checkpoint(lambda cp: None))
for label, change in [
    ('version-bool', lambda c: c.update(version=True)),
    ('extra', lambda c: c.update(extra=0)),
    ('missing', lambda c: c.pop('router')),
    ('count', lambda c: c['receipts'].pop()),
    ('sequence-gap', lambda c: c['receipts'][0].update(sequence=0)),
    ('next-bool', lambda c: c.update(next_sequence=True)),
    ('duplicate-id', lambda c: c['receipts'][1]['record'].update(id=c['receipts'][0]['record']['id'])),
    ('forged-result', lambda c: c['receipts'][0]['result'].update(stem='forged')),
    ('result-extra', lambda c: c['receipts'][0]['result'].update(extra=0)),
    ('noncanonical-language', lambda c: c['receipts'][0]['record'].update(language='EN')),
    ('record-default-missing', lambda c: c['receipts'][0]['record'].pop('meta')),
    ('router-default-missing', lambda c: c['router']['routes']['en'].pop('normalization')),
    ('router-alias-case', lambda c: c['router'].update(aliases={'EN_us': 'en'}))
]:
    obs('ledger-checkpoint-' + label, lambda change=change: ledger_checkpoint(change))


def mixed_frames():
    st = stream()
    parts = [wire({'id': 'a', 'token': 'running'}), b'', b'\xff', b'{', wire({'id': 'a', 'token': 'other'}), wire({'id': 'b', 'token': 'x', 'language': 'fr'}), wire({'id': 'c', 'token': 'Schränke', 'language': 'de'})]
    data = b'\n'.join(parts) + b'\r\n' + wire({'id': 'a', 'token': 'running'})
    return [st.feed(data, final=True), framing(st), st.ledger.snapshot()]
obs('mixed-physical-lines', mixed_frames)

strict_frames = [
    ('duplicate-root', b'{"id":"a","id":"b","token":"x"}'),
    ('duplicate-nested', b'{"id":"a","token":"x","meta":{"x":[{"n":1,"n":2}]}}'),
    ('duplicate-escaped-key', b'{"id":"a","token":"x","meta":{"a":1,"\\u0061":2}}'),
    ('nan', b'{"id":"a","token":"x","meta":{"n":NaN}}'),
    ('infinity', b'Infinity'), ('negative-infinity', b'-Infinity'),
    ('overflow', b'{"id":"a","token":"x","meta":{"n":1e999}}'),
    ('bom', b'\xef\xbb\xbf{"id":"a","token":"x"}'),
    ('trailing', b'{"id":"a","token":"x"} null'),
    ('blank', b' \t\r'), ('array', b'[]'), ('null', b'null'), ('boolean', b'true'), ('number', b'17'), ('string', b'"word"'),
    ('escaped-surrogate', b'{"id":"a","token":"\\ud800"}'),
    ('escaped-pair', b'{"id":"a","token":"\\ud83d\\ude00"}'),
    ('utf-surrogate', b'{"id":"a","token":"\xed\xa0\x80"}'),
    ('utf-overlong', b'\xc0\xaf'), ('utf-incomplete', b'\xe2\x82'),
    ('large-integer', b'{"id":"a","token":"x","meta":{"n":9007199254740992}}'),
    ('unicode-separators', wire({'id': 'a', 'token': 'a\u0085b\u2028c\u2029d'})),
    ('non-json-whitespace', '\u0085{}'.encode('utf-8')),
    ('ordinary-whitespace', b' \t{"id":"a","token":"cats"}\r\t '),
    ('interior-cr', b'{"id":"a",\r"token":"cats"}')
]
for label, payload in strict_frames:
    obs('frame-' + label, lambda payload=payload: stream().feed(payload + b'\n', final=True))


def split_unicode():
    data = wire({'id': 'a', 'token': 'Schränke', 'language': 'de'}) + b'\r\n'
    cut = data.index('ä'.encode('utf-8')) + 1
    st = stream()
    first = st.feed(data[:cut])
    cp = json.loads(json.dumps(st.snapshot()))
    branch = StemStream.from_snapshot(cp)
    return [first, framing(st), branch.feed(data[cut:]), st.feed(data[cut:]), branch.feed(data), framing(branch)]
obs('split-unicode-resume', split_unicode)


def chunked_every_byte():
    data = wire({'id': 'a', 'token': 'cafés'}) + b'\r\n' + b'\xff\n' + wire({'id': 'b', 'token': 'ponies'}) + b'\n' + b'X' * 90 + b'\n' + wire({'id': 'a', 'token': 'cafés'})
    st = stream(64)
    events = []
    for byte in data:
        events.extend(st.feed(bytes([byte])))
        st = StemStream.from_snapshot(json.loads(json.dumps(st.snapshot())))
    events.extend(st.feed(b'', final=True))
    return [events, framing(st), st.ledger.snapshot()]
obs('bytewise-checkpoint-continuation', chunked_every_byte)


def boundary_cr(kind):
    payload = wire({'id': 'a', 'token': 'cats'})
    st = stream(len(payload))
    initial = st.feed(payload + b'\r')
    cp = st.snapshot()
    restored = StemStream.from_snapshot(json.loads(json.dumps(cp)))
    if kind == 'terminated':
        end = restored.feed(b'\n', final=True)
    elif kind == 'final':
        end = restored.feed(b'', final=True)
    else:
        end = restored.feed(b'X\r\n' + payload + b'\n', final=True)
    return [initial, {k: v for k, v in cp.items() if k != 'ledger'}, end, framing(restored)]
for kind in ['terminated', 'final', 'extended']:
    obs('boundary-cr-' + kind, lambda kind=kind: boundary_cr(kind))


def discarded():
    st = stream(8)
    first = st.feed(b'\xff' * 9)
    before = framing(st)
    st = StemStream.from_snapshot(json.loads(json.dumps(st.snapshot())))
    second = st.feed(b'\x00' * 17)
    middle = framing(st)
    last = st.feed(b'\r\n\xff\n{}\n', final=True)
    return [first, before, second, middle, last, framing(st)]
obs('discard-without-early-error', discarded)
obs('discard-final-boundary', lambda: stream(3).feed(b'\xff' * 12, final=True))
obs('exact-limit-invalid-utf', lambda: stream(3).feed(b'\xff' * 3 + b'\r\n', final=True))
obs('empty-final', lambda: stream().feed(b'', final=True))
obs('terminators-no-phantom', lambda: stream().feed(b'\n\r\n\r', final=True))


def invalid_feed():
    st = stream()
    prefix = b'{"id":"a",'
    st.feed(prefix)
    results = []
    for data, final in [('text', False), (bytearray(b'\n'), False), (memoryview(b'\n'), False), (b'\n', 1), (b'\n', None)]:
        results.append([attempt(lambda data=data, final=final: st.feed(data, final=final)), framing(st)])
    results.append(st.feed(b'', final=False))
    results.append(st.feed(b'"token":"cats"}', final=True))
    results.append(attempt(lambda: st.feed('wrong', final=1)))
    results.append(framing(st))
    resumed = StemStream.from_snapshot(st.snapshot())
    results.append(attempt(lambda: resumed.feed(b'')))
    return results
obs('call-validation-atomicity', invalid_feed)

for label, size in [('bool', True), ('zero', 0), ('too-large', 16777217), ('float', 8.0)]:
    obs('line-limit-' + label, lambda size=size: stream(size).snapshot())
obs('stream-ledger-type', lambda: StemStream(router()).snapshot())
obs('ledger-router-type', lambda: StemLedger(None).snapshot())


def shared_ledger():
    l = ledger()
    st = StemStream(l)
    rec = {'id': 'a', 'token': 'running', 'meta': {'tags': ['base']}}
    direct = l.apply(rec)
    framed = st.feed(wire(rec) + b'\n')
    cp = json.loads(json.dumps(st.snapshot()))
    branch = StemStream.from_snapshot(cp)
    cp['ledger']['receipts'][0]['record']['meta']['tags'].append('edit')
    cp['ledger']['router']['routes']['en']['exceptions']['running'] = 'edit'
    framed[0]['event']['meta']['tags'].append('event-edit')
    branch_event = branch.feed(wire(rec) + b'\n' + wire({'id': 'b', 'token': 'skies'}) + b'\n')
    original_event = st.feed(wire({'id': 'c', 'token': 'ponies'}) + b'\n')
    direct['meta']['tags'].append('direct-edit')
    return [st.ledger is l, branch.ledger is l, branch_event, original_event, l.snapshot(), branch.ledger.snapshot()]
obs('retained-ledger-branch-isolation', shared_ledger)


def checkpoint_frame(changes, tail=None):
    cp = stream(4).snapshot()
    cp.update(changes)
    st = StemStream.from_snapshot(cp)
    if tail is None:
        return st.snapshot()
    return [framing(st), st.feed(tail, final=True), framing(st)]

for label, changes in [
    ('extra', {'extra': 0}), ('version-bool', {'version': True}),
    ('offset-bool', {'offset': True}), ('offset-negative', {'offset': -1}),
    ('line-zero', {'line': 0}), ('line-bool', {'line': True}),
    ('pending-bool', {'pending_size': False}), ('closed-int', {'closed': 1}),
    ('pending-over-offset', {'pending_size': 1, 'pending_hex': '61'}),
    ('line-over-offset', {'offset': 2, 'line': 4}),
    ('line-over-completed', {'offset': 2, 'pending_size': 2, 'pending_hex': '6162', 'line': 2}),
    ('uppercase-hex', {'offset': 1, 'pending_size': 1, 'pending_hex': 'FF'}),
    ('odd-hex', {'offset': 1, 'pending_size': 1, 'pending_hex': 'f'}),
    ('space-hex', {'offset': 1, 'pending_size': 1, 'pending_hex': '  '}),
    ('size-mismatch', {'offset': 2, 'pending_size': 2, 'pending_hex': '61'}),
    ('pending-lf', {'offset': 1, 'pending_size': 1, 'pending_hex': '0a'}),
    ('over-limit-noncr', {'offset': 5, 'pending_size': 5, 'pending_hex': '6161616161'}),
    ('over-buffer-limit', {'offset': 6, 'pending_size': 6, 'pending_hex': '61616161610d'}),
    ('discard-too-small', {'offset': 4, 'pending_size': 4, 'pending_hex': None}),
    ('closed-pending', {'offset': 1, 'pending_size': 1, 'pending_hex': '61', 'closed': True}),
    ('closed-discard', {'offset': 5, 'pending_size': 5, 'pending_hex': None, 'closed': True}),
    ('hex-type', {'pending_hex': []}), ('invalid-ledger', {'ledger': {}})
]:
    obs('stream-checkpoint-' + label, lambda changes=changes: checkpoint_frame(changes))

obs('checkpoint-no-history-proof', lambda: checkpoint_frame({'offset': 1000, 'line': 2}, b'{}\n'))
obs('checkpoint-pending-invalid-utf', lambda: checkpoint_frame({'offset': 101, 'line': 7, 'pending_size': 1, 'pending_hex': 'ff'}, b'\n'))
obs('checkpoint-pending-split-utf', lambda: checkpoint_frame({'offset': 1, 'pending_size': 1, 'pending_hex': 'c3'}, b'\xa9\n'))
obs('checkpoint-arbitrary-discard', lambda: checkpoint_frame({'offset': 20, 'line': 4, 'pending_size': 5, 'pending_hex': None}, b'\r\n'))
obs('checkpoint-arbitrary-cr', lambda: checkpoint_frame({'offset': 5, 'pending_size': 5, 'pending_hex': '20207b7d0d'}, b'\n'))
obs('checkpoint-closed-history', lambda: checkpoint_frame({'offset': 50, 'line': 1, 'closed': True}))
