# Asciinema Recording Workflow for PoC Demonstrations

## Quick Start

```bash
# 1. Start recording
asciinema rec /tmp/poc_<finding-id>.cast

# 2. Run your PoC script
python3 poc_<finding-id>_<slug>.py

# 3. Stop recording (Ctrl+D or type `exit`)

# 4. Convert to GIF (for platforms that don't support video)
agg /tmp/poc_<finding-id>.cast /tmp/poc_<finding-id>.gif --cols 120 --rows 40

# 5. For a static screenshot (Bugbounty.sa only — PNG/JPEG/PDF)
agg /tmp/poc_<finding-id>.cast /tmp/poc_screenshot.png --last-frame-only
```

## Platform Media Limits

| Platform     | Video       | GIF        | Image        | Max Size |
|-------------|-------------|------------|--------------|----------|
| HackerOne   | MP4/WebM    | Yes        | PNG/JPEG     | 10 MB    |
| Bugcrowd    | MP4/WebM    | Yes        | PNG/JPEG/GIF | 400 MB   |
| Intigriti   | MP4/WebM    | Yes        | PNG/JPEG     | 10 MB    |
| YesWeHack   | MP4/WebM    | Yes        | PNG/JPEG     | 10 MB    |
| Bugbounty.sa| No          | No*        | PNG/JPEG/PDF | 5 MB     |

*Bugbounty.sa only accepts PNG/JPEG/PDF attachments. Use `agg --last-frame-only`
for a static frame capture.

## Recommended Workflow

1. **Record first:** Run `asciinema rec` before executing the PoC. This captures
   the terminal session cleanly.
2. **Use descriptive filenames:** `poc_<finding-id>_<slug>.cast` so evidence is
   traceable.
3. **Convert for the target platform:**
   - H1/Bugcrowd/YWH/Intigriti: MP4 or GIF
   - Bugbounty.sa: PNG screenshot via `agg --last-frame-only`
4. **Attach alongside the report:** Place the media file in the program workspace
   at `programs/<workspace_slug>/findings/` next to the finding markdown.
5. **Reference in the report:** Include a screenshot/video reference in the PoC
   section: `[See attached GIF](poc_<id>.gif)` or describe what the video shows.

## Advanced Options

```bash
# Custom terminal size (match your actual terminal)
agg /tmp/poc.cast /tmp/poc.gif --cols 140 --rows 45

# Limit to specific time range (first 60 seconds only)
agg /tmp/poc.cast /tmp/poc.gif --max-duration 60

# Higher quality (larger file)
agg /tmp/poc.cast /tmp/poc.gif --scale 2

# Upload to asciinema.org for sharing (optional)
asciinema upload /tmp/poc.cast
```

## Integration with PoC Scripts

PoC scripts should print output designed for terminal recording:
- Use ANSI colors sparingly (they render fine in GIF but may look odd in screenshots)
- Print clear section headers (`=== Step 1: ...`)
- Include timestamps for time-based vulnerabilities
- Print the vulnerable condition result prominently
- End with a clear PASS/FAIL line

Example output format:
```
=== PoC: IDOR in /api/v1/users/{id} ===
[1] Authenticating as user A (attacker)...
    Token obtained: eyJhbGci...
[2] Requesting user B's profile (victim)...
    GET /api/v1/users/USER_B_ID HTTP/1.1
    Authorization: Bearer eyJhbGci...
[3] Response received (200 OK):
    {"id":"USER_B_ID","email":"victim@example.com","ssn":"123-45-6789"}
[4] VULNERABILITY CONFIRMED: Attacker accessed victim's PII (email + SSN)
RESULT: VULNERABLE
```
