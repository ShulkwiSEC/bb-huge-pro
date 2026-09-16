# Immunefi Report Template

## Structure

```markdown
# [Bug Class] — [Protocol Name] — [Severity]

## Summary

[One paragraph with: root cause, affected function, economic impact, attack cost.
Include numbers where possible: "attacker can drain $X in Y transactions."]

## Vulnerability Details

**Contract:** `VulnerableContract.sol`
**Function:** `claimRedemption()`
**Bug Class:** Accounting State Desynchronization
**Severity:** Critical

### Root Cause

[Exact code snippet showing the vulnerable code with comments]

## Proof of Concept

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;
// Foundry PoC — run: forge test --match-test test_exploit -vvvv

contract ExploitTest is Test {
    // ... full working exploit
}
```

## Impact

[Quantified: "Attacker can drain X% of TVL = $Y at current rates.
Requires $Z gas. Attack is repeatable."]

## Recommended Fix

[Specific code change with before/after]
```

## Immunefi-Specific Notes

- **Tone:** PoC-first. The working exploit code IS the primary deliverable.
- **Severity:** Researcher-classified. Use Immunefi's own severity classification (Critical/High/Medium/Low/Insight).
- **Deliverable:** Foundry/Hardhat test that reproduces the exploit. Not just a description.
- **Economic impact:** Always quantify in USD. "Can drain $X" not "can drain funds."
- **Attachments:** Attach exploit code as .sol file. Include gas estimates.
- **Safe harbor:** Immunefi enforces it. Stay within scope. Never exploit mainnet.
