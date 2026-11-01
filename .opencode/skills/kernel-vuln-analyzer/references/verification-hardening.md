# Verification Hardening: Auditing Untrusted-Input Parsers

This reference covers the analysis mode for bugs in code whose job is to **turn
untrusted or on-disk data into structures that later code trusts** — log/journal
recovery, on-disk metadata readers, netlink/attribute parsers, packet/protocol
decoders, ELF/module loaders, ioctl unpacking, restore-from-checkpoint paths.

For these bugs, the crash exposes *one* missing check, but the real defect is that
the layer's contract — "produce only well-formed structures from arbitrary input" —
is under-enforced in general. The fix is a comprehensive, layered verification
design, not a spot-fix. See SKILL.md Phase 3.5 for the in-workflow summary; this
file is the depth reference and worked example.

## Why spot-fixing gets rejected

A maintainer who asks for verification hardening does not want:

- the single check the PoC needed, plus
- the pre-existing scattered checks relocated into a new helper.

That reads as **refactoring dressed up as a fix**. It shows the analysis stopped at
the crash instead of asking "what else can malformed input do here?" The whole
value an LLM brings to this task is exhaustive pattern-matching over the layer —
use it for that, not for locating one line.

## The framing that unlocks the analysis

Point the model (or your Explore subagent) at the **whole file/function**, with
this framing — treat it as a subject-matter peer, not a code monkey:

> Assume every byte this code reads from {disk/journal/socket/user} is
> attacker-controlled and may be arbitrarily malformed. The structures built here
> are later parsed as fixed-layout types and dereferenced, so if this code gets
> anything wrong we risk crashes and buffer overruns downstream. Perform analysis
> to determine the issues the existing code does *not* catch, and propose a plan to
> robustly verify the data before it is used.

Note what this framing does **not** do: it does not spoon-feed the answer, does not
micromanage, and does not name the bug. It states the situation and the trust
assumption, then asks for analysis + a plan. That is enough for a capable model to
find far more than the one issue that crashed.

## Method

### 1. Map the trust boundary

- **Entry**: where does untrusted data arrive (which buffer, which length, which
  field is read first)?
- **First trust**: where is the assembled structure first dereferenced, used to
  size an allocation, or used as an index/loop bound? Verification belongs at that
  boundary, *before* first use — not sprinkled through the consumers.

### 2. Identify the bootstrap (self-describing) fields

The fields the code reads first *in order to know how to parse the rest*: a type
tag, an element/region count, a length, an offset. These are the highest-value
targets because everything downstream trusts them. "Read a count from disk, then
loop/allocate on it" is the canonical bootstrap-field bug.

### 3. Find the commit point

Incremental parsers accumulate input piece by piece. There is a point where the
code decides it will consume no more input for the current item and finalizes it.
At that point the header, layout, counts, and total assembled size are all known
and nothing downstream has consumed them yet — so that is where whole-object
verification goes. Concretely there are usually **two** verifications here:

- verify the **finishing** item (it is now complete — is it well-formed?), then
- comprehensively verify the **new** item's header before trusting it to drive the
  next round of parsing.

### 4. Enumerate every missing check (whole-layer, exhaustive)

Build a table over the *entire* layer, not the crash path:

| Site (file:line) | What it trusts | How input can malform it | Missing check |
|---|---|---|---|
| header decode | type tag | unknown/garbage type used to dispatch | known-type check |
| header decode | element count | count > per-type max → OOB loop/alloc | count vs per-type max |
| region append | region size | oversized region → overflow on cast | per-type size cap |
| continuation | accumulator non-empty | append to `[count-1]` with count==0 | underflow/NULL guard |
| item finalize | total size | parts ≠ declared whole | total/layout consistency |
| next-item start | boundary | new header seen mid-item | out-of-sync detection |
| any cast site | buffer length | `iov_len < sizeof(struct)` | structural minimum |
| offsets | in-bounds | offset past buffer end | bounds check |
| alignment | natural alignment | misaligned → downstream misread | alignment check |

### 5. Design the two-tier abstraction (before writing code)

Collapse the checks into two tiers — mixing them is what makes verification code
incomplete and unmaintainable:

- **Generic / structural** (type-agnostic), run once at the commit point for every
  item: known-type, count vs per-type max, per-region size sanity, alignment,
  minimum sizes, out-of-sync detection.
- **Type-specific / semantic**: each item type validates its own region count and
  per-region sizes against what *that* type requires, before its consumer casts and
  dereferences. Best expressed as a per-type `verify()` callback in the existing ops
  table, so the knowledge lives next to the type.

Write down which checks live in which tier and where each is invoked. **This design
is the deliverable** — confirm it at the high level before any code.

### 6. Decompose into a single-change-per-patch series

Once the design is agreed, split it so each patch does exactly one thing and the
tree is bisectable after each:

1. Add the generic structural verifier (no callers yet).
2. Call it at the commit point (verify finishing item + new header).
3. Add a per-type `verify()` callback slot to the ops table + implementations.
4. Enforce the per-type callback before the consumer runs.

Then generate code one patch at a time, reviewing hunk by hunk.

## Worked example: an incremental record decoder

Consider a recovery routine that rebuilds log items from journal regions. Each
item's first region begins with `{ u16 type; u16 nregions; }`; the decoder reads
`nregions`, then accumulates that many regions into an array, then hands the
assembled item to a type-specific consumer that casts region buffers to fixed
structs.

**Spot-fix (rejected):** the PoC set `nregions` huge; the decoder looped past the
array. Fix = clamp `nregions <= MAX`, and move the two existing sanity checks into
`verify_item()`. Ships, "no longer crashes." Maintainer: *this isn't
comprehensive.*

**Comprehensive (accepted)** — applying the method:

- *Trust boundary*: the assembled `item` is first trusted when the consumer casts
  `item->region[0]` to a struct and reads block numbers/lengths from it.
- *Bootstrap fields*: `type` and `nregions`, read from the first 4 bytes.
- *Commit point*: where the decoder sees a new region header while an item is still
  open, or the item reaches `nregions` — that is where the item is finalized.
- *Enumeration* surfaces, beyond the one crash: `type` never checked against known
  values before dispatch; `nregions` not bounded by the *per-type* maximum (only
  by an absolute cap); first region shorter than `sizeof(header)` so `type`/
  `nregions` are read from garbage; a continuation region appended when the
  accumulator is empty (`[nregions-1]` underflow); a non-header region whose first
  two bytes are a *known type* (a new header arriving before the current item was
  expected to end); per-region size never bounded by the max any region of that
  type may have; total assembled size never reconciled with the header.
- *Two-tier design*:
  - **Generic** `verify_item_header(hdr, len)` at the commit point: `len >=
    sizeof(hdr)`; `type` is known; `nregions` within the known-type maximum;
    alignment ok. And `verify_finishing_item(item)`: all regions present, no region
    carried a stray known-type header, total size consistent.
  - **Per-type** `ops[type]->verify(item)`: region count and each region's size
    match what this specific type requires, before the consumer touches it.
- *Patch series*: (1) add `verify_item_header` + `verify_finishing_item`; (2) call
  them at the finalize/new-header transition; (3) add `.verify` to the ops table +
  per-type implementations; (4) call `ops->verify` before the consumer runs.

The result rejects *every* enumerated malformation before first use, cleanly split
across a generic layer and a per-type layer — which is what "robust verification"
means, and what the spot-fix failed to deliver.

## Checklist

- [ ] Framed the analysis as "assume all input is malformed; find everything the
      code fails to catch" — pointed at the whole file, not the crash line.
- [ ] Located the trust boundary and the bootstrap fields.
- [ ] Located the commit point; planned to verify finishing item + new header there.
- [ ] Enumerated missing checks as a whole-layer table (not just the crash path).
- [ ] Split checks into generic-structural vs type-specific tiers, with call sites.
- [ ] Confirmed the design at the high level before coding.
- [ ] Decomposed into a single-change-per-patch, bisectable series.
