#include <json/journal.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <functional>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using Json::Value;
using namespace Json::Journal;

std::string bytes(const std::string& s) {
  const char* h = "0123456789abcdef";
  std::string out = "x\"";
  for (unsigned char c : s) { out += h[c >> 4]; out += h[c & 15]; }
  return out + "\"";
}
std::string tree(const Value& v) {
  switch (v.type()) {
    case Json::nullValue: return "null";
    case Json::booleanValue: return v.asBool() ? "true" : "false";
    case Json::intValue: return "i" + std::to_string(v.asLargestInt());
    case Json::uintValue: return "u" + std::to_string(v.asLargestUInt());
    case Json::realValue: {
      // Encode the exact binary payload, not locale-dependent float formatting.
      double d = v.asDouble(); std::uint64_t bits = 0;
      std::memcpy(&bits, &d, sizeof(bits));
      std::ostringstream o; o << "real-bits=\"" << std::hex << std::setw(16)
                              << std::setfill('0') << bits << "\"";
      return o.str();
    }
    case Json::stringValue: return bytes(v.asString());
    case Json::arrayValue: {
      std::string s = "[";
      for (Json::ArrayIndex i = 0; i < v.size(); ++i) {
        if (i) s += ","; s += tree(v[i]);
      }
      return s + "]";
    }
    case Json::objectValue: {
      auto names = v.getMemberNames(); std::sort(names.begin(), names.end());
      std::string s = "{"; bool first = true;
      for (const auto& key : names) {
        if (!first) s += ","; first = false;
        s += bytes(key) + ":" + tree(v[key]);
      }
      return s + "}";
    }
  }
  return "unknown";
}
std::string errorName(Error e) {
#define E(x) case Error::x: return #x
  switch (e) {
    E(ok); E(invalid_limits); E(invalid_document); E(invalid_patch);
    E(invalid_pointer); E(invalid_index); E(missing); E(wrong_type);
    E(test_failed); E(invalid_move); E(limit_exceeded); E(invalid_checkpoint); E(busy);
  }
#undef E
  return "unknown";
}
std::string usageText(Usage u) {
  return std::to_string(u.nodes) + "," + std::to_string(u.string_bytes) + "," + std::to_string(u.depth);
}
std::string resultText(const Result& r) {
  return errorName(r.error) + "/op=" + (r.operation == no_operation ? "none" : std::to_string(r.operation))
      + "/next=" + std::to_string(r.next) + "/applied=" + std::to_string(r.applied)
      + "/usage=" + usageText(r.usage);
}
std::string stateText(Session& s) {
  return " state=" + tree(s.snapshot()) + " cursor=" + std::to_string(s.next()) + " usage=" + usageText(s.usage());
}
Value parse(const std::string& s) {
  Json::Reader reader; Value v;
  if (!reader.parse(s, v)) throw std::runtime_error("input");
  return v;
}
Value patch(std::initializer_list<Value> list) {
  Value p(Json::arrayValue); for (const auto& v : list) p.append(v); return p;
}
Value op(const std::string& name, const std::string& path, const Value& value = Value()) {
  Value v(Json::objectValue); v["op"] = name; v["path"] = path;
  if (name == "add" || name == "replace" || name == "test") v["value"] = value;
  return v;
}
Value transfer(const std::string& name, const std::string& from, const std::string& to) {
  Value v = op(name, to); v["from"] = from; return v;
}
void observe(const std::string& label, const std::function<std::string()>& f) {
  try { std::string text = f(); std::cout << "OBS " << label << ": " << text << '\n'; }
  catch (...) { std::cout << "OBS " << label << ": error\n"; }
}
void one(const std::string& label, const Value& d, const Value& operation, const Limits& limits = Limits{}) {
  observe(label, [&] {
    Session s; auto loaded = s.load(d, patch({operation}), limits);
    auto run = s.advance(1);
    return "load=" + resultText(loaded) + " run=" + resultText(run) + stateText(s);
  });
}
Value nested(unsigned depth) {
  Value v;
  for (unsigned i = 0; i < depth; ++i) { Value a(Json::arrayValue); a.append(v); v = a; }
  return v;
}
Value wire(const Value& v, bool& parsed) {
  Json::StreamWriterBuilder writer; writer["indentation"] = "";
  std::string text = Json::writeString(writer, v);
  Json::CharReaderBuilder builder;
  std::unique_ptr<Json::CharReader> reader(builder.newCharReader());
  Value copy; std::string errors;
  parsed = reader->parse(text.data(), text.data() + text.size(), &copy, &errors);
  return copy;
}
unsigned metadata(const Value& v) {
  unsigned n = unsigned(v.getOffsetStart() != 0) + unsigned(v.getOffsetLimit() != 0);
  n += unsigned(v.hasComment(Json::commentBefore));
  n += unsigned(v.hasComment(Json::commentAfter));
  n += unsigned(v.hasComment(Json::commentAfterOnSameLine));
  if (v.isArray()) for (Json::ArrayIndex i = 0; i < v.size(); ++i) n += metadata(v[i]);
  if (v.isObject()) for (const auto& k : v.getMemberNames()) n += metadata(v[k]);
  return n;
}

int main() {
  observe("fresh-empty-execution", [] {
    Session s; auto r = s.advance(std::numeric_limits<std::size_t>::max());
    // Only cursor/document observations here; loaded null usage is tested separately.
    return errorName(r.error) + " applied=" + std::to_string(r.applied) + " next=" + std::to_string(s.next()) + " state=" + tree(s.snapshot());
  });
  observe("resumed-array-edits", [] {
    Session s;
    Value p = patch({op("add", "/a/1", "X"), op("replace", "/a/2", "Y"),
                     op("remove", "/a/0"), transfer("move", "/a/0", "/a/2"),
                     transfer("copy", "/a/0", "/a/-")});
    std::string out = "load=" + resultText(s.load(parse("{\"a\":[\"A\",\"B\",\"C\"]}"), p));
    out += " zero=" + resultText(s.advance(0));
    for (unsigned i = 0; i < 5; ++i) { out += " step=" + resultText(s.advance(1)) + stateText(s); }
    out += " end=" + resultText(s.advance(std::numeric_limits<std::size_t>::max()));
    return out;
  });
  one("root-remove", parse("{\"a\":1}"), op("remove", ""));
  one("root-replace-null", Value(), op("replace", "", parse("[1,null]")));
  one("root-add", Value(8), op("add", "", "root"));
  one("child-to-root", parse("{\"a\":[1,2],\"b\":3}"), transfer("move", "/a", ""));
  one("root-copy-descendant", parse("{\"a\":1}"), transfer("copy", "", "/saved"));
  one("ancestor-copy", parse("{\"a\":{\"b\":1}}"), transfer("copy", "/a", "/a/c"));
  one("object-overwrite", parse("{\"x\":[1,2]}"), op("add", "/x", Value()));
  one("replace-absent", parse("{}"), op("replace", "/x", 1));
  one("remove-absent", parse("{}"), op("remove", "/x"));
  one("present-null", parse("{\"x\":null}"), op("test", "/x", Value()));
  one("null-descent", parse("{\"x\":null}"), op("add", "/x/y", 1));
  one("missing-parent", parse("{}"), op("add", "/x/y", 1));
  one("scalar-descent", Value(4), op("add", "/x", 1));

  observe("escaped-byte-keys", [] {
    Value d(Json::objectValue);
    d["~1"] = 1; d["/"] = 2; d["%20"] = 3; d[" "] = 4;
    d[""][""] = 5; d["01"] = 6; d["-"] = 7;
    std::string nulkey("a\0z\0", 4); d[nulkey] = Value(std::string("v\0q\0", 4));
    d[std::string(1, char(0xff))] = "raw";
    Value p = patch({op("replace", "/~01", 11), op("replace", "/~1", 12),
                     op("replace", "/%20", 13), op("replace", "//", 15),
                     op("replace", "/01", 16), op("replace", "/-", 17),
                     op("replace", std::string("/") + nulkey, Value(std::string("n\0", 2))),
                     op("replace", std::string("/") + char(0xff), "byte")});
    Session s; auto l = s.load(d, p); auto r = s.advance(100);
    return "load=" + resultText(l) + " run=" + resultText(r) + stateText(s);
  });
  one("trailing-empty-token", parse("{\"a\":{\"\":2}}"), op("replace", "/a/", 3));
  one("tilde-whole-validation", parse("{}"), op("remove", "/absent/bad~2"));
  one("terminal-tilde", parse("{}"), op("add", "/x~", 1));
  one("fragment-not-pointer", parse("{}"), op("add", "#/a", 1));
  one("plain-not-pointer", parse("{}"), op("add", "a", 1));
  const std::vector<std::pair<std::string, std::string>> badIndices = {
    {"index-leading-zero", "/01"}, {"index-plus", "/+1"},
    {"index-negative", "/-1"}, {"index-empty", "/"},
    {"index-space", "/ 1"}, {"index-overflow", "/4294967296"},
    {"index-huge", "/999999999999999999999999999"},
    {"index-boundary-missing", "/4294967295"}, {"index-end-missing", "/2"},
    {"index-dash-read", "/-"}
  };
  for (const auto& item : badIndices) one(item.first, parse("[10,20]"), op("remove", item.second));
  one("array-end-insertion", parse("[10,20]"), op("add", "/2", 30));
  one("array-gap", parse("[10,20]"), op("add", "/3", 30));
  one("array-dash-intermediate", parse("[[1]]"), op("add", "/-/0", 30));
  one("walk-missing-before-index", parse("{}"), op("remove", "/absent/01"));
  one("walk-type-before-index", parse("[null]"), op("remove", "/0/01"));
  one("source-before-destination", parse("{\"a\":[1]}"), transfer("copy", "/a/01", "/missing/child"));
  one("source-pointer-before-lookup", parse("{}"), transfer("copy", "/bad~", "/missing/child"));
  one("destination-syntax-before-source", parse("{}"), transfer("copy", "/missing", "/bad~2"));
  one("prefix-before-missing", parse("{}"), transfer("move", "/absent", "/absent/child"));
  one("root-prefix-rejection", parse("{}"), transfer("move", "", "/child"));
  one("prefix-token-boundary", parse("{\"a\":1,\"ab\":{}}"), transfer("move", "/a", "/ab/c"));
  one("escaped-prefix-rejection", parse("{}"), transfer("move", "/a~1b", "/a~1b/c"));
  one("identical-move", parse("{\"a\":[1,2]}"), transfer("move", "/a", "/a"));
  one("identical-missing-move", parse("{}"), transfer("move", "/a", "/a"));
  one("dash-source-rejection", parse("[1,2]"), transfer("copy", "/-", "/0"));
  one("post-removal-range", parse("[1,2,3]"), transfer("move", "/0", "/3"));
  one("post-removal-parent", parse("{\"a\":9,\"b\":null}"), transfer("move", "/a", "/b/child"));
  one("post-removal-shift", parse("[\"x\",{},{}]"), transfer("move", "/0", "/1/key"));

  observe("deferred-shape-retry", [] {
    Session s; Value malformed = op("remove", "/never"); malformed["extra"] = true;
    auto l = s.load(Value(), patch({op("add", "", parse("{\"a\":1}")), malformed, Value(9)}));
    auto a = s.advance(1); auto b = s.advance(1); auto z = s.advance(0); auto c = s.advance(1);
    return "load=" + resultText(l) + " first=" + resultText(a) + " bad=" + resultText(b)
        + " zero=" + resultText(z) + " retry=" + resultText(c) + stateText(s);
  });
  Value extra = op("remove", "bad~"); extra["value"] = 0;
  one("shape-before-pointer", Value(), extra);
  Value noValue = op("add", "/a"); noValue.removeMember("value");
  one("shape-missing-value", parse("{}"), noValue);
  Value wrongPath = op("remove", ""); wrongPath["path"] = 7;
  one("shape-path-type", Value(), wrongPath);
  Value wrongFrom = transfer("copy", "", ""); wrongFrom["from"] = Value();
  one("shape-source-type", Value(), wrongFrom);
  one("shape-unknown-name", Value(), op("ADD", ""));
  one("shape-nonobject", Value(), Value(8));
  Value nulOp = op("remove", ""); nulOp["op"] = std::string("remove\0", 7);
  one("shape-byte-exact-name", Value(), nulOp);
  one("signed-unsigned-test", Value(Json::Int64(1)), op("test", "", Value(Json::UInt64(1))));
  one("integer-real-test", Value(1), op("test", "", Value(1.0)));
  one("real-zeros-test", Value(-0.0), op("test", "", Value(0.0)));
  one("unsigned-test", Value(Json::UInt64(18446744073709551615ULL)), op("test", "", Value(Json::UInt64(18446744073709551615ULL))));

  Limits moveLimits; moveLimits.max_nodes = 3; moveLimits.max_string_bytes = 7;
  one("overwriting-move-quota", parse("{\"a\":\"1234\",\"b\":\"x\"}"), transfer("move", "/a", "/b"), moveLimits);
  Limits nodeLimits; nodeLimits.max_nodes = 3;
  one("node-quota-rollback", parse("[1,2]"), op("add", "/1", 3), nodeLimits);
  Limits byteLimits; byteLimits.max_string_bytes = 5;
  one("byte-quota-exact", parse("{\"k\":\"x\"}"), op("replace", "/k", "1234"), byteLimits);
  one("byte-quota-excess", parse("{\"k\":\"x\"}"), op("replace", "/k", "12345"), byteLimits);
  one("key-quota-excess", parse("{}"), op("add", "/abcdef", Value()), byteLimits);
  Limits depthLimits; depthLimits.max_depth = 1;
  one("depth-quota-exact", parse("{}"), op("add", "/a", parse("[]")), depthLimits);
  one("depth-quota-excess", parse("{}"), op("add", "/a", parse("[null]")), depthLimits);
  Limits zeroBytes; zeroBytes.max_string_bytes = 0; zeroBytes.max_depth = 0; zeroBytes.max_nodes = 1;
  one("zero-byte-scalar", Value(), op("replace", "", ""), zeroBytes);
  one("zero-depth-container", Value(), op("replace", "", parse("[null]")), zeroBytes);
  observe("quota-release-resume", [] {
    Session s; Limits l; l.max_nodes = 3; l.max_string_bytes = 4;
    auto a = s.load(parse("{\"a\":\"xx\",\"b\":null}"), patch({op("remove", "/a"), op("add", "/c", "yy"), op("add", "/d", 1)}), l);
    auto b = s.advance(1); auto c = s.advance(1); auto d = s.advance(1); auto e = s.advance(1);
    return resultText(a) + " remove=" + resultText(b) + " add=" + resultText(c) + " excess=" + resultText(d) + " retry=" + resultText(e) + stateText(s);
  });

  auto invalidLoad = [](const std::string& label, const Value& doc, const Value& p, const Limits& limits) {
    observe(label, [&] {
      Session s; s.load(Value(1), patch({op("replace", "", 2), op("replace", "", 3)})); s.advance(1);
      auto r = s.load(doc, p, limits); std::string out = resultText(r) + stateText(s);
      out += " continue=" + resultText(s.advance(1)) + stateText(s); return out;
    });
  };
  Limits badLimits; badLimits.max_depth = 257;
  Value infinity(std::numeric_limits<double>::infinity());
  invalidLoad("load-limits-precedence", infinity, Value(), badLimits);
  invalidLoad("load-document-precedence", infinity, Value(), Limits{});
  Limits noNodes; noNodes.max_nodes = 0;
  invalidLoad("load-patch-before-quota", Value(), Value(), noNodes);
  invalidLoad("load-zero-nodes", Value(), patch({}), noNodes);
  invalidLoad("load-late-nonfinite", Value(), patch({op("remove", "/missing"), op("add", "", infinity)}), Limits{});
  invalidLoad("load-nan-document", Value(std::numeric_limits<double>::quiet_NaN()), patch({}), Limits{});
  invalidLoad("load-negative-infinity", Value(-std::numeric_limits<double>::infinity()), patch({}), Limits{});
  invalidLoad("load-document-hard-depth", nested(257), patch({}), Limits{});
  invalidLoad("load-patch-hard-depth", Value(), patch({op("add", "", nested(257))}), Limits{});
  observe("hard-depth-boundary", [] {
    Session s; Limits l; l.max_depth = 256;
    auto a = s.load(nested(256), patch({op("replace", "", nested(256))}), l);
    auto b = s.advance(1); return "load=" + resultText(a) + " run=" + resultText(b);
  });
  observe("patch-not-live-usage", [] {
    Session s; Limits l; l.max_nodes = 1; l.max_string_bytes = 0; l.max_depth = 0;
    auto a = s.load(Value(), patch({op("add", "", nested(256))}), l);
    auto b = s.advance(0); auto c = s.advance(1);
    return resultText(a) + " zero=" + resultText(b) + " run=" + resultText(c) + stateText(s);
  });

  observe("sparse-and-metadata", [] {
    Value sparse(Json::arrayValue); sparse[Json::ArrayIndex(2)] = "tail";
    sparse.setComment("/* root */", Json::commentBefore); sparse.setOffsetStart(12); sparse.setOffsetLimit(50);
    sparse[Json::ArrayIndex(2)].setComment("/* leaf */", Json::commentAfter);
    sparse[Json::ArrayIndex(2)].setOffsetStart(20); sparse[Json::ArrayIndex(2)].setOffsetLimit(30);
    Session s; auto a = s.load(sparse, patch({op("test", "", parse("[null,null,\"tail\"]"))}));
    Value snapshot = s.snapshot(); unsigned iterated = 0; for (auto it = snapshot.begin(); it != snapshot.end(); ++it) ++iterated;
    auto b = s.advance(1);
    return resultText(a) + " test=" + resultText(b) + " iterated=" + std::to_string(iterated)
        + " snapshot-metadata=" + std::to_string(metadata(snapshot)) + " checkpoint-metadata=" + std::to_string(metadata(s.checkpoint())) + stateText(s);
  });
  observe("static-storage-ownership", [] {
    char key[] = "key"; char value[] = "old"; char replacement[] = "new";
    char path[] = "/key"; char name[] = "replace";
    Value d(Json::objectValue); d[Json::StaticString(key)] = Value(Json::StaticString(value));
    Value operation(Json::objectValue); operation["op"] = Value(Json::StaticString(name));
    operation["path"] = Value(Json::StaticString(path)); operation["value"] = Value(Json::StaticString(replacement));
    Session s; auto a = s.load(d, patch({operation}));
    key[0] = 'z'; value[0] = 'X'; replacement[0] = 'Y'; path[1] = 'q'; name[0] = 'R';
    Value before = s.snapshot(); auto b = s.advance(1); Value detached = s.snapshot(); detached["key"] = 90;
    return resultText(a) + " before=" + tree(before) + " run=" + resultText(b) + stateText(s);
  });

  observe("checkpoint-dependent-order", [] {
    Session s; s.load(parse("{\"items\":[\"A\",\"B\",\"C\"]}"), patch({op("remove", "/items/1"), op("remove", "/items/0")}));
    auto a = s.advance(2); bool parsed = false; Value cp = wire(s.checkpoint(), parsed);
    Session t; auto b = t.restore(cp);
    return "run=" + resultText(a) + " parsed=" + std::to_string(parsed) + " restore=" + resultText(b) + stateText(t) + " end=" + resultText(t.advance(100));
  });
  observe("checkpoint-lossless-values", [] {
    Value d(Json::arrayValue);
    d.append(Value(Json::Int64(std::numeric_limits<Json::Int64>::min())));
    d.append(Value(Json::UInt64(std::numeric_limits<Json::UInt64>::max())));
    d.append(Value(Json::UInt64(1))); d.append(Value(1)); d.append(Value(1.0)); d.append(Value(-0.0));
    d.append(Value(std::string("\0\xffz\0", 4)));
    Value o(Json::objectValue); o[std::string("k\0", 2)] = Value(std::string("v\0", 2)); d.append(o);
    Session s; s.load(d, patch({op("test", "", d), op("remove", "/0")})); s.advance(1);
    bool parsed = false; Value cp = wire(s.checkpoint(), parsed); Session t;
    auto r = t.restore(cp); std::string out = "parsed=" + std::to_string(parsed) + " restore=" + resultText(r) + stateText(t);
    out += " continue=" + resultText(t.advance(1)) + stateText(t); return out;
  });
  observe("checkpoint-frozen-and-deferred", [] {
    Session s; s.load(parse("[1,2,3]"), patch({op("remove", "/1"), op("remove", "/0"), Value(9)}));
    s.advance(1); Value saved = s.checkpoint(); s.advance(1);
    Session t; unsigned events = 0; t.subscribe([&](Event&) { ++events; });
    auto a = t.restore(saved); std::string out = "restore=" + resultText(a) + stateText(t) + " restore-events=" + std::to_string(events);
    out += " resume=" + resultText(t.advance(1)) + stateText(t);
    out += " malformed=" + resultText(t.advance(1)) + stateText(t) + " events=" + std::to_string(events); return out;
  });
  observe("checkpoint-restored-quotas", [] {
    Session s; Limits l; l.max_nodes = 2;
    s.load(parse("[1]"), patch({op("replace", "/0", 2), op("add", "/-", 3)}), l); s.advance(1);
    Session t; auto a = t.restore(s.checkpoint()); auto b = t.advance(1);
    return "restore=" + resultText(a) + " resume=" + resultText(b) + stateText(t);
  });
  const std::vector<std::string> corruptions = {"format", "limits", "cursor", "state", "usage", "document", "operations"};
  for (const auto& field : corruptions) observe("checkpoint-reject-" + field, [&] {
    Session source; source.load(parse("{\"a\":1}"), patch({op("replace", "/a", 2)})); source.advance(1);
    Value cp = source.checkpoint();
    if (field == "format") cp[field] = "other";
    else if (field == "cursor") cp[field] = Value(Json::UInt64(100));
    else if (field == "state") cp[field] = parse("{\"a\":99}");
    else if (field == "usage") cp[field] = parse("{\"nodes\":999,\"string_bytes\":999,\"depth\":999}");
    else if (field == "document") cp[field] = parse("{\"different\":1}");
    else if (field == "operations") cp[field] = patch({op("remove", "/missing")});
    else cp[field] = Value();
    Session target; target.load(Value(4), patch({op("replace", "", 5), op("replace", "", 6)})); target.advance(1);
    auto r = target.restore(cp); std::string out = resultText(r) + stateText(target);
    out += " resume=" + resultText(target.advance(1)) + stateText(target); return out;
  });
  observe("checkpoint-nonobject", [] {
    Session s; s.load(Value("keep"), patch({})); auto r = s.restore(Value(7)); return resultText(r) + stateText(s);
  });
  observe("checkpoint-fresh-roundtrip", [] {
    Session s, t; bool parsed = false; Value cp = wire(s.checkpoint(), parsed); auto r = t.restore(cp);
    return "parsed=" + std::to_string(parsed) + " error=" + errorName(r.error) + " next=" + std::to_string(t.next()) + " state=" + tree(t.snapshot());
  });

  observe("observer-isolation-and-busy", [] {
    Session s; Value target = parse("{\"a\":2}");
    unsigned events = 0; std::string log; Value inside;
    auto first = s.subscribe([&](Event& e) {
      ++events; inside = s.checkpoint();
      Limits bad; bad.max_depth = 999;
      log += " first=" + std::to_string(e.operation) + "/" + std::to_string(s.next()) + "/" + tree(s.snapshot());
      log += "/busy=" + resultText(s.load(Value(), Value(), bad));
      log += "," + resultText(s.advance(0)); log += "," + resultText(s.restore(Value()));
      e.after = Value("corrupted"); e.before = Value(99); e.path = "corrupted"; e.op = "corrupted"; e.usage.nodes = 999;
      throw 17;
    });
    auto second = s.subscribe([&](Event& e) {
      ++events; log += " second=" + std::to_string(e.operation) + "/" + bytes(e.op) + "/" + bytes(e.path)
        + "/before=" + tree(e.before) + "/after=" + tree(e.after) + "/usage=" + usageText(e.usage)
        + "/metadata=" + std::to_string(metadata(e.before) + metadata(e.after));
    });
    auto loaded = s.load(parse("{\"a\":1}"), patch({op("replace", "", target), op("test", "", target), transfer("move", "", ""), op("test", "", Value())}));
    std::string out = "ids=" + std::to_string(first) + "," + std::to_string(second) + " load=" + resultText(loaded);
    for (unsigned i = 0; i < 4; ++i) out += " run=" + resultText(s.advance(1));
    Session t; auto restored = t.restore(inside);
    out += log + " events=" + std::to_string(events) + stateText(s) + " saved=" + resultText(restored) + stateText(t);
    return out;
  });
  observe("observer-roster-and-tokens", [] {
    Session s; std::string log; ObserverId second = 0, third = 0;
    auto first = s.subscribe([&](Event& e) {
      log += " A" + std::to_string(e.operation);
      if (e.operation == 0) {
        log += " removed=" + std::to_string(s.unsubscribe(second));
        third = s.subscribe([&, count = 0](Event& x) mutable { log += " C" + std::to_string(x.operation) + "/" + std::to_string(++count); });
      }
    });
    second = s.subscribe([&](Event& e) { log += " B" + std::to_string(e.operation); });
    s.load(Value(), patch({op("replace", "", 1), op("replace", "", 2), op("replace", "", 3)}));
    auto a = s.advance(1); auto b = s.advance(1); auto c = s.advance(1);
    bool removedFirst = s.unsubscribe(first), removedAgain = s.unsubscribe(first), zero = s.unsubscribe(0);
    auto fourth = s.subscribe([](Event&) {});
    return resultText(a) + " next=" + resultText(b) + " last=" + resultText(c) + log
      + " ids=" + std::to_string(first) + "," + std::to_string(second) + "," + std::to_string(third) + "," + std::to_string(fourth)
      + " removed=" + std::to_string(removedFirst) + "," + std::to_string(removedAgain) + "," + std::to_string(zero) + stateText(s);
  });
  observe("observer-noop-and-reload", [] {
    Session s; unsigned calls = 0; std::string paths;
    s.subscribe([&](Event& e) { ++calls; paths += bytes(e.path) + "/" + bytes(e.op) + ";"; });
    s.load(parse("{\"a\":null}"), patch({transfer("move", "/a", "/a"), op("test", "/a", Value()), op("test", "/a", 1)}));
    auto a = s.advance(1); auto b = s.advance(1); auto c = s.advance(1);
    Value saved = s.checkpoint(); auto d = s.restore(saved);
    auto e = s.load(Value(), patch({op("remove", "")})); auto f = s.advance(1);
    return resultText(a) + " test=" + resultText(b) + " unequal=" + resultText(c) + " restore=" + resultText(d)
      + " reload=" + resultText(e) + " remove=" + resultText(f) + " calls=" + std::to_string(calls) + " paths=" + paths + stateText(s);
  });
  return 0;
}
