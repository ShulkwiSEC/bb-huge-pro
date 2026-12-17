---
title: "The core idea: an orchestrator that never hunts"
tags:
  - Harness
  - Multi-Agent
  - Architecture
---

# The core idea: an orchestrator that never hunts

This is based on the collected data out of the experience and researching, not an invention from
scratch: running many AI agents against a bug bounty target at once, instead of one agent working
alone. The problem it solves: a single agent that reasons step by step latches onto its first guess
and keeps reading new evidence as if it confirms that guess. Multiple agents reduce that risk only
if they are built so one agent's guess cannot infect another's reading of the facts.

See `referee-art.md` for the shape of this mapped onto bb-huge's actual roster.

## This builds on work already underway

A coordinator agent that delegates to specialist sub-agents and never tests the target itself is not
a new invention here. At least one commercial tool's coordinator carries an explicit instruction
that it is a coordination agent only; its sub-agents are the ones calling tools and sending
requests. A security team at a major open-source foundation has reported running coordinated agents
against its own protocol code and getting a real, disclosed vulnerability out of it. They describe
the agents as search tools, not oracles — the same referee-and-players framing used below.

One cited academic result on hierarchical multi-agent teams reports a sizeable improvement over one
large agent on exploitation tasks. That is one result, not a settled number, and most of what is
public about these systems comes from vendors describing their own products, which is worth reading
skeptically.

What follows takes that direction as a starting point, not as the destination. It adds three pieces
that public accounts of these systems do not describe: a role built to find bugs that are only
dangerous in combination; a way for the set of specialists to grow to fit a target instead of
staying fixed in advance; and a hard line around knowledge of known, already-published exploits,
keeping it out of any agent's autonomous reach.

## The core problem: an agent convinces itself

A model that reasons in one long run carries its own earlier reasoning forward as context. Once it
writes "this looks like it might be an access problem," later ambiguous evidence gets read through
that lens. The model's attention weighs recent context heavily, and that earlier line is now part of
the context.

This is not a belief the model holds and could be talked out of. It is a property of how one long
run of reasoning conditions the next token. Telling the model to "be skeptical of your own
hypotheses" does not fix it. That instruction is just more text sitting in the same contaminated
context.

The fix is structural, not motivational: separate the step that forms a guess from the step that
checks it, by giving them separate agents with separate, fresh contexts. An agent that has never
seen the first guess cannot be biased by it.

## The split: referee and players

One agent, the lead orchestrator, holds the state: scope, what has been tried, what is confirmed,
which specialists exist. It never tests the target itself and never forms a theory about what is
wrong with it — bb-huge already enforces this as "mandatory delegation": specialist work must go
through dispatch, never performed inline by the lead. Every other agent is a player. A player does
the actual looking, testing, and judging, inside a narrow task the orchestrator handed it.

The split matters because every other agent's output converges on the orchestrator. If the
orchestrator forms opinions while reading, its opinion becomes the lens every later agent's output
gets filtered through. That recreates the anchoring problem one level up. Keeping the orchestrator a
pure router avoids it.

## Facts only, never conclusions

Every player reports in a fixed shape: what it did, and what came back. The report may not contain
words like "likely," "I believe," or "vulnerable." A report that states a conclusion gives the next
reader something to anchor on before that reader has seen the other reports. A report that states
only an observation gives the reader nothing to anchor on, because no verdict sits in the text to be
swayed by. In bb-huge, this is the handoff contract's Evidence field: observed facts only, with
verdict words confined to a separate Verdict field.

The orchestrator reads every report before it forms a view about any of them. It does not update its
view report by report as reports arrive. That order matters: forming a partial view after the first
report, then reading the second report through that view, recreates the same single-agent problem
inside the orchestrator's own head. A dispatched batch gets collected in full before the lead
orients on any single result in it.

## Two different axes, not one role per task

Early designs for this kind of system describe roles by pipeline stage: a recon agent, then a
testing agent, then a validation agent. That framing is incomplete. A human hunter develops a feel
for authorization bugs, or for business-logic bugs — not a feel for "testing in general." A testing
agent needs the same kind of depth in one weakness, not breadth across all of them.

The two axes stay separate. A **stage** is the task the orchestrator hands out right now: look at
the surface, test a guess, check a claimed result, judge what it proves, write it up. A **specialty**
is a standing identity with a built-in suspicion. An access-control specialist assumes every
reference to "my data" is unguarded until proven otherwise. A business-logic specialist ignores what
the interface checks and hunts for the sequence of allowed steps that produces a state nobody
intended. bb-huge's vuln-class hunter roster already works this way — the same specialty gets
dispatched for whichever stage task is current.

The orchestrator hands a stage's task to a fresh copy of a specialty. The same specialty can do recon
this round and testing next round. Every time, it starts with no memory of its own earlier reasoning
on this target, only the stage's inputs. That is what makes the specialty a reusable identity, not a
fixed assembly line of separate agents.

## The expensive bugs live in the leftovers

A fixed set of specialists, each looking only through its own lens, will correctly report "nothing
interesting here" on two separate small facts that are only dangerous together — an
exposed-but-abandoned piece of infrastructure, and a client-side reference that trusts that
infrastructure by name. Neither half is a bug. Combined, one controls what the other trusts.

No specialist focused on one category will ever connect the two, because connecting them requires
looking across categories on purpose. The design answer is a role whose only job is that: it is fed
exactly the pile of facts every other specialist already decided were not interesting alone, and it
looks for combinations. It is the one role defined by not belonging to any single vulnerability
class. bb-huge's `combinator-hunter` is this role — distinct from `chain-builder`, which starts from
one already-confirmed primitive and looks to escalate it further.

## The specialist roster grows itself, carefully

A fixed list of specialists, written in advance, cannot cover every kind of feature a real target
has. The alternative is to let the orchestrator notice when a reported surface does not match
anything on its list, and draft a new specialist's identity for it.

Letting the roster grow on its own needs three guards, or it degrades instead of improving:

1. **Duplicate check.** A new specialist is compared against the existing ones. If its suspicion
   already exists under a different name, it is discarded, and the existing one is used.
2. **Probation.** A new specialist's first few results are checked more closely than an established
   one's, until it has earned the same trust.
3. **Pruning.** Any specialist, new or old, that stops producing anything useful is retired or folded
   into a neighbor, so the roster does not grow without bound.

Only the orchestrator performs this drafting — a dispatched specialist never spawns another
specialist on its own. A specialist earns permanence, not persistence by default: it stays a
probationary, easily-removed identity until it has actually proven itself, then it is reviewed and
folded into the standing roster for everyone, not kept alive quietly by one agent that happened to
like it.

## Where known-exploit knowledge does not belong

Most of what a specialist needs is general know-how: what a weak point in this category usually
looks like. Knowledge of a specific, already-published vulnerability in a specific piece of software
is different in kind, not just in detail. Testing a hypothesis is reversible and safe to automate,
because a wrong guess just produces a boring result. Running a known exploit against a real system is
not reversible in the same way, and whether it is appropriate depends on the target, the program's
rules, and the moment, not on whether the agent happens to know about it.

For that reason, this kind of knowledge should never be something an agent holds and acts on by
itself. When a specialist identifies exactly what software and version a target runs, that fact goes
back as a flagged item for a person to decide what, if anything, to do with it. The system should not
shortcut that decision just because the knowledge of a known exploit is available to it.

## What this buys, and what it does not

This design does not make any individual agent better at reasoning. It changes what information an
agent sees and when, so that one agent's guess cannot quietly become every other agent's assumption.
It also creates a role, the cross-category specialist, capable of catching the combination bugs that
a category-by-category search structurally cannot see.

It does not remove the need for a person to check the result. Independent checking inside the system
raises confidence; it is not the same as a person verifying a finding before it is reported as real.
