const fs = require('fs');
const vm = require('vm');
const base = 'horizon/static/horizon/js/';
function load(ctx, name) {
  vm.runInContext(fs.readFileSync(base + name, 'utf8'), ctx);
}
function store(initial) {
  let data = initial == null ? null : initial;
  return {
    getItem() { return data; },
    setItem(key, value) { data = value; },
    removeItem() { data = null; },
    value() { return data; }
  };
}
function world(storage) {
  const alerts = [];
  const ctx = vm.createContext({horizon: {}, window: {localStorage: storage || null}});
  ctx.horizon.alert = function(level, text) { alerts.push([level, text]); };
  load(ctx, 'horizon.message_stream_codec.js');
  load(ctx, 'horizon.message_streams.js');
  return {ctx, alerts, c: ctx.horizon.messageStreamCodec, m: ctx.horizon.messageStreams};
}
function failure(e) {
  if (e && e.name === 'MessageStreamError' && ['BAD_JSON', 'BAD_STATE', 'BAD_ENVELOPE'].includes(e.code)) {
    return {error: e.name, code: e.code};
  }
  return {error: 'error'};
}
function capture(fn) { try { return fn(); } catch (e) { return failure(e); } }
function obs(label, fn) {
  const value = capture(fn);
  console.log('OBS ' + label + ': ' + JSON.stringify(value === undefined ? null : value));
}
function record(seq, text, level) {
  return {seq: String(seq), level: level || 'info', text: text === undefined ? 'item-' + seq : text};
}
function envelope(stream, after, messages) { return {version: 1, stream, after, messages}; }
function header(stream, after, messages) { return JSON.stringify(envelope(stream, after, messages)); }
function checkpoint(streams) { return {version: 1, streams}; }
function entry(id, cursor, pending) { return {id, cursor, pending}; }
function state(session) {
  const s = session.snapshot();
  return typeof s === 'string' ? JSON.parse(s) : s;
}
function status(result) { return {accepted: result.accepted, reason: result.reason}; }
const w = world();
const c = w.c;
obs('protocol-constants', () => ({version: c.VERSION, header: c.HEADER, name: c.ERROR_NAME, levels: c.LEVELS, limits: c.LIMITS}));
obs('explicit-error', () => { const e = c.error('BAD_STATE'); return {name: e.name, code: e.code, message: e.message}; });
obs('decimal-order', () => [
  ['0','0'], ['9','10'], ['100','99'], ['9007199254740992','9007199254740993'],
  ['9007199254740993','9007199254740992'], ['8'.repeat(128),'9'.repeat(128)]
].map(pair => c.compareSequences(pair[0], pair[1])));
obs('decimal-carries', () => ['0','8','9','19','99','1099','9007199254740991','9007199254740992','9'.repeat(127)].map(x => c.nextSequence(x)));
obs('decimal-invalid', () => ['', '00', '01', '-1', '+1', '1e2', '1.0', ' 1', 1, null, '1'.repeat(129)].map(x => capture(() => c.nextSequence(x))));
obs('comparison-types', () => [capture(() => c.compareSequences(1, '2')), capture(() => c.compareSequences('2', null))]);
obs('envelope-canonical-keys', () => JSON.stringify(c.readEnvelope('  ' + JSON.stringify({messages: [{text: '\n<&>😀', level: 'danger', seq: '12'}, {text: '', seq: '11', level: 'success'}, record('12', 'duplicate')], after: '10', stream: 'Tenant-42:jobs._', version: 1}) + '\n')));
obs('duplicate-json-members', () => c.readEnvelope('{"version":2,"version":1,"stream":"old","stream":"new","after":"0","messages":[]}'));
obs('envelope-input-kinds', () => [undefined, null, 4, {}, [], '', '{', 'null', '[]', 'true', '{}'].map(x => capture(() => c.readEnvelope(x))));
obs('envelope-root-schema', () => {
  const v = envelope('s', '0', []);
  return [Object.assign({}, v, {extra: 1}), {stream:'s',after:'0',messages:[]}, Object.assign({},v,{version:'1'}), Object.assign({},v,{version:2}), Object.assign({},v,{messages:{}})].map(x => capture(() => c.readEnvelope(JSON.stringify(x))));
});
obs('stream-id-boundaries', () => ['', '_a', '-x', 'a b', 'é', 'a/b', 'a'.repeat(64), 'a'.repeat(65), '0A_:.z-'].map(id => capture(() => c.readEnvelope(header(id, '0', [])).stream)));
obs('cursor-boundaries', () => ['0', '01', 0, '', '-2', ' 1', '1e3', '9'.repeat(128), '1'.repeat(129)].map(after => capture(() => c.readEnvelope(header('s', after, [])).after)));
obs('record-sequence-schema', () => ['0', '01', '', 1, '-1', '1.0', '1e2', '1'.repeat(129), '2'].map(seq => capture(() => c.readEnvelope(header('s', '1', [{seq,level:'info',text:''}])).messages)));
obs('record-cursor-relation', () => ['8', '9', '10'].map(seq => capture(() => c.readEnvelope(header('s', '9', [record(seq)])).messages)));
obs('record-members', () => [null, [], {seq:'1',level:'info'}, {seq:'1',text:''}, {seq:'1',level:'info',text:'',tags:''}, {seq:'1',level:1,text:''}, {seq:'1',level:'info',text:5}].map(r => capture(() => c.readEnvelope(header('s','0',[r])))));
obs('level-preservation', () => ['info','success','warning','error','danger','Info',' info','fatal',''].map(level => capture(() => c.readEnvelope(header('s','0',[record('1','',level || 'INVALID')])).messages)));
obs('text-code-unit-boundaries', () => ['', 'x'.repeat(4096), 'x'.repeat(4097), '😀'.repeat(2048), '😀'.repeat(2049)].map(text => capture(() => { const r = c.readEnvelope(header('s','0',[record('1',text)])); return r.messages[0].text.length; })));
obs('envelope-count-boundaries', () => [0,256,257].map(n => capture(() => c.readEnvelope(header('s','0',Array.from({length:n}, (_,i) => record(i+1)))).messages.length)));
obs('envelope-duplicates-legal', () => c.readEnvelope(header('s','0',[record('2','first'),record('2','second'),record('1','last')])));
obs('checkpoint-canonical', () => {
  const input = {streams: [
    {pending:[{text:'ten',level:'error',seq:'10'},record('9','nine'),record('9007199254740993','large')],cursor:'0',id:'a'},
    entry('A','9',[]), entry('0a','0',[])], version:1};
  const before = JSON.stringify(input);
  const text = c.writeState(input);
  return {before, after:JSON.stringify(input), text, read:JSON.stringify(c.readState(text)), roundtrip:c.writeState(c.readState(text))};
});
obs('checkpoint-input-kinds', () => [undefined,null,7,{},'', '{', 'null','[]','{}'].map(x => capture(() => c.readState(x))));
obs('checkpoint-empty-and-maximum', () => [checkpoint([]),checkpoint([entry('max','9'.repeat(128),[])])].map(s => c.writeState(s)));
obs('checkpoint-second-stream-validation', () => {
  return [record('9','seen'),record('8','older'),{seq:'10',level:'Info',text:''}, {seq:'10',level:'info',text:'',extra:1}].map(r => {
    const s = checkpoint([entry('a','0',[]),entry('b','9',[r])]);
    return {read:capture(() => c.readState(JSON.stringify(s))), write:capture(() => c.writeState(s))};
  });
});
obs('checkpoint-duplicate-identities', () => [
  checkpoint([entry('a','0',[]),entry('a','1',[])]),
  checkpoint([entry('a','0',[record('2'),record('2')])]),
  checkpoint([entry('a','0',[record('2')]),entry('b','0',[record('2')])]),
  checkpoint([entry('constructor','0',[]),entry('toString','0',[])])
].map(s => capture(() => c.writeState(s))));
obs('checkpoint-exact-shapes', () => [
  {version:1,streams:[],extra:0}, {version:'1',streams:[]}, {version:1,streams:{}},
  checkpoint([{id:'a',cursor:'0',pending:[],extra:0}]),
  checkpoint([{id:'a',cursor:'0'}]), checkpoint([entry('a',0,[])]), checkpoint([entry('a','0',null)])
].map(s => ({read:capture(() => c.readState(JSON.stringify(s))),write:capture(() => c.writeState(s))})));
obs('checkpoint-stream-capacity', () => [16,17].map(n => capture(() => c.readState(JSON.stringify(checkpoint(Array.from({length:n},(_,i)=>entry('s'+i,'0',[]))))).streams.length)));
obs('checkpoint-global-capacity', () => [256,257].map(n => {
  const records = Array.from({length:n},(_,i)=>record(i+1));
  const s = checkpoint([entry('a','0',records.slice(0,128)),entry('b','0',records.slice(128))]);
  return {read:capture(() => c.readState(JSON.stringify(s)).streams.map(x=>x.pending.length)),write:capture(() => JSON.parse(c.writeState(s)).streams.map(x=>x.pending.length))};
}));
obs('checkpoint-detached-copies', () => {
  const source = checkpoint([entry('z','0',[record('3','original'),record('2','second')])]);
  const encoded = JSON.stringify(source);
  const decoded = c.readState(encoded);
  decoded.streams[0].pending[0].text = 'changed';
  decoded.streams.push(entry('a','0',[]));
  return {source, fresh:c.readState(encoded), altered:decoded};
});
obs('adapter-no-header', () => {
  const x=world();
  return {results:[x.m.handleResponse({getResponseHeader(){return null;}}),x.m.handleResponse(''),x.m.handleResponse({})].map(status),alerts:x.alerts};
});
obs('adapter-malformed-header', () => {
  const x=world();
  return {results:['{broken}', ' ', '{}', header('s','0',[record('0')])].map(h=>status(x.m.handleResponse(h))), alerts:x.alerts, state:state(x.m.shared())};
});
obs('ordered-bootstrap-and-replay', () => {
  const x=world(); const h=header('jobs','41',[record('44','last','error'),record('42','first','success'),record('43','middle','warning')]);
  const first=status(x.m.handleResponse(h)); const saved=state(x.m.shared());
  const again=status(x.m.handleResponse(h));
  return {first,again,alerts:x.alerts,saved,current:state(x.m.shared())};
});
obs('large-gap-recovery', () => {
  const x=world(); const s=x.m.shared();
  s.ingest(header('precise','9007199254740991',[record('9007199254740993','third')]));
  const gap={alerts:x.alerts.slice(),state:state(s)};
  s.retry(); const retried=state(s);
  s.ingest(header('precise','9007199254740991',[record('9007199254740992','second')]));
  return {gap,retried,alerts:x.alerts,state:state(s)};
});
obs('advisory-cursor-and-first-duplicate', () => {
  const x=world(); const s=x.m.shared();
  s.ingest(header('s','0',[record('3','original'),record('3','original')]));
  s.ingest(header('s','3',[record('4','four')]));
  const gap=state(s);
  s.ingest(header('s','0',[record('2','two'),record('1','one')]));
  return {gap,alerts:x.alerts,state:state(s)};
});
obs('independent-stream-cursors', () => {
  const x=world(); const s=x.m.shared();
  s.ingest(header('z','9',[record('11','z-eleven')]));
  s.ingest(header('A','0',[record('1','a-one')]));
  s.ingest(header('z','9',[record('10','z-ten')]));
  s.ingest(header('A','0',[record('1','a-one'),record('2','a-two')]));
  return {alerts:x.alerts,state:state(s)};
});
obs('persistent-reload-suppression', () => {
  const storage=store(); const x=world(storage);
  const h=header('persist','99',[record('102','later'),record('100','now')]);
  x.m.handleResponse(h); const saved=storage.value();
  const y=world(storage); y.m.handleResponse(h);
  y.m.handleResponse(header('persist','99',[record('101','bridge')]));
  return {first:x.alerts,saved,second:y.alerts,state:state(y.m.shared()),stored:storage.value()};
});
obs('snapshot-detachment', () => {
  const x=world(); const s=x.m.shared();
  s.ingest(header('s','0',[record('2','original')]));
  const copy=state(s); copy.streams[0].cursor='99'; copy.streams[0].pending[0].text='tampered';
  const before=state(s);
  s.ingest(header('s','0',[record('1','one')]));
  return {before,alerts:x.alerts,after:state(s)};
});
obs('delivery-failure-and-retry', () => {
  const storage=store(); const x=world(storage); let blocked=true; const calls=[];
  x.ctx.horizon.alert=function(level,text) { calls.push([level,text]); if(blocked && text==='two') throw Error('blocked'); x.alerts.push([level,text]); };
  const s=x.m.shared();
  s.ingest(header('s','0',[record('3','three'),record('2','two'),record('1','one')]));
  const stopped=state(s); s.retry(); const stoppedAgain=state(s);
  blocked=false; s.retry(); const finished=state(s); s.retry();
  return {calls,alerts:x.alerts,stopped,stoppedAgain,finished,stored:storage.value()};
});
obs('empty-bootstrap-and-idle', () => {
  const x=world(); const s=x.m.shared(); const fresh=state(s);
  s.retry(); s.ingest(header('empty','999',[])); const bootstrapped=state(s);
  s.ingest(header('empty','1002',[])); s.retry();
  return {fresh,bootstrapped,state:state(s),alerts:x.alerts};
});
obs('legacy-valid-response', () => {
  const x=world();
  const initializers=[];
  let complete;
  x.ctx.document={};
  x.ctx.horizon.addInitFunction=function(fn) { initializers.push(fn); };
  x.ctx.horizon.ajax={get_messages(request){return request.getResponseHeader('X-Horizon-Messages');}};
  function jquery(value) {
    return {
      ajaxComplete(fn) { complete=fn; return this; },
      click() { return this; },
      alert() { return this; },
      each(fn) {
        if (Array.isArray(value)) value.forEach((item,index)=>fn.call(item,index,item));
        return this;
      }
    };
  }
  jquery.parseJSON=JSON.parse;
  x.ctx.$=jquery;
  load(x.ctx,'horizon.messages.js');
  const calls=[]; const reads=[];
  x.ctx.horizon.alert=function(){calls.push(Array.from(arguments));};
  initializers.forEach(fn=>fn());
  const legacy=JSON.stringify([['success','<b>saved</b>','safe'],['info','plain'],['warning','line\nnext','']]);
  complete({}, {getResponseHeader(name){reads.push(name);return name==='X-Horizon-Messages'?legacy:null;}}, {});
  return {calls,reads:reads.sort()};
});
