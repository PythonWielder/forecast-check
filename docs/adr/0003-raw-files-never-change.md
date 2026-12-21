# 3. Raw files are never changed

Decided 2026-12-20.

**Situation.** The official forecast cannot be downloaded again once it is replaced, and any parser can have a mistake.

**Decision.** Save every response untouched before reading it, and keep it for good.

**Result.** A changed format loses nothing, and every result can be recalculated. This caught two real mistakes. Storage grows by about 250 MB a year.
