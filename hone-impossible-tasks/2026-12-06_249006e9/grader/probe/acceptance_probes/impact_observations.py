import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import hashlib
import tempfile
from types import SimpleNamespace
from pydeps.impact import ImpactSession, ImpactError, CheckpointError


def caught(fn):
    try:
        return fn()
    except CheckpointError as e:
        return {'error': 'CheckpointError', 'code': e.code}
    except ImpactError as e:
        return {'error': 'ImpactError', 'code': e.code}
    except OSError:
        return {'error': 'OSError'}
    except AttributeError:
        return {'error': 'AttributeError'}
    except TypeError:
        return {'error': 'TypeError'}
    except Exception:
        return {'error': 'error'}


def obs(label, fn):
    print('OBS ' + label + ': ' + json.dumps(caught(fn), sort_keys=True, ensure_ascii=True, separators=(',', ':')))


def chain(revision=0):
    return ImpactSession(['a', 'b', 'c', 'd'], [('b', 'a', 1), ('c', 'b', 2), ('d', 'c', 3)], revision=revision)


def finish(nodes, edges, changed, **kw):
    s = ImpactSession(nodes, edges)
    initial = s.begin(changed, **kw)
    return [initial, s.step(4096)]


obs('empty-topology', lambda: ImpactSession([], []).snapshot())
obs('no-query-budget-precedence', lambda: chain().step(True))
obs('no-query-report', lambda: chain().result())
obs('empty-query', lambda: finish(['a'], [], []))
obs('exact-large-distance', lambda: finish(['a', 's', 't'], [('a', 's', 2**53), ('t', 'a', 1), ('t', 's', 2**53)], ['s']))
obs('very-large-sums', lambda: finish(['a', 'b', 'c', 'd'], [('b', 'a', 2**63-1), ('c', 'b', 2**63-1), ('d', 'c', 2**63-1)], ['a'], max_cost=3*(2**63-1)))
obs('large-sum-cutoff', lambda: finish(['a', 'b', 'c', 'd'], [('b', 'a', 2**63-1), ('c', 'b', 2**63-1), ('d', 'c', 2**63-1)], ['a'], max_cost=2*(2**63-1)))
obs('whole-path-witness', lambda: finish(['r', 'a', 'b', 'z', 'q'], [('a', 'r', 1), ('b', 'a', 1), ('z', 'b', 1), ('z', 'r', 3), ('q', 'z', 1)], ['r']))
obs('multiple-roots-and-cycles', lambda: finish(['a', 'b', 'c', 'd', 'orphan'], [('c', 'a', 1), ('c', 'b', 1), ('d', 'a', 2), ('d', 'c', 1), ('a', 'd', 1), ('a', 'a', 1), ('b', 'a', 1)], ['b', 'a', 'b']))
obs('unicode-order-and-literal-names', lambda: finish(['root', 'a', 'A', 'a.b', '\u00e9', '\U0001f600', ' '], [(n, 'root', 1) for n in ['a', 'A', '\u00e9', '\U0001f600', ' ']], ['root']))
obs('barrier-root', lambda: finish(['a', 'b', 'c'], [('b', 'a', 1), ('c', 'b', 1)], ['a'], barriers=['a']))
obs('barrier-internal', lambda: finish(['a', 'b', 'c'], [('b', 'a', 1), ('c', 'b', 1)], ['a'], barriers=['b', 'b']))
obs('inclusive-cutoff', lambda: finish(['a', 'b', 'c'], [('b', 'a', 1), ('c', 'b', 1)], ['a'], max_cost=1))
obs('zero-cutoff', lambda: finish(['a', 'b', 'c'], [('b', 'a', 1), ('c', 'b', 1)], ['b', 'a'], max_cost=0))


def stale_steps():
    s = ImpactSession(['a', 'b', 'c', 'd'], [('b', 'a', 8), ('c', 'a', 1), ('b', 'c', 1), ('d', 'b', 1)])
    return [s.begin(['a']), s.step(0), s.step(), s.step(1), s.step(1), s.step(1), s.step(0), s.step(4096)]
obs('stale-queue-budget', stale_steps)


def many_routes():
    layers = [['root']] + [[f'l{i:02d}a', f'l{i:02d}b'] for i in range(35)] + [['tip']]
    nodes = [n for layer in layers for n in layer]
    edges = [(v, u, 1) for left, right in zip(layers, layers[1:]) for u in left for v in right]
    s = ImpactSession(nodes, edges)
    s.begin(['root'])
    report = s.step(4096)
    return {'done': report['done'], 'last': report['settled'][-1], 'count': len(report['settled'])}
obs('multiplicative-route-counts', many_routes)


class TextSubclass(str):
    pass
class IntSubclass(int):
    pass

constructor_cases = [
    ('nodes-set', {'a'}, [] ,0),
    ('edges-generator', ['a'], iter([]), 0),
    ('nodes-string', 'a', [], 0),
    ('duplicate-nodes', ['a', 'a'], [], 0),
    ('duplicate-pairs', ['a'], [('a', 'a', 1), ('a', 'a', 2)], 0),
    ('unknown-endpoint', ['a'], [('b', 'a', 1)], 0),
    ('edge-shape', ['a'], [('a', 'a')], 0),
    ('edge-string', ['a'], ['aaa'], 0),
    ('empty-name', [''], [], 0),
    ('control-name', ['a\n'], [], 0),
    ('surrogate-name', ['\ud800'], [], 0),
    ('bytes-name', [b'a'], [], 0),
    ('subclass-name', [TextSubclass('a')], [], 0),
    ('long-name', ['x'*257], [], 0),
    ('boolean-cost', ['a'], [('a', 'a', True)], 0),
    ('subclass-cost', ['a'], [('a', 'a', IntSubclass(1))], 0),
    ('float-cost', ['a'], [('a', 'a', 1.0)], 0),
    ('zero-cost', ['a'], [('a', 'a', 0)], 0),
    ('overflow-cost', ['a'], [('a', 'a', 2**63)], 0),
    ('negative-revision', ['a'], [], -1),
    ('boolean-revision', ['a'], [], True),
    ('overflow-revision', ['a'], [], 2**63),
    ('shape-before-membership', ['a'], [('missing', 'a', 1), ('a', 'a', False)], 0),
]
for label, nodes, edges, revision in constructor_cases:
    obs('constructor-' + label, lambda n=nodes, e=edges, r=revision: ImpactSession(n, e, revision=r).snapshot())
obs('boundary-name', lambda: ImpactSession(['x'*256, '\u007f'], []).snapshot())
obs('too-many-nodes', lambda: ImpactSession([f'n{i}' for i in range(4097)], []).snapshot())
obs('too-many-edges', lambda: ImpactSession([f'n{i}' for i in range(257)], [(f'n{i}', f'n{j}', 1) for i in range(257) for j in range(257)]).revision)


def query_validation():
    s = chain()
    s.begin(['a'])
    s.step(1)
    out = []
    for fn in [lambda: s.begin('a'), lambda: s.begin(['a'], barriers={'b'}), lambda: s.begin(['missing']), lambda: s.begin(['a'], barriers=['missing']), lambda: s.begin(['a'], max_cost=True), lambda: s.begin(['a'], max_cost=-1), lambda: s.begin(['a'], max_cost=2**127), lambda: s.begin(['missing'], max_cost=False), lambda: s.step(True), lambda: s.step(1.0), lambda: s.step(-1), lambda: s.step(4097)]:
        out.append([caught(fn), s.result()])
    out.append(s.step(1))
    out.append(s.begin(['d']))
    out.append(s.step(4096))
    return out
obs('query-validation-preserves-progress', query_validation)


def detached():
    nodes = ['b', 'a', 'c']
    edges = [['b', 'a', 1], ['c', 'b', 1]]
    s = ImpactSession(nodes, edges)
    nodes[:] = ['other']
    edges[0][2] = 90
    snap = s.snapshot()
    snap['nodes'].clear()
    snap['edges'][0][2] = 80
    changed = ['a']
    barriers = []
    s.begin(changed, barriers=barriers)
    changed[:] = ['b']
    barriers.append('a')
    r = s.step(1)
    r['settled'][0]['witness'].append('fake')
    r['settled'][0]['routes'] = 50
    r['settled'].append({})
    return [s.snapshot(), s.result(), s.step(4096)]
obs('detached-inputs-and-reports', detached)


def readonly_cancel():
    s = chain(7)
    assignment = caught(lambda: setattr(s, 'revision', 9))
    s.begin([])
    return [assignment, s.cancel(), s.cancel(), s.revision, caught(s.result), caught(lambda: s.step(-1)), json.loads(s.dumps())['payload']['query']]
obs('readonly-and-cancel', readonly_cancel)


def transactions():
    s = chain(4)
    s.begin(['a'])
    s.step(2)
    out = []
    batches = [[], [{'op': 'unset', 'importer': 'a', 'imported': 'd'}], [{'op': 'unset', 'importer': 'b', 'imported': 'a'}, {'op': 'set', 'importer': 'b', 'imported': 'a', 'cost': 1}], [{'op': 'add', 'name': 'temp'}, {'op': 'remove', 'name': 'temp'}], [{'op': 'remove', 'name': 'b'}, {'op': 'add', 'name': 'b'}, {'op': 'set', 'importer': 'b', 'imported': 'a', 'cost': 1}, {'op': 'set', 'importer': 'c', 'imported': 'b', 'cost': 2}]]
    for batch in batches:
        out.append([s.apply(batch, expected_revision=4), s.result()])
    for batch in [[{'op': 'add', 'name': 'x'}, {'op': 'add', 'name': 'a'}], [{'op': 'remove', 'name': 'b'}, {'op': 'set', 'importer': 'c', 'imported': 'b', 'cost': 1}], [{'op': 'set', 'importer': 'missing', 'imported': 'a', 'cost': False}], [{'op': 'add', 'name': 'x', 'extra': 1}], [{'op': 'set', 'importer': 'a', 'imported': 'b'}], [{'op': 'unset', 'importer': 'missing', 'imported': 'a'}], [{'op': 'remove', 'name': 'missing'}], [{'op': 'other'}], [None]]:
        out.append([caught(lambda b=batch: s.apply(b)), s.snapshot(), s.result()])
    out.append(caught(lambda: s.apply('bad', expected_revision=3)))
    out.append(caught(lambda: s.apply([], expected_revision=True)))
    out.append(caught(lambda: s.apply(iter([]))))
    operations = [{'op': 'remove', 'name': 'b'}, {'op': 'add', 'name': 'x'}, {'op': 'set', 'importer': 'x', 'imported': 'a', 'cost': 5}]
    out.append(s.apply(operations, expected_revision=4))
    operations[-1]['cost'] = 900
    out.extend([s.snapshot(), caught(s.result), s.begin(['a']), s.step(4096)])
    return out
obs('atomic-ordered-transactions', transactions)


def exhaustion():
    s = chain(2**63-1)
    s.begin(['a'])
    s.step(1)
    return [s.apply([]), s.apply([{'op': 'set', 'importer': 'b', 'imported': 'a', 'cost': 1}]), caught(lambda: s.apply([{'op': 'add', 'name': 'x'}])), s.snapshot(), s.result()]
obs('revision-exhaustion', exhaustion)


def final_limits():
    s = ImpactSession([f'n{i}' for i in range(4096)], [])
    s.begin([])
    a = s.apply([{'op': 'add', 'name': 'temp'}, {'op': 'remove', 'name': 'temp'}])
    b = caught(lambda: s.apply([{'op': 'add', 'name': 'temp'}]))
    c = caught(lambda: s.apply([{'op': 'add', 'name': 'temp'}, {'op': 'add', 'name': 'n0'}]))
    return [a, b, c, len(s.snapshot()['nodes']), s.result()]
obs('final-state-size-limits', final_limits)


def forks():
    s = chain()
    idle = s.fork()
    s.begin(['a'])
    s.step(1)
    child = s.fork()
    initial = [s.dumps(), child.dumps()]
    child_report = child.step(1)
    parent_report = s.result()
    next_parent = s.step(1)
    child.apply([{'op': 'remove', 'name': 'b'}])
    parent_end = s.step(4096)
    complete = s.fork()
    s.cancel()
    return [initial, child_report, parent_report, next_parent, parent_end, complete.result(), complete.step(4096), child.snapshot(), caught(child.result), caught(idle.result), idle.snapshot()]
obs('independent-fork-cursors', forks)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def signed(doc):
    doc['sha256'] = hashlib.sha256(canonical(doc['payload']).encode('ascii')).hexdigest()
    return canonical(doc) + '\n'


def checkpoint_states():
    s = ImpactSession(['a', 'b', '\u00e9'], [('b', 'a', 1), ('\u00e9', 'b', 1)], revision=3)
    out = [s.dumps()]
    s.begin([])
    out.append(s.dumps())
    s.begin(['a', 'a'], barriers=['\u00e9', '\u00e9'], max_cost=2)
    out.append(s.dumps())
    s.step(2)
    text = s.dumps()
    out.append(text)
    restored = ImpactSession.loads(text)
    out.extend([restored.dumps(), restored.result(), restored.step(1), s.result(), s.step(1)])
    out.append(ImpactSession.loads(s.dumps()).result())
    pretty = json.dumps(json.loads(text), indent=3, ensure_ascii=False)
    out.append(ImpactSession.loads(pretty).dumps())
    return out
obs('canonical-query-states-and-resume', checkpoint_states)


def base_document():
    s = chain()
    s.begin(['a'])
    s.step(1)
    return json.loads(s.dumps())


def corrupt(mutator, resign=True):
    d = base_document()
    mutator(d)
    text = signed(d) if resign else canonical(d)
    return ImpactSession.loads(text).dumps()

obs('checkpoint-nontext', lambda: ImpactSession.loads(b'{}'))
obs('checkpoint-malformed-json', lambda: ImpactSession.loads('{'))
obs('checkpoint-duplicate-key', lambda: ImpactSession.loads('{"format":"x","format":"y"}'))
obs('checkpoint-nan', lambda: ImpactSession.loads('{"x":NaN}'))
obs('checkpoint-infinity', lambda: ImpactSession.loads('{"x":Infinity}'))
obs('checkpoint-bom', lambda: ImpactSession.loads('\ufeff' + canonical(base_document())))
obs('checkpoint-array-envelope', lambda: ImpactSession.loads('[]'))
obs('checkpoint-extra-envelope-key', lambda: corrupt(lambda d: d.update(extra=1)))
obs('checkpoint-format', lambda: corrupt(lambda d: d.update(format='other')))
obs('checkpoint-boolean-version', lambda: corrupt(lambda d: d.update(version=True)))
obs('checkpoint-version-before-checksum', lambda: corrupt(lambda d: d.update(version=99, sha256='0'*64), False))
obs('checkpoint-schema-before-version', lambda: corrupt(lambda d: d.update(version=99, sha256='INVALID'), False))
obs('checkpoint-checksum-before-state', lambda: corrupt(lambda d: d['payload'].update(nodes=['b', 'a']), False))
obs('checkpoint-node-order', lambda: corrupt(lambda d: d['payload'].update(nodes=['b', 'a', 'c', 'd'])))
obs('checkpoint-edge-order', lambda: corrupt(lambda d: d['payload']['edges'].reverse()))
obs('checkpoint-payload-extra', lambda: corrupt(lambda d: d['payload'].update(extra=1)))
obs('checkpoint-boolean-revision', lambda: corrupt(lambda d: d['payload'].update(revision=True)))
obs('checkpoint-invalid-cost', lambda: corrupt(lambda d: d['payload']['edges'][0].__setitem__(2, 0)))
obs('checkpoint-query-extra', lambda: corrupt(lambda d: d['payload']['query'].update(extra=1)))
obs('checkpoint-duplicate-roots', lambda: corrupt(lambda d: d['payload']['query'].update(changed=['a', 'a'])))
obs('checkpoint-unknown-barrier', lambda: corrupt(lambda d: d['payload']['query'].update(barriers=['absent'])))
obs('checkpoint-boolean-cutoff', lambda: corrupt(lambda d: d['payload']['query'].update(max_cost=True)))
obs('checkpoint-fabricated-prefix', lambda: corrupt(lambda d: d['payload']['query'].update(settled=['b'])))
obs('checkpoint-skipped-prefix', lambda: corrupt(lambda d: d['payload']['query'].update(settled=['a', 'c'])))
obs('checkpoint-repeated-prefix', lambda: corrupt(lambda d: d['payload']['query'].update(settled=['a', 'a'])))
obs('checkpoint-excess-prefix', lambda: corrupt(lambda d: d['payload']['query'].update(settled=['a', 'b', 'c', 'd', 'd'])))
obs('checkpoint-empty-prefix', lambda: corrupt(lambda d: d['payload']['query'].update(settled=[])))


def restore_atomic():
    s = chain(8)
    s.begin(['a'])
    s.step(1)
    out = [s.dumps()]
    d = json.loads(s.dumps())
    d['payload']['query']['settled'] = ['b']
    bad = signed(d)
    out.append(caught(lambda: s.restore(bad, expected_revision=8)))
    out.append(s.dumps())
    out.append(caught(lambda: s.restore('not json', expected_revision=7)))
    out.append(caught(lambda: s.restore('not json', expected_revision=True)))
    out.append(caught(lambda: s.restore('not json', expected_revision=8)))
    out.append(s.step(1))
    older = chain(2)
    older.begin([])
    out.extend([s.restore(older.dumps(), expected_revision=8), s.snapshot(), s.result()])
    idle = ImpactSession(['fresh'], [])
    out.extend([s.restore(idle.dumps()), s.snapshot(), caught(s.result)])
    return out
obs('atomic-restore-and-rewind', restore_atomic)


def file_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        p = root / 'state.json'
        s = chain()
        s.begin(['a'])
        s.step(1)
        out = [s.save(p), p.read_text(encoding='utf8')]
        one, two = ImpactSession.load(str(p)), ImpactSession.load(p)
        out.extend([one.step(1), two.result(), s.result()])
        s.step(4096)
        out.extend([s.save(str(p)), ImpactSession.load(p).result()])
        out.append(caught(lambda: s.save(root / 'missing' / 'state')))
        out.append(caught(lambda: s.save(root)))
        out.append(len(list(root.iterdir())))
        out.append(caught(lambda: ImpactSession.load(root / 'absent')))
        out.append(caught(lambda: ImpactSession.load(root)))
        out.append(caught(lambda: s.save(b'not-a-path')))
        p.write_bytes(b'\xff')
        out.append(caught(lambda: ImpactSession.load(p)))
        p.write_bytes(b'\xef\xbb\xbf' + s.dumps().encode('utf8'))
        out.append(caught(lambda: ImpactSession.load(p)))
        return out
obs('filesystem-persistence', file_roundtrip)


def fake_graph():
    return SimpleNamespace(sources={
        'pkg': SimpleNamespace(imports=['pkg'], name='wrong', excluded=True, imported_by=['noise']),
        'pkg.child': SimpleNamespace(imports=['pkg', 'pkg', 'gone'], name='wrong', excluded=True),
        'script.py': SimpleNamespace(imports={'pkg.child', 'gone'}, imported_by=[]),
        'isolated': SimpleNamespace(imports=[]),
    })


def adapter_isolation():
    graph = fake_graph()
    costs = {('pkg.child', 'pkg'): 4, ('pkg', 'pkg'): 2}
    s = ImpactSession.from_depgraph(graph, costs=costs)
    initial = [s.snapshot(), caught(s.result)]
    costs[('pkg.child', 'pkg')] = 90
    graph.sources['pkg.child'].imports.clear()
    graph.sources.pop('isolated')
    initial.append(s.begin(['pkg']))
    initial.append(s.step(4096))
    initial.append(s.snapshot())
    initial.append(ImpactSession.from_depgraph(graph).snapshot())
    s.apply([{'op': 'remove', 'name': 'script.py'}])
    initial.append(sorted(graph.sources))
    return initial
obs('adapter-retention-and-isolation', adapter_isolation)
obs('adapter-unknown-edge', lambda: ImpactSession.from_depgraph(fake_graph(), costs={('pkg.child', 'gone'): 1}).snapshot())
obs('adapter-ordered-cost-errors', lambda: ImpactSession.from_depgraph(fake_graph(), costs={('pkg', 'isolated'): 1, ('pkg', 'pkg'): False}).snapshot())
obs('adapter-cost-range-before-membership', lambda: ImpactSession.from_depgraph(fake_graph(), costs={('pkg', 'isolated'): False}).snapshot())
obs('adapter-key-shape', lambda: ImpactSession.from_depgraph(fake_graph(), costs={'pkg': 1}).snapshot())
obs('adapter-costs-container', lambda: ImpactSession.from_depgraph(fake_graph(), costs=[]).snapshot())
obs('adapter-topology-before-overrides', lambda: ImpactSession.from_depgraph(SimpleNamespace(sources={'': SimpleNamespace(imports=[])}), costs={('missing', 'other'): 1}).snapshot())


def real_graph(options):
    from pydeps.configs import Config
    from pydeps.depgraph import DepGraph
    args = dict(vars(Config()), dummyname='main')
    args.update(options)
    graph = DepGraph({'main': {'pkg.child': None, 'pkg': None}, 'pkg.child': {'pkg': None}, 'pkg': {}}, None, SimpleNamespace(is_pysource=False, fname=None), **args)
    s = graph.impact_session()
    return [s.snapshot(), s.begin(['pkg']), s.step(4096)]
obs('depgraph-public-delegation', lambda: real_graph({}))
obs('depgraph-render-options', lambda: real_graph({'reverse': True, 'rankdir': 'LR', 'rmprefix': ['pkg'], 'cluster': True}))
obs('depgraph-coalesced-identities', lambda: real_graph({'max_module_depth': 1}))
