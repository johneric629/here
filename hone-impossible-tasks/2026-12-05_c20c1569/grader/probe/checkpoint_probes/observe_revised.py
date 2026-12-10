import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
from collections import OrderedDict
from semantica.pipeline import CheckpointStore, CheckpointError, ExecutionEngine, Pipeline, PipelineStep
from semantica.pipeline.checkpoint_codec import encode_checkpoint, decode_checkpoint
from semantica.utils.exceptions import ValidationError, SemanticaError


def observe(label, action):
    try:
        value = action()
    except CheckpointError as exc:
        value = {'error': exc.code, 'text': str(exc)}
    except Exception:
        value = {'error': 'error'}
    print('OBS ' + label + ': ' + json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')), flush=True)


def encoded(value):
    return encode_checkpoint(value).decode('utf-8')


def decoded(value):
    result = decode_checkpoint(value)
    return {'type': type(result).__name__, 'canonical': encoded(result)}


def nested(n, value):
    for _ in range(n):
        value = [value]
    return value


class Text(str):
    pass


class Number(int):
    pass


class Sequence(list):
    pass


observe('error-vocabulary', lambda: {
    'code': CheckpointError('CP_VALUE', 'invalid value').code,
    'message': CheckpointError('CP_VALUE', 'invalid value').message,
    'text': str(CheckpointError('CP_VALUE', 'invalid value')),
    'validation': isinstance(CheckpointError('CP_VALUE', 'invalid value'), ValidationError),
    'base': isinstance(CheckpointError('CP_VALUE', 'invalid value'), SemanticaError),
})
observe('canonical-unicode', lambda: encoded({'z': 'line\n\t"\\', 'é': '😀', 'e\u0301': '\u0000', 'a': [True, 1, 1.0, False, None, -0.0]}))
observe('integer-boundaries', lambda: decoded(encoded([-2**63, 2**63-1])))
shared = {'items': ['shared']}
observe('repeated-reference', lambda: encoded([shared, shared]))
observe('scalar-depth-limit', lambda: encoded(nested(64, 0)))
observe('beyond-depth-limit', lambda: encoded(nested(65, 0)))
cycle = []
cycle.append(cycle)
indirect = {'child': []}
indirect['child'].append(indirect)
for label, value in [
    ('cycle-direct', cycle), ('cycle-indirect', indirect),
    ('integer-overflow', 2**63), ('integer-underflow', -2**63-1),
    ('float-infinity', float('inf')), ('float-negative-infinity', -float('inf')),
    ('float-nan', float('nan')), ('surrogate-value', '\ud800'),
    ('surrogate-key', {'\udfff': 1}), ('nonstring-key', {1: 'one'}),
    ('boolean-key', {True: 2}), ('tuple-value', (1, 2)),
    ('bytes-value', b'abc'), ('ordered-mapping', OrderedDict([('a', 1)])),
    ('text-subclass', Text('abc')), ('integer-subclass', Number(1)),
    ('list-subclass', Sequence([1])), ('text-key-subclass', {Text('a'): 1}),
]:
    observe(label, lambda value=value: encoded(value))

for label, payload in [
    ('whitespace-input', ' \t\r\n {"z":1,"a":true} \n'),
    ('escaped-pair', '"\\ud83d\\ude00"'),
    ('distinct-unicode-keys', '{"é":1,"e\\u0301":2}'),
    ('duplicate-escaped-key', '{"\\u0041":1,"A":1}'),
    ('duplicate-nested-key', '{"outer":[{"x":0,"x":2}]}'),
    ('nonstandard-nan', 'NaN'), ('nonstandard-infinity', '-Infinity'),
    ('overflow-number', '1e400'), ('overflow-integer', '9223372036854775808'),
    ('escaped-surrogate', '"\\ud800"'), ('trailing-data', '{} []'),
    ('empty-json', ''), ('trailing-comma', '[1,]'),
    ('bom-text', '\ufeff{}'), ('bom-bytes', b'\xef\xbb\xbf{}'),
    ('invalid-byte-offset', bytes([91,34,195,169,34,44,255,93])),
    ('encoding-before-bom', b'\xef\xbb\xbf\xff'),
    ('encoding-before-json', b'not json\xff'),
    ('decoder-bytearray', bytearray(b'null')),
    ('decoder-text-subclass', Text('null')), ('decoder-none', None),
    ('parser-deep-nesting', '[' * 2000 + '0' + ']' * 2000),
]:
    observe(label, lambda payload=payload: decoded(payload))

observe('store-invalid-encoding', lambda: CheckpointStore.from_json(bytes([91,34,195,169,34,44,255,93])))


def envelope(runs=None, **changes):
    result = {'kind': 'semantica.checkpoint_store', 'version': 1, 'runs': [] if runs is None else runs}
    result.update(changes)
    return result


def imported(payload):
    return decode_checkpoint(CheckpointStore.from_json(payload).export_json())

observe('import-extra-key', lambda: imported(encoded(envelope(extra=0))))
observe('import-boolean-version', lambda: imported(encoded(envelope(version=True))))
observe('import-duplicate-runs', lambda: imported(encoded(envelope([
    {'run_id': 'r', 'revision': 1, 'checkpoint': {}},
    {'run_id': 'r', 'revision': 2, 'checkpoint': {}},
]))))
observe('import-boolean-revision', lambda: imported(encoded(envelope([
    {'run_id': 'r', 'revision': True, 'checkpoint': {}},
]))))
observe('import-json-duplicate', lambda: imported('{"version":1,"version":1,"runs":[]}'))


def step(name, handler=None, dependencies=None, config=None):
    return PipelineStep(name=name, step_type='file_ingest', handler=handler,
                        dependencies=[] if dependencies is None else dependencies,
                        config={} if config is None else config)


def pipeline(steps=None):
    return Pipeline(name='portable-probe', steps=[] if steps is None else steps)


def summary(result, include_output=True):
    # Timing and metadata layouts are intentionally not observed here.
    value = {'success': result.success, 'errors': result.errors,
             'metrics': {key: result.metrics.get(key) for key in ['steps_executed', 'steps_failed']}}
    if include_output and result.success:
        value['output'] = result.output
    return value


def prepare(store, run_id='r'):
    return ExecutionEngine().execute_checkpointed(pipeline(), store=store, run_id=run_id, max_steps=0)


def portable_copies():
    store = CheckpointStore()
    prepare(store)
    revision = store.read('r')['revision']
    doc = {'items': [{'v': 1}]}
    assigned = store.compare_and_set('r', doc, expected_revision=revision)
    doc['items'][0]['v'] = 99
    first = store.read('r')
    first.clear()
    restored = CheckpointStore.from_json(store.export_json())
    before = decode_checkpoint(restored.export_json())['runs'][0]
    assigned_again = store.compare_and_set('r', {'different': True}, expected_revision=assigned)
    after = decode_checkpoint(restored.export_json())['runs'][0]
    return {'assigned': assigned, 'assigned_again': assigned_again,
            'restored_revision': before['revision'],
            'restored_items': before['checkpoint']['items'],
            'still_detached': after['checkpoint']['items'],
            'original_revision': store.read('r')['revision']}

observe('store-detached-roundtrip', portable_copies)


def identity():
    store = CheckpointStore()
    for name in ['Straße', 'strasse', 'Z', ' a ']:
        prepare(store, name)
        revision = store.read(name)['revision']
        store.compare_and_set(name, {'text': 'Cafe\u0301'}, expected_revision=revision)
    restored = CheckpointStore.from_json(store.export_json())
    runs = decode_checkpoint(restored.export_json())['runs']
    return {'runs': [{'run_id': r['run_id'], 'revision': r['revision'],
                      'text': r['checkpoint']['text']} for r in runs],
            'case_revisions': [restored.read(name)['revision'] for name in ['Straße', 'strasse']]}

observe('store-unicode-identities', identity)


def stale_write():
    store = CheckpointStore()
    prepare(store)
    revision = store.read('r')['revision']
    store.compare_and_set('r', {'token': 'new'}, expected_revision=revision)
    error = None
    try:
        store.compare_and_set('r', {'token': 'stale'}, expected_revision=revision)
    except CheckpointError as exc:
        error = exc.code
    record = decode_checkpoint(store.export_json())['runs'][0]
    return {'error': error, 'revision': record['revision'], 'token': record['checkpoint']['token']}

observe('store-stale-write', stale_write)


def bounded_resume():
    calls = []
    def handler(name):
        def run(data, **kwargs):
            calls.append(name)
            return data + [name]
        return run
    p = pipeline([step('tail', handler('tail'), ['first']),
                  step('first', handler('first')),
                  step('independent', handler('independent'))])
    engine = ExecutionEngine()
    store = CheckpointStore()
    results = [summary(engine.execute_checkpointed(p, [], store=store, run_id='r', max_steps=0), False)]
    results.append(summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True, max_steps=1), False))
    store = CheckpointStore.from_json(store.export_json())
    results.append(summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True, max_steps=1), False))
    results.append(summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True)))
    results.append(summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True, max_steps=0)))
    return {'results': results, 'calls': calls, 'revision': store.read('r')['revision']}

observe('bounded-portable-resume', bounded_resume)
observe('empty-plan-completion', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline(), {'start': [1]}, store=CheckpointStore(), run_id='empty', max_steps=0)))
observe('handlerless-passthrough', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline([step('identity')]), [1, True, None], store=CheckpointStore(), run_id='r')))
observe('configured-handler', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline([step('scale', lambda data, factor: data * factor, config={'factor': 3})]), 7, store=CheckpointStore(), run_id='r')))


def restart_conflict():
    calls = []
    p = pipeline([step('once', lambda data: calls.append('called') or data)])
    engine = ExecutionEngine()
    store = CheckpointStore()
    engine.execute_checkpointed(p, 4, store=store, run_id='r', max_steps=0)
    try:
        engine.execute_checkpointed(p, 9, store=store, run_id='r')
    except CheckpointError as exc:
        return {'error': exc.code, 'calls': calls, 'revision': store.read('r')['revision']}
    return {'calls': calls, 'revision': store.read('r')['revision']}

observe('restart-protects-progress', restart_conflict)


def changed_plan(change):
    engine = ExecutionEngine()
    store = CheckpointStore()
    p = pipeline([step('alpha', lambda data: data + 1), step('beta', lambda data: data * 2, ['alpha'])])
    engine.execute_checkpointed(p, 10, store=store, run_id='r', max_steps=1)
    change(p)
    return summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True))

observe('rebound-handler', lambda: changed_plan(lambda p: setattr(p.steps[1], 'handler', lambda data: data + 100)))
observe('changed-step-config', lambda: changed_plan(lambda p: p.steps[1].config.update({'extra': 1})))
observe('changed-pipeline-name', lambda: changed_plan(lambda p: setattr(p, 'name', 'different')))
observe('changed-step-type', lambda: changed_plan(lambda p: setattr(p.steps[1], 'step_type', 'document_parse')))
observe('changed-parallel-flag', lambda: changed_plan(lambda p: setattr(p.steps[1], 'parallel_safe', True)))
observe('changed-dependencies', lambda: changed_plan(lambda p: setattr(p.steps[1], 'dependencies', [])))
observe('changed-declaration-order', lambda: changed_plan(lambda p: p.steps.reverse()))


def execute_options(**options):
    args = {'store': CheckpointStore(), 'run_id': 'r'}
    args.update(options)
    return summary(ExecutionEngine().execute_checkpointed(pipeline(), **args))

observe('option-store-type', lambda: execute_options(store={}))
observe('option-resume-integer', lambda: execute_options(resume=1))
observe('option-bound-boolean', lambda: execute_options(max_steps=True))
observe('option-bound-negative', lambda: execute_options(max_steps=-1))
observe('option-bound-float', lambda: execute_options(max_steps=1.0))
observe('resume-missing-run', lambda: execute_options(resume=True))
observe('invalid-initial-data', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline(), (1,), store=CheckpointStore(), run_id='r')))
observe('invalid-pipeline-object', lambda: summary(ExecutionEngine().execute_checkpointed(None, store=CheckpointStore(), run_id='r')))
observe('duplicate-step-names', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline([step('a'), step('a')]), store=CheckpointStore(), run_id='r')))
observe('unknown-dependency', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline([step('a', dependencies=['missing'])]), store=CheckpointStore(), run_id='r')))
observe('circular-dependencies', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline([step('a', dependencies=['b']), step('b', dependencies=['a'])]), store=CheckpointStore(), run_id='r')))
observe('invalid-plan-value', lambda: summary(ExecutionEngine().execute_checkpointed(pipeline([step('a', config={'x': (1,)})]), store=CheckpointStore(), run_id='r')))


def retry_isolation():
    calls = []
    source = {'items': []}
    def handler(data):
        calls.append(len(data['items']))
        data['items'].append('x')
        if len(calls) == 1:
            raise RuntimeError('temporary')
        return data
    engine = ExecutionEngine()
    policy = engine.failure_handler.get_retry_policy('file_ingest')
    policy.max_retries = 1
    store = CheckpointStore()
    result = engine.execute_checkpointed(pipeline([step('retry', handler)]), source, store=store, run_id='r')
    return {'calls': calls, 'source': source, 'result': summary(result), 'revision': store.read('r')['revision']}

observe('retry-input-isolation', retry_isolation)


def budgets():
    counts = {'a': 0, 'b': 0}
    def handler(name):
        def run(data):
            counts[name] += 1
            if counts[name] == 1:
                raise RuntimeError('temporary')
            return data + [name]
        return run
    engine = ExecutionEngine()
    engine.failure_handler.get_retry_policy('file_ingest').max_retries = 1
    result = engine.execute_checkpointed(pipeline([step('a', handler('a')), step('b', handler('b'), ['a'])]), [], store=CheckpointStore(), run_id='r')
    return {'counts': counts, 'result': summary(result)}

observe('per-step-retry-budgets', budgets)


def failure_resume(checkpoint_exception=False):
    calls = []
    engine = ExecutionEngine()
    engine.failure_handler.get_retry_policy('file_ingest').max_retries = 0
    def first(data):
        calls.append('first')
        return data + ['first']
    def broken(data):
        calls.append('broken')
        if checkpoint_exception:
            raise CheckpointError('CP_VALUE', 'invalid value')
        raise RuntimeError('handler exploded')
    p = pipeline([step('first', first), step('second', broken, ['first'])])
    store = CheckpointStore()
    failed = summary(engine.execute_checkpointed(p, [], store=store, run_id='r'), False)
    before = store.read('r')['revision']
    def repaired(data):
        calls.append('repaired')
        return data + ['repaired']
    p.steps[1].handler = repaired
    done = summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True))
    return {'failed': failed, 'before': before, 'done': done, 'calls': calls}

observe('failed-step-resume', failure_resume)
observe('handler-checkpoint-exception', lambda: failure_resume(True))


def invalid_output():
    store = CheckpointStore()
    calls = []
    def invalid(data):
        calls.append('invalid')
        return ('not', 'json')
    p = pipeline([step('bad', invalid), step('later', lambda data: calls.append('later'), ['bad'])])
    try:
        result = ExecutionEngine().execute_checkpointed(p, 1, store=store, run_id='r')
        outcome = summary(result)
    except CheckpointError as exc:
        outcome = {'error': exc.code}
    return {'outcome': outcome, 'calls': calls, 'revision': store.read('r')['revision']}

observe('output-domain-validation', invalid_output)


def write_race():
    store = CheckpointStore()
    calls = []
    def handler(data):
        calls.append('ran')
        revision = store.read('r')['revision']
        store.compare_and_set('r', {'raced': True}, expected_revision=revision)
        return data
    p = pipeline([step('racing', handler), step('later', lambda data: calls.append('later'), ['racing'])])
    try:
        result = ExecutionEngine().execute_checkpointed(p, 1, store=store, run_id='r')
        outcome = summary(result)
    except CheckpointError as exc:
        outcome = {'error': exc.code}
    return {'outcome': outcome, 'calls': calls, 'revision': store.read('r')['revision']}

observe('post-handler-revision-conflict', write_race)


def corrupted_resume(field, value):
    store = CheckpointStore()
    engine = ExecutionEngine()
    p = pipeline([step('a', lambda data: data)])
    engine.execute_checkpointed(p, 1, store=store, run_id='r', max_steps=0)
    doc = store.read('r')
    revision = doc['revision']
    doc[field] = value
    store.compare_and_set('r', doc, expected_revision=revision)
    return summary(engine.execute_checkpointed(p, store=store, run_id='r', resume=True))

observe('resume-invalid-version', lambda: corrupted_resume('version', True))
observe('resume-invalid-status', lambda: corrupted_resume('status', 'paused'))
observe('resume-invalid-prefix', lambda: corrupted_resume('completed', [{'index': 0, 'name': 'other', 'output': 1}]))
observe('resume-nonsequential-index', lambda: corrupted_resume('completed', [{'index': 1, 'name': 'a', 'output': 1}]))
