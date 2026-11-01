# Builder.io CMS integration — security patterns (public key + drafts)

Verified on Everand (www.everand.com, 2026-11-01): finding filed (hypothesis 103 / finding 33).

## The pattern to test on any Builder.io site
1. Find the public space key in page HTML: `apiKey=` in pixel tags, image `srcSet`/asset paths (`cdn.builder.io/api/v1/...?space=...`), `meta.lastPreviewUrl` JSON, RSC payloads. It is often INJECTED SERVER-SIDE — NOT in JS bundles; grep the HTML document itself.
2. Query the content API READ-ONLY:
   - `https://cdn.builder.io/api/v3/content/<model>?apiKey=<key>` — published only (control).
   - `&includeUnpublished=true` — returns DRAFTS unless the space enabled "Restrict Public API Key from Querying Unpublished Content".
   - `&query.published.$ne=published` — drafts + archived.
   - `https://cdn.builder.io/api/v1/models?apiKey=<key>` — manage tier; should 401 with a public key.
3. Discriminator: draft `previewUrl` paths 404 on the site itself → content genuinely unpublished (not "known public files" OOS).
4. Controls: bogus key → 401; no key → 401 (API validates keys).

## Framing notes
- Vendor documents public-key draft access as the DEFAULT — triage pushback risk ("by design"). Counter: the defect is the site's config (toggle off); remediation = one space setting; unpublished content is not linked anywhere.
- `builder.user.role.name=Admin` query params are CLIENT-SIDE preview cosmetics — server-side responses identical (token-multiset diff: only echoed query + A/B randomness). Don't report role spoofing without server-side diff.
- No write requests ever needed — disclosure is the finding; writes are program-prohibited data modification.
