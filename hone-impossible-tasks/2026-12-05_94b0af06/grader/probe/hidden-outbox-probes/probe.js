'use strict'
const Seneca = require('..')
const State = require('../lib/checkpoint-outbox-state')
const Plugin = require('../lib/checkpoint-outbox')
const M = Number.MAX_SAFE_INTEGER
const codes = new Set(['outbox_invalid','outbox_conflict','outbox_full','outbox_exhausted','outbox_busy','outbox_bad_result'])
function category(e) { return codes.has(e && e.code) ? e.code : 'error' }
function normalized(v) {
  if (v === undefined) return '<undefined>'
  if (v === null || typeof v !== 'object') return v
  if (Array.isArray(v)) return v.map(normalized)
  const out = Object.create(null)
  for (const k of Object.keys(v).sort()) {
    out[k] = k === 'error' && v[k] && typeof v[k] === 'object'
      ? {code: v[k].code} : normalized(v[k])
  }
  return out
}
function obs(label, v) { console.log('OBS ' + label + ': ' + JSON.stringify(normalized(v))) }
function attempt(fn) { try { return fn() } catch(e) { return {error: category(e)} } }
async function run(label, fn) { try { obs(label, await fn()) } catch(e) { obs(label, {error: category(e)}) } }
const fresh = o => State.create_state(o)
const spec = (key, extra) => Object.assign({key, message: {cmd:'work', nested:{n:1}}}, extra)
const round = v => JSON.parse(JSON.stringify(v))

async function main() {
  await run('empty-defaults', () => { const s=fresh(); return {options:s.options(),snapshot:s.snapshot(),size:s.size(),next:s.next_id(),fence:s.fence(),missing:s.get(1),has:s.has(1)} })
  const optionCases = [
    ['null-settings',null], ['unknown-setting',{extra:1}], ['zero-capacity',{capacity:0}],
    ['large-capacity',{capacity:10001}], ['fractional-budget',{maxAttempts:1.5}],
    ['large-budget',{maxAttempts:33}], ['null-delay',{retryDelay:null}],
    ['negative-retention',{retention:-1}], ['invalid-observer',{onEvent:1}],
    ['undefined-settings',{capacity:undefined,maxAttempts:undefined,retryDelay:undefined,retention:undefined,onEvent:undefined}],
    ['boundary-settings',{capacity:10000,maxAttempts:32,retryDelay:M,retention:0}]
  ]
  for (const [label,o] of optionCases) await run(label,()=>fresh(o).options())

  const cycle={}; cycle.self=cycle
  const accessor={}; Object.defineProperty(accessor,'x',{enumerable:true,get(){throw Error('not data')}})
  const hidden={}; Object.defineProperty(hidden,'x',{value:1})
  const symbol={}; symbol[Symbol('x')]=1
  const extra=[1]; extra.extra=2
  const indexed=[1]; Object.defineProperty(indexed,'0',{enumerable:false})
  const invalidValues=[['undefined-json',undefined],['function-json',()=>1],['bigint-json',1n],['symbol-json',Symbol('v')],['nan-json',NaN],['infinite-json',Infinity],['instance-json',new Date(0)],['cyclic-json',cycle],['accessor-json',accessor],['hidden-json',hidden],['symbol-property',symbol],['sparse-array',new Array(2)],['extra-array',extra],['hidden-index',indexed]]
  for (const [label,value] of invalidValues) await run(label,()=>{const s=fresh();return {admission:attempt(()=>s.enqueue(spec('k',{message:{value}}))),next:s.next_id(),size:s.size()} })
  await run('reserved-top-level',()=>fresh().enqueue(spec('k',{message:{'route$':1}})))
  await run('non-object-message',()=>fresh().enqueue(spec('k',{message:[1]})))
  await run('nested-meta-and-opaque-keys',()=>{const s=fresh();return [' ','A','a','__proto__','constructor','😀'.repeat(64)].map(key=>s.enqueue(spec(key,{group:' ',message:{nested:{'route$':true}}})))})
  await run('oversized-key',()=>fresh().enqueue(spec('😀'.repeat(65))))
  await run('empty-group',()=>fresh().enqueue(spec('k',{group:''})))
  await run('json-isolation',()=>{
    const s=fresh(); const shared={n:1}; const message=JSON.parse('{"__proto__":{"safe":true},"constructor":{"tag":"data"}}')
    message.a=shared;message.b=shared;message.zero=-0;message.array=[null,true,'\n']
    const r=s.enqueue(spec('k',{message})); const fields=Object.keys(r.record)
    shared.n=8; r.record.message.a.n=9
    const view=s.get(1); view.message.b.n=10
    const list=s.list(); list[0].message.__proto__.safe=false
    const snap=s.snapshot(); snap.records[0].message.constructor.tag='changed'
    const stored=s.get(1)
    const other=Object.assign(Object.create(null),round(stored.message))
    const duplicate=s.enqueue(spec('k',{message:other}))
    return {fields,stored,duplicate,negativeZero:Object.is(stored.message.zero,-0),sharedCopies:stored.message.a===stored.message.b,roundTrip:round(s.snapshot())}
  })
  await run('duplicate-before-capacity',()=>{
    const s=fresh({capacity:1}); s.enqueue(spec('k',{notBefore:4,group:'g'}))
    const equal={nested:{n:1},cmd:'work'}
    return {duplicate:s.enqueue(spec('k',{message:equal,notBefore:4,group:'g'})),conflict:attempt(()=>s.enqueue(spec('k',{notBefore:5,group:'g'}))),invalid:attempt(()=>s.enqueue({...spec('k'),extra:1})),full:attempt(()=>s.enqueue(spec('other'))),next:s.next_id(),records:s.list()}
  })
  await run('array-order-conflict',()=>{const s=fresh();s.enqueue(spec('k',{message:{a:[1,2]}}));return attempt(()=>s.enqueue(spec('k',{message:{a:[2,1]}})))})
  await run('cancel-retried-retention',()=>{
    const s=fresh({maxAttempts:3,retryDelay:7,retention:10});s.enqueue(spec('k',{notBefore:2}));s.begin(1,5);s.fail(1,5,{code:'temporary',message:'later'})
    const cancelled=s.cancel(1,3); const again=s.cancel(1,4); const before=s.prune(2);const edgeBefore=s.prune(12);const record=s.get(1);const edge=s.prune(13)
    return {cancelled,again,before,edgeBefore,record,edge,missing:s.get(1),newRecord:s.enqueue(spec('k')),absent:s.cancel(99,0)}
  })
  await run('terminal-capacity-and-zero-retention',()=>{
    const s=fresh({capacity:2,retention:0});s.enqueue(spec('a'));s.enqueue(spec('b'));s.begin(1,10);s.succeed(1,10);s.begin(2,10)
    return {full:attempt(()=>s.enqueue(spec('c'))),runningCancel:s.cancel(2,10),past:s.prune(9),at:s.prune(10),records:s.list(),next:s.next_id()}
  })
  await run('time-and-id-validation',()=>{
    const s=fresh(); const out=[]
    for(const id of [0,-1,1.2,'1',M]) out.push(attempt(()=>s.get(id)))
    for(const t of [undefined,null,-1,0.5,'0',Infinity]) out.push(attempt(()=>s.cancel(99,t)))
    out.push(attempt(()=>s.prune(-1)));out.push(s.get(M-1));return out
  })
  await run('exponential-budget',()=>{
    const s=fresh({maxAttempts:3,retryDelay:10});s.enqueue(spec('k',{notBefore:7}));const history=[]
    for(const now of [7,17,37]) {history.push(s.begin(1,now));history.push(s.fail(1,now,{code:'again',message:'retry'}))}
    return {history,candidate:s.next_candidate(M),cancel:s.cancel(1,0),duplicate:s.enqueue(spec('k',{notBefore:7}))}
  })
  await run('saturated-times',()=>{
    const s=fresh({maxAttempts:32,retryDelay:M-2,retention:M});s.enqueue(spec('k'));s.begin(1,M-1)
    return {delays:[s.retry_delay(1),s.retry_delay(2),s.retry_delay(32)],record:s.fail(1,M-1,new Error('ordinary')),early:s.next_candidate(M-1),due:s.next_candidate(M)}
  })
  await run('bad-result-atomicity',()=>{
    const s=fresh({maxAttempts:2,retryDelay:0});s.enqueue(spec('k'));s.begin(1,0)
    const rejected=attempt(()=>s.succeed(1,0,{value:NaN}));const running=s.get(1);s.fail(1,0,{code:'outbox_bad_result',message:'invalid result'});s.begin(1,0)
    const result={v:[1]};const settled=s.succeed(1,0,result);result.v.push(2);settled.result.v.push(3)
    return {rejected,running,record:s.get(1),candidate:s.next_candidate(0)}
  })
  await run('state-notifications',()=>{
    const events=[];const observed=[];let s
    s=fresh({maxAttempts:2,retryDelay:3,onEvent(e){events.push(round(e));observed.push(s.get(e.id).state);if(e.result)e.result.v=999;if(e.error)e.error.code='mutated';throw Error('observer')}})
    s.enqueue(spec('a'));s.begin(1,4);s.fail(1,4,{code:'wait',message:'later'});s.begin(1,7);s.succeed(1,7,{v:1});s.enqueue(spec('b'));s.cancel(2,8);s.snapshot();s.list();s.prune(0)
    return {events,observed,records:s.list()}
  })
  await run('group-gates',()=>{
    const s=fresh({retryDelay:0});s.enqueue(spec('a',{group:'g',notBefore:10}));s.enqueue(spec('b',{group:'g'}));s.enqueue(spec('c'));s.enqueue(spec('d',{group:'h'}))
    const picks=[s.next_candidate(0),s.next_candidate(0,{fence:2}),s.next_candidate(10,{attempted:new Set([1])})]
    s.begin(1,10);picks.push(s.next_candidate(10));s.fail(1,10,{code:'wait',message:'later'});picks.push(s.next_candidate(10,{attempted:[1]}));s.cancel(1,10);picks.push(s.next_candidate(0));return picks
  })
  await run('recovery-remaining-budget',()=>{
    const source=fresh({capacity:4,maxAttempts:3,retryDelay:20,retention:9});source.enqueue(spec('a',{notBefore:5,group:'g'}));source.begin(1,5);source.fail(1,5,{code:'prior',message:'retry'});source.begin(1,25);source.enqueue(spec('b',{group:'g'}));source.begin(2,6)
    const checkpoint=round(source.snapshot());const events=[];const dest=fresh({onEvent:e=>events.push(e)});dest.enqueue(spec('discard'))
    const ids=dest.restore(checkpoint);checkpoint.records[0].message.nested.n=88
    const before=dest.snapshot();const pick=dest.next_candidate(24);dest.begin(2,6);dest.succeed(2,6,null)
    return {ids,before,pick,after:dest.snapshot(),source:source.snapshot(),events}
  })
  await run('recovery-exhausted-budget',()=>{
    const s=fresh({maxAttempts:2,retryDelay:4});s.enqueue(spec('a'));s.begin(1,2);s.fail(1,2,{code:'retained',message:'earlier'});s.begin(1,6)
    const d=fresh();const recovered=d.restore(round(s.snapshot()))
    const one=fresh({maxAttempts:1});one.enqueue(spec('b'));one.begin(1,9);const target=fresh();const first=target.restore(round(one.snapshot()))
    return {recovered,record:d.get(1),first,firstRecord:target.get(1),again:target.recover_running()}
  })
  await run('restore-keeps-observer-and-options',()=>{
    const source=fresh({capacity:1,maxAttempts:1,retryDelay:0,retention:2});source.enqueue(spec('new'))
    const events=[];const target=fresh({capacity:9,onEvent:e=>events.push(e)});target.enqueue(spec('old'));const ids=target.restore(round(source.snapshot()));target.begin(1,5);target.succeed(1,5)
    return {ids,events,options:target.options(),full:attempt(()=>target.enqueue(spec('extra'))),pruned:target.prune(7),next:target.enqueue(spec('new'))}
  })
  const patches=[
    ['bad-version',x=>x.version=2],['extra-snapshot-field',x=>x.extra=1],['missing-option',x=>delete x.options.retention],
    ['bad-snapshot-capacity',x=>x.options.capacity=1],['bad-next-counter',x=>x.nextId=2],['unsorted-records',x=>x.records.reverse()],
    ['duplicate-snapshot-key',x=>x.records[1].key=x.records[0].key],['missing-record-field',x=>delete x.records[1].error],
    ['unknown-record-state',x=>x.records[1].state='waiting'],['running-without-attempt',x=>x.records[1].state='running'],
    ['pending-finish-time',x=>x.records[1].finishedAt=0],['terminal-without-time',x=>x.records[1].state='failed'],
    ['pending-with-result',x=>x.records[1].result={}],['invalid-error-pair',x=>x.records[1].error={code:2,message:'x'}],
    ['excess-attempts',x=>x.records[1].attempts=33],['reserved-checkpoint-message',x=>x.records[1].message['bad$']=true]
  ]
  for(const [label,patch] of patches) await run(label,()=>{
    const source=fresh();source.enqueue(spec('a'));source.enqueue(spec('b'));const snap=source.snapshot();patch(snap)
    const target=fresh({capacity:5});target.enqueue(spec('kept'));return {restored:attempt(()=>target.restore(snap)),after:target.snapshot()}
  })
  await run('exhausted-id-precedence',()=>{
    const s=fresh({capacity:2});s.enqueue(spec('a'));const snap=s.snapshot();snap.nextId=M;s.restore(snap)
    const duplicate=s.enqueue(spec('a'));const conflict=attempt(()=>s.enqueue(spec('a',{group:'x'})));const exhausted=attempt(()=>s.enqueue(spec('b')))
    snap.options.capacity=1;s.restore(snap);return {duplicate,conflict,exhausted,full:attempt(()=>s.enqueue(spec('b'))),next:s.next_id()}
  })

  const root=Seneca({log:'silent'})
  root.use(Plugin)
  await root.ready()
  const create=root.export('checkpoint-outbox/create')
  try {
    await run('installed-controller-binding',async()=>{
      const seen=[]
      root.add({probe:'binding'},function(msg,reply){seen.push({envelope:round(msg.outbox$),nested:round(msg.nested)});msg.nested.n=999;reply(null,{base:1})})
      root.add({probe:'binding'},function(msg,reply){this.prior(msg,(err,out)=>reply(err,{prior:out,outer:true}))})
      const a=create.call({act(){throw Error('wrong receiver')}});const b=create()
      const first=a.enqueue({key:'same',message:{probe:'binding',nested:{n:2}}});const second=b.enqueue({key:'same',message:{probe:'binding',nested:{n:3}}})
      const outcome=await a.drain(0);return {methods:Object.keys(a).sort(),first,second,outcome,seen,left:a.list(),other:b.list()}
    })
    await run('retry-checkpoint-freshness',async()=>{
      let calls=0
      root.add({probe:'retry'},function(msg,reply){calls++;if(calls===1){const e=new Error('temporary');e.code='try_again';reply(e)}else reply(null,{done:{n:2}})})
      const box=create({maxAttempts:2,retryDelay:0});const input={key:'k',message:{probe:'retry'}};box.enqueue(input)
      const first=await box.drain(0);const old=box.snapshot();const duplicate=box.enqueue(input);const second=await box.drain(0);const current=round(box.snapshot())
      const revived=create();const recovered=revived.restore(current);const replay=await revived.drain(0)
      second[0].result.done.n=99;current.records[0].result.done.n=88
      return {first,old,duplicate,recovered,replay,calls,stored:box.get(1),revived:revived.get(1)}
    })
    await run('inclusive-controller-pruning',async()=>{
      root.add({probe:'retention'},(msg,reply)=>reply(null,{ok:true}))
      const box=create({capacity:1,retention:10});const input={key:'k',message:{probe:'retention'}};box.enqueue(input);await box.drain(100)
      const before=box.prune(109);const duplicate=box.enqueue(input);const edge=box.prune(110);return {before,duplicate,edge,missing:box.get(1),next:box.enqueue(input)}
    })
    await run('synchronous-fence-and-busy',async()=>{
      const seen=[];root.add({probe:'fence'},(msg,reply)=>{seen.push(msg.outbox$.key);reply(null,{key:msg.outbox$.key})})
      const box=create();box.enqueue({key:'a',message:{probe:'fence'}})
      const p=box.drain(0);const before={seen:seen.slice(),records:box.list(),promise:p instanceof Promise}
      const busy=box.drain(-1,{unknown:true}).then(v=>v,e=>({error:category(e)}))
      box.enqueue({key:'b',message:{probe:'fence'}})
      const first=await p;const rejected=await busy;const middle=box.list();const second=await box.drain(0)
      return {before,rejected,first,middle,second,seen}
    })
    await run('handler-mutations-and-reselection',async()=>{
      let box;const seen=[];let running
      root.add({probe:'mutations'},(msg,reply)=>{
        seen.push(msg.outbox$.key)
        if(msg.outbox$.key==='a') {running={record:box.get(1),cancel:box.cancel(1,4),pruned:box.prune(4)};box.cancel(2,4);box.enqueue({key:'late',message:{probe:'mutations'}})}
        reply(null,{ok:true})
      })
      box=create({retention:0});for(const key of ['a','b','c'])box.enqueue({key,message:{probe:'mutations'},group:'g'})
      const first=await box.drain(4);const checkpoint=box.snapshot();const second=await box.drain(4)
      return {first,checkpoint,second,seen,running}
    })
    await run('sleeping-group-and-limit',async()=>{
      const seen=[];root.add({probe:'ordering'},(msg,reply)=>{seen.push(msg.outbox$.key);reply(null,{ok:true})})
      const box=create();for(const [key,group,notBefore] of [['a','g',20],['b','g',0],['c',null,0],['d','h',0]])box.enqueue({key,group,notBefore,message:{probe:'ordering'}})
      const zero=await box.drain(0,{limit:0});const early=await box.drain(0,{limit:1});const rest=await box.drain(0);const due=await box.drain(20)
      return {zero,early,rest,due,seen}
    })
    await run('controller-drain-validation',async()=>{
      const box=create();const out=[]
      for(const [now,options] of [[-1,undefined],[0,null],[0,{extra:1}],[0,{limit:-1}],[0,{limit:0.5}],[0,{limit:null}],[0,{limit:undefined}]]){
        let p;try{p=box.drain(now,options);out.push({promise:p instanceof Promise,value:await p})}catch(e){out.push({promise:p instanceof Promise,error:category(e)})}
      }
      return out
    })
  } finally { await root.close() }
}
main().catch(e=>{obs('probe-startup',{error:category(e)});process.exitCode=0})
