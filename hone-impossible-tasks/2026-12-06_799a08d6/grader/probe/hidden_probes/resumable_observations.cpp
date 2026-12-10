#include <taskflow/algorithm/resumable_pipeline_json.hpp>
#include <iostream>
#include <sstream>
#include <limits>
#include <locale>
#include <stdexcept>
#include <functional>
#include <vector>
#include <string>

// Quote bytes independently of the feature under observation.
std::string quote(const std::string& s) {
  const char* hex = "0123456789abcdef";
  std::string r = "\"";
  for(unsigned char c : s) {
    if(c == '"' || c == '\\') { r += '\\'; r += char(c); }
    else if(c >= 32 && c <= 126) r += char(c);
    else { r += "\\x"; r += hex[c >> 4]; r += hex[c & 15]; }
  }
  return r + '"';
}
template <typename F> void observe(const std::string& label, F f) {
  try {
    auto result = f();
    std::cout << "OBS " << label << ": " << quote(result) << '\n';
  }
  catch(const std::invalid_argument& e) {
    std::cout << "OBS " << label << ": error invalid_argument " << quote(e.what()) << '\n';
  }
  catch(...) { std::cout << "OBS " << label << ": error\n"; }
}
std::string numbers(const std::vector<size_t>& a) {
  std::string s = "[";
  for(size_t i=0; i<a.size(); ++i) { if(i) s += ','; s += std::to_string(a[i]); }
  return s + ']';
}
std::string journal(const tf::ResumableSnapshot& s) { return tf::resumable_pipeline_json(s); }
tf::ResumableStage stage(std::string name) {
  return {std::move(name), tf::PipeType::PARALLEL,
    [](const tf::ResumableContext&, std::string&) {}};
}
std::string describe(const tf::ResumablePlan& p) {
  std::string s = "declared=" + std::to_string(p.num_stages()) + " selected=" + std::to_string(p.num_selected());
  for(const auto& d : p.stages()) s += " name=" + quote(d.name);
  return s + " indices=" + numbers(p.selected());
}
void plans() {
  const std::vector<tf::ResumableStage> d = {stage(" \tAlpha\r\n"), stage("BETA"), stage("_Gamma.9-x"), stage("Delta")};
  const std::vector<std::pair<std::string,std::string>> selections = {
    {"all-stages", "*"}, {"blank-selection", " \t\r\n"},
    {"first-exclusion", "!Beta"}, {"positive-start", "DELTA,alpha"},
    {"later-overrides", "*,!alpha,!beta,ALPHA"},
    {"wildcard-clears", "beta,!*"}, {"wildcard-restores", "!*,delta,*,!_gamma.9-X"},
    {"duplicate-clauses", "beta,beta,!beta,beta"},
    {"spaced-negation", " ! aLpHa , bEtA "},
    {"trailing-comma", "alpha,"}, {"leading-comma", ",alpha"},
    {"empty-middle", "alpha, ,beta"}, {"bare-negation", "!"},
    {"double-negation", "!!alpha"}, {"bad-wildcard", "a*"},
    {"bad-selector-name", "*,!1bad"}, {"unknown-folded", "*,!MiSsInG"},
    {"first-clause-error", "missing,!!beta"}, {"selector-control", "alpha,\vbeta"}
  };
  for(const auto& [label, sel] : selections) observe(label, [&] { return describe(tf::ResumablePlan(d,sel)); });
  observe("decode-normalization", [] {
    return describe(tf::ResumablePlan({stage("  Decode\t"),stage("STORE")}, " ! dEcOdE , sToRe "));
  });
  observe("default-plan", [] { return describe(tf::ResumablePlan()); });
  observe("empty-declarations", [] { return describe(tf::ResumablePlan({}, "!* , *")); });
  observe("empty-unknown", [] { return describe(tf::ResumablePlan({}, "ghost")); });
  observe("declaration-copy", [&] {
    auto owned = d;
    tf::ResumablePlan p(owned, "delta,alpha");
    owned[0].name = "changed";
    auto copy = p;
    tf::ResumablePlan moved(std::move(copy));
    return describe(moved);
  });
  std::vector<std::pair<std::string,std::string>> badnames = {
    {"name-empty",""}, {"name-digit","9a"}, {"name-dot",".a"},
    {"name-space","a b"}, {"name-formfeed","\fa"}, {"name-vertical","a\v"},
    {"name-nonascii",std::string("a\xc3\xa9")}, {"name-nul",std::string("a\0b",3)}
  };
  for(const auto& [label,name] : badnames) observe(label,[&] {
    return describe(tf::ResumablePlan({stage("ok"), stage(name)}, "missing"));
  });
  observe("duplicate-priority", [] {
    auto b=stage(" A "); b.type=static_cast<tf::PipeType>(99); b.work={};
    return describe(tf::ResumablePlan({stage("a"),b}, "!!"));
  });
  observe("type-priority", [] {
    auto b=stage("b"); b.type=static_cast<tf::PipeType>(99); b.work={};
    return describe(tf::ResumablePlan({stage("a"),b}, "missing"));
  });
  observe("callable-priority", [] {
    auto b=stage("b"); b.work={};
    return describe(tf::ResumablePlan({b,stage("!")}, "missing"));
  });
  observe("excluded-invalid-declaration", [] {
    auto b=stage("b"); b.work={};
    return describe(tf::ResumablePlan({stage("a"),b}, "a"));
  });
  observe("construction-no-work", [] {
    size_t calls=0;
    auto a=stage("a"); a.work=[&](const auto&, auto&){++calls;};
    tf::ResumablePlan p({a});
    tf::ResumablePipeline pipe(2,p,{"a"});
    return "calls="+std::to_string(calls)+" "+journal(pipe.snapshot());
  });
}

struct ByteError : std::exception {
  const char* what() const noexcept override { return "bad\xff!\0hidden"; }
};

void runtime() {
  for(const auto& pair : std::vector<std::pair<std::string,size_t>>{
      {"zero-lines",0}, {"excessive-lines",size_t(std::numeric_limits<int>::max())+1},
      {"maximum-lines",std::numeric_limits<size_t>::max()}}) {
    observe(pair.first,[&] {
      tf::ResumablePipeline p(pair.second,tf::ResumablePlan(),{});
      return "lines="+std::to_string(p.num_lines());
    });
  }
  for(const auto& pair : std::vector<std::pair<std::string,size_t>>{{"bounded-admission",2},{"zero-admission",0}}) {
    observe(pair.first,[&] {
      std::vector<size_t> called;
      tf::ResumablePlan plan({{"Record",tf::PipeType::SERIAL,[&](const auto& c,auto& s){called.push_back(c.token); s += "!";}}});
      tf::ResumablePipeline p(3,plan,{"a","b","c","d"},pair.second);
      tf::Taskflow f; f.composed_of(p); tf::Executor e(4); e.run(f).get();
      return "calls="+numbers(called)+" "+journal(p.snapshot());
    });
  }
  observe("empty-input-epochs", [] {
    tf::ResumablePipeline p(3,tf::ResumablePlan({stage("a")}),{});
    tf::Taskflow f; f.composed_of(p); tf::Executor e(2);
    e.run(f).get(); e.run(f).get();
    return journal(p.snapshot());
  });
  observe("no-selected-windows", [] {
    tf::ResumablePipeline p(2,tf::ResumablePlan({stage("a")},"!*"),{"m","n","o"},1);
    tf::Taskflow f; f.composed_of(p); tf::Executor e(2);
    e.run(f).get(); std::string r=journal(p.snapshot());
    p.set_window(0); e.run(f).get(); r += " / "+journal(p.snapshot());
    p.set_window(1); e.run(f).get(); r += " / "+journal(p.snapshot());
    p.set_window(std::numeric_limits<size_t>::max()); e.run(f).get();
    return r+" / "+journal(p.snapshot());
  });
  observe("default-empty-plan-runtime", [] {
    tf::ResumablePipeline p(1,tf::ResumablePlan(),{"x","y"});
    tf::Taskflow f; f.composed_of(p); tf::Executor e(1); e.run(f).get();
    return journal(p.snapshot());
  });

  // Checkpoint failures at two different selected positions, with a cached
  // completed suffix outside the later, smaller admission window.
  observe("checkpoint-timeline", [] {
    auto prefix = stage("  Load\t");
    prefix.work=[](const tf::ResumableContext& c,std::string& s) {
      s += "L";
      if(c.token==2 && c.attempt==1) { s += "discard"; throw 17; }
    };
    auto check = stage("Check"); check.type=tf::PipeType::SERIAL;
    check.work=[](const tf::ResumableContext& c,std::string& s) {
      s += "C";
      if(c.token==0 && c.attempt<=2) throw ByteError();
    };
    auto finish = stage("Final");
    finish.work=[](const tf::ResumableContext& c,std::string& s) {
      s += "["+std::to_string(c.epoch)+","+std::to_string(c.token)+","+std::to_string(c.stage)+","+std::to_string(c.attempt)+","+std::string(c.name)+"]";
    };
    auto excluded=stage("unused"); excluded.work=[](const auto&,auto& s){s+="excluded";};
    tf::ResumablePlan plan({prefix,excluded,check,stage("other"),finish},"final,load,check");
    std::vector<std::string> inputs={"x","y","z","w","q"};
    tf::ResumablePipeline p(3,plan,inputs,4);
    inputs.assign(1,"changed"); plan=tf::ResumablePlan();
    tf::Taskflow f; f.composed_of(p); tf::Executor e(4);
    const auto& live=p.snapshot();
    auto* graph=&p.graph();
    std::string r="initial="+journal(live);
    e.run(f).get(); auto saved=live; r += " / first="+journal(live);
    p.set_window(0); r += " / changed="+journal(live);
    e.run(f).get(); r += " / paused="+journal(live);
    p.set_window(1);
    for(int i=0;i<3;++i) { e.run(f).get(); r += " / narrow="+journal(live); }
    p.set_window(std::numeric_limits<size_t>::max());
    e.run(f).get(); r += " / remaining="+journal(live);
    e.run(f).get(); r += " / exhausted="+journal(live);
    r += " / saved="+journal(saved);
    p.set_window(2); p.reset();
    r += " / reset="+journal(live)+" window="+std::to_string(p.window())+" lines="+std::to_string(p.num_lines())+" graph-stable="+std::to_string(graph==&p.graph());
    e.run(f).get(); return r+" / restarted="+journal(live);
  });
  observe("stateful-reset", [] {
    tf::ResumablePlan plan({{"count",tf::PipeType::SERIAL,
      [n=size_t(0)](const auto&,std::string& s) mutable {s += std::to_string(++n);}}});
    tf::ResumablePipeline p(1,plan,{"v"},1);
    tf::Taskflow f; f.composed_of(p); tf::Executor e(1);
    e.run(f).get(); auto r=journal(p.snapshot());
    p.reset(); e.run(f).get(); return r+" / "+journal(p.snapshot());
  });
  for(const auto& pair : std::vector<std::pair<std::string,size_t>>{{"single-worker-journal",1},{"many-worker-journal",4}}) {
    observe(pair.first,[&] {
      std::vector<tf::ResumableStage> stages;
      for(size_t k=0;k<3;++k) {
        auto s=stage("Stage"+std::to_string(k));
        s.type=k==1 ? tf::PipeType::SERIAL : tf::PipeType::PARALLEL;
        s.work=[](const tf::ResumableContext& c,std::string& v){
          v += "|"+std::string(c.name)+":"+std::to_string(c.stage)+":"+std::to_string(c.attempt);
        };
        stages.push_back(s);
      }
      tf::ResumablePipeline p(4,tf::ResumablePlan(stages),{"a","b","c","d","e","f"},2);
      tf::Taskflow f; f.composed_of(p); tf::Executor e(pair.second);
      e.run(f).get(); e.run(f).get(); p.set_window(std::numeric_limits<size_t>::max()); e.run(f).get();
      return journal(p.snapshot());
    });
  }
}

std::string bytes(std::initializer_list<unsigned> b) {
  std::string s; for(auto x:b) s += char(x); return s;
}
struct Grouping : std::numpunct<char> {
  char do_thousands_sep() const override {return '_';}
  std::string do_grouping() const override {return "\1";}
};
void reporting() {
  observe("default-shared-types", [] {
    tf::ResumableContext c; tf::ResumableStage d; tf::ResumableSnapshot s;
    s.items.emplace_back(); s.events.emplace_back();
    return "context="+std::to_string(c.epoch)+","+std::to_string(c.token)+","+std::to_string(c.stage)+","+std::to_string(c.attempt)+","+quote(std::string(c.name))+" stage="+quote(d.name)+","+std::to_string(d.type==tf::PipeType::PARALLEL)+","+std::to_string(bool(d.work))+" "+journal(s);
  });
  observe("bare-journal", [] {return journal(tf::ResumableSnapshot());});
  observe("ascii-byte-projection", [] {
    tf::ResumableSnapshot s;
    tf::ResumableItem i;
    for(unsigned c=0;c<128;++c) i.value += char(c);
    i.error=std::string("\0\0",2); s.items.push_back(i);
    tf::ResumableEvent e; e.name="a\"b\\c/d<e>f&g"; e.value=i.value; e.error=i.error; s.events.push_back(e);
    return journal(s);
  });
  observe("unicode-boundaries", [] {
    tf::ResumableSnapshot s;
    std::vector<std::string> values={
      bytes({0xc2,0x80}),bytes({0xdf,0xbf}),bytes({0xe0,0xa0,0x80}),
      bytes({0xed,0x9f,0xbf}),bytes({0xee,0x80,0x80}),bytes({0xef,0xbf,0xbf}),
      bytes({0xf0,0x90,0x80,0x80}),bytes({0xf0,0x9f,0x99,0x82}),
      bytes({0xf1,0x80,0x80,0x80}),bytes({0xf3,0xbf,0xbf,0xbf}),bytes({0xf4,0x8f,0xbf,0xbf}),
      bytes({0xc3,0xa9,0xe4,0xb8,0xad,0xe2,0x82,0xac})};
    for(const auto& v:values) {tf::ResumableItem i; i.value=v; s.items.push_back(i);}
    return journal(s);
  });
  observe("malformed-unicode", [] {
    tf::ResumableSnapshot s;
    std::vector<std::string> values={
      bytes({0xc0,0xaf}),bytes({0xc1,0xbf}),bytes({0x80,0x80}),bytes({0xc3}),
      bytes({0xe0,0x9f,0xbf}),bytes({0xed,0xa0,0x80}),bytes({0xed,0xbf,0xbf}),
      bytes({0xf0,0x8f,0xbf,0xbf}),bytes({0xf4,0x90,0x80,0x80}),
      bytes({0xf5,0x80,0x80,0x80}),bytes({0xfe,0xff}),bytes({0xf0,0x9f,0x98}),
      bytes({0xe2,0x82}),bytes({0xe2,0x41,0x82}),bytes({0xf0,0x90,0x41,0x80}),
      bytes({0xe2,0xc3,0xa9}),bytes({0xff,0x61,0x62,0x63,0xe2,0x82,0xac})};
    for(const auto& v:values) {tf::ResumableEvent e; e.name=v; e.value=v; e.error=v; s.events.push_back(e);}
    return journal(s);
  });
  observe("initial-supplementary-input", [] {
    tf::ResumablePipeline p(1,tf::ResumablePlan(),{bytes({0xf0,0x9f,0x99,0x82})});
    return journal(p.snapshot());
  });
  observe("unvalidated-snapshot", [] {
    const auto m=std::numeric_limits<size_t>::max();
    tf::ResumableSnapshot s; s.epoch=m; s.cursor=m-1; s.begin=90210; s.end=3; s.selected={m,4,4,0};
    tf::ResumableItem a; a.value="second"; a.next=m; a.visited=false; a.failed=true; a.error="error"; a.attempts={m,0,123456};
    s.items.push_back(a); a.value="first"; a.visited=true; a.failed=false; a.attempts.clear(); s.items.push_back(a);
    tf::ResumableEvent e; e.epoch=9; e.token=m; e.stage=42; e.attempt=m; e.name="Z"; e.success=true; e.error="still emitted";
    s.events.push_back(e); e.epoch=1; e.token=0; e.stage=0; e.name="A"; e.success=false; s.events.push_back(e);
    auto first=journal(s); auto second=journal(s);
    return first+" / again="+second+" / stored="+numbers(s.selected)+" events="+std::to_string(s.events[0].epoch)+","+std::to_string(s.events[1].epoch);
  });
  observe("locale-independent-numbers", [] {
    tf::ResumableSnapshot s; s.epoch=1234567890; s.selected={1000,std::numeric_limits<size_t>::max()};
    auto old=std::locale(); std::locale::global(std::locale(std::locale::classic(),new Grouping));
    std::string result;
    try {result=journal(s);} catch(...) {std::locale::global(old); throw;}
    std::locale::global(old); return result;
  });
}
int main() {
  plans(); runtime(); reporting();
}
