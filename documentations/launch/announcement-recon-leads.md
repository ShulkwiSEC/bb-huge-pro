# Announcement: 24 recon stages and the Leads view

The feature is real and already merged: the recon engine went from 13 to 24 stages, and the Target tab now shows what
the stages found as leads. This page rewrites how we announce it, using the STEPPS drivers, and keeps the flat version
next to it so the difference is visible.

## Before: the version nobody retells

> **bb-huge v1.1: new recon stages and a Leads view.** This release adds 11 recon stages (takeover_scan, asset_intel,
> cloud_assets, content_fuzz, source_leaks, api_discovery, js_endpoints, js_deep, static_files, vuln_probes,
> change_monitor), two new crawlers, a Leads tab, and an Intel tab. See the changelog for details.

It is accurate, and it gives a reader nothing to repeat. A list of stage names makes nobody look interesting for passing it on.

## After: the version people can retell

**Title:** Our recon engine skipped [525] stages last quarter because the rules said no

*(Replace the number with your own: run `python scripts/hunt_wrapped.py --json` and use `gate_said_no`. The count is
all you need to publish. No program names.)*

**Opening, the story first:**

> Every hunter with an AI agent has a story about the day it did something it shouldn't have. [Fill in the real incident,
> two or three sentences.] bb-huge now has 24 recon stages, and 11 of them won't run unless the program's own policy
> allows scanning. Over [N runs] the gate refused [525] stages. Those are [525] chances to get a warning that never happened.

**Then three things worth repeating**, each one a sentence a hunter can say to a friend:

1. A 200 isn't a finding. A hit now has to show up in the response body: a `.git/HEAD` that starts with `ref:`, an
   OpenAPI document that parses, the magic bytes of the archive. Soft-404 servers don't fool it.
2. It tells you which hosts to open first, and why. Each lead carries its evidence and the usual next step, and the host
   list ranks by them.
3. Anything on your list that stopped resolving but still serves a script to your in-scope pages is flagged. If the domain is
   free to register, whoever takes it runs code on those pages. (`js_deep`, abandoned script hosts.)

**Then something to do in two minutes:**

> Open the [slides](https://shulkwisec.github.io/bb-huge-pro/slides/), go to the "The gate in action" slide and press 1 to 4: it shows which of the 24 stages
> run under four example policies, from the real parser. And here are [ten checks](scope-safe-checklist.md) for any agent
> setup, ours or not.

**Close with the thing to show off:**

> Run `python scripts/hunt_wrapped.py` and post your card. It has numbers only. Tell us what your gate said no to most.

## Where each part comes from

| STEPPS driver | Where it shows up in the announcement |
|---|---|
| Social currency | The surprising number, and a card you can post that says you hunt carefully |
| Triggers | The policy sentence hunters read every week ("automated scanners are not allowed"), tied to the gate demo |
| Emotion | Surprise at the count, and the shared sting of the ban story |
| Public | The card and the badge carry the repository link |
| Practical value | The gate demo in the talk and the checklist, useful without installing anything |
| Stories | The incident that created the gate, ending in the product |

## Channels

- **GitHub release notes** (the tag): the "After" text, with the changelog underneath for people who want the list.
- **Discussions, Announcements category:** the same post, ending with the question "what did your agent do that you wish it hadn't?"
- **X or LinkedIn:** the title, the three repeatable lines, one screenshot of the Target tab on demo data, the talk link.
- **Show HN:** the title becomes the lead of the first comment (see the launch kit).

## Before you publish

- [ ] The incident in the opening is true and the program isn't identifiable.
- [ ] The number is yours, from `hunt_wrapped.py --json`, and has no names attached.
- [ ] The screenshot is demo data on reserved `.test` domains. **Not** the real-program screenshot currently at the top of the README.
- [ ] The talk link works (Pages is deployed) and the card script runs on a clean checkout.

## Score

| Driver | Before | After |
|---|---|---|
| Social currency | 0 | 2 |
| Triggers | 0 | 1 |
| Emotion | 0 | 1 |
| Public | 0 | 2 |
| Practical value | 1 | 2 |
| Stories | 0 | 1 once the incident is in, 2 once someone else retells it |

Raw 1 before, 9 after (maps to 8 of 10). The jump comes from the opening story, the number and the two things to do.
