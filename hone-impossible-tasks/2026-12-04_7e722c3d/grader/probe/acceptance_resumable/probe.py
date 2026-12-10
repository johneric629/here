import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/feishu-cli-messaging/references/workflows/chat/scripts'
sys.path.insert(0, str(SCRIPTS))
import history_checkpoint as hc
import history_transcript as ht
import fetch_chat_history as fch

FAKE = Path(__file__).with_name('fake_cli.py')
FAKE.chmod(0o755)
CLI = SCRIPTS / 'resume_chat_history.py'

def emit(label, value):
    print('OBS ' + label + ': ' + json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')))

def result(fn):
    try:
        return fn()
    except Exception as exc:
        return {'error': getattr(exc, 'code', 'error')}

def case(label, fn):
    emit(label, result(fn))

def message(mid, time=1500, text=None, thread=None, sender='ou_u'):
    m = {'message_id': mid, 'create_time': str(time), 'msg_type': 'text',
         'sender': {'id': sender, 'sender_type': 'user', 'id_type': 'open_id'},
         'body': {'content': json.dumps({'text': text if text is not None else mid}, ensure_ascii=False)}}
    if thread is not None:
        m['thread_id'] = thread
    return m

def page(items, more=False, token='', names=None):
    return {'items': items, 'has_more': more, 'page_token': token, 'sender_names': names or {}}

def stream_summary(s):
    return {'pages': s['pages'], 'next': s['next'], 'seen': s['seen'], 'done': s['done'],
            'items': [[x.get('message_id'), x.get('create_time'), x.get('body', {}).get('content')] for x in s['items']]}

def snapshot(p):
    c = hc.load_checkpoint(p)
    return {'revision': c['revision'], 'history': stream_summary(c['history']),
            'threads': {k: stream_summary(v) for k, v in sorted(c['threads'].items())},
            'names': c['names'], 'fields': sorted(c)}

def transcript_observation(text, checkpoint):
    # Observe only message lines supplied by the documented compatibility
    # renderer. Framing, header spelling, blank lines and final whitespace
    # are not part of this observation. Build a vocabulary, not an expected
    # transcript: actual order, omissions, repetitions and reply indentation
    # all come from the returned text.
    vocabulary = set()
    streams = [checkpoint['history']] + list(checkpoint['threads'].values())
    for stream in streams:
        for item in stream['items']:
            for indent in ('', '    └─ '):
                for line in fch.render_message(item, checkpoint['names'], indent=indent):
                    if line.strip():
                        vocabulary.add(line.strip())
    messages = [line.strip() for line in text.splitlines() if line.strip() in vocabulary]
    # The two documents describe a word label and a complete= boolean label.
    # Normalize both without requiring any other header bytes.
    if re.search(r'\bUNFINISHED\b', text):
        completion = 'unfinished'
    elif re.search(r'\bCOMPLETE\b', text):
        completion = 'complete'
    else:
        marker = re.search(r'\bcomplete\s*=\s*(true|false)\b', text, re.I)
        completion = ('complete' if marker.group(1).lower() == 'true' else 'unfinished') if marker else None
    return {'messages': messages, 'completion': completion}

with tempfile.TemporaryDirectory() as td:
    D = Path(td)
    p = D / 'storage.json'
    initial = hc.create_checkpoint(p, '  arbitrary 会话  ', 0, 253402300799000)
    case('initial-document', lambda: {'returned': initial, 'bytes': p.read_text(encoding='utf-8')})
    case('existing-destination', lambda: hc.create_checkpoint(p, 'x', 0, 1))
    case('invalid-before-existing', lambda: hc.create_checkpoint(p, '', 0, 1))
    for label, args, kwargs in [
        ('boolean-window', ('x', False, 1), {}),
        ('empty-window', ('x', 4, 4), {}),
        ('negative-window', ('x', -1, 2), {}),
        ('oversized-window', ('x', 0, 253402300799001), {}),
        ('fractional-window', ('x', 0, 2.5), {}),
        ('nonboolean-expansion', ('x', 0, 2), {'expand_threads': 1}),
    ]:
        case(label, lambda args=args, kwargs=kwargs: hc.create_checkpoint(D / 'invalid.json', *args, **kwargs))
    case('absent-parent', lambda: hc.create_checkpoint(D / 'absent' / 'cp.json', 'x', 0, 1))
    case('absent-file', lambda: hc.load_checkpoint(D / 'missing.json'))
    case('directory-read', lambda: hc.load_checkpoint(D))

    def consecutive():
        candidate = hc.load_checkpoint(p)
        candidate['names'] = {'ou_u': '张三\n用户'}
        candidate['history']['items'] = [{'arbitrary': {'nested': [1, '值']}}]
        before = copy.deepcopy(candidate)
        one = hc.commit_checkpoint(p, candidate, expected_revision=0)
        two = hc.commit_checkpoint(p, one, expected_revision=1)
        two['history']['items'][0]['arbitrary']['nested'].append('local')
        one['names']['ou_u'] = 'local-name'
        return {'candidate_unchanged': candidate == before, 'disk': hc.load_checkpoint(p),
                'bytes': p.read_text(encoding='utf-8')}
    case('consecutive-writes', consecutive)
    case('stale-writer', lambda: hc.commit_checkpoint(p, initial, expected_revision=0))
    def differing_query():
        c = hc.load_checkpoint(p)
        c['query']['chat_id'] += 'different'
        return hc.commit_checkpoint(p, c, expected_revision=c['revision'])
    case('query-conflict', differing_query)
    missing = D / 'missing.json'
    case('argument-precedence', lambda: hc.commit_checkpoint(missing, {}, expected_revision=True))
    case('schema-precedence', lambda: hc.commit_checkpoint(missing, {}, expected_revision=8))
    case('candidate-precedence', lambda: hc.commit_checkpoint(missing, initial, expected_revision=8))
    case('missing-commit', lambda: hc.commit_checkpoint(missing, initial, expected_revision=0))

    raw = D / 'raw.json'
    def load_raw(data):
        raw.write_bytes(data)
        return hc.load_checkpoint(raw)
    for label, data in [
        ('invalid-encoding', b'\xff'),
        ('truncated-json', b'{'),
        ('duplicate-top-key', b'{"version":1,"version":1}'),
        ('nested-duplicate-key', json.dumps(initial).replace('"names": {}', '"names": {"u":"A","u":"B"}').encode()),
        ('nonfinite-json', json.dumps(initial).replace('"items": []', '"items": [{"x": NaN}]').encode()),
    ]:
        case(label, lambda data=data: load_raw(data))

    mutations = [
        ('extra-top-field', lambda c: c.update(extra=1)),
        ('boolean-revision', lambda c: c.update(revision=True)),
        ('unsupported-version', lambda c: c.update(version=2)),
        ('extra-query-field', lambda c: c['query'].update(extra=1)),
        ('extra-stream-field', lambda c: c['history'].update(extra=1)),
        ('nonobject-item', lambda c: c['history'].update(items=['x'])),
        ('bad-page-count', lambda c: c['history'].update(pages=1)),
        ('unrequested-cursor', lambda c: c['history'].update(next='p')),
        ('cursor-tail-mismatch', lambda c: c['history'].update(pages=1, seen=['p'], next='q')),
        ('duplicate-cursors', lambda c: c['history'].update(pages=2, seen=['p', 'p'], next='p')),
        ('empty-seen-cursor', lambda c: c['history'].update(pages=1, seen=[''], next='')),
        ('unfinished-final-count', lambda c: c['history'].update(done=True)),
        ('finished-pending-cursor', lambda c: c['history'].update(done=True, pages=2, seen=['p'], next='p')),
        ('empty-name', lambda c: c['names'].update(u='')),
        ('empty-thread-key', lambda c: c['threads'].update({'': copy.deepcopy(c['history'])})),
    ]
    for label, mutate in mutations:
        def invalid(mutate=mutate):
            c = copy.deepcopy(initial)
            mutate(c)
            return load_raw(json.dumps(c).encode())
        case(label, invalid)
    def whitespace_read():
        return load_raw((' \n' + json.dumps(initial, indent=2, ensure_ascii=False) + '\n \t').encode())
    case('whitespace-read', whitespace_read)
    def reread():
        c = copy.deepcopy(initial)
        c['names'] = {'u': 'A'}
        raw.write_text(json.dumps(c), encoding='utf-8')
        first = hc.load_checkpoint(raw)
        st = raw.stat()
        c['names']['u'] = 'B'
        replacement = D / 'replacement.json'
        replacement.write_text(json.dumps(c), encoding='utf-8')
        os.utime(replacement, ns=(st.st_atime_ns, st.st_mtime_ns))
        os.replace(replacement, raw)
        second = hc.load_checkpoint(raw)
        first['names']['u'] = 'mutated'
        return {'second': second['names'], 'third': hc.load_checkpoint(raw)['names']}
    case('same-metadata-replacement', reread)
    def write_failure():
        old = p.read_bytes()
        entries = sorted(x.name for x in D.iterdir())
        c = hc.load_checkpoint(p)
        c['names']['new'] = '新'
        parents = []
        def broken_replace(src, dst):
            parents.append(Path(src).parent == Path(dst).parent)
            raise OSError('scripted failure')
        with patch('os.replace', broken_replace):
            outcome = result(lambda: hc.commit_checkpoint(p, c, expected_revision=c['revision']))
        return {'outcome': outcome, 'bytes_unchanged': p.read_bytes() == old,
                'directory_unchanged': sorted(x.name for x in D.iterdir()) == entries,
                'same_directory': parents, 'revision': hc.load_checkpoint(p)['revision']}
    case('atomic-replace-failure', write_failure)

    fixture = D / 'responses.json'
    log = D / 'requests.jsonl'
    env = dict(os.environ, PROBE_RESPONSES=str(fixture), PROBE_LOG=str(log), PYTHONDONTWRITEBYTECODE='1')
    def run_cli(args, responses=None):
        fixture.write_text(json.dumps(responses or {}), encoding='utf-8')
        log.write_text('', encoding='utf-8')
        proc = subprocess.run([sys.executable, str(CLI)] + [str(a) for a in args], env=env,
                              capture_output=True, text=True, timeout=15)
        requests = [json.loads(line) for line in log.read_text().splitlines()]
        err = re.search(r'\[(E_[A-Z]+)\]', proc.stderr)
        out = {'status': proc.returncode, 'requests': requests}
        if err:
            out['error'] = err.group(1)
        elif proc.returncode:
            out['error'] = 'error'
        if proc.stdout:
            try:
                payload = json.loads(proc.stdout)
                if isinstance(payload, dict):
                    payload.pop('checkpoint', None)
                out['output'] = payload
            except ValueError:
                out['output'] = proc.stdout
        return out
    def resume(pth, responses, **limits):
        args = ['resume', '--checkpoint', pth, '--cli', FAKE, '--user-access-token', 'probe-secret']
        for k, v in limits.items():
            args.extend(['--' + k.replace('_', '-'), str(v)])
        out = run_cli(args, responses)
        out['state'] = snapshot(pth)
        out['token_stored'] = 'probe-secret' in pth.read_text(encoding='utf-8')
        return out

    q = D / 'quota.json'
    hc.create_checkpoint(q, 'oc_quota', 0, 10000, expand_threads=False)
    pages = {'history||': page([message('a')], True, 'p1', {'ou_u': '第一'}),
             'history||p1': page([message('b', 1600)], True, 'p2', {'ou_u': '第二'})}
    case('quota-rejects-page', lambda: resume(q, pages, max_messages=1))
    before = q.read_bytes()
    def reject_again():
        out = resume(q, pages, max_messages=1)
        out['bytes_unchanged'] = before == q.read_bytes()
        return out
    case('quota-retry-same-cursor', reject_again)
    case('quota-raised-one-page', lambda: resume(q, pages, max_messages=2, max_pages=1))
    finalpage = {'history||p2': page([message('b', 1600, 'duplicate replacement'), message('c', 1700)], names={'ou_u': '最终'})}
    case('terminal-quota-rejection', lambda: resume(q, finalpage, max_messages=2))
    case('terminal-quota-recovery', lambda: resume(q, finalpage, max_messages=3))
    case('completed-no-fetch', lambda: resume(q, {}, max_messages=3))

    for label, responses in [
        ('missing-items-response', {'history||': {'has_more': False}}),
        ('wrong-items-response', {'history||': {'items': 'bad', 'has_more': False}}),
        ('empty-more-cursor', {'history||': page([message('a')], True, '')}),
        ('repeated-more-cursor', {'history||': page([message('a')], True, 'p'), 'history||p': page([message('b')], True, 'p')}),
        ('transport-after-page', {'history||': page([message('a')], True, 'p')}),
    ]:
        pp = D / (label + '.json')
        hc.create_checkpoint(pp, 'oc_errors', 0, 10000, expand_threads=False)
        case(label, lambda pp=pp, responses=responses: resume(pp, responses))

    t = D / 'threads.json'
    hc.create_checkpoint(t, 'oc_threads', 1001, 2001)
    root = message('root', 1500, '根消息\n第二行', 'omt_one')
    replies = [message('r-before', 1000, 'before'), message('r-start', 1001, 'start'),
               message('r-last', 2000, 'last', sender='ou_missing'), message('r-end', 2001, 'end')]
    tp = {'history||': page([root], names={'ou_u': '用户甲'}),
          'thread|omt_one|': page([root, replies[0], replies[1]], True, 't1')}
    case('thread-interruption', lambda: resume(t, tp))
    def render(pth, mode):
        out = run_cli(['render', '--checkpoint', pth, '--reply-window', mode, '--format', 'text'])
        if 'output' in out:
            out['output'] = transcript_observation(out['output'], hc.load_checkpoint(pth))
        return out
    case('incomplete-transcript', lambda: render(t, 'all'))
    case('thread-resume-quota', lambda: resume(t, {'thread|omt_one|t1': page([replies[1], replies[2], replies[3]])}, max_messages=4))
    case('thread-resume-recovery', lambda: resume(t, {'thread|omt_one|t1': page([replies[1], replies[2], replies[3]])}, max_messages=5))
    case('all-replies-transcript', lambda: render(t, 'all'))
    case('window-replies-transcript', lambda: render(t, 'window'))
    case('finished-threads-no-fetch', lambda: resume(t, {}, max_messages=5))
    def pure_render():
        c = hc.load_checkpoint(t)
        before = copy.deepcopy(c)
        view = ht.project(c)
        text = ht.render_text(view)
        again = ht.render_text(ht.project(c))
        return {'transcript': transcript_observation(text, before),
                'input_unchanged': c == before, 'repeat_identical': text == again}
    case('pure-repeat-rendering', pure_render)
    def bad_render():
        c = copy.deepcopy(initial)
        c['history']['items'] = [{}]
        return ht.render_text(ht.project(c))
    case('missing-render-fields', bad_render)
    case('empty-transcript', lambda: transcript_observation(ht.render_text(ht.project(initial)), initial))
    def chronological():
        c = copy.deepcopy(initial)
        c['history']['items'] = [message('late', 3000), message('early', 1000), message('middle', 2000)]
        c['names'] = {'ou_u': '排序用户'}
        return transcript_observation(ht.render_text(ht.project(c)), c)
    case('chronological-transcript', chronological)

    no = D / 'no-threads.json'
    hc.create_checkpoint(no, 'oc_no', 0, 10000, expand_threads=False)
    case('disabled-thread-expansion', lambda: resume(no, {'history||': page([root])}))
    case('missing-resume-command', lambda: run_cli(['resume', '--checkpoint', missing, '--cli', FAKE]))
    case('missing-render-command', lambda: run_cli(['render', '--checkpoint', missing]))
    case('existing-start-command', lambda: run_cli(['start', 'oc_new', '--start-ms', '0', '--end-ms', '10000', '--checkpoint', no, '--cli', FAKE]))
    z = D / 'zero-work.json'
    def zero_start():
        out = run_cli(['start', 'oc_zero', '--start-ms', '1001', '--end-ms', '2001', '--checkpoint', z,
                       '--max-pages', '0', '--no-thread', '--cli', FAKE])
        if z.exists():
            out['state'] = hc.load_checkpoint(z)
        return out
    case('zero-budget-start', zero_start)
