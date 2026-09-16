# Pre-Submit Checklist

Run this checklist before finalizing ANY report on ANY platform. Every unchecked item is a potential rejection.

```
[ ] Title follows formula: [Class] in [endpoint] allows [actor] to [impact]
[ ] Feature Context paragraph is the first paragraph of the report
[ ] First sentence states exact impact in plain English
[ ] Steps to Reproduce has exact HTTP request (copy-paste ready)
[ ] Response showing the bug is included (screenshot or JSON body)
[ ] Two test accounts used — not just one account testing itself
[ ] CVSS score calculated and included
[ ] Recommended fix is 1-2 sentences (not a lecture)
[ ] No typos in endpoint paths or parameter names
[ ] Report is < 600 words — triagers skim long reports
[ ] Severity claimed matches impact described — don't overclaim
[ ] Never used "could potentially" or "may allow"
[ ] PoC is reproducible by triager from a fresh state
[ ] Runnable PoC script attached (poc_<id>_<slug>.py or .sh, you executed it,
    run command + real output in report — .http alone NEVER counts)
[ ] Searched hacktivity for duplicates before writing
```

---

## SEVERITY SELF-ASSESSMENT

Each YES raises severity:

```
1. Exposes PII / health / financial data of other users?        → +1 severity
2. Allows account takeover or privilege escalation?             → +2 severity
3. Requires ZERO user interaction from victim?                  → +1 severity
4. Affects ALL users (not specific condition)?                  → +1 severity
5. Remotely exploitable with no internal network access?        → baseline for High+
```

---

## THE SINGLE BIGGEST MISTAKE

Claiming an attack works "in theory" or "could be chained to [bigger impact]" without demonstrating it.

Two valid paths:
1. **Show concrete impact end-to-end.** Capture the chain on a test account. Paste the full request/response sequence.
2. **Downgrade the severity claim** to match what you actually demonstrated. "IDOR on /api/users/{uid} reading email + role" is real; "IDOR chained to potential admin takeover" is not until you demonstrate the takeover.

Pick one. Never split the difference with "could potentially."
