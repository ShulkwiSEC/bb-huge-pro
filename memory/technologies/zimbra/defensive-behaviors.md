# Zimbra Defensive Behaviors

How Zimbra instances respond to testing activity.

## Service Shutdown Pattern

**Trigger:** Multiple rapid probes to admin console (port 7071) or version disclosure testing  
**Behavior:** All ports close simultaneously (25, 443, 587, 993, 995, 7071)  
**Duration:** ~30 minutes before services recover  
**Recovery:** Services come back all at once, same configuration

### What this means
- The target has active IR/detection capability
- A single researcher probing triggers the same response as a real attack
- Defenders cannot distinguish between security testing and hostile activity
- When services come back, the attack surface is identical — nothing was patched during the shutdown

### Operational implication
- Don't panic when services go down — they'll come back
- Use downtime to analyze existing evidence and plan next steps
- After recovery, the same endpoints are available with the same vulnerabilities
- The shutdown is purely reactive, not proactive remediation

## Admin Console Closure

**Trigger:** Version disclosure probing on port 7071  
**Behavior:** Port 7071 specifically closed, other ports remain  
**Recovery:** Port reopens after broader shutdown cycle

### What this means
- Admin console is monitored separately from other services
- Version timestamp disclosure is treated as a security incident
- The admin console is the most sensitive surface — protect it last, detect it first

## Rate Limiting

**Trigger:** Rapid SMTP VRFY or authentication attempts  
**Behavior:** Connection drops or temporary IP block  
**Workaround:** Space requests 5-10 seconds apart, use VPN for stable IP

## Detection Signatures

Based on observed behavior, the target likely monitors:
- Port 7071 access (admin console)
- Rapid authentication attempts
- Version fingerprinting requests
- Unusual URL patterns (e.g., `/~user/`, `?autodrag=`)
