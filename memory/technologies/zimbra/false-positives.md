# Zimbra False Positives

Things that look like vulnerabilities but aren't.

## SMTP Relay Without EHLO

**What it looks like:** External `RCPT TO` returns `250 2.1.0 Ok` — suggests open relay  
**Reality:** The server accepts the recipient during the MAIL FROM state but denies relay during the actual delivery phase when EHLO context is present  
**Fix:** Always include `EHLO` in the SMTP conversation before testing relay behavior  
**Correct test:**
```
EHLO test.local
MAIL FROM:<attacker@external.com>
RCPT TO:<victim@internal.com>
```
**Expected result:** `554 5.7.1 <victim@internal.com>: Relay access denied`

## SOAP AUTH_FAILED for Invalid Users

**What it looks like:** Different error messages for valid vs invalid users could enable enumeration  
**Reality:** All attempts return identical `AUTH_FAILED` response regardless of user validity  
**Conclusion:** SOAP auth error enumeration does NOT work on Zimbra 8.8.15

## Calendar Freebusy "Busy" Status

**What it looks like:** Freebusy endpoint returns appointment data without auth — is this a vulnerability?  
**Reality:** Freebusy is designed to share availability. The vulnerability is that it returns APPOINTMENT-LEVEL data (IDs, specific time slots) rather than just abstract availability. The user enumeration (response size) is the higher-severity finding.  
**Correct reporting:** Report as information disclosure (CWE-200), not as an access control bypass.
