# Hunt Engine — decision quality under real target noise

Use after scope/session initialization when the next action is not obvious, or when recon/testing is
producing noise instead of evidence.

## 1. Compress the target into a security model

Do not start from vulnerability names. Start from application behavior.

| Question | Output |
|---|---|
| Who can act? | anonymous, user, privileged role, service, tenant |
| What is valuable? | object, secret, money-like state, workflow state, code execution boundary |
| Where is trust assumed? | client/server, tenant, role, origin, parser, proxy/cache, webhook/fetcher |
| What changes state? | create/update/delete/invite/reset/approve/upload/import/mutate |
| What security invariant should hold? | ownership, authorization, integrity, confidentiality, freshness, isolation |

The result should fit on one screen. If it does not, choose one workflow and model that first.

## 2. Generate hypotheses from invariants

A hypothesis must identify a boundary and a discriminating experiment.

Good:
> A low-privilege member may be able to update a resource owned by another controlled account
> because the server appears to trust an object identifier without re-checking ownership.

Weak:
> Test IDOR everywhere.

Good:
> The import feature may allow server-side retrieval of an operator-controlled URL; if the server
> follows redirects across a trust boundary, callback evidence should differ from a client-side
> fetch.

Weak:
> Try SSRF payloads.

## 3. Rank by information gain

For each candidate, ask:

- If true, is the impact meaningful under this program?
- Can the attacker reach/control the relevant input?
- Is there an actual trust boundary or sensitive state?
- Do we already have a differential signal?
- Can a safe, low-request experiment distinguish vulnerable from secure behavior?
- Is the branch likely duplicated or already falsified in portal memory?

Choose the hypothesis with the best combination, not simply the scariest vulnerability class.

## 4. Design the minimal experiment

Every experiment has five slots:

```yaml
hypothesis: <falsifiable claim>
control: <known-good baseline>
variant: <one meaningful change>
expected_secure: <what a correct implementation should do>
discriminator: <observable result that separates explanations>
```

Change one meaningful variable at a time. A test that changes identity, object, method, headers,
body, and timing simultaneously cannot explain why the result changed.

## 5. Interpret results precisely

| Result | Meaning | Next move |
|---|---|---|
| Positive | discriminator matches vulnerable explanation | reproduce, minimize, prove impact |
| Negative | this exact claim/test was falsified | record reason, choose next hypothesis |
| Ambiguous | multiple explanations fit | one clarification test |
| Blocked | prerequisite unavailable | resolve/park; continue another branch |

Do not convert “negative” into “the class is safe,” or “interesting” into “confirmed.”

## 6. Promotion quality gate

Before promoting to a finding, answer yes to each:

- Is the target/action in scope and policy-compliant?
- Can another researcher reproduce it from the evidence?
- What security invariant is violated?
- What can the attacker do that they should not be able to do?
- Does the evidence show causality rather than correlation?
- Was impact demonstrated with minimal, controlled data/actions?
- Was existing work checked for duplicates or a prior stronger explanation?

If any answer is missing, remain at observation/hypothesis and write the missing proof as the next
action.
