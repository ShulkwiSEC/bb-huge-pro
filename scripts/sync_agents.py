#!/usr/bin/env python3
import os
import glob
import re

# Define harness directories
HARNESSES = {
    "opencode": ".opencode/agents",
    "claude": ".claude/agents",
    "codex": ".codex/agents",
}

def ensure_dirs():
    for path in HARNESSES.values():
        os.makedirs(path, exist_ok=True)

def parse_agent_file(file_path):
    """Parses an agent file (.md or .toml) into a normalized dict."""
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    name = os.path.splitext(os.path.basename(file_path))[0]
    description = ""
    instructions = ""
    model = "gpt-5.6-terra"
    model_reasoning_effort = "medium"

    if file_path.endswith(".toml"):
        # Parse TOML
        n_match = re.search(r'^name\s*=\s*"([^"]+)"', content, re.MULTILINE)
        d_match = re.search(r'^description\s*=\s*"([^"]+)"', content, re.MULTILINE)
        m_match = re.search(r'^model\s*=\s*"([^"]+)"', content, re.MULTILINE)
        r_match = re.search(r'^model_reasoning_effort\s*=\s*"([^"]+)"', content, re.MULTILINE)
        
        if n_match: name = n_match.group(1)
        if d_match: description = d_match.group(1)
        if m_match: model = m_match.group(1)
        if r_match: model_reasoning_effort = r_match.group(1)

        # Extract developer_instructions (triple-quoted or standard quoted)
        dev_match = re.search(r'developer_instructions\s*=\s*"""(.*?)"""', content, re.DOTALL)
        if dev_match:
            instructions = dev_match.group(1).strip()
        else:
            dev_str = re.search(r'developer_instructions\s*=\s*"(.*)"\s*$', content, re.DOTALL)
            if dev_str:
                raw = dev_str.group(1)
                try:
                    instructions = bytes(raw, "utf-8").decode("unicode_escape")
                except Exception:
                    instructions = raw.replace("\\n", "\n").replace("\\t", "\t")
                instructions = re.sub(r"^---\n.*?\n---\n*", "", instructions, flags=re.DOTALL).strip()

    elif file_path.endswith(".md"):
        # Parse Frontmatter Markdown (OpenCode / Claude)
        fm_match = re.search(r"^---\n(.*?)\n---\n*(.*)", content, re.DOTALL)
        if fm_match:
            header, instructions = fm_match.group(1), fm_match.group(2).strip()
            n_match = re.search(r"^name:\s*(.+)$", header, re.MULTILINE)
            d_match = re.search(r"^description:\s*(.+)$", header, re.MULTILINE)
            if n_match: name = n_match.group(1).strip().strip('"\'')
            if d_match: description = d_match.group(1).strip().strip('"\'')
        else:
            instructions = content.strip()

    return {
        "name": name,
        "description": description or f"{name} agent",
        "instructions": instructions,
        "model": model,
        "model_reasoning_effort": model_reasoning_effort
    }

def format_opencode(data):
    return f"""---
name: {data['name']}
description: {data['description']}
mode: subagent
permission:
  "*": allow
memory: project
---

{data['instructions']}
"""

def format_claude(data):
    return f"""---
name: {data['name']}
description: {data['description']}
tools: "*"
memory: project
---

{data['instructions']}
"""

def format_codex(data):
    # Escape quotes inside description if needed
    safe_desc = data['description'].replace('"', '\\"')
    return f"""name = "{data['name']}"
description = "{safe_desc}"
model = "{data['model']}"
model_reasoning_effort = "{data['model_reasoning_effort']}"
developer_instructions = \"\"\"
{data['instructions']}
\"\"\"
"""

def main():
    ensure_dirs()

    # Step 1: Map existing agents across all harnesses
    # Structure: agents[agent_name] = { 'opencode': filepath, 'claude': filepath, 'codex': filepath }
    agents_map = {}

    for harness, path in HARNESSES.items():
        ext = "*.toml" if harness == "codex" else "*.md"
        for filepath in glob.glob(os.path.join(path, ext)):
            base_name = os.path.splitext(os.path.basename(filepath))[0]
            if base_name not in agents_map:
                agents_map[base_name] = {}
            agents_map[base_name][harness] = filepath

    print(f"Found {len(agents_map)} total unique agents across harnesses.\n")

    synced_count = 0

    # Step 2: For each agent, find a source harness and generate missing target files
    for base_name, found in agents_map.items():
        missing_harnesses = [h for h in HARNESSES.keys() if h not in found]
        if not missing_harnesses:
            continue

        # Choose best available source file (prefer opencode -> claude -> codex)
        source_harness = ("opencode" if "opencode" in found else 
                          ("claude" if "claude" in found else "codex"))
        source_file = found[source_harness]
        
        agent_data = parse_agent_file(source_file)

        for target in missing_harnesses:
            target_dir = HARNESSES[target]
            
            if target == "opencode":
                target_file = os.path.join(target_dir, f"{base_name}.md")
                content = format_opencode(agent_data)
            elif target == "claude":
                target_file = os.path.join(target_dir, f"{base_name}.md")
                content = format_claude(agent_data)
            elif target == "codex":
                target_file = os.path.join(target_dir, f"{base_name}.toml")
                content = format_codex(agent_data)

            with open(target_file, "w", encoding="utf-8") as f:
                f.write(content)

            print(f"[+] Created missing agent: {target_file} (Source: {source_harness})")
            synced_count += 1

    if synced_count == 0:
        print("All harnesses are already fully in sync!")
    else:
        print(f"\nSuccessfully created {synced_count} missing agent file(s).")

if __name__ == "__main__":
    main()
