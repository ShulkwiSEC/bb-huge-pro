# PoC capture by vulnerability class

Worked examples of `.opencode/rules/reporting.md`'s two Reproduction-artifact
principles ("capture the impact, not just the trigger" and "minimum tooling
a triager can actually redo"), one per common vulnerability class. Each entry
names the automation to build and the exact thing the capture must show —
not the mechanism firing, the attacker's actual outcome. Use the entry
matching the finding's class as a starting point, not a rigid template; adapt
the specific endpoint/payload to the real target.

1. **Account takeover via password-reset flaw.** A standalone script that
   requests a password reset, extracts/calculates the token, executes the
   reset for the victim account, and outputs a success confirmation
   token/cookie — then (per `browser-poc`) load that session in a real
   browser and show the attacker inside the victim's account.
2. **IDOR on PII leakage.** A dual-session fetch script making one HTTP GET
   with Account A's auth token against Account B's resource identifier,
   printing only the response status and the leaked sensitive attributes.
3. **Arbitrary file read / path traversal (LFI).** A single `curl` execution
   line targeting the vulnerable parameter, fetching a non-destructive
   target (e.g. `/etc/hostname` or a static config header), displaying the
   returned file contents.
4. **Blind SSRF.** Script the trigger request using a public DNS/HTTP
   listener placeholder (e.g. `https://httpbin.org/anything` or an OAST
   domain), capturing and displaying the outbound header/IP footprint
   returned in the application response.
5. **CSRF on a sensitive action.** A self-submitting HTML artifact with an
   auto-executing script tag (`document.forms[0].submit()`) that completes
   the state change without a manual click.
6. **Stored XSS.** A headless browser script (`opencode-in-chrome`/
   `cloakbrowser`) that injects the benign payload (e.g. writing
   `document.domain` into a DOM element), navigates to the impacted page,
   and captures a screenshot of the execution state — per `browser-poc`.
7. **Reflected XSS.** A single, fully URL-encoded trigger link plus a
   headless script that opens it, waits for the DOM execution event, and
   prints the evaluated `location.href` context.
8. **Privilege escalation via mass assignment.** A script submitting the
   modified JSON body with elevated parameters (e.g. `"is_admin": true`),
   immediately followed by an authenticated query to the profile/`me`
   endpoint showing the updated permission array.
9. **Missing rate limiting on a sensitive endpoint.** A lightweight loop
   sending ~15 sequential requests in a couple of seconds, displaying a
   timestamped log of `200 OK` statuses proving the absence of throttling.
10. **CORS misconfiguration (arbitrary origin trusted).** A client-side fetch
    script sending an arbitrary `Origin` header, capturing and printing both
    `Access-Control-Allow-Origin` and `Access-Control-Allow-Credentials: true`.
11. **GraphQL introspection exposure.** A single POST script executing a
    `__schema` query, printing/saving the JSON response proving introspection
    is enabled.
12. **OAuth state-parameter omission (pre-auth CSRF).** A browser-automation
    script that starts the authorization flow, captures the redirect URL
    without a `state` parameter, and replays it in a second session.
13. **BOLA on deletion.** Create a resource on Account B, execute an
    authenticated DELETE from Account A, then a final GET on Account B
    confirming `404 Not Found`.
14. **Server-side template injection.** An API/form payload with a
    non-destructive math expression (e.g. `{{7*7}}`), printing the rendered
    `49` directly from the response.
15. **XXE.** A script sending an inline XML entity payload referencing a
    static safe target, printing the parsed entity value from the response.
16. **Unauthenticated admin/internal API endpoint.** An unauthenticated
    `curl` command targeting the endpoint, with output filtered to the
    sensitive summary metrics/records it returns.
17. **JWT `alg: none` / weak-signature bypass.** A script generating a
    modified unsigned token (`"alg": "none"`), calling the API with it, and
    printing the resulting `200 OK` body.
18. **Arbitrary file upload.** A multipart POST uploading a benign payload
    with an alternate extension or traversal sequence, followed by an
    automated GET verifying the file is accessible.
19. **Open redirect.** An automated HEAD/GET to the vulnerable endpoint,
    filtering response headers to show the `302` status and the reflected
    external `Location:` header.
20. **Business logic: negative-quantity purchase.** A cart checkout payload
    with negative integers, followed immediately by a balance query showing
    the credited total.
21. **Session not invalidated after password change/logout.** Capture
    Session Token A, execute the reset/logout call, then replay Token A
    showing continued `200 OK` access.
22. **IDOR on file downloads.** A script iterating a few consecutive document
    IDs, saving headers and content-length proving cross-tenant retrieval.
23. **Race condition (e.g. coupon double-spend).** A multi-threaded script
    (Python `asyncio`/`concurrent.futures`) sending concurrent requests,
    logging the multiple successful responses.
24. **Missing function-level access control.** A GET/POST using a standard
    user's token against an admin-only route, capturing the authorized
    success response.
25. **HTTP request smuggling (CL.TE/TE.CL).** A raw-socket or formatted
    script sending the crafted dual Content-Length/Transfer-Encoding
    payload, showing the timing or response differential it produces.
26. **Subdomain takeover.** A DNS query (`dig CNAME target.com`) showing the
    dangling CNAME, paired with an HTTP fetch showing the cloud provider's
    unclaimed-page indicator.
27. **Predictable token generation.** A script deriving the token from its
    generation logic (e.g. server timing), then an API call proving the
    derived token is valid.
28. **Secrets hardcoded in client-side JS.** One `curl` + `grep`/`ripgrep`
    command fetching the remote bundle and extracting the secret pattern.
29. **Verbose error disclosure.** A malformed-input request, capturing and
    formatting the `500` response body containing the stack trace/internal
    path it leaks.
30. **Unauthenticated WebSocket action.** A short script (e.g. Python
    `websocket-client`) connecting without cookies/headers, sending a
    command message, and printing the returned socket response.
