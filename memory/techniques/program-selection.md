# Bug Bounty Program Selection Guide

Source: intel-opencode (MIT) — adapted for our workflow.
Why: Choosing the right program is the highest-leverage decision in bug bounty.

## Selection Criteria

### Tier 1: Must-Haves
- [ ] Clear scope (specific domains, apps, APIs — not vague)
- [ ] Documented response/triage SLAs
- [ ] Explicit safe-harbor language (disclose.io 4-element model)
- [ ] Paid bounties (not swag-only for critical findings)
- [ ] Responsive program team (check public resolution metrics)

### Tier 2: High-Value Indicators
- [ ] Recent asset additions (new scope = less tested)
- [ ] Low researcher count (less competition)
- [ ] Wide scope (more attack surface)
- [ ] No scanner bans (faster testing)
- [ ] VDP + BBP (safe harbor even if no payout)

### Tier 3: Red Flags
- [ ] No safe-harbor language
- [ ] Vague exclusions ("anything at our discretion")
- [ ] Swag-only rewards
- [ ] >90 day response SLA
- [ ] History of N/A on valid findings
- [ ] No public program page (hard to verify terms)

## Platform Comparison

| Platform | Strengths | Weaknesses |
|----------|-----------|------------|
| HackerOne | Largest, most programs, good triage | High competition, slow some programs |
| Bugcrowd | Good enterprise programs, VRT | VRT can be restrictive |
| Intigriti | European programs, monthly challenges | Smaller pool |
| YesWeHack | European/government, good SLAs | Less known |
| Immunefi | Web3/DeFi only, high bounties | Crypto-specific |
| HackenProof | Blockchain focus | Niche |
| bugbounty.sa | Saudi/MENA focus, bbsa CLI integration | Regional |

## Program Research Checklist

Before starting a program:
1. Read the FULL program policy (not just the scope page)
2. Check hacktivity for recent findings (what's been found?)
3. Check program's response time (public metrics or community reports)
4. Note the disclosure timeline (90 days standard, varies)
5. Identify the triage team's preferences (check program updates)
6. Test one low-risk finding first (calibrate response time)

## Expected Value Calculation

```
EV = (bounty × acceptance_probability) - (time_invested × hourly_cost)

Example:
- Bounty: $500 (medium)
- Acceptance rate: 40% (based on program history)
- Time to find: 8 hours
- Hourly cost: $50

EV = ($500 × 0.4) - (8 × $50) = $200 - $400 = -$200 (negative — skip)

Better program:
- Bounty: $2000 (high)
- Acceptance rate: 30%
- Time to find: 4 hours
- Hourly cost: $50

EV = ($2000 × 0.3) - (4 × $50) = $600 - $200 = $400 (positive — worth it)
```

## Scope Analysis

### High-Value Targets (Within Scope)
- Authentication/authorization endpoints
- Admin panels
- API endpoints (especially GraphQL, REST)
- File upload features
- Payment/checkout flows
- OAuth/SSO integration
- Password reset flows
- User profile/settings (IDOR candidate)
- Search functionality (injection candidate)

### Low-Value Targets (Usually Not Worth It)
- Static content pages
- Blog/news sections
- Documentation
- Status pages
- Marketing pages
- CDN-served assets

## Timing Strategy

- **New programs**: First 2 weeks = gold rush (less tested, fast triage)
- **Established programs**: Focus on new scope additions
- **End-of-year**: Some programs increase bounties for holiday season
- **Post-incident**: Companies sometimes add scope after breaches
