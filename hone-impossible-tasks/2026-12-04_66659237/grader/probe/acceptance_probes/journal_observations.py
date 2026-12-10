import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import io
import json
import hashlib
import subprocess
from pygments import format as pygments_format
from pygments.token import Token
from pygments.formatters import TokenJournalFormatter, get_formatter_by_name, get_formatter_for_filename
from pygments.formatters.tokenjournal import JournalWriter, JournalError, JournalReadResult, read_token_journal


def error(e):
    return {'error': type(e).__name__, **({'code': e.code} if isinstance(e, JournalError) else {})}


def attempt(fn):
    try:
        return fn()
    except Exception as e:
        return error(e)


def obs(label, fn):
    value = attempt(fn)
    print('OBS ' + label + ': ' + json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')))


def c(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(',', ':')).encode('ascii')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replay(data, recover=False):
    r = read_token_journal(data, recover=recover)
    return {'tokens': [[repr(t), s] for t, s in r.tokens], 'checkpoint': r.checkpoint,
            'consumed': r.consumed, 'complete': r.complete,
            'result_tuple': isinstance(r, tuple), 'result_type': isinstance(r, JournalReadResult),
            'pair_tuples': all(isinstance(p, tuple) for p in r.tokens)}


def archive(batches, policy='preserve'):
    out = io.BytesIO()
    w = JournalWriter(out, newline=policy)
    states = [w.checkpoint()]
    returns = []
    for batch in batches:
        returns.append(w.write_batch(batch))
        states.append(w.checkpoint())
    returns.append(w.finish())
    states.append(w.checkpoint())
    return {'wire': out.getvalue().decode('ascii'), 'states': states, 'returns': returns,
            'read': replay(out.getvalue()), 'closed-write': attempt(lambda: w.write_batch([])),
            'closed-finish': attempt(w.finish)}


obs('empty-preserved', lambda: archive([]))
obs('explicit-empty-frames', lambda: archive([[], [(Token.Text, '')], []], 'lf'))
obs('unicode-offsets', lambda: archive([[(Token.Text, '\U0001f642\u2028é'), (Token.Name, 'e\u0301'),
                                       (Token.Name, '\x00\t"\\'), (Token, '\r\n\u0085\u2029')]]))
obs('canonical-alias-merging', lambda: archive([[(Token.String, 'a'), (Token.Literal.String, 'b'),
                                               (Token.Name, ''), (Token.String, 'c'),
                                               (Token.Name.JournalCase_7, 'd'), (Token.Name.Journalcase_7, 'e')],
                                              [(Token.Name.Journalcase_7, 'f')]]))
obs('streaming-owners', lambda: archive([[(Token.Name, 'x\r')], [], [(Token.String, '')],
                                       [(Token.String, '\ny\r'), (Token.Comment, '\r'),
                                        (Token.Name, '\nz\r\nw\rQ\n\u2028')]], 'lf'))
obs('pending-finalization', lambda: archive([[(Token.Comment, '\r')], []], 'lf'))
obs('pending-same-owner', lambda: archive([[(Token.Name, 'é\r')],
                                         [(Token.Name, 'a'), (Token.Name, '\r'), (Token.Name, '\nb')]], 'lf'))


def resumed():
    a = io.BytesIO()
    w = JournalWriter(a, newline='lf')
    w.write_batch([(Token.Name, 'x\r')])
    cp = json.loads(json.dumps(w.checkpoint()))
    cp_other = w.checkpoint()
    cp_other['chars'] = 99
    snapshot = w.checkpoint()
    prefix = a.getvalue()
    recovered = read_token_journal(prefix + b'["frame",2,garbage', recover=True)
    b = io.BytesIO()
    v = JournalWriter(b, checkpoint=json.loads(json.dumps(recovered.checkpoint)))
    before = b.getvalue().hex()
    cp['pending'] = None
    recovered.checkpoint['chars'] = 88
    v.write_batch([])
    v.write_batch([(Token.String, '\ny')])
    v.finish()
    return {'initial': snapshot, 'resume_constructor_bytes': before,
            'wire': (prefix + b.getvalue()).decode('ascii'), 'read': replay(prefix + b.getvalue()),
            'end': v.checkpoint()}


obs('checkpoint-resumption', resumed)


class Sink:
    def __init__(self):
        self.data = b''
        self.events = []
        self.break_write = False
    def write(self, data):
        if not isinstance(data, bytes):
            raise TypeError('binary only')
        if self.break_write:
            self.data += data[:13]
            raise OSError('interrupted')
        self.data += data
        return len(data)


def streaming(raise_next=False):
    out = Sink()
    def source():
        yield Token.Name, 'a\r'
        yield Token.String, '\nb'
        out.events.append(['producer', replay(out.data, True)])
        if raise_next:
            raise RuntimeError('producer stopped')
        yield Token.Comment, 'c'
    result = attempt(lambda: TokenJournalFormatter(newline='lf', batch_size=2).format(source(), out))
    return {'call': result, 'events': out.events, 'read': replay(out.data, True)}


obs('stream-commit-before-lookahead', streaming)
obs('stream-committed-before-exception', lambda: streaming(True))


def io_failure():
    s = Sink()
    w = JournalWriter(s, newline='lf')
    w.write_batch([(Token.Name, 'a\r')])
    s.break_write = True
    first = attempt(lambda: w.write_batch([(Token.String, '\nx')]))
    last = w.checkpoint()
    second = attempt(lambda: w.write_batch([]))
    third = attempt(w.finish)
    return {'first': first, 'next': second, 'finish': third, 'checkpoint': last,
            'read': replay(s.data, True)}


obs('failed-output-is-transactional', io_failure)


def iterator_failure():
    out = io.BytesIO()
    w = JournalWriter(out)
    def source():
        yield Token.Name, 'not committed'
        raise RuntimeError('iterator')
    result = attempt(lambda: w.write_batch(source()))
    return {'call': result, 'checkpoint': w.checkpoint(), 'read': replay(out.getvalue(), True)}


obs('iterator-no-partial-commit', iterator_failure)


def formatted(opts, tokens):
    out = Sink()
    f = TokenJournalFormatter(**opts)
    result = f.format(iter(tokens), out)
    return {'return': result, 'wire': out.data.decode('ascii'), 'read': replay(out.data)}


obs('formatter-binary-ignored-encodings', lambda: formatted({'batch_size': '02', 'newline': 'lf',
    'encoding': 'utf-16', 'outencoding': 'latin1', 'unused': 'value'},
    [(Token.Text, 'é\r'), (Token.Name, ''), (Token.String, '\n🙂'), (Token.Name, 'z'), (Token.Text, '')]))
obs('top-level-binary-formatting', lambda: {'wire': pygments_format([(Token.Text, '🙂\u2028é')], TokenJournalFormatter()).decode('ascii')})
obs('formatter-empty', lambda: formatted({}, []))
obs('formatter-discovery', lambda: [type(get_formatter_by_name('tokenjournal')).__name__,
                                     type(get_formatter_for_filename('x.ptj')).__name__])

for label, opts in [
    ('batch-zero', {'batch_size': 0}), ('batch-too-large', {'batch_size': 1025}),
    ('batch-boolean', {'batch_size': True}), ('batch-float', {'batch_size': 2.0}),
    ('batch-space', {'batch_size': ' 2'}), ('batch-sign', {'batch_size': '+2'}),
    ('batch-fraction', {'batch_size': '2.0'}), ('batch-unicode-digits', {'batch_size': '٢'}),
    ('batch-none', {'batch_size': None}), ('newline-none', {'newline': None}),
    ('newline-uppercase', {'newline': 'LF'})]:
    obs('option-' + label, lambda opts=opts: formatted(opts, []))


def invalid_batch(tokens):
    out = io.BytesIO()
    w = JournalWriter(out)
    result = attempt(lambda: w.write_batch(tokens))
    return {'call': result, 'checkpoint': w.checkpoint(), 'wire_length': len(out.getvalue())}


for label, tokens in [
    ('string-type', [('Token.Name', 'x')]), ('bytes-value', [(Token.Name, b'x')]),
    ('wrong-pair-length', [(Token.Name, 'x', 0)]), ('string-pair', ['ab']),
    ('pair-iterator', [iter([Token.Name, 'x'])]), ('lone-surrogate', [(Token.Name, '\ud800')]),
    ('explicit-surrogate-pair', [(Token.Text, '\ud83d\ude00')]),
    ('noniterable-source', None), ('too-many-empty-pairs', [(Token.Text, '')] * 1025),
    ('too-many-codepoints', [(Token.Text, 'a' * 65537)]),
    ('oversized-name', [(getattr(Token, 'X' * 250), 'x')])]:
    obs('input-' + label, lambda tokens=tokens: invalid_batch(tokens))


def large_batch(tokens, pending=False):
    out = io.BytesIO()
    w = JournalWriter(out, newline='lf')
    if pending:
        w.write_batch([(Token.Comment, '\r')])
    result = w.write_batch(tokens)
    w.finish()
    r = read_token_journal(out.getvalue())
    frames = [json.loads(line) for line in out.getvalue().splitlines()][1:]
    return {'return': result, 'checkpoint': r.checkpoint, 'wire_sha': digest(out.getvalue()),
            'rows_per_frame': [len(f[2]) for f in frames],
            'token_lengths': [len(s) for t, s in r.tokens] if len(r.tokens) < 10 else [len(r.tokens), sum(len(s) for t, s in r.tokens)]}


obs('limit-empty-pairs-inclusive', lambda: large_batch([(Token.Text, '')] * 1024))
obs('limit-codepoints-inclusive', lambda: large_batch([(Token.Text, '🙂' * 65536)], True))
obs('limit-extra-pending-row', lambda: large_batch([(Token.Name if i % 2 == 0 else Token.String, 'x') for i in range(1024)], True))
obs('limit-name-inclusive', lambda: archive([[(getattr(Token, 'Y' * 249), 'x')]]))


def base_checkpoint():
    return JournalWriter(io.BytesIO(), newline='lf').checkpoint()


def checkpoint_case(changes, remove=None, explicit=None, finish=False):
    cp = base_checkpoint()
    cp.update(changes)
    if remove:
        del cp[remove]
    out = io.BytesIO()
    w = JournalWriter(out, checkpoint=cp, newline=explicit)
    cp['chars'] = 123
    initial = w.checkpoint()
    result = attempt(w.finish) if finish else attempt(lambda: w.write_batch([]))
    return {'initial': initial, 'call': result, 'end': w.checkpoint(), 'wire': out.getvalue().decode('ascii')}


for label, changes, remove in [
    ('extra-key', {'extra': 0}, None), ('missing-key', {}, 'pending'),
    ('bool-version', {'version': True}, None), ('bool-sequence', {'sequence': False}, None),
    ('bool-offset', {'offset': True}, None), ('negative-chars', {'chars': -1}, None),
    ('zero-offset', {'offset': 0}, None), ('zero-wrong-digest', {'digest': '0' * 64}, None),
    ('zero-wrong-offset', {'offset': 99}, None), ('zero-pending', {'pending': 'Token.Name'}, None),
    ('nonbool-closed', {'closed': 0}, None), ('uppercase-digest', {'sequence': 1, 'offset': 100, 'digest': 'A' * 64}, None),
    ('byte-ratio', {'sequence': 1, 'offset': 100, 'chars': 1, 'bytes': 5}, None),
    ('alias-pending', {'sequence': 1, 'offset': 100, 'pending': 'Token.String'}, None),
    ('closed-resume', {'sequence': 1, 'offset': 100, 'closed': True}, None)]:
    obs('checkpoint-' + label, lambda changes=changes, remove=remove: checkpoint_case(changes, remove))
obs('checkpoint-policy-conflict', lambda: checkpoint_case({}, explicit='preserve'))
obs('writer-invalid-policy', lambda: JournalWriter(io.BytesIO(), newline='LF'))
obs('checkpoint-unseen-history', lambda: checkpoint_case({'sequence': 17, 'chars': 10, 'bytes': 20,
    'pending': 'Token.Name.Custom', 'offset': 100, 'digest': '0' * 64}, finish=True))
M = 2**63 - 1
obs('overflow-sequence', lambda: checkpoint_case({'sequence': M, 'offset': 100}))
obs('overflow-wire-offset', lambda: checkpoint_case({'sequence': 1, 'offset': M}))
obs('overflow-pending-character', lambda: checkpoint_case({'sequence': 1, 'offset': 100,
    'chars': M, 'bytes': M, 'pending': 'Token.Name'}, finish=True))


def overflow_utf8():
    cp = base_checkpoint()
    cp.update(sequence=1, offset=100, chars=M-1, bytes=M-1)
    out = io.BytesIO()
    w = JournalWriter(out, checkpoint=cp)
    call = attempt(lambda: w.write_batch([(Token.Name, 'é')]))
    return {'call': call, 'checkpoint': w.checkpoint(), 'written': len(out.getvalue())}


obs('overflow-byte-counter', overflow_utf8)


def manual(bodies, policy='lf'):
    h = c(['pygments-token-journal', 1, policy])
    data = h + b'\n'
    previous = digest(h)
    for body in bodies:
        previous = digest(bytes.fromhex(previous) + c(body))
        data += c(body + [previous]) + b'\n'
    return data


first = ['frame', 1, [['Token.Name', 'é🙂', 0, 0]], 'Token.Comment', False]
last = ['frame', 2, [['Token.Comment', '\n', 2, 6]], None, True]
valid = manual([first, last])
obs('reader-independent-valid-wire', lambda: replay(valid))
header = manual([])
ordinary = manual([first])
for label, data in [('empty', b''), ('partial-header', header[:-1]), ('header-only', header),
                    ('ordinary-only', ordinary), ('unterminated-final', valid[:-1]),
                    ('partial-json-tail', ordinary + b'[invalid\xff'),
                    ('after-final-partial', valid + b'x'), ('after-final-lines', valid + b'\xff\n\n')]:
    for recovery in (False, True):
        obs('tail-' + label + ('-recover' if recovery else '-strict'),
            lambda data=data, recovery=recovery: replay(data, recovery))

for label, data, recovery in [('bytearray', bytearray(valid), False), ('memoryview', memoryview(valid), False),
                              ('text', valid.decode('ascii'), False), ('integer-flag', valid, 1), ('none-flag', valid, None)]:
    obs('reader-type-' + label, lambda data=data, recovery=recovery: replay(data, recovery))


def malformed(label, data):
    for recovery in (False, True):
        obs('malformed-' + label + ('-recover' if recovery else '-strict'),
            lambda data=data, recovery=recovery: replay(data, recovery))


malformed('blank-record', b'\n')
malformed('header-version-bool', c(['pygments-token-journal', True, 'lf']) + b'\n')
malformed('header-extra-field', c(['pygments-token-journal', 1, 'lf', 0]) + b'\n')
malformed('header-policy', c(['pygments-token-journal', 1, 'LF']) + b'\n')
malformed('leading-space', b' ' + valid)
malformed('crlf', valid.replace(b'\n', b'\r\n'))
malformed('bom', b'\xef\xbb\xbf' + valid)
malformed('literal-unicode', valid.replace(b'\\u00e9', 'é'.encode()))
malformed('uppercase-escape', valid.replace(b'\\u00e9', b'\\u00E9'))
malformed('committed-junk-tail', ordinary + b'garbage\n')

bad_bodies = [
    ('sequence-gap', ['frame', 2, [], None, False]),
    ('sequence-bool', ['frame', True, [], None, False]),
    ('final-integer', ['frame', 1, [], None, 0]),
    ('rows-object', ['frame', 1, {}, None, False]),
    ('empty-text', ['frame', 1, [['Token.Name', '', 0, 0]], None, False]),
    ('alias-name', ['frame', 1, [['Token.String', 'x', 0, 0]], None, False]),
    ('nested-root-name', ['frame', 1, [['Token.Token', 'x', 0, 0]], None, False]),
    ('lowercase-name', ['frame', 1, [['Token.name', 'x', 0, 0]], None, False]),
    ('surrogate-text', ['frame', 1, [['Token.Name', '\ud800', 0, 0]], None, False]),
    ('bool-offset', ['frame', 1, [['Token.Name', 'x', False, 0]], None, False]),
    ('wrong-char-offset', ['frame', 1, [['Token.Name', 'x', 1, 0]], None, False]),
    ('wrong-byte-offset', ['frame', 1, [['Token.Name', 'é', 0, 0], ['Token.Text', 'x', 1, 1]], None, False]),
    ('unmerged-rows', ['frame', 1, [['Token.Name', 'x', 0, 0], ['Token.Name', 'y', 1, 1]], None, False]),
    ('lf-carriage-return', ['frame', 1, [['Token.Name', '\r', 0, 0]], None, False]),
    ('pending-alias', ['frame', 1, [], 'Token.String', False]),
    ('final-pending', ['frame', 1, [], 'Token.Name', True]),
    ('unexpected-final-row', ['frame', 1, [['Token.Name', '\n', 0, 0]], None, True]),
    ('too-many-frame-codepoints', ['frame', 1, [['Token.Text', 'x' * 65538, 0, 0]], None, False]),
    ('too-many-frame-rows', ['frame', 1, [['Token.Name' if i % 2 else 'Token.Text', 'x', i, i] for i in range(1026)], None, False]),
]
for label, body in bad_bodies:
    malformed(label, manual([body]))
malformed('preserve-pending', manual([['frame', 1, [], 'Token.Name', False]], 'preserve'))
malformed('missing-final-pending-row', manual([first, ['frame', 2, [], None, True]]))
malformed('wrong-final-owner', manual([first, ['frame', 2, [['Token.Name', '\n', 2, 6]], None, True]]))


def altered_digest(kind):
    lines = valid.splitlines()
    frame = json.loads(lines[1])
    if kind == 'mismatch':
        frame[-1] = '0' * 64
    elif kind == 'uppercase':
        frame[-1] = frame[-1].upper()
    elif kind == 'short':
        frame[-1] = '0' * 63
    elif kind == 'schema-first':
        frame[-1] = '0' * 64
        frame[2][0][2] = 1
    return lines[0] + b'\n' + c(frame) + b'\n' + lines[2] + b'\n'


for kind in ('mismatch', 'uppercase', 'short', 'schema-first'):
    malformed('digest-' + kind, altered_digest(kind))


def cut_points():
    out = []
    positions = [0, 1, len(header)-1, len(header), len(header)+1,
                 len(ordinary)-1, len(ordinary), len(ordinary)+1, len(valid)-1, len(valid)]
    for n in positions:
        r = read_token_journal(valid[:n], recover=True)
        out.append({'cut': n, 'consumed': r.consumed, 'complete': r.complete,
                    'tokens': [[repr(t), s] for t, s in r.tokens], 'checkpoint': r.checkpoint})
    return out


obs('commit-boundary-cuts', cut_points)
obs('exception-code-contract', lambda: {'known': [JournalError(code).code for code in
    ['option', 'token', 'limit', 'state', 'format', 'integrity', 'truncated']],
    'value_error': isinstance(JournalError('token'), ValueError),
    'unknown': attempt(lambda: JournalError('unknown'))})


def cli():
    p = subprocess.run([sys.executable, '-m', 'pygments', '-l', 'text', '-f', 'tokenjournal',
                        '-O', 'newline=lf,batch_size=128'], input='é🙂\r\nx\r'.encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    return {'returncode': p.returncode, 'read': replay(p.stdout), 'wire_sha': digest(p.stdout)}


obs('command-line-binary-output', cli)
