"""Build a small task context from current work and explicitly retrieved sources."""

import re
from pathlib import Path


WORD_RE = re.compile(r"[\w]+|[^\w\s]", re.UNICODE)
STOP_WORDS = {"the", "and", "for", "are", "was", "were", "with", "from", "this", "that", "when", "what", "where", "which", "into", "only", "have", "has", "not", "all", "but", "then"}


def token_estimate(text: str) -> int:
    """Conservative, provider-neutral estimate; not a model tokenizer."""
    return len(WORD_RE.findall(text))


def _terms(text: str) -> set[str]:
    terms = set()
    for word in re.findall(r"[\w-]+", text):
        parts = [word.casefold(), *re.split(r"_+", word.casefold())]
        terms.update(part for part in parts if len(part) > 2 and part not in STOP_WORDS)
    return terms


def _chunks(label: str, content: str, query: set[str]) -> list[tuple[float, str]]:
    results = []
    for raw in re.split(r"\n\s*\n", content):
        block = raw.strip()
        if not block:
            continue
        terms = _terms(block)
        overlap = terms & query
        if len(overlap) >= min(2, len(query)):
            score = len(overlap) / (len(query) + len(terms))
            results.append((score, f"### {label}\n{block}"))
    return results


def assemble_context(root: Path, task: str, sources: list[tuple[str, Path]], token_budget: int,
                     recall: list[tuple[str, str]] | None = None) -> str:
    """Assemble task, complete compact work state, and highest-relevance source blocks.

    `recall` holds pre-retrieved (label, text) excerpts; they are ranked, deduplicated
    and budgeted exactly like the source files, so they can win or lose on relevance.
    """
    task = task.strip()
    if not task:
        raise ValueError("task must describe the exact objective or next action")
    if token_budget < 1:
        raise ValueError("token budget must be positive")

    state_path = root / "PROGRESS.md"
    if not state_path.is_file():
        raise FileNotFoundError(f"missing {state_path}; create the Current Work State first")
    state = state_path.read_text(encoding="utf-8").strip()
    base = f"# Task\n{task}\n\n{state}\n"
    base_tokens = token_estimate(base)
    if base_tokens > token_budget:
        raise ValueError(
            f"Current Work State and task need about {base_tokens} tokens, exceeding budget {token_budget}; "
            "shorten the state or raise the task budget"
        )

    query = _terms(task)
    if not query:
        raise ValueError("task must include enough specific terms to retrieve relevant context")
    ranked: list[tuple[float, str]] = []
    seen: dict[str, int] = {}
    blocks = [(label, path.read_text(encoding="utf-8")) for label, path in sources]
    blocks.extend(recall or ())
    for label, content in blocks:
        for score, block in _chunks(label, content, query):
            header, _, body = block.partition("\n")
            canonical = re.sub(r"\s+", " ", body).casefold()
            if canonical in seen:
                index = seen[canonical]
                previous_score, previous_block = ranked[index]
                previous_header, _, previous_body = previous_block.partition("\n")
                labels = previous_header.removeprefix("### ").split(" | ")
                new_label = header.removeprefix("### ")
                if new_label not in labels:
                    labels.append(new_label)
                ranked[index] = (max(previous_score, score), f"### {' | '.join(labels)}\n{previous_body}")
            else:
                seen[canonical] = len(ranked)
                ranked.append((score, block))

    ranked.sort(key=lambda item: item[0], reverse=True)
    included = [base]
    used = base_tokens
    for _, block in ranked:
        addition = "\n" + block + "\n"
        cost = token_estimate(addition)
        if used + cost <= token_budget:
            included.append(addition)
            used += cost
            continue

        header, _, paragraph = block.partition("\n")
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", paragraph)
                     if part.strip()]
        sentences = [
            (len(_terms(sentence) & query) / max(len(_terms(sentence)), 1), sentence)
            for sentence in sentences if _terms(sentence) & query
        ]
        sentences.sort(key=lambda item: item[0], reverse=True)
        selected: list[str] = []
        for _, sentence in sentences:
            excerpt = f"{header} (excerpt)\n" + "\n".join(selected + [sentence])
            if used + token_estimate("\n" + excerpt + "\n") <= token_budget:
                selected.append(sentence)
        if selected:
            excerpt = f"{header} (excerpt)\n" + "\n".join(selected)
            included.append("\n" + excerpt + "\n")
            used += token_estimate("\n" + excerpt + "\n")

    return "\n".join(included).rstrip() + f"\n\n[Context budget: ~{used}/{token_budget} tokens]\n"
