# Unbounce dangling-subdomain takeover — fingerprint + claim wall

# What works (verified on prueba.everand.com, Everand/Inspectiv, 2026-11-01)

## Fingerprint chain (all four together = high confidence, passive-only proof)
1. `dig CNAME <host>` → `<hash>.unbouncepages.com.` (page-hash hostname, not the generic custom-domain target)
2. HTTPS GET → Cloudflare `error code: 1001` (DNS points to Unbounce but no page recognizes the host)
3. TLS SNI handshake → `no peer certificate available` (page deleted ⇒ no cert issued anymore)
4. Direct GET of the CNAME target root → HTTP 404 body exactly `The requested URL was not found on this server.`

Any one alone is weak; the combination is causal (edge doesn't know host → cert gone → provider origin confirms freed page).

## Claim wall (as of 2026-11)
- Free trial ONLY publishes on a free `*.unbouncepages.com` subdomain.
- ALL three domain-connection paths (Connect a Domain / Manual / WordPress) hard-gate on a PAID plan: Starter $22/mo → Optimize $187/mo. Upgrade links contain `/subscription_plans/end_trial/<plan>_<year>_annual`.
- No credit card / phone needed to create + verify the trial account (mailtm temp email works; reCAPTCHA passed in CloakBrowser).
- ⇒ Bug bounty programs that mandate "working PoC" will block here; either budget ~$22 for a one-shot claim+cancel, or report fingerprint-only (most triage accepts the 4-chain as proof of claimability; impact wording = content spoofing on trusted host).

## Impact wording lessons (from validator adversarial pass)
- DO claim: attacker-controlled content on a trusted in-scope domain (phishing credibility, defacement).
- Do NOT claim without an extra primitive: cookie theft / session exfil. Unbounce-hosted pages give the attacker JS in-page only — HttpOnly cookies are not readable, and Unbounce does NOT forward raw request headers to page owners. No delivery channel ⇒ validator kills the pillar.
- OAuth-redirect-allowlist ATO via squatted host is a SEPARATE program-policy question (some programs explicitly OOS it, e.g. Everand).
- Zero historical references to the host in URL corpora = severity pressure (theoretical victim pool), not a kill.

## Cleanup
Remove the custom domain from the Unbounce account after capture; host returns to CF 1001 + TLS-fail dangling state (re-verify with one curl + dig).
