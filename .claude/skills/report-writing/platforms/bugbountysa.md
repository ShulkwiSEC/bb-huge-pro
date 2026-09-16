# Bugbounty.sa Report Template

## Structure (via bbsa CLI)

Reports are submitted via the `bbsa` CLI, which converts Markdown to HTML for the platform's Quill rich-text editor. The editor supports: h3/h4, bold/underline/strike (no italic), code, one-level lists, quotes, links. No tables or embedded images. 5000-char limit per field.

**IMPORTANT:** Do NOT paste raw Markdown into the web editor — it renders `**asterisks**` literally. Always use `bbsa` CLI.

```markdown
## Summary

[Feature Context paragraph first — what the feature does, who uses it, data handled, auth state.]

[One paragraph: what the bug is, where it is, what an attacker can do.]

## Steps to Reproduce

1. [Step with exact HTTP request]
2. [Step with expected vs actual]
3. [Step showing impact]

## Impact

[Quantified, specific. What data, how many users, what can attacker do.]

## Severity Request

**Requested:** [Critical/High/Medium/Low]
**CVSS 3.1:** X.X — [vector string]

[1-2 sentences justifying the severity. Anchor in CVSS + business impact.]

## Remediation

[1-2 sentences max. Concrete fix.]
```

## Bugbounty.sa-Specific Notes

- **Format:** Markdown → HTML via bbsa CLI. NEVER paste raw Markdown.
- **Submission:** IRREVERSIBLE. No researcher edit/withdraw after submission.
- **Attachments:** PNG, JPEG, PDF only. Max 5 files.
- **PoC:** Mandatory. Runnable script + real output.
- **Severity:** Self-assessed. Include CVSS vector string to anchor triager.
- **Char limit:** 5000 per field. Be concise.
- **CLI command:** `bbsa reports push <draft_id> --agree`

### bbsa Draft Workflow

```bash
# 1. Create draft
bbsa reports draft --program <slug> --title "..." --summary "..." --poc "..." --impact "..."

# 2. Review locally
bbsa reports list --status draft

# 3. Submit (IRREVERSIBLE)
bbsa reports push <draft_id> --agree
```
