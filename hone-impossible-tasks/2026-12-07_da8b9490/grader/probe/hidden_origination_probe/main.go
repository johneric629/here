package main

import (
 "encoding/json"
 "errors"
 "fmt"
 "io"
 "net/http"
 "net/url"
 "strings"
 "time"

 "github.com/twilio/twilio-go/client"
 api "github.com/twilio/twilio-go/rest/trunking/v1"
)

var trunk = "TK" + strings.Repeat("0",32)
var epoch = time.Date(2025,1,1,0,0,0,0,time.UTC)
var sentinel = errors.New("probe-body-error")
func sp(s string)*string{return &s}
func bp(b bool)*bool{return &b}
func sid(n int)string{return fmt.Sprintf("OU%032x",n)}
func row(n,p,w int)api.TrunkingV1OriginationUrl{return api.TrunkingV1OriginationUrl{Sid:sp(sid(n)),SipUrl:sp(fmt.Sprintf("sip:host%d.example",n)),Priority:p,Weight:w}}
func errorValue(e error)interface{} {
 if e==nil{return nil}
 if v,ok:=e.(*api.OriginationError);ok{return map[string]interface{}{"code":v.Code,"page":v.Page}}
 return "error"
}
func emit(label string, f func()interface{}) {
 defer func(){if p:=recover();p!=nil{if e,ok:=p.(error);ok{b,_:=json.Marshal(errorValue(e));fmt.Printf("OBS %s: %s\n",label,b)}else{fmt.Printf("OBS %s: %q\n",label,"error")}}}()
 b,e:=json.Marshal(f());if e!=nil{fmt.Printf("OBS %s: %q\n",label,"error");return};fmt.Printf("OBS %s: %s\n",label,b)
}
type page struct{body string; status int; readBad,closeBad bool; sendErr error}
type fake struct{client.BaseClient; pages []page; events []string; requests []interface{}; index int}
func (f *fake) AccountSid()string{return "AC"+strings.Repeat("1",32)}
func (f *fake) SendRequest(method,raw string,data url.Values,headers map[string]interface{}, auth ...byte)(*http.Response,error){
 f.index++; n:=f.index; f.events=append(f.events,fmt.Sprintf("get-%d",n))
 u,e:=url.Parse(raw);if e!=nil{return nil,e};q:=u.Query();for k,vs:=range data{for _,v:=range vs{q.Add(k,v)}}
 f.requests=append(f.requests,map[string]interface{}{"method":method,"host":u.Host,"path":u.Path,"query":q})
 if n>len(f.pages){return nil,sentinel};p:=f.pages[n-1];if p.sendErr!=nil{return nil,p.sendErr};status:=p.status;if status==0{status=200}
 return &http.Response{StatusCode:status,Body:&body{Reader:strings.NewReader(p.body),f:f,n:n,readBad:p.readBad,closeBad:p.closeBad},Header:http.Header{}},nil
}
type body struct{*strings.Reader; f *fake;n int;readBad,closeBad bool}
func(b *body)Read(p []byte)(int,error){if b.readBad{return 0,sentinel};return b.Reader.Read(p)}
func(b *body)Close()error{b.f.events=append(b.f.events,fmt.Sprintf("close-%d",b.n));if b.closeBad{return sentinel};return nil}
var _ io.ReadCloser=(*body)(nil)
func service(f *fake)*api.ApiService{return api.NewApiServiceWithClient(f)}
func router(o api.OriginationRouterOptions)(*api.OriginationRouter,*fake){f:=&fake{};r,e:=api.NewOriginationRouter(service(f),trunk,o);if e!=nil{panic(e)};return r,f}
func install(r *api.OriginationRouter,rows ...api.TrunkingV1OriginationUrl){if e:=r.Replace(rows);e!=nil{panic(e)}}
func pick(r *api.OriginationRouter,t time.Time,ex ...string)interface{}{l,e:=r.Next(t,ex);return map[string]interface{}{"lease":l,"error":errorValue(e)}}
func sequence(r *api.OriginationRouter,n int)[]interface{}{out:=[]interface{}{};for i:=0;i<n;i++{out=append(out,pick(r,epoch))};return out}
func envelope(rows []api.TrunkingV1OriginationUrl,next string)string{b,_:=json.Marshal(map[string]interface{}{"origination_urls":rows,"meta":map[string]interface{}{"next_page_url":next}});return string(b)}
func continuation(token string)string{return "/v1/Trunks/"+trunk+"/OriginationUrls?PageSize=50&PageToken="+token}
func main(){
 emit("bad-trunk",func()interface{}{_,e:=api.NewOriginationRouter(service(&fake{}),"TKbad",api.OriginationRouterOptions{});return errorValue(e)})
 emit("fresh-session",func()interface{}{r,f:=router(api.OriginationRouterOptions{FailureThreshold:-1,Cooldown:-1,MaxPages:-1});return map[string]interface{}{"snapshot":r.Snapshot(),"zero":pick(r,time.Time{}),"empty":pick(r,epoch),"requests":f.index}})
 emit("error-chain",func()interface{}{e:=&api.OriginationError{Code:"transport",Page:2,Err:sentinel};var target *api.OriginationError;return map[string]interface{}{"is":errors.Is(e,sentinel),"as":errors.As(e,&target),"unwrap":e.Unwrap()==sentinel,"nil":(&api.OriginationError{Code:"time"}).Unwrap()==nil}})
 emit("sorted-copies",func()interface{}{r,f:=router(api.OriginationRouterOptions{});a,b,c:=row(3,10,65535),row(2,0,1),row(1,0,2);a.Enabled=bp(false);a.TrunkSid=sp(trunk);c.SipUrl=sp("sip:Odd%Target/é?x=y");install(r,a,b,c);*a.Sid=sid(99);*b.SipUrl="sip:mutated";*a.Enabled=true;s:=r.Snapshot();s.Routes[0].SipURL="sip:snapshot-mutation";return map[string]interface{}{"snapshot":r.Snapshot(),"lease":pick(r,epoch),"requests":f.index}})
 emit("weighted-history",func()interface{}{r,_:=router(api.OriginationRouterOptions{});install(r,row(3,20,100),row(2,10,40),row(1,10,60));return map[string]interface{}{"picks":sequence(r,16),"snapshot":r.Snapshot()}})
 emit("three-way-ties",func()interface{}{r,_:=router(api.OriginationRouterOptions{});install(r,row(3,0,1),row(2,0,1),row(1,0,1));return sequence(r,9)})
 emit("exclusion-fallback",func()interface{}{r,_:=router(api.OriginationRouterOptions{});disabled:=row(4,0,500);disabled.Enabled=bp(false);install(r,row(1,0,1),row(2,1,1),disabled);return []interface{}{pick(r,epoch,sid(1),sid(1),"unknown"),pick(r,epoch,sid(1),sid(2)),pick(r,epoch,"unknown"),r.Snapshot()}})
 emit("excluded-credit-history",func()interface{}{r,_:=router(api.OriginationRouterOptions{});install(r,row(1,0,6),row(2,0,4),row(3,1,1));out:=sequence(r,1);out=append(out,pick(r,epoch,sid(1)),pick(r,epoch,sid(1),sid(2)),pick(r,epoch,sid(1),sid(2),sid(3)));return append(out,sequence(r,8)...)} )
 emit("single-use-feedback",func()interface{}{r,_:=router(api.OriginationRouterOptions{});install(r,row(1,0,1));l,e:=r.Next(epoch,nil);z:=r.Report(l.ID,false,time.Time{});before:=r.Snapshot();ok:=r.Report(l.ID,true,epoch);again:=r.Report(l.ID,false,epoch);unknown:=r.Report(999,true,epoch);return []interface{}{errorValue(e),errorValue(z),before,errorValue(ok),errorValue(again),errorValue(unknown),pick(r,epoch),r.Snapshot()}})
 emit("cooldown-boundary",func()interface{}{r,_:=router(api.OriginationRouterOptions{FailureThreshold:1,Cooldown:time.Minute});install(r,row(1,0,1),row(2,1,1));l,_:=r.Next(epoch,nil);e:=r.Report(l.ID,false,epoch);return []interface{}{errorValue(e),pick(r,epoch),pick(r,epoch.Add(time.Minute-time.Nanosecond)),pick(r,epoch.Add(time.Minute))}})
 emit("late-success-clears-health",func()interface{}{r,_:=router(api.OriginationRouterOptions{FailureThreshold:1,Cooldown:time.Minute});install(r,row(1,0,1));a,_:=r.Next(epoch,nil);b,_:=r.Next(epoch,nil);e1:=r.Report(b.ID,false,epoch);blocked:=pick(r,epoch);e2:=r.Report(a.ID,true,epoch);return []interface{}{errorValue(e1),blocked,errorValue(e2),pick(r,epoch),r.Snapshot()}})
 emit("default-health-options",func()interface{}{r,_:=router(api.OriginationRouterOptions{FailureThreshold:-2,Cooldown:-1});install(r,row(1,0,1));out:=[]interface{}{};for i:=0;i<3;i++{l,e:=r.Next(epoch,nil);out=append(out,l,errorValue(e),errorValue(r.Report(l.ID,false,epoch)))};return append(out,pick(r,epoch.Add(29*time.Second)),pick(r,epoch.Add(30*time.Second)))})
 emit("success-resets-failures",func()interface{}{r,_:=router(api.OriginationRouterOptions{FailureThreshold:2});install(r,row(1,0,1));out:=[]interface{}{};for _,success:=range []bool{false,true,false,false}{l,e:=r.Next(epoch,nil);out=append(out,l,errorValue(e),errorValue(r.Report(l.ID,success,epoch)))};return append(out,pick(r,epoch))})
 emit("replacement-health-and-removal",func()interface{}{r,_:=router(api.OriginationRouterOptions{FailureThreshold:1,Cooldown:time.Minute});a:=row(1,0,1);install(r,a);l,_:=r.Next(epoch,nil);r.Report(l.ID,false,epoch);a.Weight=9;install(r,a);blocked:=pick(r,epoch);install(r);empty:=r.Snapshot();install(r,a);return []interface{}{blocked,empty,pick(r,epoch),r.Snapshot()}})
 emit("empty-invalidates",func()interface{}{r,_:=router(api.OriginationRouterOptions{});install(r,row(1,0,1));l,_:=r.Next(epoch,nil);e:=r.Replace(nil);s:=r.Snapshot();report:=r.Report(l.ID,true,epoch);install(r,row(2,0,1));return []interface{}{errorValue(e),s,errorValue(report),pick(r,epoch)}})
 emit("invalid-transaction",func()interface{}{r,_:=router(api.OriginationRouterOptions{FailureThreshold:1});install(r,row(1,0,6),row(2,0,4));a,_:=r.Next(epoch,nil);bad:=row(3,0,0);e:=r.Replace([]api.TrunkingV1OriginationUrl{bad});s:=r.Snapshot();feedback:=r.Report(a.ID,false,epoch);return []interface{}{errorValue(e),s,errorValue(feedback),pick(r,epoch),r.Snapshot()}})
 validation:=[]struct{name string;change func(*api.TrunkingV1OriginationUrl)}{
 {"missing-identifier",func(a *api.TrunkingV1OriginationUrl){a.Sid=nil}},
 {"malformed-identifier",func(a *api.TrunkingV1OriginationUrl){a.Sid=sp("ou"+strings.Repeat("1",32))}},
 {"foreign-trunk",func(a *api.TrunkingV1OriginationUrl){a.TrunkSid=sp("TK"+strings.Repeat("1",32))}},
 {"missing-address",func(a *api.TrunkingV1OriginationUrl){a.SipUrl=nil}},
 {"uppercase-scheme",func(a *api.TrunkingV1OriginationUrl){a.SipUrl=sp("SIP:host")}},
 {"empty-target",func(a *api.TrunkingV1OriginationUrl){a.SipUrl=sp("sip:")}},
 {"negative-priority",func(a *api.TrunkingV1OriginationUrl){a.Priority=-1}},
 {"excess-priority",func(a *api.TrunkingV1OriginationUrl){a.Priority=65536}},
 {"zero-weight-disabled",func(a *api.TrunkingV1OriginationUrl){a.Weight=0;a.Enabled=bp(false)}},
 {"negative-weight",func(a *api.TrunkingV1OriginationUrl){a.Weight=-1}},
 {"excess-weight",func(a *api.TrunkingV1OriginationUrl){a.Weight=65536}},
 }
 for _,v:=range validation{v:=v;emit(v.name,func()interface{}{r,_:=router(api.OriginationRouterOptions{});a:=row(1,0,1);v.change(&a);e:=r.Replace([]api.TrunkingV1OriginationUrl{a});return []interface{}{errorValue(e),r.Snapshot()}})}
 emit("forbidden-address-bytes",func()interface{}{r,_:=router(api.OriginationRouterOptions{});out:=[]interface{}{};for i:=0;i<=33;i++{b:=byte(i);if i==33{b=127};a:=row(1,0,1);a.SipUrl=sp("sip:a"+string([]byte{b})+"b");out=append(out,errorValue(r.Replace([]api.TrunkingV1OriginationUrl{a})))};return out})
 emit("duplicate-and-case",func()interface{}{r,_:=router(api.OriginationRouterOptions{});a:=row(1,65535,65535);dup:=r.Replace([]api.TrunkingV1OriginationUrl{a,a});a.Sid=sp("OU"+strings.Repeat("a",32));b:=a;b.Sid=sp("OU"+strings.Repeat("A",32));e:=r.Replace([]api.TrunkingV1OriginationUrl{a,b});return []interface{}{errorValue(dup),errorValue(e),r.Snapshot(),pick(r,epoch)}})
 emit("resource-bound",func()interface{}{r,_:=router(api.OriginationRouterOptions{});rows:=make([]api.TrunkingV1OriginationUrl,4096);for i:=range rows{rows[i]=row(i,0,1)};e:=r.Replace(rows);s:=r.Snapshot();rows=append(rows,api.TrunkingV1OriginationUrl{});big:=r.Replace(rows);after:=r.Snapshot();return map[string]interface{}{"install":errorValue(e),"count":len(s.Routes),"generation":s.Generation,"excess":errorValue(big),"afterCount":len(after.Routes),"afterGeneration":after.Generation}})
 emit("complete-refresh",func()interface{}{r,f:=router(api.OriginationRouterOptions{MaxPages:3});install(r,row(9,0,1));old,_:=r.Next(epoch,nil);f.pages=[]page{{body:envelope([]api.TrunkingV1OriginationUrl{row(2,4,3)},continuation("next"))},{body:envelope([]api.TrunkingV1OriginationUrl{row(1,1,2)},"")}};e:=r.Refresh();return map[string]interface{}{"error":errorValue(e),"snapshot":r.Snapshot(),"old":errorValue(r.Report(old.ID,true,epoch)),"next":pick(r,epoch),"requests":f.requests,"events":f.events}})
 emit("empty-refresh",func()interface{}{r,f:=router(api.OriginationRouterOptions{});install(r,row(1,0,1));l,_:=r.Next(epoch,nil);f.pages=[]page{{body:`{"origination_urls":null}`}};e:=r.Refresh();return []interface{}{errorValue(e),r.Snapshot(),errorValue(r.Report(l.ID,true,epoch)),pick(r,epoch),f.events}})
 refreshCases:=[]struct{name string;pages []page;budget int}{
 {"page-budget",[]page{{body:envelope([]api.TrunkingV1OriginationUrl{row(2,0,1)},continuation("second"))}},1},
 {"second-page-decoding",[]page{{body:envelope([]api.TrunkingV1OriginationUrl{row(2,0,1)},continuation("second"))},{body:`{"origination_urls":`}},2},
 {"first-page-status",[]page{{status:500,body:`{}`}},2},
 {"first-page-shape",[]page{{body:`{"origination_urls":"not-an-array"}`}},2},
 {"first-page-trailing",[]page{{body:`{} {}`}},2},
 {"request-interruption",[]page{{sendErr:sentinel}},2},
 {"read-interruption",[]page{{body:`{}`,readBad:true}},2},
 {"close-interruption",[]page{{body:envelope([]api.TrunkingV1OriginationUrl{row(2,0,1)},continuation("second")),closeBad:true},{body:`{}`}},2},
 {"malformed-continuation",[]page{{body:envelope(nil,"https://trunking.twilio.com/%zz")}},2},
 }
 for _,v:=range refreshCases{v:=v;emit(v.name,func()interface{}{r,f:=router(api.OriginationRouterOptions{MaxPages:v.budget});install(r,row(1,0,6),row(3,0,4));l,_:=r.Next(epoch,nil);f.pages=v.pages;e:=r.Refresh();s:=r.Snapshot();report:=r.Report(l.ID,true,epoch);return map[string]interface{}{"error":errorValue(e),"cause":errors.Is(e,sentinel),"snapshot":s,"report":errorValue(report),"next":pick(r,epoch),"requests":f.requests,"events":f.events}})}
 emit("retry-from-first-page",func()interface{}{r,f:=router(api.OriginationRouterOptions{MaxPages:2});install(r,row(9,0,1));f.pages=[]page{{body:envelope(nil,continuation("two"))},{body:`broken`},{body:envelope([]api.TrunkingV1OriginationUrl{row(1,0,1)},"")}};a:=r.Refresh();before:=r.Snapshot();b:=r.Refresh();return []interface{}{errorValue(a),before,errorValue(b),r.Snapshot(),f.requests,f.events}})
}
