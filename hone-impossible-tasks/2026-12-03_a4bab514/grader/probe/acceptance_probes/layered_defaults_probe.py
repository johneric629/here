import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import click
from click.testing import CliRunner
from click.default_layers import DefaultLayers, MASK, DefaultResolution
from click.default_reports import capture_defaults, DefaultReport


def emit(label, value):
    print('OBS ' + label + ': ' + json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def category(exc):
    if isinstance(exc, TypeError):
        return 'error TypeError'
    if isinstance(exc, ValueError):
        return 'error ValueError'
    return 'error'


def run(label, fn):
    try:
        emit(label, fn())
    except BaseException as exc:
        emit(label, category(exc))


def store(rules, name='base'):
    s = DefaultLayers()
    s.set_layer(name, rules)
    return s


def resolution(s, path, name):
    r = s.resolve(path, name)
    value = {'kind': 'masked'} if r.value is MASK else {'kind': 'factory'} if callable(r.value) else {'kind': 'literal', 'data': r.value}
    return {'state': r.state, 'value': value, 'layer': r.layer, 'selector': r.selector, 'public_type': isinstance(r, DefaultResolution)}


def empty_case():
    s = DefaultLayers()
    return [s.revision, s.names(), resolution(s, (), 'absent'), capture_defaults(s).to_json(), capture_defaults(None, ('x',)).to_json()]
run('empty-stores', empty_case)


def matching_case():
    s = store([
        (('**',), {'global_value': 1, 'choice': 'everywhere'}),
        ((), {'root_only': 2, 'choice': 'root'}),
        (('*',), {'one_segment': 3}),
        (('build', '**'), {'choice': 'branch', 'branch_only': 4}),
        (('build', '*'), {'choice': 'child'}),
        (('build', 'docs', '**'), {'choice': 'docs'}),
        (('Build',), {'case_only': 5}),
    ])
    paths = [(), ('build',), ('build', 'docs'), ('build', 'docs', 'all'), ('build', 'web'), ('serve',), ('Build',), ('*',), ('**',), ('**', 'x')]
    return [[p, s.names(p), resolution(s, p, 'choice')] for p in paths]
run('wildcard-boundaries', matching_case)


def specificity_case():
    s = store([
        (('a', '**'), {'x': 'literal-short', 'keep': 7}),
        (('*', '*', '*'), {'x': 'long-wild'}),
        (('a', '*', '**'), {'x': 'literal-long'}),
        (('*', 'b', '**'), {'x': 'later-tie'}),
        (('a', 'b', '*'), {'other': 8}),
        (('a', 'b', '**'), {'x': MASK}),
        (('a', 'b', 'c'), {'other': 9}),
    ])
    return [[p, s.names(p), resolution(s, p, 'x'), resolution(s, p, 'keep'), resolution(s, p, 'other')] for p in [('a',), ('a', 'z'), ('a', 'z', 'c'), ('q', 'b', 'c'), ('a', 'b'), ('a', 'b', 'c')]]
run('specificity-and-omissions', specificity_case)


def tied_case():
    s = store([(('a', '*'), {'x': 11}), (('*', 'b'), {'x': 12}), (('a', '*', '**'), {'x': 13}), (('a', 'b'), {'y': 14})])
    return [resolution(s, ('a', 'b'), 'x'), resolution(s, ('a', 'b', 'c'), 'x')]
run('later-rule-ties', tied_case)


def priority_case():
    s = store([(('a', 'b'), {'x': 1, 'retained': 2})], 'Site')
    s.set_layer(' site ', [(('**',), {'x': 3})])
    out = [[s.revision, resolution(s, ('a', 'b'), 'x')]]
    s.set_layer('Site', [(('a', 'b'), {'x': 4, 'retained': 5})])
    out.append([s.revision, resolution(s, ('a', 'b'), 'x'), resolution(s, ('a', 'b'), 'retained')])
    out.append([s.remove_layer('missing'), s.revision])
    out.append([s.remove_layer('Site'), s.revision])
    s.set_layer('Site', [(('a', 'b'), {'x': 6})])
    out.append([s.revision, resolution(s, ('a', 'b'), 'x'), s.names(('a', 'b'))])
    s.set_layer('Site', [(('a', 'b'), {'x': 6})])
    out.append(s.revision)
    s.set_layer('Site', [])
    out.append([s.revision, resolution(s, ('a', 'b'), 'x')])
    return out
run('layer-priority-replacement', priority_case)


def invalidation_case():
    s = DefaultLayers()
    old = s.resolve(('deploy',), 'port')
    out = [resolution(s, ('deploy',), 'port')]
    s.set_layer('base', [(('deploy', '**'), {'port': 8100})])
    out.append(resolution(s, ('deploy',), 'port'))
    saved = s.resolve(('deploy',), 'port')
    s.set_layer('overlay', [(('deploy',), {'port': MASK})])
    out.append(resolution(s, ('deploy',), 'port'))
    out.append(s.names(('deploy',)))
    s.remove_layer('overlay')
    out.append(resolution(s, ('deploy',), 'port'))
    s.remove_layer('base')
    out.append(resolution(s, ('deploy',), 'port'))
    out.append([old.state, old.value, saved.state, saved.value, s.revision])
    return out
run('cached-state-transitions', invalidation_case)


def ownership_case():
    calls = []
    def factory():
        calls.append('called')
        return 'fresh'
    shared = {'items': ['original']}
    values = {'payload': [shared, shared], 'factory': factory, 'null': None, 'masked': MASK, 'empty': '', 'off': False}
    pair = [(), values]
    rules = [pair]
    s = store(rules)
    shared['items'].append('input-edit')
    values['new_name'] = 4
    pair[0] = ('elsewhere',)
    rules.clear()
    first = s.resolve((), 'payload')
    first.value[0]['items'].append('result-edit')
    return [s.names(), resolution(s, (), 'payload'), first.value, s.resolve((), 'factory').value is factory, s.resolve((), 'masked').value is MASK, resolution(s, (), 'null'), resolution(s, (), 'empty'), resolution(s, (), 'off'), calls]
run('literal-ownership', ownership_case)


def readonly_case():
    s = store([((), {'x': 4})])
    r = s.resolve((), 'x')
    ctx = click.Context(click.Command('sample'), default_layers=s)
    attempts = []
    for obj, field, value in [(s, 'revision', 99), (r, 'state', 'missing'), (r, 'value', 99), (r, 'layer', 'other'), (r, 'selector', ('other',)), (ctx, 'default_layers', None), (ctx, 'default_layer_path', ('other',))]:
        try:
            setattr(obj, field, value)
            attempts.append('assigned')
        except BaseException:
            attempts.append('error')
    return [attempts, s.revision, resolution(s, (), 'x'), ctx.default_layers is s, ctx.default_layer_path]
run('read-only-properties', readonly_case)


def rejected_case(name, rules):
    s = store([((), {'x': {'items': ['retained']}})])
    previous = s.resolve((), 'x')
    before = capture_defaults(s)
    try:
        s.set_layer(name, rules)
        outcome = 'returned'
    except BaseException as exc:
        outcome = category(exc)
    return [outcome, s.revision, previous.value, before.to_json(), capture_defaults(s).to_json()]

cycle = []
cycle.append(cycle)
class IntChild(int):
    pass
class DictChild(dict):
    pass
bad_cases = [
    ('bad-layer-type', 2, []),
    ('empty-layer-name', '', []),
    ('bad-rule-container', 'base', iter([])),
    ('short-rule-pair', 'base', [((),)]),
    ('long-rule-pair', 'base', [((), {}, 3)]),
    ('list-selector', 'base', [([], {})]),
    ('empty-selector-segment', 'base', [(('',), {})]),
    ('numeric-selector-segment', 'base', [((3,), {})]),
    ('interior-recursive-wildcard', 'base', [(('**', 'x'), {})]),
    ('nonplain-values', 'base', [((), DictChild(x=1))]),
    ('numeric-parameter-name', 'base', [((), {1: 2})]),
    ('hyphenated-parameter-name', 'base', [((), {'bad-name': 2})]),
    ('unicode-parameter-name', 'base', [((), {'naïve': 2})]),
    ('newline-parameter-name', 'base', [((), {'x\n': 2})]),
    ('tuple-literal', 'base', [((), {'x': (1, 2)})]),
    ('bytes-literal', 'base', [((), {'x': b'a'})]),
    ('set-literal', 'base', [((), {'x': {1, 2}})]),
    ('subclass-literal', 'base', [((), {'x': IntChild(3)})]),
    ('numeric-tree-key', 'base', [((), {'x': {1: 'a'}})]),
    ('nested-sentinel', 'base', [((), {'x': [MASK]})]),
    ('nested-factory', 'base', [((), {'x': {'child': lambda: 1}})]),
    ('infinite-literal', 'base', [((), {'x': float('inf')})]),
    ('nan-literal', 'base', [((), {'x': [float('nan')]})]),
    ('cyclic-literal', 'base', [((), {'x': cycle})]),
    ('late-replacement-fault', 'base', [((), {'x': 88}), (('valid',), {'bad-name': 7})]),
    ('late-insertion-fault', 'new', [((), {'x': 88}), (('valid',), {'x': object()})]),
]
for label, name, rules in bad_cases:
    run(label, lambda name=name, rules=rules: rejected_case(name, rules))


def query_errors():
    s = DefaultLayers()
    actions = [lambda: s.names([]), lambda: s.names(('',)), lambda: s.names((1,)), lambda: s.resolve((), ''), lambda: s.resolve((), 3), lambda: s.resolve((), '1abc'), lambda: s.remove_layer(''), lambda: s.remove_layer(None), lambda: capture_defaults({}, ()), lambda: capture_defaults(None, []), lambda: capture_defaults(None, ('',)), lambda: capture_defaults(None, (1,))]
    out = []
    for action in actions:
        try:
            out.append(action())
        except BaseException as exc:
            out.append(category(exc))
    return [out, s.revision]
run('invalid-query-inputs', query_errors)


def report_case():
    events = []
    def factory():
        events.append('evaluated')
        return 90
    payload = {'kind': 'factory', 'items': ['été', {'text': 'a\nb\t"'}], 'zero': 0, 'no': False, 'null': None}
    s = store([(('build', '**'), {'z_mask': MASK, 'a_factory': factory, 'payload': payload}), (('elsewhere',), {'unmatched': 4})], '配置')
    r = capture_defaults(s, ('build', 'docs'))
    initial = r.to_json()
    exported = r.to_dict()
    exported['path'].append('edit')
    exported['revision'] = 100
    for entry in exported['entries']:
        entry['selector'].append('edit')
        if entry['name'] == 'payload':
            entry['value']['data']['items'][1]['text'] = 'export-edit'
        else:
            entry['value']['kind'] = 'edit'
    exported['entries'].clear()
    payload['items'][0] = 'input-edit'
    s.set_layer('配置', [])
    s.set_layer('later', [(('**',), {'new_name': 7})])
    return {'public_type': isinstance(r, DefaultReport), 'initial': initial, 'again': r.to_json(), 'dict': r.to_dict(), 'current': capture_defaults(s, ('build', 'docs')).to_json(), 'events': events}
run('detached-provenance-exports', report_case)


def deep_case():
    value = 'bottom'
    for i in range(1400):
        value = [value]
    path = tuple('node' for _ in range(350))
    s = store([(('*', '**'), {'tree': value})])
    r = s.resolve(path, 'tree')
    report = capture_defaults(s, path)
    data = report.to_dict()['entries'][0]['value']['data']
    def dimensions(x):
        depth = 0
        while isinstance(x, list):
            depth += 1
            x = x[0]
        return [depth, x]
    return [dimensions(r.value), dimensions(data), len(report.to_dict()['path']), s.names(path)]
run('deep-trees-and-paths', deep_case)


def source(ctx, name):
    value = ctx.get_parameter_source(name)
    return None if value is None else value.name


def invocation_case(raw, args=(), env_value=None, mapping=None, attach='invoke'):
    s = store([((), {'jobs': raw})])
    @click.command(context_settings={'default_layers': s} if attach == 'settings' else {})
    @click.option('--jobs', type=int, default=3, envvar='CLICK_ACCEPTANCE_JOBS')
    @click.pass_context
    def cli(ctx, jobs):
        return {'jobs': jobs, 'source': source(ctx, 'jobs'), 'path': ctx.default_layer_path, 'same_store': ctx.default_layers is s, 'report': ctx.default_report().to_dict()}
    extra = {} if attach == 'settings' else {'default_layers': s}
    if mapping is not None:
        extra['default_map'] = mapping
    result = CliRunner().invoke(cli, list(args), env={'CLICK_ACCEPTANCE_JOBS': env_value}, standalone_mode=False, **extra)
    if result.exception is not None:
        return {'error': category(result.exception)}
    return result.return_value

run('layer-value-source', lambda: invocation_case('17'))
run('settings-keyword-forwarding', lambda: invocation_case('18', attach='settings'))
run('legacy-map-priority', lambda: invocation_case('17', mapping={'jobs': '22'}))
run('environment-priority', lambda: invocation_case('17', env_value='23', mapping={'jobs': '22'}))
run('command-line-priority', lambda: invocation_case('17', args=['--jobs', '24'], env_value='23', mapping={'jobs': '22'}))
run('explicit-null-default', lambda: invocation_case(None))
run('masked-own-default', lambda: invocation_case(MASK))
run('masked-map-default', lambda: invocation_case(MASK, mapping={'jobs': '22'}))
run('masked-environment-value', lambda: invocation_case(MASK, env_value='23'))
run('masked-command-line-value', lambda: invocation_case(MASK, args=['--jobs', '24']))


def factory_case():
    events = []
    def factory():
        events.append('factory')
        return ('6', '7')
    s = store([((), {'pair': factory})])
    @click.command()
    @click.option('--pair', type=int, nargs=2)
    @click.pass_context
    def cli(ctx, pair):
        return [pair, source(ctx, 'pair'), ctx.default_report().to_dict()]
    before = capture_defaults(s).to_json()
    result = CliRunner().invoke(cli, [], default_layers=s, standalone_mode=False)
    return [before, events, result.return_value, None if result.exception is None else category(result.exception), capture_defaults(s).to_json()]
run('factory-return-conversion', factory_case)


def varied_parameters():
    s = store([((), {'item': ['a', 'b'], 'pair': ['4', '5'], 'flag': True, 'count': 7, 'target': 'destination'})])
    @click.command()
    @click.option('--item', multiple=True)
    @click.option('--pair', type=int, nargs=2)
    @click.option('--flag/--no-flag', default=False)
    @click.option('--count', count=True)
    @click.argument('target')
    @click.pass_context
    def cli(ctx, **kwargs):
        return [kwargs, {k: source(ctx, k) for k in sorted(kwargs)}]
    result = CliRunner().invoke(cli, [], default_layers=s, standalone_mode=False)
    return result.return_value if result.exception is None else category(result.exception)
run('argument-and-multivalue-defaults', varied_parameters)


def help_case():
    events = []
    def factory():
        events.append('factory')
        return 9
    s = store([((), {'jobs': 8, 'hidden_default': MASK, 'dynamic': factory, 'text': ''})])
    @click.command()
    @click.option('--jobs', type=int, default=3, show_default=True)
    @click.option('--hidden-default', default=6, show_default=True)
    @click.option('--dynamic', type=int, default=1, show_default=True)
    @click.option('--text', default='legacy', show_default=True)
    def cli(**kwargs):
        events.append('command')
    result = CliRunner().invoke(cli, ['--help'], default_layers=s, terminal_width=120, color=False)
    return [result.exit_code, [line.strip() for line in result.output.splitlines() if line.strip().startswith('--')], events]
run('help-default-rendering', help_case)


def live_context_case():
    s = store([(('deploy', '**'), {'port': 8100})])
    root = click.Context(click.Command('root'), info_name='ignored-root', default_layers=s)
    child = click.Context(click.Command('internal-name'), parent=root, info_name='deploy')
    grandchild = click.Context(click.Command('leaf'), parent=child, info_name='docs')
    before = child.default_report()
    out = [[root.default_layer_path, child.default_layer_path, grandchild.default_layer_path, child.default_layers is s, child.lookup_default('port')]]
    s.set_layer('overlay', [(('deploy',), {'port': MASK})])
    out.append([child.lookup_default('port'), resolution(s, ('deploy',), 'port')])
    s.remove_layer('overlay')
    out.append([child.lookup_default('port'), grandchild.lookup_default('port'), child.default_report().to_dict(), before.to_dict()])
    s.set_layer('base', [(('deploy', '**'), {'port': 8200})])
    out.append([child.lookup_default('port'), grandchild.lookup_default('port')])
    return out
run('bound-context-live-removal', live_context_case)


def nested_case(turbo=False):
    s = store([(('build', 'docs'), {'jobs': 2}), (('build', 'alias'), {'jobs': 4}), (('unvisited',), {'unknown_name': 9})])
    events = []
    @click.group()
    @click.option('--turbo', is_flag=True)
    @click.pass_context
    def root(ctx, turbo):
        events.append(['root', ctx.default_layer_path])
        if turbo:
            s.set_layer('runtime', [(('build', '*'), {'jobs': 16})])
    @root.group()
    @click.pass_context
    def build(ctx):
        events.append(['group', ctx.default_layer_path])
    @click.command('different-internal-name')
    @click.option('--jobs', type=int, default=1)
    @click.pass_context
    def leaf(ctx, jobs):
        events.append(['leaf', ctx.default_layer_path, jobs, ctx.default_layers is s])
        return ctx.default_report().to_dict()
    build.add_command(leaf, 'docs')
    build.add_command(leaf, 'alias')
    args = ['--turbo'] if turbo else []
    args += ['build', 'alias']
    result = CliRunner().invoke(root, args, default_layers=s, standalone_mode=False, prog_name='outer-display')
    return [events, result.return_value, None if result.exception is None else category(result.exception)]
run('nested-alias-paths', nested_case)
run('parent-callback-live-replacement', lambda: nested_case(True))


def normalization_case():
    s = store([(('Mixed',), {'jobs': 7}), (('mixed',), {'jobs': 8})])
    @click.group(context_settings={'token_normalize_func': str.lower})
    def root():
        pass
    @click.command()
    @click.option('--jobs', type=int)
    @click.pass_context
    def child(ctx, jobs):
        return [ctx.default_layer_path, jobs, ctx.default_report().to_dict()]
    root.add_command(child, 'Mixed')
    result = CliRunner().invoke(root, ['Mixed'], default_layers=s, standalone_mode=False)
    return result.return_value if result.exception is None else category(result.exception)
run('case-sensitive-selectors', normalization_case)


def validation_case(mode):
    events = []
    def eager(ctx, param, value):
        events.append('eager')
        return value
    class TrackedType(click.ParamType):
        name = 'tracked'
        def convert(self, value, param, ctx):
            events.append('conversion')
            return value
    @click.command()
    @click.option('--touch', is_flag=True, is_eager=True, callback=eager)
    @click.option('--required-value', required=True)
    @click.option('--ask', prompt=True)
    @click.option('--converted', type=TrackedType(), default='value')
    def cli(**kwargs):
        events.append('command')
    s = store([((), {'unknown_name': 1})])
    args = ['--help'] if mode == 'help' else ['--touch']
    result = CliRunner().invoke(cli, args, input='answer\n', default_layers=s, standalone_mode=False)
    return {'events': events, 'error': result.exception is not None, 'exit_code': result.exit_code, 'prompt_lines': [line for line in result.output.splitlines() if line.startswith('Ask:')]}
run('validation-before-eager-and-prompt', lambda: validation_case('ordinary'))
run('validation-before-help', lambda: validation_case('help'))


def local_validation_case():
    events = []
    s = store([(('build', '**'), {'child_only': 2})])
    @click.group()
    def root():
        events.append('root')
    def eager(ctx, param, value):
        events.append('group-eager')
        return value
    @root.group()
    @click.option('--touch', is_flag=True, is_eager=True, callback=eager)
    def build(touch):
        events.append('build')
    @build.command()
    @click.option('--child-only', type=int)
    def docs(child_only):
        events.append(['docs', child_only])
    report = capture_defaults(s, ('build',)).to_dict()
    result = CliRunner().invoke(root, ['build', '--touch', 'docs'], default_layers=s, standalone_mode=False)
    return [events, result.exception is not None, report]
run('command-local-validation-boundary', local_validation_case)


def entrypoints_case():
    s = store([((), {'jobs': '19'})])
    @click.command()
    @click.option('--jobs', type=int, default=1)
    @click.pass_context
    def cli(ctx, jobs):
        return [jobs, ctx.default_layer_path]
    with cli.make_context('display', [], default_layers=s) as ctx:
        made = [ctx.params, ctx.default_report().to_dict()]
    invoked = cli.main(args=[], prog_name='fixed-display', default_layers=s, standalone_mode=False)
    plain = click.Context(cli)
    return [made, invoked, plain.default_layers, plain.default_report().to_dict()]
run('direct-context-and-main-entrypoints', entrypoints_case)
