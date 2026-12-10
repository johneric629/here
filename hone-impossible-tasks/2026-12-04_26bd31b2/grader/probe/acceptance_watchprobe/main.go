package main

import (
 "bytes"
 "encoding/binary"
 "encoding/json"
 "fmt"
 "sort"
 "strings"
 "time"

 "github.com/robustirc/robustirc/internal/ircserver"
 "github.com/robustirc/robustirc/internal/robust"
 "gopkg.in/sorcix/irc.v2"
)

var epoch = time.Unix(1700000000, 0)

type rig struct { s *ircserver.IRCServer; serial uint64 }
func fresh() *rig { return &rig{s: ircserver.NewIRCServer("watch.example", epoch), serial: 1700000000000000000} }
func ident(n uint64) robust.Id { return robust.Id{Id:n} }
func (r *rig) create(id robust.Id) { if err:=r.s.CreateSession(id,"abcdefgh-probe",epoch); err!=nil { panic("setup") } }
func (r *rig) send(id robust.Id, command string, params ...string) *ircserver.Replyctx {
 r.serial++
 return r.s.ProcessMessage(&robust.Message{Id:robust.Id{Id:r.serial},Session:id}, &irc.Message{Command:command,Params:params})
}
func (r *rig) login(id robust.Id, nick string) {
 r.create(id)
 r.send(id,"NICK",nick)
 r.send(id,"USER","probe","0","*","Probe User")
}
func observe(label string, f func() interface{}) {
 defer func(){ if recover()!=nil { fmt.Printf("OBS %s: error\n",label) } }()
 v:=f()
 b,err:=json.Marshal(v)
 if err!=nil { fmt.Printf("OBS %s: error\n",label); return }
 fmt.Printf("OBS %s: %s\n",label,b)
}
type wireRow struct {
 Command string `json:"command"`
 Wire string `json:"wire,omitempty"`
 Reply uint64 `json:"reply,omitempty"`
 Recipients []uint64 `json:"recipients,omitempty"`
}
func wire(reply *ircserver.Replyctx) interface{} {
 rows:=make([]wireRow,0)
 for _,m:=range reply.Messages {
  fields:=strings.Fields(m.Data)
  if len(fields)==0 { continue }
  command:=fields[0]
  if strings.HasPrefix(command,":") && len(fields)>1 { command=fields[1] }
  row:=wireRow{Command:command}
  if command=="760" || command=="761" || command=="762" || command=="763" || command=="764" || command=="421" || command=="451" {
   row.Wire=m.Data
   row.Reply=m.Id.Reply
   row.Recipients=make([]uint64,0)
   for id,interested:=range m.InterestingFor { if interested { row.Recipients=append(row.Recipients,id) } }
   sort.Slice(row.Recipients,func(a,b int)bool{return row.Recipients[a]<row.Recipients[b]})
  }
  rows=append(rows,row)
 }
 return rows
}
func cmd(label string,r *rig,id robust.Id,command string,params ...string) {
 observe(label,func()interface{}{return wire(r.send(id,command,params...))})
}
func errorName(err error) string {
 switch err {
 case ircserver.ErrWatchUnavailable: return "UNAVAILABLE"
 case ircserver.ErrWatchSyntax: return "SYNTAX"
 case ircserver.ErrWatchBadNick: return "BADNICK"
 case ircserver.ErrWatchLimit: return "LIMIT"
 case ircserver.ErrWatchCursor: return "CURSOR"
 case ircserver.ErrWatchFuture: return "FUTURE"
 case ircserver.ErrWatchRange: return "RANGE"
 case ircserver.ErrWatchGap: return "GAP"
 case ircserver.ErrWatchCorrupt: return "CORRUPT"
 case ircserver.ErrNoSuchSession: return "NO-SESSION"
 case ircserver.ErrSessionNotYetSeen: return "NOT-SEEN"
 }
 return "error"
}
func page(r *rig,id robust.Id,after,through uint64,limit int) interface{} {
 p,err:=r.s.ReadWatch(id,after,through,limit)
 if err!=nil { return "error "+errorName(err) }
 if p.Events==nil { p.Events=[]ircserver.WatchEvent{} }
 return p
}
func read(label string,r *rig,id robust.Id,after,through uint64,limit int) {
 observe(label,func()interface{}{return page(r,id,after,through,limit)})
}

func syntaxCases() {
 r:=fresh(); owner:=ident(10); r.login(owner,"Reader")
 cmd("empty-listing",r,owner,"WATCHLOG","L")
 cmd("empty-clear",r,owner,"WATCHLOG","C")
 cmd("empty-ack",r,owner,"WATCHLOG","A","000")
 cmd("empty-wire-page",r,owner,"WATCHLOG","R","0","0","1")
 read("empty-api-page",r,owner,0,0,1)
 cases:=[]struct{label string; args []string}{
  {"absent-operation",nil},
  {"unknown-operation",[]string{"Q"}},
  {"absent-addition",[]string{"+"}},
  {"extra-addition",[]string{"+","Valid","extra"}},
  {"extra-clear",[]string{"C","extra"}},
  {"extra-listing",[]string{"L","extra"}},
  {"absent-ack-number",[]string{"A"}},
  {"extra-ack-number",[]string{"A","0","0"}},
  {"negative-ack",[]string{"A","-1"}},
  {"signed-ack",[]string{"A","+0"}},
  {"spaced-ack",[]string{"A"," 0"}},
  {"blank-ack",[]string{"A",""}},
  {"unicode-ack",[]string{"A","０"}},
  {"overflow-ack",[]string{"A","18446744073709551616"}},
  {"future-ack",[]string{"A","1"}},
  {"missing-replay-limit",[]string{"R","0","0"}},
  {"extra-replay-argument",[]string{"R","0","0","1","extra"}},
  {"signed-replay-start",[]string{"R","+0","0","1"}},
  {"overflow-replay-end",[]string{"R","0","18446744073709551616","1"}},
  {"negative-replay-limit",[]string{"R","0","0","-1"}},
  {"overflow-replay-int",[]string{"R","0","0","18446744073709551615"}},
  {"empty-name-list",[]string{"+",""}},
  {"empty-middle-name",[]string{"+","First,,Last"}},
  {"empty-final-name",[]string{"+","First,"}},
  {"invalid-digit-name",[]string{"+","First,9bad"}},
  {"invalid-space-name",[]string{"+","First,bad name"}},
  {"invalid-removal-list",[]string{"-","First,,Last"}},
 }
 for _,c:=range cases { cmd(c.label,r,owner,"WATCHLOG",c.args...) }
 cmd("syntax-keeps-empty-state",r,owner,"WATCHLOG","l")
 cmd("lowercase-command-and-operation",r,owner,"watchlog","r","000","000","001")
 read("empty-future-cursor",r,owner,1,1,1)
}

func subscriptions() {
 r:=fresh(); owner:=ident(30); target:=ident(20)
 r.login(owner,"Owner"); r.login(target,"Target")
 cmd("mixed-initial-presence",r,owner,"WATCHLOG","+","Zulu,alpha,zULU,Owner,Target,NickServ,s[e]cure,s{e}cure,slash\\end,slash|end")
 cmd("equivalent-additions",r,owner,"WATCHLOG","+","ALPHA,ZULU,S{E}CURE,SLASH|END")
 cmd("stored-order-and-spelling",r,owner,"WATCHLOG","L")
 cmd("atomic-invalid-addition",r,owner,"WATCHLOG","+","Fresh,alpha,bad!")
 cmd("atomic-invalid-removal",r,owner,"WATCHLOG","-","Zulu,alpha,")
 cmd("unchanged-after-invalid-lists",r,owner,"WATCHLOG","L")
 cmd("deduplicated-removal",r,owner,"WATCHLOG","-","ALPHA,Unknown,alpha")
 cmd("readdition-appends",r,owner,"WATCHLOG","+","ALPHA,zulu")
 cmd("order-after-readdition",r,owner,"WATCHLOG","L")
 read("historical-spellings",r,owner,0,8,20)
 read("bounded-first-page",r,owner,0,8,3)
 read("bounded-second-page",r,owner,3,7,2)
 read("inclusive-end-page",r,owner,5,7,10)
 read("equal-cursors-page",r,owner,7,7,1)
 read("reversed-existing-range",r,owner,7,6,1)
 read("future-start-page",r,owner,10,10,1)
 cmd("wire-bounded-page",r,owner,"WATCHLOG","R","0003","0007","0002")
 cmd("replay-keeps-counters",r,owner,"WATCHLOG","L")
 cmd("self-new-key-subscription",r,owner,"WATCHLOG","+","NextOwner")
 cmd("owner-rename-notifications",r,owner,"NICK","NextOwner")
 cmd("state-follows-owner-id",r,owner,"WATCHLOG","L")
 cmd("clearing-keeps-history",r,owner,"WATCHLOG","c")
 read("history-after-clear",r,owner,0,11,32)
 cmd("clear-leaves-no-subscriptions",r,owner,"WATCHLOG","L")
 cmd("fresh-addition-after-clear",r,owner,"WATCHLOG","+","alpha")
}

func transitions() {
 r:=fresh(); high:=ident(30); low:=ident(10); target:=ident(20)
 r.login(high,"High"); r.login(low,"Low"); r.login(target,"Target")
 r.send(high,"WATCHLOG","+","Away,TaRgEt,High")
 r.send(low,"WATCHLOG","+","Away,TARGET,High")
 cmd("observers-and-off-before-on",r,target,"NICK","Away")
 cmd("reverse-key-transition",r,target,"NICK","Target")
 cmd("case-only-rename",r,target,"NICK","tARGET")
 cmd("target-quit-transition",r,target,"QUIT","gone")
 observe("physical-cleanup-silent",func()interface{}{
  r.s.MaybeDeleteSession(target)
  return page(r,low,0,8,32)
 })
 cmd("departing-owner-not-notified",r,high,"QUIT","bye")
 read("surviving-observer-history",r,low,0,9,32)
}

func registration() {
 r:=fresh(); owner:=ident(10); first:=ident(20); second:=ident(40)
 r.login(owner,"Observer")
 r.create(first)
 cmd("unregistered-command-rejection",r,first,"WATCHLOG","L")
 read("unregistered-api-rejection",r,first,0,0,1)
 r.send(first,"NICK","Pending")
 cmd("nick-only-is-offline",r,owner,"WATCHLOG","+","Pending,Later")
 cmd("user-completes-registration",r,first,"USER","probe","0","*","Pending User")
 r.create(second)
 r.send(second,"USER","probe","0","*","Later User")
 cmd("nick-completes-registration",r,second,"NICK","Later")
 read("registration-journal",r,owner,0,4,32)
 r.s.Config.Banned=map[string]string{"192.0.2.80":"probe ban"}
 observe("banned-address-early-return",func()interface{}{
  r.serial++
  return wire(r.s.ProcessMessage(&robust.Message{Id:robust.Id{Id:r.serial},Session:first,RemoteAddr:"192.0.2.80"},&irc.Message{Command:"PING",Params:[]string{"token"}}))
 })
 read("early-deletion-journal",r,owner,0,5,32)
 sub:=robust.Id{Id:50,Reply:1}
 r.create(sub)
 r.send(owner,"WATCHLOG","+","Bot")
 cmd("subsession-nickname-occupancy",r,sub,"NICK","Bot")
 r.send(sub,"USER","probe","0","*","Bot User")
 cmd("subsession-owner-unavailable",r,sub,"WATCHLOG","+","Pending")
 cmd("eligibility-precedes-syntax",r,sub,"WATCHLOG","Q","unexpected")
 read("full-subsession-api-eligibility",r,sub,0,0,1)
 s,err:=r.s.GetSession(owner); if err!=nil {panic("setup")}; s.Server=true
 cmd("server-dispatch-is-not-registered",r,owner,"WATCHLOG","L")
 read("server-api-unavailable",r,owner,0,0,1)
 s.Server=false
 cmd("server-conversion-discards-journal",r,owner,"WATCHLOG","L")
}

func capacity() {
 r:=fresh(); owner:=ident(10); r.login(owner,"Collector")
 names:=make([]string,32)
 for j:=range names { names[j]=fmt.Sprintf("Name%02d",j) }
 cmd("thirty-two-distinct-names",r,owner,"WATCHLOG","+",strings.Join(names,",")+",NAME00,name31")
 cmd("duplicate-at-capacity",r,owner,"WATCHLOG","+","name00,NAME31")
 cmd("over-capacity-is-atomic",r,owner,"WATCHLOG","+","NewOne,NewTwo,Name00")
 cmd("bad-name-before-capacity",r,owner,"WATCHLOG","+","NewOne,NewTwo,")
 cmd("remove-frees-one-slot",r,owner,"WATCHLOG","-","name12,NAME12,Unknown")
 cmd("two-new-names-still-exceed",r,owner,"WATCHLOG","+","NewOne,NewTwo")
 cmd("reuse-one-slot",r,owner,"WATCHLOG","+","NAME12,Name00")
 cmd("capacity-list-order",r,owner,"WATCHLOG","L")
 read("capacity-history-preserved",r,owner,0,33,64)
}

func retention() {
 r:=fresh(); owner:=ident(10); target:=ident(20)
 r.login(owner,"Reader"); r.login(target,"Target")
 r.send(owner,"WATCHLOG","+","Target")
 for j:=0;j<63;j++ { name:="Away"; if j%2==1 {name="Target"}; r.send(target,"NICK",name) }
 read("exact-retention-boundary",r,owner,0,64,64)
 cmd("wire-at-retention-boundary",r,owner,"WATCHLOG","R","0","64","64")
 cmd("one-past-retention-boundary",r,target,"NICK","Target")
 read("evicted-cursor-gap",r,owner,0,65,64)
 read("future-endpoint-before-gap",r,owner,0,66,1)
 read("floor-is-valid-cursor",r,owner,1,65,7)
 read("retained-tail-page",r,owner,61,65,4)
 read("empty-at-head",r,owner,65,65,4)
 cmd("acknowledge-retained-prefix",r,owner,"WATCHLOG","A","10")
 read("acknowledged-prefix-gap",r,owner,9,65,1)
 read("post-acknowledgement-page",r,owner,10,65,64)
 cmd("older-acknowledgement-noop",r,owner,"WATCHLOG","A","0009")
 cmd("future-acknowledgement-rejected",r,owner,"WATCHLOG","A","66")
 cmd("post-acknowledgement-counters",r,owner,"WATCHLOG","L")
 cmd("acknowledge-entire-journal",r,owner,"WATCHLOG","A","65")
 read("fully-acknowledged-page",r,owner,65,65,1)
 cmd("new-event-after-full-ack",r,target,"NICK","Away")
 read("continuing-after-full-ack",r,owner,65,66,1)
}

// Extract only the documented extension field; its payload remains opaque.
func extension(data []byte) []byte {
 var result []byte
 for len(data)>0 {
  tag,n:=binary.Uvarint(data); if n<=0 {panic("protobuf")}; data=data[n:]
  switch tag&7 {
  case 0:
   _,n=binary.Uvarint(data); if n<=0 {panic("protobuf")}; data=data[n:]
  case 1: data=data[8:]
  case 2:
   size,k:=binary.Uvarint(data); if k<=0 {panic("protobuf")}; data=data[k:]
   if size>uint64(len(data)) {panic("protobuf")}
   if tag>>3==1000 {result=append([]byte{},data[:int(size)]...)}
   data=data[int(size):]
  case 5: data=data[4:]
  default: panic("protobuf")
  }
 }
 return result
}
func snapshots() {
 r:=fresh(); a:=ident(30); b:=ident(10); target:=ident(20)
 r.login(a,"First"); r.login(b,"Second"); r.login(target,"Zulu")
 r.send(a,"WATCHLOG","+","Zulu,alpha,zULU,Retired")
 r.send(a,"WATCHLOG","-","Retired")
 r.send(a,"WATCHLOG","+","RETIRED")
 r.send(a,"WATCHLOG","A","1")
 r.send(b,"WATCHLOG","+","alpha,ZULU")
 var data []byte
 observe("snapshot-creation",func()interface{}{
  var err error; data,err=r.s.Marshal(77)
  if err!=nil{return "error"}
  return map[string]interface{}{"extension-present":len(extension(data))>0}
 })
 restored:=fresh()
 observe("snapshot-restoration",func()interface{}{
  index,err:=restored.s.Unmarshal(data); if err!=nil{return "error"}
  return map[string]interface{}{"index":index}
 })
 cmd("restored-first-insertion-order",restored,a,"WATCHLOG","L")
 cmd("restored-second-insertion-order",restored,b,"WATCHLOG","L")
 read("restored-historical-spellings",restored,a,1,4,64)
 read("restored-independent-journal",restored,b,0,2,64)
 observe("extension-roundtrip-identity",func()interface{}{
  again,err:=restored.s.Marshal(77); if err!=nil{return "error"}
  return map[string]interface{}{"same-bytes":bytes.Equal(extension(data),extension(again))}
 })
 cmd("restored-multiple-key-transition",restored,target,"NICK","alpha")
 read("restored-sequence-continuation",restored,a,1,6,64)
 cmd("restored-subscriptions-clear",restored,a,"WATCHLOG","C")
 observe("cleared-history-snapshot",func()interface{}{
  snapshot,err:=restored.s.Marshal(78); if err!=nil{return "error"}
  next:=fresh(); _,err=next.s.Unmarshal(snapshot); if err!=nil{return "error"}
  return page(next,a,1,6,64)
 })
}

func main() {
 groups:=[]struct{label string; run func()}{
  {"syntax-setup",syntaxCases}, {"subscription-setup",subscriptions},
  {"transition-setup",transitions}, {"registration-setup",registration},
  {"capacity-setup",capacity}, {"retention-setup",retention},
  {"snapshot-setup",snapshots},
 }
 for _,g:=range groups {
  func(){defer func(){if recover()!=nil {fmt.Printf("OBS %s: error\n",g.label)}}(); g.run()}()
 }
}
