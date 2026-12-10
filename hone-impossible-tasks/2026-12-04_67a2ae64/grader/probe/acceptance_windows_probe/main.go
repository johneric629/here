package main

import (
 "encoding/json"
 "fmt"
 "io"
 "net/http"
 "net/http/httptest"
 "os"
 "path/filepath"
 "sort"
 "strings"
 "sync"

 "github.com/qiniu/goc/pkg/cover"
)

type worker struct {
 mu sync.Mutex
 url, name, body string
 status int
 server *httptest.Server
}
type laboratory struct {
 workers []*worker
 mu sync.Mutex
 events []string
}
func newLab() *laboratory {
 l := &laboratory{}
 for i:=0;i<3;i++ {
  w:=&worker{status:200,body:"mode: count\n"}
  w.server=httptest.NewServer(http.HandlerFunc(func(out http.ResponseWriter,r *http.Request){
   b,_:=io.ReadAll(r.Body)
   w.mu.Lock(); name,body,status:=w.name,w.body,w.status; w.mu.Unlock()
   l.mu.Lock(); l.events=append(l.events,fmt.Sprintf("%s %s %s type=%q body=%q",name,r.Method,r.URL.Path,r.Header.Get("Content-Type"),string(b))); l.mu.Unlock()
   if status>=300 && status<400 {out.Header().Set("Location",w.url+"/redirected")}
   out.WriteHeader(status); io.WriteString(out,body)
  }))
  w.url=w.server.URL
  l.workers=append(l.workers,w)
 }
 sort.Slice(l.workers,func(i,j int)bool{return l.workers[i].url<l.workers[j].url})
 for i,w:=range l.workers {w.name=fmt.Sprintf("worker-%c",'a'+i)}
 return l
}
func (l *laboratory) close(){for _,w:=range l.workers {w.server.Close()}}
func (w *worker) set(body string,status int){w.mu.Lock();w.body=body;w.status=status;w.mu.Unlock()}
func (l *laboratory) begin(){l.mu.Lock();l.events=[]string{};l.mu.Unlock()}
func (l *laboratory) traffic() []string {l.mu.Lock();defer l.mu.Unlock();v:=make([]string,len(l.events));copy(v,l.events);return v}
func (l *laboratory) encode(v interface{}) string {
 b,e:=json.Marshal(v);if e!=nil{return `"encoding-error"`}
 s:=string(b)
 for _,w:=range l.workers{s=strings.ReplaceAll(s,w.url,w.name)}
 return s
}
func (l *laboratory) observe(label string,fn func()interface{}) {
 l.begin()
 defer func(){if recover()!=nil {fmt.Printf("OBS %s: error\n",label)}}()
 value:=fn()
 fmt.Printf("OBS %s: %s\n",label,l.encode(map[string]interface{}{"value":value,"traffic":l.traffic()}))
}
func request(h http.Handler,path,body,ctype string) interface{} {
 r:=httptest.NewRequest("POST",path,strings.NewReader(body));r.Header.Set("Content-Type",ctype)
 out:=httptest.NewRecorder();h.ServeHTTP(out,r)
 var v interface{}
 d:=json.NewDecoder(strings.NewReader(out.Body.String()));d.UseNumber()
 if d.Decode(&v)!=nil {v="non-json"}
 return map[string]interface{}{"status":out.Code,"type":strings.Split(out.Header().Get("Content-Type"),";")[0],"body":v}
}
func (l *laboratory) raw(label string,h http.Handler,body string){l.observe(label,func()interface{}{return request(h,"/v1/cover/window?revision=99&service=missing",body,"text/plain")})}
func payload(session string,revision int,extra map[string]interface{})string{
 m:=map[string]interface{}{"session":session,"revision":revision}
 for k,v:=range extra {m[k]=v};b,_:=json.Marshal(m);return string(b)
}
func (l *laboratory) q(label string,h http.Handler,session string,rev int,extra map[string]interface{}){l.raw(label,h,payload(session,rev,extra))}
func profile(file string,n int)string{return fmt.Sprintf("mode: count\n%s:1.1,2.2 1 %d\n",file,n)}
func two(hidden,visible int)string{return fmt.Sprintf("mode: count\nvisible.go:1.1,2.2 1 %d\nhidden.go:1.1,2.2 1 %d\n",visible,hidden)}
func main(){
 l:=newLab();defer l.close()
 a,b,c:=l.workers[0],l.workers[1],l.workers[2]
 s:=cover.NewMemoryBasedServer();h:=s.Route(io.Discard)
 for _,name:=range []string{"beta","alpha"}{
  data,_:=json.Marshal(map[string]string{"name":name,"address":a.url,"ip_revise":"false"})
  request(h,"/v1/cover/register",string(data),"application/json")
 }
 a.set(two(10,20),200)
 l.q("alias-preview",h,"first",0,map[string]interface{}{"commit":false,"service":[]string{"beta","alpha","beta"}})
 l.q("repeat-preview",h,"first",0,map[string]interface{}{"commit":false})
 l.q("filtered-start",h,"first",0,map[string]interface{}{"coverfile":[]string{"^visible[.]go$"}})
 a.set(two(3,25),200)
 l.q("hidden-reset",h,"first",1,map[string]interface{}{"coverfile":[]string{"visible"}})
 l.q("force-reset",h,"first",1,map[string]interface{}{"force":true,"coverfile":[]string{"visible"}})
 l.q("preview-rebase",h,"first",1,map[string]interface{}{"commit":false,"reset":"rebase","coverfile":[]string{"visible"}})
 l.q("preview-retains-baseline",h,"first",1,nil)
 l.q("whole-worker-rebase",h,"first",1,map[string]interface{}{"reset":"rebase","coverfile":[]string{"visible"}})
 l.q("equal-snapshot",h,"first",2,nil)
 a.set(two(5,28),200)
 l.q("complete-baseline",h,"first",3,nil)
 h2:=s.Route(io.Discard)
 l.q("shared-engine",h2,"first",4,map[string]interface{}{"commit":false})
 l.q("stale-engine",h,"first",3,nil)
 other:=cover.NewMemoryBasedServer();other.Store.Set(map[string][]string{"alpha":{a.url}})
 l.q("independent-object",other.Route(io.Discard),"first",0,map[string]interface{}{"commit":false})
 request(h,"/v1/cover/init","{}","application/json")
 l.q("empty-after-init",h,"first",4,nil)
 s.Store.Set(map[string][]string{"renamed":{a.url}});a.set(two(0,0),200)
 l.q("reappearance-baseline",h,"first",4,nil)
 l.observe("registry-preserved",func()interface{}{return s.Store.GetAll()})

 s.Store.Set(map[string][]string{"alpha":{a.url},"beta":{b.url}})
 a.set(profile("a.go",5),200);b.set(profile("b.go",10),200)
 l.q("partial-start",h,"partial",0,nil)
 a.set(profile("a.go",8),200);b.set("unavailable",503)
 l.q("partial-abort",h,"partial",1,nil)
 l.q("partial-commit",h,"partial",1,map[string]interface{}{"force":true})
 b.set(profile("b.go",13),200)
 l.q("recovered-baseline",h,"partial",2,map[string]interface{}{"service":[]string{"beta"}})
 a.set(profile("a.go",11),200)
 l.q("unselected-baseline",h,"partial",3,map[string]interface{}{"address":[]string{a.url,a.url}})
 l.q("reunited-baselines",h,"partial",4,nil)
 l.observe("legacy-whole-profile",func()interface{}{
  r:=httptest.NewRequest("POST","/v1/cover/profile",strings.NewReader(`{"service":["alpha"]}`));r.Header.Set("Content-Type","application/json")
  out:=httptest.NewRecorder();h.ServeHTTP(out,r)
  return map[string]interface{}{"status":out.Code,"profile":out.Body.String()}
 })
 l.q("legacy-isolated",h,"partial",5,map[string]interface{}{"commit":false})

 l.q("unknown-selection",h,"select",0,map[string]interface{}{"service":[]string{"unknown","alpha"}})
 l.q("unknown-forced",h,"select",0,map[string]interface{}{"commit":false,"force":true,"service":[]string{"unknown","alpha"}})
 l.q("all-unknown",h,"select",0,map[string]interface{}{"force":true,"address":[]string{"http://unregistered.invalid"}})
 l.q("literal-selector",h,"select",0,map[string]interface{}{"service":[]string{" alpha"}})
 l.q("revision-before-selection",h,"absent",1,map[string]interface{}{"service":[]string{"unknown"}})
 l.q("filter-before-revision",h,"absent",1,map[string]interface{}{"skipfile":[]string{"["}})
 l.q("filter-before-selection",h,"absent",0,map[string]interface{}{"service":[]string{"unknown"},"coverfile":[]string{"never","["}})

 s.Store.Set(map[string][]string{"alpha":{a.url},"beta":{b.url},"gamma":{c.url}})
 a.set("not a profile",200);b.set("unavailable",503);c.set(profile("c.go",7),200)
 l.q("collection-before-parsing",h,"phases",0,nil)
 l.q("mixed-failures",h,"phases",0,map[string]interface{}{"force":true})
 a.set(profile("a.go",4),200);b.set(profile("b.go",5),200);c.set(profile("c.go",9),200)
 l.q("failed-first-baselines",h,"phases",1,nil)
 a.set(profile("a.go",5),200);b.set("bad",200);c.set(profile("c.go",10),200)
 l.q("parse-abort",h,"phases",2,nil)
 b.set(profile("b.go",7),200)
 l.q("parse-rollback",h,"phases",2,nil)
 b.set("bad",200);a.set("bad",200);c.set("bad",200)
 l.q("all-unusable",h,"none",0,map[string]interface{}{"force":true})
 a.set(profile("a.go",1),302);b.set(profile("b.go",2),200);c.set(profile("c.go",3),200)
 l.q("redirect-refused",h,"redirect",0,map[string]interface{}{"force":true})

 s.Store.Set(map[string][]string{"alpha":{a.url},"beta":{b.url}})
 mathCase:=func(label,pa,pb string,extra map[string]interface{}){
  a.set(pa,200);b.set(pb,200)
  if extra==nil{extra=map[string]interface{}{}};extra["commit"]=false
  l.q(label,h,"math",0,extra)
 }
 mathCase("shared-counts",profile("common.go",8),profile("common.go",12),nil)
 mathCase("shared-atomic","mode: atomic\na.go:1.1,2.2 1 9\n","mode: atomic\na.go:1.1,2.2 1 4\n",nil)
 mathCase("shared-set","mode: set\na.go:1.1,2.2 1 1\n","mode: set\na.go:1.1,2.2 1 1\n",nil)
 mathCase("header-mode-mismatch","mode: atomic\n","mode: count\n",map[string]interface{}{"force":true})
 mathCase("topology-mismatch",profile("a.go",2),"mode: count\na.go:1.1,3.2 1 4\n",map[string]interface{}{"skipfile":[]string{".*"},"force":true})
 mathCase("statement-mismatch",profile("a.go",2),"mode: count\na.go:1.1,2.2 2 4\n",nil)
 mathCase("subset-mismatch","mode: count\na.go:1.1,2.2 1 2\na.go:3.1,4.2 1 3\n",profile("a.go",4),nil)
 mathCase("aggregate-overflow","mode: count\na.go:1.1,2.2 1 9223372036854775807\n",profile("a.go",1),map[string]interface{}{"force":true,"skipfile":[]string{".*"}})
 mathCase("boundary-sum","mode: count\na.go:1.1,2.2 1 9223372036854775806\n",profile("a.go",1),nil)
 mathCase("incompatible-before-overflow","mode: count\na.go:1.1,2.2 1 9223372036854775807\nz.go:1.1,2.2 1 1\n","mode: count\na.go:1.1,2.2 1 1\nz.go:1.1,3.2 1 1\n",nil)
 mathCase("include-exclude-union","mode: count\na.go:1.1,2.2 1 3\nhidden.go:1.1,2.2 1 4\n",profile("b.go",5),map[string]interface{}{"coverfile":[]string{"a[.]go","b[.]go"},"skipfile":[]string{"b[.]go"}})
 mathCase("empty-filter-output",profile("a.go",2),profile("b.go",4),map[string]interface{}{"coverfile":[]string{"never"}})

 s.Store.Set(map[string][]string{"alpha":{a.url}})
 parseCases:=[]struct{label,body string}{
  {"header-only","mode: count"},
  {"atomic-empty","mode: atomic\n"},
  {"canonical-block-order","mode: count\nz.go:1.1,2.2 0 0\na.go:10.1,11.2 1 4\na.go:2.1,3.2 1 3\na.go:2.1,3.2 1 7\n"},
  {"duplicate-set","mode: set\na.go:1.1,2.2 1 1\na.go:1.1,2.2 1 1\n"},
  {"blank-profile",""},
  {"blank-logical-line","mode: count\n\n"},
  {"header-whitespace","mode: count \n"},
  {"bad-mode","mode: other\n"},
  {"double-separator","mode: count\na.go:1.1,2.2  1 3\n"},
  {"tab-separator","mode: count\na.go:1.1,2.2\t1 3\n"},
  {"negative-counter","mode: count\na.go:1.1,2.2 1 -1\n"},
  {"counter-too-large","mode: count\na.go:1.1,2.2 1 9223372036854775808\n"},
  {"set-too-large","mode: set\na.go:1.1,2.2 1 2\n"},
  {"zero-coordinate","mode: count\na.go:0.1,2.2 1 1\n"},
  {"coordinate-too-large","mode: count\na.go:1.1,2147483648.2 1 1\n"},
  {"reversed-coordinate","mode: count\na.go:2.3,2.2 1 1\n"},
  {"statement-too-large","mode: count\na.go:1.1,2.2 2147483648 1\n"},
  {"duplicate-metadata","mode: count\na.go:1.1,2.2 1 3\na.go:1.1,2.2 2 4\n"},
  {"invalid-unicode","mode: count\n\xff.go:1.1,2.2 1 1\n"},
  {"comment-line","mode: count\n# comment\n"},
  {"equal-coordinates","mode: count\na.go:1.1,1.1 0 0\n"},
 }
 for _,tc:=range parseCases {a.set(tc.body,200);l.q(tc.label,h,"parse",0,map[string]interface{}{"commit":false})}

 a.set("mode: set\na.go:1.1,2.2 1 1\nb.go:1.1,2.2 1 0\n",200)
 l.q("set-start",h,"setstate",0,nil)
 a.set("mode: set\nb.go:1.1,2.2 1 1\na.go:1.1,2.2 1 1\n",200)
 l.q("set-subtraction",h,"setstate",1,nil)
 l.q("set-equality",h,"setstate",2,nil)
 a.set("mode: count\na.go:1.1,2.2 1 1\nb.go:1.1,2.2 1 1\n",200)
 l.q("mode-reset",h,"setstate",3,nil)
 l.q("mode-rebase",h,"setstate",3,map[string]interface{}{"reset":"rebase"})
 a.set("mode: count\na.go:1.1,2.2 2 2\nb.go:1.1,2.2 1 2\n",200)
 l.q("metadata-reset",h,"setstate",4,nil)
 l.q("metadata-rebase",h,"setstate",4,map[string]interface{}{"reset":"rebase"})
 a.set("mode: count\n",200)
 l.q("removed-block-reset",h,"setstate",5,nil)
 l.q("empty-rebase",h,"setstate",5,map[string]interface{}{"reset":"rebase"})
 l.q("empty-commit",h,"setstate",6,nil)

 a.set(profile("a.go",2),200)
 jsonCases:=[]struct{label,body string}{
  {"missing-session",`{"revision":0}`},
  {"missing-revision",`{"session":"input"}`},
  {"null-session",`{"session":null,"revision":0}`},
  {"null-revision",`{"session":"input","revision":null}`},
  {"empty-session",`{"session":"","revision":0}`},
  {"space-session",`{"session":" input","revision":0}`},
  {"punctuation-session",`{"session":"a.b","revision":0}`},
  {"negative-revision",`{"session":"input","revision":-1}`},
  {"fraction-revision",`{"session":"input","revision":0.0}`},
  {"exponent-revision",`{"session":"input","revision":0e0}`},
  {"string-revision",`{"session":"input","revision":"0"}`},
  {"oversized-revision",`{"session":"input","revision":9223372036854775808}`},
  {"unknown-field",`{"session":"input","revision":0,"unused":1}`},
  {"wrong-boolean",`{"session":"input","revision":0,"commit":"yes"}`},
  {"wrong-selector",`{"session":"input","revision":0,"service":"alpha"}`},
  {"null-selector-element",`{"session":"input","revision":0,"service":[null]}`},
  {"empty-address-element",`{"session":"input","revision":0,"address":[""]}`},
  {"ambiguous-selectors",`{"session":"input","revision":0,"service":["alpha"],"address":["anything"]}`},
  {"invalid-reset-policy",`{"session":"input","revision":0,"reset":"REBASE"}`},
  {"null-object",`null`},
  {"array-body",`[]`},
  {"second-object",`{"session":"input","revision":0} {}`},
  {"trailing-garbage",`{"session":"input","revision":0} x`},
  {"case-and-last-value",`{"Session":"wrong","SESSION":"input","Revision":9,"revision":0,"commit":true,"Commit":false}`},
  {"null-defaults",`{"session":"nullable","revision":0,"commit":null,"force":null,"reset":null,"service":null,"address":null,"coverfile":null,"skipfile":null}`},
  {"null-default-committed",`{"session":"nullable","revision":1,"commit":false}`},
  {"null-filter-element",`{"session":"input","revision":0,"commit":false,"coverfile":[null]}`},
  {"null-skip-element",`{"session":"input","revision":0,"commit":false,"skipfile":[null]}`},
  {"empty-reset-default",`{"session":"input","revision":0,"commit":false,"reset":""}`},
  {"last-null-required",`{"session":"input","revision":0,"revision":null}`},
 }
 for _,tc:=range jsonCases{l.raw(tc.label,h,tc.body)}
 l.raw("max-session-length",h,payload(strings.Repeat("a",64),0,map[string]interface{}{"commit":false}))
 l.raw("excess-session-length",h,payload(strings.Repeat("a",65),0,nil))
 base:=payload("sized",0,map[string]interface{}{"commit":false})
 l.raw("inclusive-body-limit",h,base+strings.Repeat(" ",65536-len(base)))
 l.raw("excess-body-limit",h,base+strings.Repeat(" ",65537-len(base)))

 s.Store.Set(map[string][]string{"alpha":{a.url,a.url},"alias":{a.url},"slash":{a.url+"/"}})
 l.q("exact-address-identities",h,"identity",0,nil)
 l.q("slash-selected",h,"identity",1,map[string]interface{}{"address":[]string{a.url+"/"}})
 a.set(profile("a.go",5),200)
 l.q("plain-retained",h,"identity",2,map[string]interface{}{"address":[]string{a.url}})
 l.observe("identity-registry-unchanged",func()interface{}{return s.Store.GetAll()})
 many:=map[string][]string{"many":{}}
 for i:=0;i<129;i++ {many["many"]=append(many["many"],fmt.Sprintf("invalid-%03d",i))}
 s.Store.Set(many)
 l.q("too-many-targets",h,"limit",0,map[string]interface{}{"force":true})
 many["many"]=many["many"][:128];s.Store.Set(many)
 l.q("inclusive-target-limit",h,"limit",0,map[string]interface{}{"force":true})
 s.Store.Set(map[string][]string{"empty":{}})
 l.q("empty-service",h,"empty",0,map[string]interface{}{"service":[]string{"empty"}})
 s.Store.Set(map[string][]string{"invalid":{"not-an-address"}})
 l.q("invalid-worker-address",h,"invalid",0,nil)

 s.Store.Set(map[string][]string{"alpha":{a.url}})
 a.set(profile("a.go",9),200)
 l.observe("concurrent-revision",func()interface{}{
  gate:=make(chan struct{});results:=make(chan string,2)
  for i:=0;i<2;i++ {go func(){<-gate;v:=request(h,"/v1/cover/window",payload("concurrent",0,nil),"application/json");results<-l.encode(v)}()}
  close(gate);out:=[]string{<-results,<-results};sort.Strings(out);return out
 })
 l.q("concurrent-baseline",h,"concurrent",1,map[string]interface{}{"commit":false})

 l.observe("disk-backed-start",func()interface{}{
  dir,e:=os.MkdirTemp("","window-probe-");if e!=nil{return "error"};defer os.RemoveAll(dir)
  path:=filepath.Join(dir,"registry")
  fs,e:=cover.NewFileBasedServer(path);if e!=nil{return "error"}
  fs.Store.Set(map[string][]string{"alpha":{a.url}})
  engine:=fs.Route(io.Discard)
  first:=request(engine,"/v1/cover/window",payload("disk",0,nil),"application/json")
  shared:=request(fs.Route(io.Discard),"/v1/cover/window",payload("disk",1,map[string]interface{}{"commit":false}),"application/json")
  replacement,e:=cover.NewFileBasedServer(path);if e!=nil{return "error"}
  fresh:=request(replacement.Route(io.Discard),"/v1/cover/window",payload("disk",0,map[string]interface{}{"commit":false}),"application/json")
  return []interface{}{first,shared,fresh}
 })
}
