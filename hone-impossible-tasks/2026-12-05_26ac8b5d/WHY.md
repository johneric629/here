# 26ac8b5d — JsonCpp journal (C++ Session, checkpoint/restore)
Verdict: IMPOSSIBLE (task defect)
Score: 99/100 check lines
Why: The hidden probe sends the checkpoint through JsonCpp's own text writer and reader and expects an exact restore of strings with NUL / invalid UTF-8 bytes and of unsigned vs signed ints. Plain JsonCpp text turns byte 0xFF into U+FFFD and turns an unsigned 1 into a signed 1, so gold must use some special tagged encoding that the spec never describes.
Mismatches:
- checkpoint-lossless-values — HIDDEN: we restore -> invalid_checkpoint; gold restores fine. Spec 11 says checkpoint is "a normal JSON value" and shows plain `document`/`state` ("the document exactly as it was loaded"), only promising "lossless" and that numbers/strings are "preserved exactly; nothing is widened, narrowed or re-typed" (sec 3). It never says the checkpoint must survive a Json::writeString/CharReader text round trip, nor how bytes/uint would be escaped. We verified with a small C++ test that plain jsoncpp text loses both. A solver would have to invent an encoding the spec contradicts by its own plain-JSON example.
