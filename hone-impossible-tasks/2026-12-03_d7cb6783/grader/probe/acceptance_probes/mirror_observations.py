import copy
import json
import os
import sys

sys.path.insert(0, os.getcwd())

from pex.resolve.lockfile.mirror_policy import MirrorError, MirrorPolicy
from pex.resolve.lockfile.mirror_plan import MirrorPlan
from pex.resolve.lockfile.mirror_session import MirrorSession
from pex.resolve.lockfile import json_codec


def emit(label, action):
    try:
        value = action()
    except MirrorError as e:
        value = {'error': e.code, 'value_error': isinstance(e, ValueError)}
        if e.code in ('cycle', 'hop-limit', 'unmatched'):
            value['message'] = str(e)
    except Exception:
        value = {'error': 'error'}
    print('OBS ' + label + ': ' + json.dumps(value, sort_keys=True, separators=(',', ':')))


def rule(name, source='https://old.example/packages/', target='https://mirror.example/packages/', **kw):
    return dict({'id': name, 'from': source, 'to': target}, **kw)


def policy(rules=(), **kw):
    return MirrorPolicy.from_json(json.dumps(dict({'version': 1, 'rules': list(rules)}, **kw)))


def rewrite(p, url='https://old.example/packages/demo-1-py3-none-any.whl', project='Demo'):
    result = p.rewrite(url, project)
    return {'url': result.url, 'trace': result.rule_ids, 'tuple_trace': isinstance(result.rule_ids, tuple)}


emit('default-document', lambda: policy().as_json_data())
emit('one-hop-boundary', lambda: rewrite(policy([rule('move')], max_hops=1)))
emit('zero-hop-empty', lambda: rewrite(policy(max_hops=0)))
emit('zero-hop-barrier', lambda: rewrite(policy([rule('stay', target=None)], max_hops=0, require_match=True)))
emit('zero-hop-denied', lambda: rewrite(policy([rule('move')], max_hops=0)))
emit('identity-before-budget', lambda: rewrite(policy([rule('same', target='https://old.example/packages/')], max_hops=0)))
chain = [rule('first', target='https://staging.example/p/'), rule('second', 'https://staging.example/p/', 'https://mirror.example/final/')]
emit('two-hop-boundary', lambda: rewrite(policy(chain, max_hops=2)))
emit('second-hop-denied', lambda: rewrite(policy(chain, max_hops=1)))
emit('terminal-barrier', lambda: rewrite(policy(chain + [rule('stop', 'https://mirror.example/', None)], max_hops=2)))
emit('return-cycle', lambda: rewrite(policy([rule('out'), rule('back', 'https://mirror.example/packages/', 'https://old.example/packages/')], max_hops=1)))
emit('growing-chain', lambda: rewrite(policy([rule('grow', target='https://old.example/packages/deeper/')], max_hops=3)))
emit('unmatched-normalized', lambda: rewrite(policy(require_match=True), project='My__Demo.Name'))
emit('matched-then-terminal', lambda: rewrite(policy([rule('move')], require_match=True)))
emit('hash-fragment-removal', lambda: rewrite(policy([rule('move')]), 'https://old.example/packages/demo.whl?token=a%2Fb#sha256=abcdef'))
emit('retained-fragment', lambda: rewrite(policy([rule('move')]), 'https://old.example/packages/demo.zip?x=1&x=2#subdirectory=src'))
emit('mixed-fragment', lambda: rewrite(policy([rule('move')]), 'https://old.example/packages/demo.zip#sha256=abcdef&subdirectory=src'))

selection = [rule('scoped-short', 'https://old.example/', 'https://scoped.example/', projects=['Demo']), rule('wild-long', 'https://old.example/packages/', 'https://wild.example/')]
emit('scope-before-length', lambda: rewrite(policy(selection)))
emit('scope-exclusion', lambda: rewrite(policy(selection), project='Other'))
emit('longest-before-order', lambda: rewrite(policy([rule('long'), rule('short', 'https://old.example/', 'https://short.example/')])))
emit('last-tie-wins', lambda: rewrite(policy([rule('earlier'), rule('later', target='https://last.example/')])) )
emit('scoped-barrier', lambda: rewrite(policy([rule('keep', 'https://old.example/', None, projects=['DEMO']), rule('move')], require_match=True)))
emit('normalized-scope', lambda: rewrite(policy([rule('scope', projects=['my.demo', 'My__Demo', 'z', 'A'])]), project='MY--DEMO'))
emit('prefix-boundary', lambda: rewrite(policy([rule('move')]), 'https://old.example/packages-old/a.whl'))
emit('literal-escape-match', lambda: rewrite(policy([rule('escaped', 'https://old.example/p%20a/', 'https://mirror.example/p/')]), 'https://old.example/p%20a/x.whl'))
emit('literal-escape-case', lambda: rewrite(policy([rule('escaped', 'https://old.example/p%2Fa/', 'https://mirror.example/p/')]), 'https://old.example/p%2fa/x.whl'))
emit('literal-path-segments', lambda: rewrite(policy([rule('move')]), 'https://old.example/packages/../other//x.whl'))
emit('credentials-allowed', lambda: rewrite(policy(), 'https://user:secret@old.example:443/a?b=c#subdirectory=s'))
emit('empty-url-path', lambda: rewrite(policy(), 'https://old.example'))
emit('ipv-six-prefix', lambda: rewrite(policy([rule('ipv', 'https://[::1]:443/p/', 'http://[::2]:80/q/')]), 'https://[::1]:443/p/x.whl'))


def independent_policy():
    data = {'version': 1, 'rules': [rule('scoped', projects=['Z', 'my.demo', 'MY__DEMO', 'a'])]}
    p = MirrorPolicy.from_json_data(data)
    data['rules'][0]['projects'].append('injected')
    data['rules'][0]['to'] = 'https://changed.example/'
    exported = p.as_json_data()
    exported['rules'][0]['projects'].clear()
    exported['rules'].clear()
    return p.as_json_data()


emit('policy-container-isolation', independent_policy)


def readonly_policy():
    p = policy([rule('move')])
    result = p.rewrite('https://old.example/packages/x.whl', 'demo')
    outcomes = []
    for obj, name, value in [(p, 'max_hops', 0), (p, 'version', 7), (p, 'rules', ()), (result, 'url', 'https://changed.example/x'), (result, 'rule_ids', ())]:
        try:
            setattr(obj, name, value)
            outcomes.append('assigned')
        except Exception:
            outcomes.append('error')
    return {'assignments': outcomes, 'policy': p.as_json_data(), 'result': [result.url, result.rule_ids]}


emit('read-only-policy-result', readonly_policy)

invalid_documents = [
    ('broken-json', '{'),
    ('duplicate-root', '{"version":1,"version":1,"rules":[]}'),
    ('duplicate-rule', '{"version":1,"rules":[{"id":"x","from":"https://h/p/","to":null,"to":null}]}'),
    ('array-root', '[]'),
    ('missing-rules', '{"version":1}'),
    ('missing-version', '{"rules":[]}'),
]
for label, text in invalid_documents:
    emit('schema-' + label, lambda text=text: MirrorPolicy.from_json(text).as_json_data())

invalid_data = [
    ('boolean-version', {'version': True}), ('float-version', {'version': 1.0}),
    ('text-version', {'version': '1'}), ('other-version', {'version': 2}),
    ('boolean-hops', {'max_hops': False}), ('float-hops', {'max_hops': 1.0}),
    ('negative-hops', {'max_hops': -1}), ('excess-hops', {'max_hops': 65}),
    ('numeric-match', {'require_match': 1}), ('unknown-member', {'extra': None}),
    ('null-rules', {'rules': None}), ('object-rules', {'rules': {}}),
    ('duplicate-id', {'rules': [rule('x'), rule('x')]}),
    ('empty-id', {'rules': [rule('')]}), ('long-id', {'rules': [rule('x' * 65)]}),
    ('unicode-id', {'rules': [rule('é')]}), ('newline-id', {'rules': [rule('x\n')]}),
    ('unknown-rule-member', {'rules': [rule('x', priority=1)]}),
    ('empty-projects', {'rules': [rule('x', projects=[])]}),
    ('text-projects', {'rules': [rule('x', projects='demo')]}),
    ('invalid-project', {'rules': [rule('x', projects=['-demo'])]}),
    ('nontext-project', {'rules': [rule('x', projects=[7])]}),
    ('too-many-rules', {'rules': [rule('r' + str(i)) for i in range(257)]}),
]
for label, patch in invalid_data:
    data = dict({'version': 1, 'rules': []}, **patch)
    emit('schema-' + label, lambda data=data: MirrorPolicy.from_json(json.dumps(data)).as_json_data())

bad_prefixes = [
    'HTTPS://host/p/', 'ftp://host/p/', 'https://host', 'https://host/p',
    'https:///p/', 'https://u@host/p/', 'https://u:p@host/p/',
    'https://host/p/?', 'https://host/p/#', 'https://host:/p/',
    'https://host:0/p/', 'https://host:65536/p/', 'https://host:abc/p/',
    'https://host:1.0/p/', 'https://[::1/p/', 'https://host/p a/',
    'https://host/é/', 'https://host/p\x7f/',
]
for i, prefix in enumerate(bad_prefixes):
    emit('prefix-source-' + str(i), lambda prefix=prefix: policy([rule('bad', source=prefix)]).as_json_data())
    emit('prefix-target-' + str(i), lambda prefix=prefix: policy([rule('bad', target=prefix)]).as_json_data())

for i, url in enumerate([None, 1, '', 'file:///a.whl', 'HTTPS://h/a', 'https:///a', 'https://h:/a', 'https://h:0/a', 'https://h:65536/a', 'https://h/a b', 'https://h/é', 'https://h/a\n', 'https://[::1/a']):
    emit('url-argument-' + str(i), lambda url=url: rewrite(policy(require_match=True), url))
for i, project in enumerate([None, 1, '', '-demo', 'demo-', 'demo name', 'é']):
    emit('project-argument-' + str(i), lambda project=project: rewrite(policy(require_match=True), project=project))

emit('maximum-policy-bounds', lambda: {'hops': policy(max_hops=64).max_hops, 'rules': len(policy([rule('r' + str(i), target=None) for i in range(256)]).as_json_data()['rules'])})


def lock_data():
    return {
        'pex_version': '2.33.0', 'style': 'strict', 'requires_python': [],
        'target_systems': [], 'pip_version': '24.3.1', 'resolver_version': 'pip-2020-resolver',
        'requirements': ['alpha==1', 'beta==2'], 'constraints': [],
        'allow_prereleases': False, 'allow_wheels': True, 'allow_builds': True,
        'prefer_older_binary': False, 'use_pep517': None, 'build_isolation': True,
        'transitive': True,
        'locked_resolves': [{'platform_tag': None, 'locked_requirements': [
            {'project_name': 'alpha', 'version': '1', 'requires_dists': [], 'requires_python': '>=3.8',
             'artifacts': [{'url': 'https://old.example/packages/alpha-1-py3-none-any.whl', 'algorithm': 'sha256', 'hash': 'a' * 64}]},
            {'project_name': 'beta', 'version': '2', 'requires_dists': [], 'requires_python': None,
             'artifacts': [{'url': 'https://old.example/packages/beta-2-py3-none-any.whl', 'algorithm': 'sha256', 'hash': 'b' * 64}]}
        ]}]
    }


def make_lock(data=None):
    return json_codec.loads(json.dumps(lock_data() if data is None else data))


def make_plan():
    return MirrorPlan.create(make_lock(), policy([rule('move')]))


def plan_identity():
    lock = make_lock()
    p = policy([rule('move')])
    a = MirrorPlan.create(lock, p)
    b = MirrorPlan.create(lock, MirrorPolicy.from_json(json.dumps(p.as_json_data(), indent=3)))
    c = MirrorPlan.create(lock, policy([rule('other-id')]))
    return {'total': a.total, 'equivalent': a.digest == b.digest, 'trace-sensitive': a.digest != c.digest, 'hex-length': len(a.digest), 'hexadecimal': all(ch in '0123456789abcdef' for ch in a.digest)}


emit('plan-identity-relations', plan_identity)
for i, value in enumerate([-1, True, 1.0, '0', None, 200]):
    emit('event-index-' + str(i), lambda value=value: make_plan().event(value))
    emit('snapshot-cursor-' + str(i), lambda value=value: make_plan().snapshot(value))
for i, mode in enumerate(['unknown', '', None, True, 1]):
    emit('plan-mode-' + str(i), lambda mode=mode: MirrorPlan.create(make_lock(), policy(), mode=mode).total)
emit('plan-lock-type', lambda: MirrorPlan.create({}, policy()).total)
emit('plan-policy-type', lambda: MirrorPlan.create(make_lock(), {}).total)
emit('session-plan-type', lambda: MirrorSession.create({}).cursor)
emit('session-callback-type', lambda: MirrorSession.create(make_plan(), on_event=4).cursor)


def eager_error():
    return MirrorPlan.create(make_lock(), policy(require_match=True)).total


emit('planning-eager-rewrite', eager_error)


def conflict(same):
    data = lock_data()
    artifacts = data['locked_resolves'][0]['locked_requirements'][0]['artifacts']
    artifacts.append({'url': 'https://second.example/packages/alpha-1-py3-none-any.whl', 'algorithm': 'sha256', 'hash': ('a' if same else 'c') * 64})
    p = policy([rule('first'), rule('second', 'https://second.example/packages/', 'https://mirror.example/packages/')])
    plan = MirrorPlan.create(make_lock(data), p)
    return {'total': plan.total}


emit('different-fingerprints', lambda: conflict(False))
emit('equal-fingerprints', lambda: conflict(True))


def progress():
    plan = make_plan()
    seen = []
    holder = []
    def callback(event):
        seen.append(holder[0].cursor)
    session = MirrorSession.create(plan, on_event=callback)
    holder.append(session)
    states = [[session.cursor, session.total, session.done]]
    session.step(0)
    states.append([session.cursor, session.total, session.done])
    session.step()
    states.append([session.cursor, session.total, session.done])
    checkpoint = json.loads(json.dumps(session.checkpoint()))
    resumed_seen = []
    resumed = MirrorSession.create(plan, checkpoint=checkpoint, on_event=lambda event: resumed_seen.append('event'))
    checkpoint['cursor'] = 0
    states.append([resumed.cursor, resumed.total, resumed.done])
    resumed.step(100)
    resumed.step(100)
    states.append([resumed.cursor, resumed.total, resumed.done])
    states.append([session.cursor, session.total, session.done])
    fresh = resumed.checkpoint()
    fresh['cursor'] = 0
    return {'states': states, 'callback-cursors': seen, 'resumed-callbacks': resumed_seen, 'checkpoint-cursor': resumed.checkpoint()['cursor'], 'checkpoint-version': resumed.checkpoint()['version']}


emit('portable-resume-progress', progress)


def invalid_step(value):
    session = MirrorSession.create(make_plan())
    try:
        session.step(value)
    except MirrorError as e:
        return {'error': e.code, 'cursor': session.cursor, 'done': session.done}
    return {'cursor': session.cursor, 'done': session.done}


for i, value in enumerate([-1, True, False, 1.0, '1', None]):
    emit('step-count-' + str(i), lambda value=value: invalid_step(value))


def entry_resume():
    lock = make_lock()
    before = json_codec.as_json_data(lock)
    p = policy([rule('move')])
    session = lock.mirror(p)
    session.step(1)
    resumed = lock.mirror(p, checkpoint=json.loads(json.dumps(session.checkpoint())))
    resumed.step(20)
    return {'first': session.cursor, 'resumed': resumed.cursor, 'total': resumed.total, 'done': resumed.done, 'input-unchanged': before == json_codec.as_json_data(lock)}


emit('lock-entry-resumption', entry_resume)


def empty_session():
    data = lock_data()
    data['requirements'] = []
    data['locked_resolves'] = []
    session = make_lock(data).mirror(policy(require_match=True))
    session.step(5)
    resumed = MirrorSession.create(MirrorPlan.create(make_lock(data), policy(require_match=True)), checkpoint=json.loads(json.dumps(session.checkpoint())))
    return {'cursor': resumed.cursor, 'total': resumed.total, 'done': resumed.done}


emit('empty-lock-completion', empty_session)
