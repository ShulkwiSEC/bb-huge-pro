# Referral campaign: "Bring a hunter"

Built with Jonah Berger's STEPPS (*Contagious*), centered on social currency. bb-huge is free and open source, so nobody
gets paid for a referral. What spreads a tool like this is what its users look like when they mention it. The campaign
gives hunters something true and worth showing about themselves.

## The idea

Hunters care about their standing: with programs, with triagers, with each other. The scariest thing for a hunter with an AI
agent is a ban for scanning something the policy ruled out. So the thing worth showing off is the opposite of reckless:
**"I hunt with an agent that has a gate, and the gate said no N times."**

That is the whole campaign. Everything below makes the number easy to get, easy to show and easy to retell.

## Social currency: what the hunter gets to say about themselves

| Object | What it says about you | How it works |
|---|---|---|
| The hunt card | "I hunt carefully, and I have the numbers." | `python scripts/hunt_wrapped.py` reads your local run data and writes an SVG: programs, stages run, leads, and the headline, how many times the gate refused a stage. Numbers only. No program names, hosts or findings. You look at the file before you share it. |
| The badge | "I use a tool that takes scope seriously." | One line of Markdown for a README, a write-up or a profile (below). It links back to the repo. |
| Contributor tiers | "I helped make the gate smarter." | Real contributions get a visible name in the release notes, and in a contributors section of the README once there are names to put in it. |
| Founding hunters | "I was here before launch." | A fixed, honest list of the people who tried it before the public launch and said so. Opt-in. Closes at launch, so the scarcity is real. |

The badge:

```markdown
[![Hunted with bb-huge](https://img.shields.io/badge/hunted%20with-bb--huge-7c6aff)](https://github.com/ShulkwiSEC/bb-huge-pro)
```

Do **not** put the badge or the card inside a report submitted to a program. Reports are for the program. Put it in your own
README, blog, profile or conference slides.

### Contributor tiers

They are earned by merged work, so they can't be faked, and each one maps to something the project needs.

| Tier | Earned by |
|---|---|
| Scout | First merged change of any kind, including docs |
| Stage builder | A merged recon stage |
| Policy whisperer | An accepted real policy phrasing the gate got wrong (issue #14), with a test |
| Platform pioneer | A merged platform adapter |
| Gatekeeper | Three of the above |

## Triggers: what reminds people

A trigger has to be frequent and already in the hunter's week. This one is: the sentence "automated scanners are not allowed"
(or "no brute forcing", "max 5 requests per second") in a program policy. Hunters read that sentence constantly. The line to
attach to it is short: **"Run it through the gate."**

Make the gate demo (the "The gate in action" slide of the talk) and the one-line CLI the place that sentence leads to: `python scripts/tool_policy.py --program <slug> --tool nuclei`
prints the verdict and the line that decided it. Mention them wherever the sentence shows up in our own content.

## Emotion: what makes them tell someone

- **Awe or surprise:** a real number from a real run. The gate said no hundreds of times, and each one is a request that
  never went out. Show one run where two stages are skipped and the run still finishes with leads.
- **Anxiety, put to use:** every hunter knows a story about a ban or a warning. Don't dramatize it. Ask for the story
  ("what did your agent do that you wish it hadn't?") and let the replies carry the emotion.

## Public: make the tool visible in use

- The badge and the card are both visible by design, and both carry the repository link.
- The hero image in the README is a run, not a logo. Anyone who sees it sees the gate working.
- The demo slide shows a skipped stage together with the quote that decided it. A screenshot of that is easy to post and contains only the example policy.

## Practical value: why they pass it on

- The **gate demo and the CLI** answer a question hunters really ask: what can my agent safely run on this program?
- The **scope-safe agent checklist** ([here](scope-safe-checklist.md)) is ten tests for any setup, bb-huge or not. It is
  the thing to forward to the friend whose agent has no gate.
- The checklist is useful to someone who never installs bb-huge. That is the point: help first, and the tool follows.

## Stories: the one worth retelling

The story is why the gate exists: an agent that scanned something the policy ruled out. It only works if it's true.

> **[Fill in the real incident.]** What the agent was doing, what the policy said, what happened, and what you built.
> Keep it short enough to retell over coffee. The brand must be inside the story: the gate is how it ends.

Until the true version is written, don't publish a substitute. The Trojan Horse test: if someone can retell the story without
saying "bb-huge", it doesn't work yet.

## How a referral actually happens

1. A hunter makes their card, or runs the gate on a policy they're reading.
2. They paste the card or the one-line verdict somewhere other hunters are (a Discord, a chat, a post).
3. Someone asks how. The answer is the repo link, or the talk link, or the badge.
4. That person opens the talk, or runs the one-line CLI on a policy they already have, and decides.

There are no referral codes, no tracking pixels and no accounts. Measure it with questions, not surveillance (see below).

## Measuring without tracking anyone

| Question | How to ask |
|---|---|
| How did you hear about bb-huge? | A monthly poll in Discussions (category "Polls") |
| How many people open the talk? | Not measured. The page doesn't phone home. Ask for stories instead. |
| Is the badge spreading? | Search GitHub for `"hunted with bb-huge"` once a month |
| Did the card get shared? | The "Show and tell" category: ask people to post theirs |
| Is the contributor ladder working? | Count merged `good first issue` items and second-time contributors |

## Ethics

- The card shows numbers only. It never includes a program name, a host or a finding, and the script says so on the card.
- Nothing here ranks or shames hunters against each other. There's no public leaderboard of "most skipped".
- Scarcity is real or absent: "Founding hunters" closes on the launch date, and the list is only people who chose to be on it.
- Never ask a hunter to post about a program. Policies and findings are theirs and the program's.

## STEPPS score for this campaign

Each driver: 0 absent, 1 present but weak, 2 strong and deliberate.

| Driver | Score | Why | To reach 2 |
|---|---|---|---|
| Social currency | 2 | The card, the badge, the tiers and the founding list all say something good and true about the hunter | |
| Triggers | 1 | The policy sentence is a frequent cue, but we have not tested that hunters connect it to bb-huge | Show five hunters the gate demo and ask what they'd remember it by |
| Emotion | 1 | The numbers are surprising, but there's no real demo clip yet | Record the 60-second run with the skipped stages (see the launch kit) |
| Public | 2 | The badge and the card are built to be seen and carry the link | |
| Practical value | 2 | The gate demo and the checklist are useful to people who never install it | |
| Stories | 1 | The origin story is a placeholder until the real incident is written | Write the true story and pass the retelling test |

**Raw 9 of 12, which maps to 8 of 10.** Three small jobs take it to 10: test the trigger with five hunters, record the demo
clip, and write the real incident.
