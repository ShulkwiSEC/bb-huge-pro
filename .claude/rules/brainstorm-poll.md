# Brainstorm and Poll Protocol

Before any high-stakes decision, brainstorm multiple perspectives and poll
them. This prevents tunnel vision and catches blind spots that single-agent
reasoning misses.

## When to Brainstorm

- Before confirming a finding (is this really exploitable?)
- Before choosing a hunting strategy (which target has highest EV?)
- Before writing a report (will a triager accept this?)
- Before abandoning a lead (am I sure this is dead?)
- When confidence is Medium (the danger zone — could go either way)

## The 3 Perspectives

Every high-stakes decision gets polled against three viewpoints:

### 1. Attacker Perspective
"What can I actually do with this?"
- Can I reproduce this from scratch with zero prior knowledge?
- Do I need credentials I don't have?
- Is the UUID/endpoint guessable or did I need a leak?
- What's the minimum viable exploit?

### 2. Defender/Triager Perspective
"Why would I reject this?"
- Is the impact clearly demonstrated (not theoretical)?
- Are the reproduction steps complete and unambiguous?
- Does this violate the program's scope or exclusions?
- Is this a known issue or duplicate?
- Would I pay $500+ for this report?
- **Does this class of bug have real impact on THIS endpoint?** (see domain
  rules: CORS needs sensitive data + credentials, CSRF needs state-changing,
  open redirect needs chain, missing headers = info, version leak = info)

### 3. Chain Perspective
"Does this need something else to matter?"
- Can an attacker use this standalone?
- What's the missing piece if not?
- Is the chain realistic or theoretical?
- Does the chain have higher severity than the individual bug?

## How to Poll

After forming your initial conclusion, run each perspective:

```
INITIAL CONCLUSION: [your initial assessment]

ATTACKER VIEW: [can I actually exploit this? what's missing?]
→ REFINEMENT: [adjust conclusion based on attacker view]

DEFENDER VIEW: [why would this get rejected? what's weak?]
→ REFINEMENT: [adjust conclusion based on defender view]

CHAIN VIEW: [does this need chaining? is the chain real?]
→ REFINEMENT: [adjust conclusion based on chain view]

FINAL CONCLUSION: [refined assessment after polling]
CONFIDENCE: [High/Medium/Low] — [why]
```

## Polling Rules

1. **Never skip the defender view.** This is where most findings die.
2. **Be honest in each perspective.** Don't rubber-stamp your initial conclusion.
3. **If any perspective says KILL, investigate why.** Don't dismiss it.
4. **If two perspectives disagree, the more conservative one wins.**
5. **If all three agree, confidence moves to High.**

## When NOT to Poll

- Simple, obvious findings (unauthenticated admin panel)
- When you're just logging an observation (not a finding)
- When the operator has already confirmed the approach
- Time-critical testing (race condition window)

## Example

```
INITIAL CONCLUSION: SSRF via /fetch?url= parameter, confirmed blind callback

ATTACKER VIEW: Blind callback only — I can't read the response. Need to chain
with internal service discovery to prove data exfiltration. Standalone = Info.
→ REFINEMENT: Downgrade from Medium to Informational. Need chain for impact.

DEFENDER VIEW: Triager will say "blind SSRF with no data return is informational."
No data exfil = no confidentiality impact. Program pays for impact, not technique.
→ REFINEMENT: Same. This is a building block, not a finding.

CHAIN VIEW: If I chain with internal Redis/MySQL discovery, I could prove data
exfil via DNS or OOB. That would be High/Critical. But I haven't done that yet.
→ REFINEMENT: Log as observation with chain hypothesis, not as finding.

FINAL CONCLUSION: Blind SSRF confirmed. Log as observation. Chain with internal
service enumeration → data exfil to escalate to finding.
CONFIDENCE: High — all three perspectives agree this needs chaining.
```

## Integration with Thinking Protocol

Polling replaces step 5 (Update confidence) in the thinking protocol:

```
Before acting:
1. State assumptions
2. Consider alternatives
3. Score confidence

After acting:
4. Interpret results
5. **Brainstorm and poll (3 perspectives)**  ← replaces simple "update confidence"
6. Signal uncertainty if needed
```
