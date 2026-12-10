#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
def option(name):
    try:
        return args[args.index(name) + 1]
    except (ValueError, IndexError):
        return ''

if 'thread-messages' in args:
    kind = 'thread'
    ident = args[args.index('thread-messages') + 1]
elif 'history' in args:
    kind = 'history'
    ident = option('--container-id')
else:
    kind = 'other'
    ident = ''
token = option('--page-token')
with open(os.environ['PROBE_LOG'], 'a', encoding='utf-8') as f:
    f.write(json.dumps([kind, ident, token]) + '\n')
responses = json.loads(Path(os.environ['PROBE_RESPONSES']).read_text(encoding='utf-8'))
key = kind + '|' + (ident if kind == 'thread' else '') + '|' + token
response = responses.get(key, {'transport_error': True})
if response.get('transport_error'):
    sys.stderr.write('scripted transport interruption\n')
    sys.exit(1)
print(json.dumps(response, ensure_ascii=False))
