# YesWeHack Report Template

## Structure

```markdown
# [Bug Class]: [One-line impact] in [Endpoint/Feature]

## Description

[Impact-first paragraph. Start with what an attacker can do, not how you found it.
Include: endpoint, method, parameter, data exposed, required privileges.]

## Steps to Reproduce

**Environment:**
- Attacker: [account details]
- Victim: [account details]
- Tested: [date]

**Reproduction steps:**

1. [Step]

2. Send the following request:

```
METHOD /endpoint HTTP/1.1
Host: target.com
Authorization: Bearer ATTACKER_TOKEN
```

3. Observe response:

```json
{"data": "victim private data"}
```

## Impact

[Quantified impact. What data, how many users, attacker capabilities.]

## Remediation

[1-2 sentence fix.]
```

## YesWeHack-Specific Notes

- **Tone:** Similar to Intigriti — impact-first, structured.
- **Severity:** Researcher-classified. YesWeHack uses CVSS 3.1.
- **Attachments:** PNG, GIF, MP4, PDF. Max 10 files, 25 MB each.
- **Safe harbor:** YesWeHack enforces it.
- **PoC:** Runnable script + real output preferred.
- **Language:** French or English accepted; English preferred for international triagers.
