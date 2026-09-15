# Zimbra Effective Techniques

What actually works against Zimbra 8.8.15_GA_4717.

## Calendar Freebusy User Enumeration

**Technique:** `GET /home/{user}@{domain}/cal?fmt=freebusy`  
**Auth required:** None  
**Evidence:** Response size differential between valid and invalid users. Valid users return substantially more data.  
**Severity:** Medium (5.3 CVSS 3.1) — CWE-200

### How to verify
1. Request freebusy for a known-valid user (e.g., `admin@council.gov.sd`)
2. Request freebusy for a random invalid user (e.g., `nonexistent123@council.gov.sd`)
3. Compare response sizes — valid users return significantly larger responses
4. Appointment IDs (e.g., `APPT1789423200000`) appear in valid user responses

### Impact
- Confirms user existence without authentication
- Appointment data (IDs, busy/free status) leaks without authentication

## Calendar Appointment Data Leak

**Technique:** Same endpoint as above, but focusing on appointment-level data  
**Auth required:** None  
**Evidence:** Appointment IDs with "Busy" status visible in freebusy response  
**Severity:** Low (3.7 CVSS 3.1) — CWE-200

### What leaks
- Appointment IDs (format: `APPT{unix_timestamp}000`)
- Busy/free status per time slot
- Calendar availability patterns

## SMTP VRFY User Enumeration

**Technique:** `VRFY username` on port 587 (submission)  
**Auth required:** None  
**Evidence:** Different response codes for valid vs invalid users  
**Severity:** Low (3.1 CVSS 3.1) — CWE-200

### Response patterns
- Valid user: `252 2.0.0 <user@council.gov.sd> ... cannot VRFY user` (or similar affirmative)
- Invalid user: `550 5.1.1 <user@council.gov.sd> ... User unknown`

### Caution
- Don't enumerate too fast — triggers defensive shutdown
- Space requests 5-10 seconds apart

## Build Timestamp Extraction

**Technique:** View page source of Zimbra login page, look for `?v=YYMMDDHHMMSS` in asset URLs  
**Auth required:** None  
**What it reveals:** Exact build date of the Zimbra instance

### Why it matters
- Admin console and main UI can have different build versions
- Different versions = partial patching = unpatched attack surface
- Compare build date against known patch release dates
