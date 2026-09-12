# Comment Checker — AI-Slop Detection

Rejects low-quality, AI-generated patterns in code and reports.
Fires after every file write or code generation.

## Blocked Patterns (never write these)

### Code Comments
```python
# BAD: redundant explanation
x = 5  # set x to 5

# BAD: obvious comment
import os  # import os module

# BAD: TODO without action
# TODO: fix this later

# GOOD: only comment the WHY, not the WHAT
x = RETRY_LIMIT - 1  # first attempt is index 0
```

### Report Language
```
BAD:  "This vulnerability could potentially allow..."
BAD:  "It is worth noting that..."
BAD:  "In order to..."
BAD:  "It should be noted that..."
BAD:  "The aforementioned..."
BAD:  "This is a security concern because..."
GOOD: [state the impact directly]
```

### Code Patterns
```python
# BAD: over-abstraction
class AbstractFactoryFactory:
    def create_creator(self, creator_type):
        ...

# BAD: unnecessary wrapper
def do_thing():
    return thing()

# BAD: defensive programming theater
try:
    result = something()
except Exception:
    pass  # silently swallow

# GOOD: direct code
result = something()
```

## Hook Behavior

When a blocked pattern is detected in generated code:
1. Flag the specific line/pattern
2. Output `[AI_SLOP_DETECTED]: <pattern> — rewrite without the slop`
3. The agent must rewrite the line before proceeding

When a blocked pattern is detected in a report:
1. Flag the phrase
2. Replace with direct language
3. Continue — do not block the report for language issues

## Exceptions

These are NOT slop:
- `# noqa` / `# type: ignore` — legitimate suppressions
- `# ponytail:` comments — deliberate simplification markers
- `# HACK:` / `# WORKAROUND:` — documented technical debt
- Docstrings that describe parameters and return values
- Comments explaining non-obvious business logic
