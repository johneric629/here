import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packages/client-typescript/scripts'))
from sdk_export_audit.plan import AuditPlan, AuditError, validate_subpath

CLI = ROOT / 'packages/client-typescript/scripts/audit-exports.py'


def emit(label, value):
    print('OBS ' + label + ': ' + json.dumps(value, ensure_ascii=False, separators=(',', ':')))


def observe(label, function):
    try:
        emit(label, function())
    except AuditError as e:
        emit(label, {'error': e.code, 'pointer': e.pointer, 'text': str(e)})
    except Exception:
        emit(label, 'error')


observe('default-document', lambda: AuditPlan().to_json())
observe('disabled-roundtrip', lambda: AuditPlan.from_json(AuditPlan(include_types=False).to_json()).to_json())
observe('empty-selection', lambda: AuditPlan(subpaths=[]).to_json())
observe('unicode-lexical', lambda: AuditPlan(subpaths=['.', './A', './a', './é', './e\u0301', './a~b/c', './white space']).to_json())
observe('condition-order', lambda: AuditPlan(profiles=[{'name': 'Web_1-x', 'conditions': ['browser', 'node', 'import']}, {'name': 'Bare', 'conditions': []}]).to_json())


def isolation():
    profiles = [{'name': 'Custom', 'conditions': ['import', 'node']}]
    paths = ['.', './A']
    p = AuditPlan(profiles=profiles, subpaths=paths, include_types=False)
    profiles[0]['conditions'].append('browser')
    profiles[0]['name'] = 'Changed'
    paths.append('./B')
    view = p.profiles
    view[0]['conditions'].clear()
    view.append({'name': 'Extra', 'conditions': []})
    p.subpaths.clear()
    doc = p.to_dict()
    doc['profiles'][0]['name'] = 'Again'
    doc['subpaths'].append('./C')
    doc['includeTypes'] = True
    return [p.to_json(), AuditPlan().to_json()]


observe('nested-copy-isolation', isolation)
observe('upper-limits', lambda: {'profiles': len(AuditPlan(profiles=[{'name': 'P' + str(i), 'conditions': []} for i in range(32)]).profiles), 'requests': len(AuditPlan(subpaths=['./p' + str(i) for i in range(256)]).subpaths)})

bad_options = [
    ('integer-boolean', {'include_types': 1}),
    ('null-boolean', {'include_types': None}),
    ('empty-profiles', {'profiles': []}),
    ('too-many-profiles', {'profiles': [{'name': 'P' + str(i), 'conditions': []} for i in range(33)]}),
    ('too-many-requests', {'subpaths': ['./p' + str(i) for i in range(257)]}),
    ('profile-object-shape', {'profiles': [{'name': 'A', 'conditions': [], 'other': 1}]}),
    ('profile-name-first', {'profiles': [{'name': '3bad', 'conditions': None}], 'subpaths': ['bad'], 'include_types': 1}),
    ('duplicate-profile', {'profiles': [{'name': 'A', 'conditions': []}, {'name': 'A', 'conditions': []}]}),
    ('duplicate-condition', {'profiles': [{'name': 'A', 'conditions': ['node', 'import', 'node']}]}),
    ('reserved-default', {'profiles': [{'name': 'A', 'conditions': ['default']}]}),
    ('reserved-types', {'profiles': [{'name': 'A', 'conditions': ['node', 'types']}]}),
    ('condition-type', {'profiles': [{'name': 'A', 'conditions': ['node', 5]}]}),
    ('condition-syntax', {'profiles': [{'name': 'A', 'conditions': ['node.js']}]}),
    ('request-list-shape', {'subpaths': '.'}),
    ('duplicate-request', {'subpaths': ['.', './x', '.']}),
    ('request-before-boolean', {'subpaths': ['.', './x/../y'], 'include_types': 0}),
    ('nonfinite-input', {'profiles': [], 'include_types': float('nan')}),
    ('nonjson-input', {'subpaths': {'./x'}}),
    ('nonstring-map-key', {'profiles': [{1: 'A', 'conditions': []}]}),
]
for label, options in bad_options:
    observe(label, lambda options=options: AuditPlan(**options).to_json())
cycle = []
cycle.append(cycle)
observe('cyclic-input', lambda: AuditPlan(subpaths=cycle).to_json())

invalid_requests = [('', 'empty'), ('./', 'slash'), ('./x/', 'trailing'), ('./x//y', 'empty-segment'), ('./x/./y', 'dot'), ('./../y', 'parent'), ('./x/node_modules/y', 'modules'), ('./x\\y', 'backslash'), ('./x%20y', 'percent'), ('./x\x00y', 'nul'), ('./x?y', 'query'), ('./x#y', 'fragment'), ('./x*y', 'pattern'), (9, 'number')]
for request, label in invalid_requests:
    observe('request-' + label, lambda request=request: validate_subpath(request, '/selected/2', 'RESOLVE'))
observe('request-unicode-valid', lambda: validate_subpath('./目录/~ item', '/selected/0', 'RESOLVE'))
observe('error-contract', lambda: {'text': str(AuditError('detail', 'OPTION', '/x~0y')), 'message': AuditError('detail', 'OPTION', '/x~0y').message, 'valueError': isinstance(AuditError('detail', 'OPTION'), ValueError)})

base = {'schema': 1, 'profiles': [{'name': 'P', 'conditions': ['node']}], 'subpaths': ['.'], 'includeTypes': False}
observe('reordered-document', lambda: AuditPlan.from_json(' { "includeTypes": false, "subpaths": ["./猫", "."], "profiles": [{"conditions": [], "name": "P"}], "schema": 1 } ').to_json())
for label, text in [
    ('syntax', '{'),
    ('nonstring', b'{}'),
    ('array-root', '[]'),
    ('missing-fields', '{}'),
    ('duplicate-root', '{"schema":1,"schema":1}'),
    ('duplicate-nested', '{"schema":1,"profiles":[{"name":"P","name":"Q","conditions":[]}],"subpaths":null,"includeTypes":true}'),
    ('nan', '{"schema":NaN}'),
    ('infinity', '{"schema":Infinity}'),
]:
    observe('json-' + label, lambda text=text: AuditPlan.from_json(text).to_json())
for label, field, value in [
    ('boolean-schema', 'schema', True),
    ('float-schema', 'schema', 1.0),
    ('future-schema', 'schema', 2),
    ('null-profiles', 'profiles', None),
    ('null-types', 'includeTypes', None),
    ('numeric-types', 'includeTypes', 0),
    ('bad-request', 'subpaths', ['.', './bad/']),
    ('extra-field', 'extra', True),
]:
    document = dict(base)
    document[field] = value
    observe('schema-' + label, lambda document=document: AuditPlan.from_json(json.dumps(document)).to_json())
for field in base:
    document = dict(base)
    del document[field]
    observe('missing-' + {'schema': 'version', 'profiles': 'profiles', 'subpaths': 'requests', 'includeTypes': 'types'}[field], lambda document=document: AuditPlan.from_json(json.dumps(document)).to_json())


def write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8')


def invoke(root, flags=()):
    result = subprocess.run([sys.executable, '-B', str(CLI), '--root', str(root), *map(str, flags)], capture_output=True, text=True, timeout=15)
    return {'exit': result.returncode}


def cli_case(label, exports, files, flags=()):
    def run():
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, 'package.json', json.dumps({'name': 'probe', 'type': 'module', 'exports': exports}))
            for relative, content in files.items():
                write(root, relative, content)
            return invoke(root, flags)
    observe(label, run)


files = {'dist/esm/index.js': 'export {};\n', 'dist/cjs/index.js': 'module.exports = {};\n', 'dist/cjs/package.json': '{"type":"commonjs"}', 'dist/types/index.d.ts': 'export {};\n'}
branches = {'import': './dist/esm/index.js', 'require': './dist/cjs/index.js', 'types': './dist/types/index.d.ts'}
cli_case('cli-complete-tree', {'.': branches}, files)
cli_case('cli-missing-runtime', {'.': branches}, {k: v for k, v in files.items() if k != 'dist/cjs/index.js'})
cli_case('cli-missing-declarations', {'.': branches}, {k: v for k, v in files.items() if k != 'dist/types/index.d.ts'})
cli_case('cli-suppress-declarations', {'.': branches}, {k: v for k, v in files.items() if k != 'dist/types/index.d.ts'}, ['--no-types'])
cli_case('cli-default-priority', {'.': {'default': './dist/esm/index.js', 'import': './absent.js', 'require': './absent.js'}}, files, ['--no-types'])
cli_case('cli-runtime-priority', {'.': {'import': './absent.js', 'default': './dist/esm/index.js'}}, files, ['--no-types'])
cli_case('cli-bare-target', {'.': './dist/esm/index.js', './猫': './dist/cjs/index.js'}, files, ['--no-types'])
cli_case('cli-directory-entry', {'.': './dist/esm'}, files, ['--no-types'])
cli_case('cli-parent-target', {'.': './../outside.js'}, files, ['--no-types'])
cli_case('cli-unavailable-profile', {'.': {'browser': './dist/esm/index.js'}}, files, ['--no-types'])
cli_case('cli-trailing-request', {'./bad/': './dist/esm/index.js'}, files, ['--no-types'])


def saved_plan():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        write(root, 'package.json', json.dumps({'exports': {'.': './dist/main.js'}}))
        write(root, 'dist/main.js', 'module.exports = {};\n')
        target = root / 'plans' / 'nested' / 'audit.json'
        first = invoke(root, ['--no-types', '--write-plan', target])
        text = target.read_text(encoding='utf-8') if target.exists() else None
        second = invoke(root, ['--plan', target])
        return {'write': first, 'plan': text, 'reload': second}


observe('cli-save-disabled-plan', saved_plan)


def inplace_plan():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        write(root, 'package.json', '{"exports":{}}')
        target = root / 'plan.json'
        write(root, 'plan.json', json.dumps({'includeTypes': True, 'subpaths': [], 'profiles': [{'conditions': [], 'name': 'Only'}], 'schema': 1}, indent=2))
        result = invoke(root, ['--plan', target, '--no-types', '--write-plan', target])
        return {'result': result, 'plan': target.read_text(encoding='utf-8')}


observe('cli-inplace-normalization', inplace_plan)


def empty_selection():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        write(root, 'package.json', '{"exports":{".":"./missing.js"}}')
        write(root, 'plan.json', AuditPlan(subpaths=[]).to_json())
        return invoke(root, ['--plan', root / 'plan.json'])


observe('cli-explicit-empty-selection', empty_selection)


def bad_plan_precedence():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        write(root, 'package.json', 'not json')
        write(root, 'plan.json', '{"schema":1}')
        destination = root / 'written.json'
        result = invoke(root, ['--plan', root / 'plan.json', '--write-plan', destination])
        return {'result': result, 'destinationExists': destination.exists()}


observe('cli-invalid-plan-no-write', bad_plan_precedence)
