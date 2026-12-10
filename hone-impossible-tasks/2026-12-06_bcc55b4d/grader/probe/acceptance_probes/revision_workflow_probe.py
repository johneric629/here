import asyncio
import copy
import json
import pathlib
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from gdocs.managers.batch_operation_manager import BatchOperationManager
from gdocs.managers.replacement_compiler import ReplacementError, compile_replacements
from gdocs.managers.replacement_plan import ReplacementPlan
from gdocs.managers.replacement_preview import render_replacement_plan


def error(e):
    if isinstance(e, ReplacementError):
        return {'error': e.code}
    if isinstance(e, TypeError):
        return {'error': 'TypeError'}
    return {'error': 'error'}


def obs(label, fn):
    try:
        value = fn()
    except Exception as e:
        value = error(e)
    print('OBS ' + label + ': ' + json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')))


def units(s):
    return len(s.encode('utf-16-le')) // 2


def run(text, start):
    return {'startIndex': start, 'endIndex': start + units(text), 'textRun': {'content': text}}


def para(text, start=1):
    return {'startIndex': start, 'endIndex': start + units(text), 'paragraph': {'elements': [run(text, start)]}}


def snap(text='cat cat\n'):
    return {'revisionId': 'rev-pinned', 'body': {'content': [para(text)]}}


def rule(find='cat', replace='rat', id='edit', **kw):
    return dict(id=id, find=find, replace=replace, **kw)


def compile_text(text, rules, **kw):
    return compile_replacements(snap(text), rules, **kw)


def plan(text='cat cat\n', rules=None, **kw):
    return ReplacementPlan.create('doc-probe', snap(text), rules if rules is not None else [rule()], **kw)


def tab(id, text, children=None):
    return {'tabProperties': {'tabId': id}, 'documentTab': {'body': {'content': [para(text)]}}, 'childTabs': children or []}


def tree():
    child = tab('child', 'cat child cat\n')
    child['documentTab']['headers'] = {'head': {'content': [para('cat header\n')]}}
    child['documentTab']['footers'] = {'foot': {'content': [para('cat footer\n')]}}
    child['documentTab']['footnotes'] = {'note': {'content': [para('cat note\n')]}}
    return {'revisionId': 'rev-pinned', 'tabs': [tab('parent', 'cat parent\n', [child]), tab('sibling', 'cat sibling\n')]}


def scopes_case():
    return compile_replacements(tree(), [rule()], scopes=[
        {'tab_id': 'child', 'segment_id': 'note'},
        {'tab_id': 'child', 'segment_id': 'head'},
        {'tab_id': 'child', 'segment_id': 'foot'},
        {'tab_id': 'child'}, {}, {'tab_id': 'parent'},
        {'tab_id': 'child', 'segment_id': 'head'}])


def table_case():
    s = snap()
    s['body']['content'] = [para('cat\n'), {'startIndex': 5, 'endIndex': 24, 'table': {'tableRows': [{'tableCells': [
        {'content': [para('cat\n', 8)]}, {'content': [para('cat\n', 16)]}
    ]}]}}, para('cat\n', 24)]
    return compile_replacements(s, [rule()])


def barriers():
    s = snap()
    s['body']['content'] = [
        {'startIndex': 1, 'endIndex': 19, 'paragraph': {'elements': [
            run('a😀', 1), run('b', 4), run('a', 6), run('b', 8),
            run('a', 9), {'startIndex': 10, 'endIndex': 11, 'inlineObjectElement': {'inlineObjectId': 'image'}},
            run('b', 11), run('a\rb\na', 12), run('b\n', 17)
        ]}}, para('a', 19), para('b\n', 20)]
    return compile_replacements(s, [rule('a😀b', 'joined', 'styled'), rule('ab', 'joined', 'plain')], options={'missing': 'skip'})


obs('basic-descending', lambda: compile_text('cat cat\n', [rule()]))
obs('delete-only', lambda: compile_text('cat and cat\n', [rule(replace='')]))
obs('literal-punctuation', lambda: compile_text('a.b aXb [x] a.b\n', [rule('a.b', '\tline\nnext')]))
obs('no-rescan', lambda: compile_text('cat dog\n', [rule('cat', 'dog', 'one'), rule('dog', 'cat', 'two')]))
obs('folded-astral-endpoints', lambda: compile_text('😀 Straße!\n', [rule('STRASSE', 'Road', match_case=False)]))
obs('fold-boundary-single', lambda: compile_text('ß s SS ﬃ ffi İ i\n', [rule('s', 'z', match_case=False)]))
obs('fold-boundary-ligature', lambda: compile_text('ﬃ ffi fi\n', [rule('fi', 'z', match_case=False)]))
obs('fold-boundary-whole', lambda: compile_text('ﬃ ffi\n', [rule('FFI', 'z', match_case=False)]))
obs('fold-dotted-letter', lambda: compile_text('İ i I i̇\n', [rule('i', 'z', match_case=False)]))
obs('no-normalization', lambda: compile_text('é é\n', [rule('é', 'E')]))
obs('styled-and-barriers', barriers)
obs('table-cell-order', table_case)
obs('nested-segments', scopes_case)
obs('scope-occurrence-order', lambda: compile_replacements(tree(), [rule(occurrence=3)], scopes=[{'tab_id': 'child'}, {'tab_id': 'parent'}]))
obs('default-tab', lambda: compile_replacements(tree(), [rule()]))
obs('missing-tab', lambda: compile_replacements(tree(), [rule()], scopes=[{'tab_id': 'absent'}]))
obs('missing-segment', lambda: compile_replacements(tree(), [rule()], scopes=[{'tab_id': 'parent', 'segment_id': 'head'}]))
obs('self-overlap-error', lambda: compile_text('aaaa\n', [rule('aa', 'x')]))
obs('self-overlap-first', lambda: compile_text('aaaa\n', [rule('aa', 'x')], options={'overlap': 'first_rule'}))
obs('longest-arbitration', lambda: compile_text('abcdabcd\n', [rule('bc', 'short', 'short'), rule('abcd', 'long', 'long')], options={'overlap': 'longest'}))
obs('first-arbitration', lambda: compile_text('abcdabcd\n', [rule('bc', 'short', 'short'), rule('abcd', 'long', 'long')], options={'overlap': 'first_rule'}))
obs('equal-length-tie', lambda: compile_text('abcabc\n', [rule('bc', 'x', 'earlier-rule'), rule('ab', 'y', 'earlier-index')], options={'overlap': 'longest'}))
obs('selection-before-conflict', lambda: compile_text('abcdabcd\n', [rule('abcd', 'x', 'first', occurrence=1), rule('bcd', 'y', 'second', occurrence=2)]))
obs('selection-before-limit', lambda: compile_text('aaaaaa\n', [rule('a', 'x', occurrence=5)], options={'max_matches': 1}))
obs('selected-missing-error', lambda: compile_text('cat\n', [rule(occurrence=2)]))
obs('selected-missing-skip', lambda: compile_text('cat\n', [rule(occurrence=2, missing='skip')]))
obs('limit-before-arbitration', lambda: compile_text('aaaa\n', [rule('aa', 'x')], options={'max_matches': 2, 'overlap': 'first_rule'}))
obs('missing-before-limit', lambda: compile_text('aaaa\n', [rule('a', 'x', 'many'), rule('z', 'x', 'none')], options={'max_matches': 1}))
obs('noop-blocks-overlap', lambda: compile_text('cat\n', [rule('cat', 'cat', 'noop'), rule('at', 'X', 'change')], options={'overlap': 'first_rule'}))
obs('falsy-rule-override', lambda: compile_text('CAT cat\n', [rule(match_case=False)], options={'match_case': True}))
obs('true-rule-override', lambda: compile_text('CAT cat\n', [rule(match_case=True)], options={'match_case': False}))
obs('missing-rule-override', lambda: compile_text('dog\n', [rule(missing='error')], options={'missing': 'skip'}))

invalid_arguments = [
    ('empty-rules', [], {}),
    ('duplicate-identifiers', [rule(), rule()], {}),
    ('unknown-rule-key', [dict(rule(), other=1)], {}),
    ('empty-needle', [rule('')], {}),
    ('newline-needle', [rule('a\nb')], {}),
    ('control-needle', [rule('a\rb')], {}),
    ('surrogate-needle', [rule('\ud800')], {}),
    ('boolean-occurrence', [rule(occurrence=True)], {}),
    ('zero-occurrence', [rule(occurrence=0)], {}),
    ('null-rule-switch', [rule(match_case=None)], {}),
    ('oversized-needle', [rule('😀' * 5001)], {}),
    ('oversized-identifier', [rule(id='x' * 65)], {}),
    ('boolean-limit', [rule()], {'options': {'max_matches': True}}),
    ('excessive-limit', [rule()], {'options': {'max_matches': 501}}),
    ('null-option', [rule()], {'options': {'missing': None}}),
    ('unknown-option', [rule()], {'options': {'extra': True}}),
    ('empty-scopes', [rule()], {'scopes': []}),
    ('empty-tab-selector', [rule()], {'scopes': [{'tab_id': ''}]}),
    ('unknown-selector', [rule()], {'scopes': [{'body': True}]})
]
for label, rules, kw in invalid_arguments:
    obs(label, lambda rules=rules, kw=kw: compile_replacements(snap(), rules, **kw))


def malformed(kind):
    s = snap()
    if kind == 'revision':
        s['revisionId'] = ''
    elif kind == 'finite':
        s['extra'] = float('inf')
    elif kind == 'span':
        s['body']['content'][0]['paragraph']['elements'][0]['endIndex'] += 1
    elif kind == 'overlapping-runs':
        s['body']['content'][0]['paragraph']['elements'].append(run('x', 3))
    elif kind == 'overlapping-paragraphs':
        s['body']['content'].append(para('cat\n', 2))
    elif kind == 'tabs':
        s = tree()
        s['tabs'].append(copy.deepcopy(s['tabs'][0]))
    elif kind == 'surrogate':
        s['extra'] = '\udfff'
    return compile_replacements(s, [rule()])

for name in ['revision', 'finite', 'span', 'overlapping-runs', 'overlapping-paragraphs', 'tabs', 'surrogate']:
    obs('snapshot-' + name, lambda name=name: malformed(name))
obs('argument-before-snapshot', lambda: compile_replacements(None, []))


def persisted():
    p = plan('😀 cat\n', [rule(replace='é\n')])
    q = ReplacementPlan.from_json(p.to_json())
    return {'saved': p.to_json(), 'restored': q.to_json(), 'document': q.document_id, 'revision': q.revision_id, 'compiled': q.compiled}


def detached():
    s = snap('cat\n')
    r = [rule()]
    p = ReplacementPlan.create('doc-probe', s, r)
    saved = p.to_dict()
    q = ReplacementPlan.from_dict(saved)
    saved['snapshot']['body']['content'][0]['paragraph']['elements'][0]['textRun']['content'] = 'dog\n'
    saved['rules'][0]['replace'] = 'external'
    s['body']['content'].clear()
    r[0]['replace'] = 'external'
    exposed = q.compiled
    exposed['requests'].clear()
    exposed['matches'][0]['after'] = 'external'
    exported = q.to_dict()
    exported['snapshot']['revisionId'] = 'external'
    reloaded = ReplacementPlan.from_json(q.to_json())
    return {'original': p.to_json(), 'restored': q.to_json(), 'reloaded': reloaded.compiled}


def bad_saved(kind):
    p = plan()
    d = p.to_dict()
    if kind == 'unknown':
        d['compiled'] = p.compiled
    elif kind == 'missing':
        del d['scopes']
    elif kind == 'version':
        d['version'] = True
    elif kind == 'uncompilable':
        d['rules'][0]['find'] = 'absent'
    elif kind == 'cycle':
        d['snapshot']['extra'] = d
    elif kind == 'nonjson':
        d['snapshot']['extra'] = {1, 2}
    return ReplacementPlan.from_dict(d).to_dict()

obs('canonical-persistence', persisted)
obs('nested-ownership', detached)
obs('constructor-restricted', lambda: ReplacementPlan())
for name in ['unknown', 'missing', 'version', 'uncompilable', 'cycle', 'nonjson']:
    obs('restore-' + name, lambda name=name: bad_saved(name))
obs('duplicate-json-key', lambda: ReplacementPlan.from_json('{"version":1,' + plan().to_json()[1:]).to_dict())
obs('nonfinite-json', lambda: ReplacementPlan.from_json(plan().to_json().replace('"version":1', '"version":NaN')).to_dict())
obs('surrogate-json', lambda: ReplacementPlan.from_json(plan().to_json().replace('doc-probe', '\\ud800')).to_dict())
obs('overdeep-json', lambda: ReplacementPlan.from_json('[' * 2000 + '0' + ']' * 2000).to_dict())
obs('preview-not-persistence', lambda: ReplacementPlan.from_json(render_replacement_plan(plan())).to_dict())


def cyclic_create(which):
    s, r = snap(), [rule()]
    if which == 'snapshot':
        s['extra'] = s
    else:
        r[0]['extra'] = r
    return ReplacementPlan.create('doc-probe', s, r).compiled

obs('cycle-in-snapshot', lambda: cyclic_create('snapshot'))
obs('cycle-in-rules', lambda: cyclic_create('rules'))


def review(**kw):
    p = plan('secret😀secret\n', [rule('secret😀', 'private\n😀', 'wide'), rule('secret', '', 'short')], options={'overlap': 'first_rule'})
    return render_replacement_plan(p, **kw)

obs('review-default', review)
obs('review-shadowed', lambda: review(include_shadowed=True, include_requests=True, preview_units=0))
obs('review-private-unlimited', lambda: review(redact=True, include_requests=True, preview_units=0))
obs('review-private-limited', lambda: review(redact=True, include_requests=True, include_shadowed=True, preview_units=1))
obs('review-empty-plan', lambda: render_replacement_plan(plan('dog\n', [rule(missing='skip')]), include_requests=True))
obs('review-boolean-budget', lambda: review(preview_units=True))
obs('review-negative-budget', lambda: review(preview_units=-1))
obs('review-integer-switch', lambda: review(redact=1))
obs('review-wrong-plan', lambda: render_replacement_plan({}))


class Call:
    def __init__(self, service, kind, result):
        self.service, self.kind, self.result = service, kind, result

    def execute(self):
        s = self.service
        s.threads.append({'kind': self.kind, 'worker': threading.get_ident() != s.owner})
        if s.hook is not None and self.kind == 'snapshot':
            s.hook()
        if s.fail_execute == self.kind:
            raise RuntimeError('offline failure')
        return self.result


class Service:
    def __init__(self, snapshot=None, revision=None, response=None):
        self.snapshot = snapshot if snapshot is not None else snap('😀 Straße!\n')
        self.revision = revision if revision is not None else {'revisionId': 'rev-pinned'}
        self.response = response if response is not None else {'writeControl': {'requiredRevisionId': 'rev-next'}, 'replies': [{'nested': {'values': [1]}}]}
        self.events, self.threads = [], []
        self.owner = threading.get_ident()
        self.fail_build = None
        self.fail_execute = None
        self.hook = None
        self.mutate_body = False

    def documents(self):
        return self

    def get(self, **kwargs):
        self.events.append(['get', copy.deepcopy(kwargs)])
        kind = 'snapshot' if kwargs.get('includeTabsContent') else 'revision'
        if self.fail_build == kind:
            raise RuntimeError('offline build failure')
        return Call(self, kind, self.snapshot if kind == 'snapshot' else self.revision)

    def batchUpdate(self, **kwargs):
        self.events.append(['batchUpdate', copy.deepcopy(kwargs)])
        if self.fail_build == 'batch':
            raise RuntimeError('offline build failure')
        if self.mutate_body:
            kwargs['body']['requests'].clear()
            kwargs['body']['writeControl']['requiredRevisionId'] = 'service-mutation'
        return Call(self, 'batch', self.response)


async def workflow(mode):
    s = Service()
    m = BatchOperationManager(s)
    p = None
    result = None
    try:
        if mode == 'bad-prepare':
            result = await m.prepare_replacements('', [rule()])
        elif mode == 'bad-options':
            result = await m.prepare_replacements('doc-probe', [rule()], options={'max_matches': True})
        elif mode == 'bad-apply':
            result = await m.apply_replacements({'revision_id': 'rev-pinned'})
        else:
            rules = [rule('STRASSE', 'Road', 'street', match_case=False)]
            if mode == 'prepare-build':
                s.fail_build = 'snapshot'
            if mode == 'prepare-execute':
                s.fail_execute = 'snapshot'
            if mode == 'bad-snapshot':
                s.snapshot = {'revisionId': False}
            if mode in ('noop', 'noop-stale'):
                rules = [rule('Road', 'Road', missing='skip')]
            if mode == 'capture-inputs':
                scopes = [{}]
                options = {'match_case': True}
                def mutate():
                    rules[0]['replace'] = 'caller-mutation'
                    rules[0]['find'] = 'absent'
                    scopes[0]['tab_id'] = 'absent'
                    options['missing'] = 'skip'
                s.hook = mutate
                p = await m.prepare_replacements('doc-probe', rules, scopes=scopes, options=options)
                result = p.compiled
            else:
                p = await m.prepare_replacements('doc-probe', rules)
                if mode in ('stale', 'noop-stale'):
                    s.revision = {'revisionId': 'rev-other'}
                if mode == 'bad-revision':
                    s.revision = {'revisionId': 9}
                if mode == 'revision-build':
                    s.fail_build = 'revision'
                if mode == 'revision-execute':
                    s.fail_execute = 'revision'
                if mode == 'batch-build':
                    s.fail_build = 'batch'
                if mode == 'batch-execute':
                    s.fail_execute = 'batch'
                if mode == 'missing-response-fields':
                    s.response = {}
                if mode == 'bad-response':
                    s.response = []
                if mode == 'bad-replies':
                    s.response = {'replies': {}}
                if mode == 'bad-control':
                    s.response = {'writeControl': []}
                if mode == 'bad-echo':
                    s.response = {'writeControl': {'requiredRevisionId': ''}}
                if mode == 'revision-extra-ignored':
                    s.revision = {'revisionId': 'rev-pinned', 'body': 'not a snapshot'}
                if mode == 'restored-apply':
                    p = ReplacementPlan.from_json(p.to_json())
                if mode == 'body-ownership':
                    s.mutate_body = True
                result = await m.apply_replacements(p)
                if mode == 'replay':
                    result = [result, await m.apply_replacements(p)]
                if mode == 'result-ownership':
                    s.response['replies'][0]['nested']['values'].append(2)
                    result['replies'][0]['nested']['values'].append(3)
                    result = {'result': result, 'response': s.response}
    except Exception as e:
        result = error(e)
    return {'result': result, 'events': s.events, 'threads': s.threads, 'compiled': p.compiled if p is not None else None}


for name in [
    'success', 'stale', 'noop', 'noop-stale', 'restored-apply', 'replay',
    'capture-inputs', 'body-ownership', 'result-ownership', 'bad-prepare',
    'bad-options', 'bad-apply', 'prepare-build', 'prepare-execute', 'bad-snapshot',
    'bad-revision', 'revision-build', 'revision-execute', 'batch-build', 'batch-execute',
    'missing-response-fields', 'bad-response', 'bad-replies', 'bad-control', 'bad-echo',
    'revision-extra-ignored'
]:
    obs('service-' + name, lambda name=name: asyncio.run(workflow(name)))


async def segmented_apply():
    s = Service(snapshot=tree())
    m = BatchOperationManager(s)
    p = await m.prepare_replacements('doc-probe', [rule()], scopes=[{'tab_id': 'child', 'segment_id': 'head'}, {'tab_id': 'child'}])
    q = ReplacementPlan.from_dict(p.to_dict())
    result = await m.apply_replacements(q)
    return {'result': result, 'events': s.events, 'threads': s.threads, 'saved': q.to_json()}

obs('service-child-header', lambda: asyncio.run(segmented_apply()))
