# No duplicate work, files or findings (applies to every agent, every task)

Duplicated reports, copies and re-done work are the main cause of confusion in this workspace.
One topic has **one** file. Resuming work means **editing that file**, never starting a new one.

## Before you create anything

1. **Search first.** Run `python3 .shared/scripts/sudasec-existing <case-id> <keyword>...` (or read the case brief) for the
   topic, host, finding ID, indicator or question you are about to work on. Read the best match.
2. **If a file already covers the topic, update it in place.** Edit the same path. Keep its name.
3. **Create a new file only when no existing file covers the topic.** Say in one line which search you ran.
4. **A new fact goes into the existing file's section for it**, not into a new "update", "addendum" or "part 2" file.

## Forbidden

- Copies: `-corrected`, `-v2`, `-final`, `-new`, `-old`, `-copy`, `-draft`, `-revised`, `-rewrite`, `-backup`, numbered
  or dated variants of an existing file. The edit history is in Git and in the file's own "Revised" line.
- A second report, summary, assessment or analysis of the same question, host or indicator set. A different audience
  (for example management) is a section or a short pointer inside the existing report, not a parallel document.
- Repeating a finished task: re-running the same research, extraction, correlation, capture or recording whose
  output already exists. Read the output instead. Re-run only when inputs changed, and then overwrite the same output.
- Re-registering, re-exporting or re-summarizing the same material in `work/`, `notes/`, `reports/` and `findings/`.
- New screenshots, GIFs or diagrams of something already captured. Reuse the existing `media/…` file and its hash.
- Delegating the same goal to two agents, or to the same agent twice. Each delegation names the one file to update.

## Where each kind of thing lives (one place only)

| Thing | The one canonical place | Update by |
|---|---|---|
| Server assessment | `reports/servers/<ip>.md` | editing it; update its row in `reports/INDEX.md` |
| New individual finding | `findings/F-NN-slug.md` | editing it; mark superseded, never delete |
| Analysis for a topic | one file in `work/<folder>/` named for the topic | editing it |
| Report or plan for a topic | one file in `reports/<folder>/` named for the topic | editing it |
| Journal | the case journal under `notes/` | appending dated entries |
| Media of a source or command | `work/media/` (`web-*`, GIFs, SVGs; log in `captures.jsonl`, `media.log`) | reusing the existing file |
| Focus note | `focus.md` | editing it |

## Names

Name a file for its topic, not its state: `cl-unk-1211-attribution.md`, never `cl-unk-1211-attribution-final-v2.md`.
Do not put dates or "corrected" in names. Put "Revised through: <date>" and a short change note inside the file.

## When two files already overlap

Do not create a third. Pick the more complete or more recent one as canonical, merge missing facts into it, then put
`Superseded by <canonical path>` as the first line of the other (keep it; evidence and history are never deleted
without the operator's say). Tell the operator which file is canonical. Run
`python3 .shared/scripts/sudasec-existing <case-id> --audit` to list overlaps.

## Finishing

End every task with: the path you updated or created, and why no existing file fit if you created one.
If you find you made a duplicate, merge it back into the canonical file and mark the duplicate superseded in the same task.
