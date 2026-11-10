---
source: sec-88
source_url: https://github.com/h0tak88r/Sec-88
source_path: web-appsec/features-abuse/social-sharing.md
license: unknown (see source repo)
ingested_at: 2026-11-10
vuln_class: web-appsec
node_type: kb
---

# Social Sharing

*   [ ] Parameter Pollution

    1. Browse through your target. say https://target.com
    2. Find a article or blog present on target website which must have a link to share that blog on different social networks such as Facebook,Twitter etc.
    3. Let's say we got and article with url: `https://taget.com/how-to-hunt` then just appened it with payload `?&u=https://attacker.com/vaya&text=another_site:https://attacker.com/vaya` so our url will become `https://taget.com/how-to-hunt?&u=https://attacker.com/vaya&text=another_site:https://attacker.com/vaya`
    4. Now hit enter with the above url and just click on share with social media. Just observe the content if it is including our payload i.e. https://attacker.com Then it is vulnerable or else try next target.

    **Reference** https://hackerone.com/reports/105953

