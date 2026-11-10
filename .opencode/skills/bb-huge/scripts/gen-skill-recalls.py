#!/usr/bin/env python3
"""
gen-skill-recalls.py
Reads all SKILL.md files under .opencode/skills/, clusters them by
bb-huge vuln/task class using keyword matching, and writes
.bb-huge-skills-recalls.md at the workspace root.

Run: python3 .opencode/skills/bb-huge/scripts/gen-skill-recalls.py
     (from the workspace root /data/Work/bb-huge)
"""

import os, re, yaml, sys
from collections import defaultdict

SKILLS_DIR  = '.opencode/skills'
OUTPUT_FILE = '.bb-huge-skills-recalls.md'

# ---------------------------------------------------------------------------
# Class taxonomy: class_key → (display_label, weight-keywords in name/desc)
# Skills are assigned to ALL matching classes; ranked by match count.
# ---------------------------------------------------------------------------
CLASSES = {
    'recon': (
        'Recon & Surface Mapping',
        ['recon', 'reconnaissance', 'surface', 'discovery', 'osint', 'shodan',
         'subdomain', 'asset', 'enumerat', 'scan', 'footprint', 'program-intel',
         'scope', 'attack-surface', 'web2-recon', 'param-fuzz', 'entry-point'],
    ),
    'checklists': (
        'Checklists & Coverage Matrices',
        ['sec-88', 'feature abuse', 'industry checklist', 'bug class coverage',
         'test matrix', 'coverage matrix', 'pre-hunt plan', 'bug-bounty-checklist'],
    ),
    'auth': (
        'Authentication & Session',
        ['auth', 'session', 'jwt', 'mfa', 'otp', 'login', 'password', 'token',
         'credential', 'cookie', 'sso', 'saml', 'broken-auth', 'account-takeover',
         'ato', 'reset', 'bypass-auth', 'authbypass', 'oauth', 'openid',
         'hunt-session', 'hunt-forgot'],
    ),
    'authz': (
        'Authorization & Access Control (IDOR/BOLA/BFLA)',
        ['idor', 'bola', 'bfla', 'access-control', 'authorization', 'privilege',
         'broken-object', 'broken-function', 'tenant', 'rbac', 'acl',
         '401-403', 'forced-browse', 'horizontal', 'vertical'],
    ),
    'xss': (
        'XSS & Browser Execution',
        ['xss', 'cross-site-scripting', 'dom-based', 'reflected', 'stored',
         'csp', 'html-injection', 'dangling-markup', 'clickjacking',
         'browser-exploit', 'prototype-pollution', 'browser-poc'],
    ),
    'sqli': (
        'SQL & NoSQL Injection',
        ['sql', 'sqli', 'sqlmap', 'nosql', 'database', 'blind-sql',
         'time-based', 'union-select'],
    ),
    'ssrf': (
        'SSRF',
        ['ssrf', 'server-side-request', 'url-fetch', 'dns-rebind'],
    ),
    'ssti': (
        'Template Injection (SSTI / CSTI)',
        ['ssti', 'template-injection', 'server-side-template', 'expression-language',
         'el-injection', 'jinja', 'twig', 'freemarker'],
    ),
    'xxe': (
        'XXE & XML',
        ['xxe', 'xml-external', 'xslt', 'xml'],
    ),
    'cmdi': (
        'Command & Code Injection',
        ['cmdi', 'command-injection', 'rce', 'remote-code', 'code-exec',
         'os-command', 'shell-inject', 'arbitrary-write'],
    ),
    'csrf_cors': (
        'CSRF & CORS',
        ['csrf', 'cors', 'cross-origin', 'clickjacking', 'ui-redress'],
    ),
    'file_upload': (
        'File Upload & Path Traversal',
        ['file-upload', 'upload', 'traversal', 'path-traversal', 'lfi',
         'directory-traversal', 'file-read', 'file-access'],
    ),
    'smuggling_cache': (
        'Request Smuggling & Cache Poisoning',
        ['smuggling', 'request-smuggl', 'cache', 'web-cache', 'cache-deception',
         'http-desync', 'cache-poison'],
    ),
    'api': (
        'API Security & GraphQL',
        ['api', 'graphql', 'rest', 'openapi', 'swagger', 'mass-assign',
         'bola', 'rate-limit', 'api-fuzz', 'api-recon', 'api-shape',
         'api-auth', 'route-to-openapi'],
    ),
    'business_logic': (
        'Business Logic',
        ['business-logic', 'payment', 'price', 'coupon', 'race', 'workflow',
         'quota', 'limit', 'logic-flaw', 'business-vuln'],
    ),
    'race': (
        'Race Conditions',
        ['race-condition', 'race', 'toctou', 'time-of-check', 'concurren'],
    ),
    'crypto': (
        'Cryptography Weaknesses',
        ['crypto', 'cryptograph', 'hash', 'rsa', 'aes', 'symmetric', 'lattice',
         'cipher', 'wycheproof', 'constant-time'],
    ),
    'oauth': (
        'OAuth / OIDC / SSO',
        ['oauth', 'oidc', 'openid', 'sso', 'saml', 'jwt-oauth', 'oauth-flow',
         'oauth-oidc'],
    ),
    'mobile': (
        'Mobile (Android / iOS)',
        ['mobile', 'android', 'ios', 'ssl-pinning', 'masvs', 'apk',
         'ios-pentest', 'android-pentest', 'offensive-mobile', 'mobile-threat'],
    ),
    'cloud': (
        'Cloud & Container Escape',
        ['aws', 'cloud', 'kubernetes', 'k8s', 'container', 'docker',
         'iam', 'gcp', 'azure', 'serverless', 'lambda'],
    ),
    'ad': (
        'Active Directory & Windows',
        ['active-directory', 'kerberos', 'ntlm', 'windows', 'ldap',
         'ad-attack', 'lateral-move', 'privilege-escal', 'acl-abuse',
         'ntlm-relay', 'coercion'],
    ),
    'linux': (
        'Linux Privilege Escalation & Post-Exploit',
        ['linux', 'privesc', 'privilege-escal', 'lateral', 'shell-script',
         'kernel-vuln', 'kernel-exploit'],
    ),
    'binary': (
        'Binary Exploitation & Reverse Engineering',
        ['binary', 'pwn', 'heap', 'rop', 'stack-overflow', 'format-string',
         'shellcode', 'exploit-dev', 'reverse-engineer', 'ctf-pwn',
         'ctf-reverse', 'vm-bytecode', 'symbolic'],
    ),
    'web3': (
        'Web3 & Smart Contracts',
        ['web3', 'smart-contract', 'solidity', 'defi', 'blockchain',
         'reentrancy', 'contract-mining'],
    ),
    'fuzzing': (
        'Fuzzing',
        ['fuzz', 'fuzzing', 'afl', 'libfuzzer', 'atheris', 'cargo-fuzz',
         'libafl', 'ruzzy', 'coverage', 'sanitizer', 'ossfuzz'],
    ),
    'recon_tools': (
        'Recon Tooling (Burp / Nuclei / httpx)',
        ['burp', 'nuclei', 'httpx', 'ffuf', 'subfinder', 'nmap',
         'scanning-tool', 'red-team-tool', 'pentest-command', 'script-lib',
         'tool-arsenal'],
    ),
    'report_evidence': (
        'Evidence, PoC & Reporting',
        ['report', 'evidence', 'poc', 'asciinema', 'write-report',
         'severity', 'submit', 'report-writing', 'chain', 'validate',
         'vulnerability-triage', 'triage'],
    ),
    'portal': (
        'bb-huge Portal & Workflow Core',
        ['bb-huge', 'bb-cli', 'bb-methodology', 'brain', 'progress',
         'portal', 'mcp-tool', 'workspace', 'hunt', 'learn', 'remember'],
    ),
}

# ---------------------------------------------------------------------------

def score_skill(name, desc, tags, classes_kw):
    """Return (class_key, score) pairs for all matching classes, sorted desc."""
    text = (name + ' ' + desc + ' ' + ' '.join(str(t) for t in tags)).lower()
    hits = []
    for cls_key, (_, kws) in classes_kw.items():
        score = sum(1 for kw in kws if kw in text)
        if score:
            hits.append((cls_key, score))
    return sorted(hits, key=lambda x: -x[1])


def _extract_technique_bullets(body):
    """Return up to 4 condensed technique lines from a skill body."""
    # Prefer sections that signal actionable content
    priority_headers = re.compile(
        r'^#{1,3}\s*(payload|technique|exploit|attack|bypass|methodology|playbook|key\s)',
        re.IGNORECASE | re.MULTILINE,
    )
    # Find best section
    sections = list(re.finditer(r'^#{1,4}\s+\S', body, re.MULTILINE))
    best_start = None
    for m in sections:
        if priority_headers.match(body[m.start():m.start()+60]):
            best_start = m.start()
            break
    if best_start is None and sections:
        # fall back to second section (skip title)
        best_start = sections[1].start() if len(sections) > 1 else sections[0].start()

    chunk = body[best_start:best_start + 1200] if best_start is not None else body[:1200]

    bullets = []
    for line in chunk.splitlines():
        line = line.strip()
        # collect bullet points and inline code lines
        if re.match(r'^[-*]\s+\S', line) or re.match(r'^`', line):
            clean = re.sub(r'\s+', ' ', line)
            clean = (clean[:117] + '…') if len(clean) > 120 else clean
            if clean not in bullets:
                bullets.append(clean)
        if len(bullets) >= 4:
            break
    return bullets


def parse_skills(skills_dir):
    skills = []
    for skill_name in sorted(os.listdir(skills_dir)):
        skill_path = os.path.join(skills_dir, skill_name, 'SKILL.md')
        if not os.path.isfile(skill_path):
            continue
        with open(skill_path) as f:
            content = f.read()
        m = re.match(r'^---\s*\n(.*?)\n---\s*\n', content, re.DOTALL)
        fm = {}
        body = content
        if m:
            try:
                fm = yaml.safe_load(m.group(1)) or {}
            except Exception:
                pass
            body = content[m.end():]
        skills.append({
            'name': skill_name,
            'description': str(fm.get('description', ''))[:200],
            'tags': fm.get('tags', []) or [],
            'domain': str(fm.get('domain', '')),
            'bullets': _extract_technique_bullets(body),
        })
    return skills


def build_recalls(skills):
    # class_key → [(score, name, description, bullets), ...]
    buckets = defaultdict(list)
    for s in skills:
        hits = score_skill(s['name'], s['description'], s['tags'], CLASSES)
        for cls_key, score in hits[:3]:
            buckets[cls_key].append((score, s['name'], s['description'], s['bullets']))

    for cls_key in buckets:
        seen = set()
        ranked = []
        for score, name, desc, bullets in sorted(buckets[cls_key], reverse=True):
            if name not in seen:
                seen.add(name)
                ranked.append((score, name, desc, bullets))
        buckets[cls_key] = ranked[:10]
    return buckets


def render_recalls(buckets):
    lines = [
        '---',
        'name: bb-huge-skills-recalls',
        'description: Skill routing map for bb-huge. Maps every vuln/task class to ranked skills with inline technique summaries. Reading this file gives immediate technique knowledge. Updated by bb-skill-master.',
        'version: auto',
        '---',
        '',
        '# bb-huge Skills Recalls',
        '',
        '> **Mandatory at session start.** Find your class below.',
        '> The inline technique notes give you immediate working knowledge.',
        '> For full payloads and methodology: `Read: .opencode/skills/<name>/SKILL.md` on the top-3 skills.',
        '> bb-skill-master updates this file after each session.',
        '',
    ]

    for cls_key, (label, _) in CLASSES.items():
        bucket = buckets.get(cls_key, [])
        if not bucket:
            continue
        lines.append(f'## {label}')
        lines.append('')
        lines.append('| # | Skill | Description |')
        lines.append('|---|---|---|')
        for i, (score, name, desc, _) in enumerate(bucket, 1):
            short_desc = (desc[:90] + '…') if len(desc) > 90 else desc
            short_desc = short_desc.replace('|', '/')
            lines.append(f'| {i} | `{name}` | {short_desc} |')
        lines.append('')

        # Inline technique notes for top-3 skills only
        lines.append('**Technique notes (top-3):**')
        for i, (score, name, desc, bullets) in enumerate(bucket[:3], 1):
            if bullets:
                lines.append(f'`{name}`:')
                for b in bullets[:3]:
                    lines.append(f'  {b}')
        lines.append('')

    lines.append('---')
    lines.append('')
    lines.append('Re-generate: `python3 .opencode/skills/bb-huge/scripts/gen-skill-recalls.py`')

    return '\n'.join(lines)


if __name__ == '__main__':
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    # root is .opencode/skills/bb-huge/../.. = workspace root
    # Actually script is at .opencode/skills/bb-huge/scripts/gen-skill-recalls.py
    # So root = workspace root when run from workspace root
    skills_dir_abs = os.path.join(os.getcwd(), SKILLS_DIR)
    output_abs = os.path.join(os.getcwd(), OUTPUT_FILE)

    if not os.path.isdir(skills_dir_abs):
        print(f'ERROR: skills dir not found: {skills_dir_abs}', file=sys.stderr)
        sys.exit(1)

    print(f'Scanning {skills_dir_abs} …')
    skills = parse_skills(skills_dir_abs)
    print(f'  Parsed {len(skills)} skills')

    buckets = build_recalls(skills)
    total_entries = sum(len(v) for v in buckets.values())
    print(f'  Clustered into {len(buckets)} classes, {total_entries} total entries')

    output = render_recalls(buckets)
    with open(output_abs, 'w') as f:
        f.write(output)
    print(f'  Written: {output_abs}')
    print('Done.')
