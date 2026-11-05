#!/usr/bin/env python3
"""
gen-skill-recalls.py
Reads all SKILL.md files under .opencode/skills/, clusters them by
bb-huge vuln/task class using keyword matching, and writes
.opencode/skills/bb-huge/references/skills-recalls.md.

Run: python3 .opencode/skills/bb-huge/scripts/gen-skill-recalls.py
     (from the workspace root /data/Work/bb-huge)
"""

import os, re, yaml, sys
from collections import defaultdict

SKILLS_DIR  = '.opencode/skills'
OUTPUT_FILE = '.opencode/skills/bb-huge/references/skills-recalls.md'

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


def parse_skills(skills_dir):
    skills = []
    for skill_name in sorted(os.listdir(skills_dir)):
        skill_path = os.path.join(skills_dir, skill_name, 'SKILL.md')
        if not os.path.isfile(skill_path):
            continue
        with open(skill_path) as f:
            content = f.read()
        m = re.match(r'^---\s*\n(.*?)\n---', content, re.DOTALL)
        fm = {}
        if m:
            try:
                fm = yaml.safe_load(m.group(1)) or {}
            except Exception:
                pass
        skills.append({
            'name': skill_name,
            'description': str(fm.get('description', ''))[:200],
            'tags': fm.get('tags', []) or [],
            'domain': str(fm.get('domain', '')),
        })
    return skills


def build_recalls(skills):
    # class_key → [(score, name, description), ...]
    buckets = defaultdict(list)
    for s in skills:
        hits = score_skill(s['name'], s['description'], s['tags'], CLASSES)
        for cls_key, score in hits[:3]:  # assign to top-3 matching classes
            buckets[cls_key].append((score, s['name'], s['description']))

    # sort each bucket by score desc, deduplicate, cap at 10
    for cls_key in buckets:
        seen = set()
        ranked = []
        for score, name, desc in sorted(buckets[cls_key], reverse=True):
            if name not in seen:
                seen.add(name)
                ranked.append((score, name, desc))
        buckets[cls_key] = ranked[:10]
    return buckets


def render_recalls(buckets):
    lines = [
        '---',
        'name: bb-huge-skills-recalls',
        'description: >-',
        '  Skill routing map for bb-huge. Maps every vuln/task class to the ranked',
        '  skills that cover it. Load this alongside bb-huge to know which deep skills',
        '  to load for the current situation. Updated by bb-skill-master after sessions.',
        'version: auto',
        '---',
        '',
        '# bb-huge Skills Recalls',
        '',
        '> **How to use:** Identify your current task class below.',
        '> Load the listed skills with `"""Load skill \`<name>\`"""` at the start of your work.',
        '> Load all listed for broad coverage; load top-2 for speed.',
        '> bb-skill-master updates this file after each session.',
        '',
    ]

    for cls_key, (label, _) in CLASSES.items():
        bucket = buckets.get(cls_key, [])
        if not bucket:
            continue
        lines.append(f'## {label}')
        lines.append('')
        lines.append('| Priority | Skill | Description |')
        lines.append('|---|---|---|')
        for i, (score, name, desc) in enumerate(bucket, 1):
            short_desc = (desc[:90] + '…') if len(desc) > 90 else desc
            short_desc = short_desc.replace('|', '/')
            lines.append(f'| {i} | `{name}` | {short_desc} |')
        lines.append('')

    lines.append('---')
    lines.append('')
    lines.append('## How bb-skill-master maintains this file')
    lines.append('')
    lines.append('After each session, `bb-skill-master`:')
    lines.append('1. Reviews which skills were loaded vs. actually consulted')
    lines.append('2. Promotes effective skills (move up in priority)')
    lines.append('3. Demotes skills that were loaded but never used')
    lines.append('4. Adds new skills that were created mid-session')
    lines.append('5. Re-runs the indexer when new skills are added to `.opencode/skills/`')
    lines.append('')
    lines.append('Re-generate from scratch: `python3 .opencode/skills/bb-huge/scripts/gen-skill-recalls.py`')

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
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)
    with open(output_abs, 'w') as f:
        f.write(output)
    print(f'  Written: {output_abs}')
    print('Done.')
