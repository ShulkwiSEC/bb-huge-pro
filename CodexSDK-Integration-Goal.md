# Goal

Add first-class `codex-sdk` and `opencode-sdk` integrations to this project.

I expect both the Codex SDK and OpenCode SDK implementations to be exceptionally strong, production-grade, deeply integrated, and ideally better engineered than the existing provider integrations.

Treat this as a genuine engineering competition among the Codex, OpenCode, and Claude implementations.

Do your absolute best to demonstrate superior:

* Architecture
* Reliability
* Developer experience
* Observability
* Maintainability
* Extensibility
* Performance
* Context efficiency
* Token efficiency
* Session management
* Tool execution
* Operational quality
* Testability
* Configuration design
* LLMOps discipline

Neither Codex nor OpenCode should be implemented as a superficial adapter, compatibility shim, or thin wrapper merely to claim provider support.

Both integrations should receive serious architectural consideration.

Take advantage of provider-native SDK capabilities whenever they materially improve the system.

The target architecture should resemble:

```text
excellent shared infrastructure
        +
first-class Codex SDK integration
        +
first-class OpenCode SDK integration
        +
strong Claude integration
        =
a production-grade multi-provider agent platform
```

Codex and OpenCode should share infrastructure where appropriate, but do not force them into identical implementations if their:

* SDK architecture
* Session model
* Context model
* Streaming semantics
* Tool system
* Cancellation behavior
* Configuration model
* Usage reporting
* Native capabilities
* Error model
* Lifecycle behavior

are materially different.

Study each SDK independently.

Understand what each provider does particularly well.

Preserve useful provider-native capabilities rather than hiding them behind a lowest-common-denominator abstraction.

However, integrity and good engineering practice are mandatory.

---

## Engineering Freedom

You have broad authority to improve the repository wherever doing so materially improves the architecture or long-term quality of the system.

You MAY:

* Build and improve the Codex harness.
* Build and improve the OpenCode harness.
* Improve the Claude harness.
* Improve the global/shared harness.
* Refactor provider abstractions.
* Improve shared agent infrastructure.
* Improve configuration architecture.
* Improve context-management infrastructure.
* Improve token/accounting infrastructure.
* Improve LLMOps infrastructure.
* Improve observability.
* Improve logging.
* Improve tracing.
* Improve retries.
* Improve cancellation.
* Improve scheduling.
* Improve concurrency.
* Improve lifecycle management.
* Introduce new shared abstractions when they genuinely reduce duplication or improve correctness.
* Migrate provider-specific functionality into shared infrastructure when that produces a better architecture.
* Improve console/UI functionality when needed to support the new architecture.
* Modify `.codex/`.
* Modify `.opencode/` if it exists.
* Modify `.claude/`.
* Modify shared/global harness code.
* Modify related provider infrastructure.
* Inspect and use `../oh-my-ctf` as an important engineering reference.
* Inspect installed SDK packages, type definitions, examples, tests, and repository-local SDK documentation when useful.
* Introduce migrations where required, provided backward compatibility is handled deliberately.

Do not artificially constrain yourself to implementing Codex and OpenCode in isolation.

If, while implementing either provider, you discover that the:

* Global harness
* Claude harness
* Provider layer
* Configuration system
* Agent runtime
* Session architecture
* Context architecture
* Tool runtime
* Observability layer
* Usage accounting
* Console
* Testing infrastructure
* Process lifecycle

should be improved, make those improvements when the engineering value justifies the change.

The standard should be:

> If a broader architectural improvement is clearly worthwhile, make it.

Do not preserve weak architecture merely to minimize the diff.

At the same time, avoid unnecessary rewrites.

Every larger refactor must have a clear engineering benefit.

---

# Competition and Fairness

This is a genuine engineering comparison among the provider implementations.

Make both the Codex and OpenCode implementations as strong as possible.

You can and should study the Claude harness and learn from:

* Its architecture
* Its abstractions
* Its strengths
* Its weaknesses
* Its edge-case handling
* Its operational behavior
* Its developer experience
* Its session handling
* Its tool handling
* Its configuration design
* Its context strategy

You may also improve Claude while doing this.

The objective is NOT to freeze Claude while making Codex or OpenCode better.

The objective is to raise the quality of the entire system while making the new integrations exceptional.

You MUST NOT:

* Intentionally sabotage Claude.
* Intentionally sabotage Codex.
* Intentionally sabotage OpenCode.
* Remove capabilities from one provider merely to make another appear superior.
* Introduce artificial disadvantages into competing providers.
* Break existing functionality without a legitimate architectural reason.
* Manipulate benchmarks or comparisons unfairly.
* Hide favorable or unfavorable results.
* Force all providers into an abstraction that disproportionately harms one provider.
* Artificially disable provider-native capabilities for comparison purposes.

If improving shared infrastructure also improves Claude, Codex, OpenCode, or future providers, that is completely acceptable and encouraged.

The implementations should compete through engineering quality, not through degrading one another.

---

# Important Reference Paths

Inspect these carefully:

```text
.codex/
.claude/
.opencode/        # if present
../oh-my-ctf
```

Also identify:

* The repository's global/shared harness
* Provider infrastructure
* Agent runtime
* Session infrastructure
* Tool runtime
* Model registry
* Configuration system
* Console/UI provider settings
* Context pipeline
* Usage accounting
* Observability infrastructure
* Provider registration
* Existing OpenCode-related code or configuration, wherever it currently lives

Do not assume `.opencode/` exists.

If OpenCode functionality currently lives elsewhere, identify the real location instead of inventing a parallel structure unnecessarily.

---

# Research Before Implementation

Before making substantial changes:

1. Inspect the complete repository architecture.
2. Identify the global/shared agent harness.
3. Inspect `.codex/`.
4. Inspect `.claude/`.
5. Inspect `.opencode/` if present.
6. Search the repository for any existing OpenCode integration, configuration, provider code, or experiments.
7. Inspect the provider abstractions.
8. Inspect configuration handling.
9. Inspect session/context handling.
10. Inspect token and usage accounting.
11. Inspect console/UI configuration related to providers, models, limits, and usage.
12. Inspect tool execution architecture.
13. Inspect cancellation and timeout handling.
14. Inspect retry behavior.
15. Inspect process lifecycle and graceful shutdown.
16. Inspect tracing/logging/telemetry.
17. Inspect `../oh-my-ctf`, especially its Codex integration and related infrastructure.
18. Determine whether `../oh-my-ctf` contains any useful patterns relevant to OpenCode or generic provider integration.
19. Inspect the actual Codex SDK APIs available to this repository.
20. Inspect the actual OpenCode SDK APIs available to this repository.
21. Inspect SDK type definitions, examples, tests, and package metadata where useful.
22. Identify provider SDK version constraints.
23. Identify lessons, previous failure modes, edge cases, and reusable architectural patterns.
24. Determine whether the current shared architecture is strong enough for high-quality Codex and OpenCode integrations.

Do not assume the existing architecture must remain unchanged.

Do not assume Codex and OpenCode should use identical architecture.

Before implementing either provider, ask:

* Is the current global harness architecturally sound?
* Are provider abstractions clean enough?
* Is too much provider-specific logic duplicated?
* Can Claude, Codex, and OpenCode benefit from shared improvements?
* Is configuration precedence well designed?
* Is session management robust?
* Is context management efficient?
* Are retries correctly centralized?
* Is cancellation correctly centralized?
* Is token usage observable?
* Is usage accounting accurate?
* Is LLMOps policy handled at the right layer?
* Does the console expose the right controls?
* Are provider capabilities modeled explicitly?
* Is provider registration extensible?
* Is tool execution provider-independent where it should be?
* Are provider-native tool capabilities preserved where useful?
* Is graceful shutdown reliable?
* Are concurrent sessions safe?
* Would a refactor now prevent significant technical debt later?
* Are there existing provider-name conditionals that should become capability-driven behavior?
* Are there abstractions that are too generic and hide important native functionality?
* Are there abstractions that are too provider-specific and prevent reuse?

If the answers indicate that shared infrastructure should change, improve it.

---

# Codex SDK Requirements

Build a complete, production-quality Codex SDK integration.

It should aim for excellent:

* Architecture
* Reliability
* Error handling
* Streaming
* Tool execution
* Session lifecycle management
* Session continuation
* Context management
* Token management
* Usage accounting
* LLMOps
* Observability
* Logging
* Tracing
* Cost awareness
* Provider configuration
* Cancellation
* Timeout handling
* Retry behavior
* Concurrency handling
* Developer experience
* Extensibility
* Testability
* Documentation
* Graceful shutdown
* Capability detection
* Model selection
* Error normalization

Do not implement Codex as a thin wrapper if a deeper integration provides a meaningfully better result.

Treat Codex as a first-class provider.

Understand the actual Codex SDK behavior rather than assuming it behaves like Claude or OpenCode.

Where Codex has valuable native capabilities, preserve them.

---

# OpenCode SDK Requirements

Build a complete, production-quality OpenCode SDK integration.

It should aim for excellent:

* Architecture
* Reliability
* Error handling
* Streaming
* Tool execution
* Session lifecycle management
* Session continuation
* Context management
* Token management
* Usage accounting
* LLMOps
* Observability
* Logging
* Tracing
* Cost awareness
* Provider configuration
* Cancellation
* Timeout handling
* Retry behavior
* Concurrency handling
* Developer experience
* Extensibility
* Testability
* Documentation
* Graceful shutdown
* Capability detection
* Model selection
* Error normalization

Do not treat OpenCode as merely a fallback mechanism for Codex or Claude.

Do not implement OpenCode as a shell-command hack if the SDK provides an appropriate programmatic interface.

Use the OpenCode SDK directly and idiomatically where practical.

Understand the actual SDK architecture before deciding how it should fit into the project.

Investigate whether OpenCode exposes concepts such as:

* Native sessions
* Provider selection
* Model selection
* Streaming
* Tool execution
* Agent execution
* Events
* Server/client lifecycle
* Authentication
* Interrupts
* Session continuation
* Usage information
* Native tools
* Structured events

Do not assume support for any capability without verifying it against the SDK version actually available to the project.

Preserve useful OpenCode-native capabilities where they materially improve the integration.

Treat OpenCode as a first-class provider.

---

# Shared Harness Architecture

Prefer a strong shared architecture over duplicated provider-specific implementations.

Where appropriate, centralize capabilities such as:

* Session lifecycle
* Tool orchestration
* Cancellation
* Retry policy
* Backoff
* Timeout management
* Context budgeting
* Context compaction
* Token accounting
* Usage accounting
* Cost accounting
* Observability
* Tracing
* Logging
* Error normalization
* Model metadata
* Provider capability detection
* Streaming events
* Concurrency management
* Graceful shutdown
* LLMOps policies
* Process lifecycle
* Provider registration
* Common configuration loading
* Runtime overrides
* Tool-result normalization
* Telemetry
* Resource cleanup

Provider-specific behavior should remain provider-specific where necessary.

Do not force Codex, OpenCode, and Claude into a lowest-common-denominator abstraction.

A good architecture should support:

```text
shared capabilities
        +
provider-specific capabilities
        =
clean first-class provider integrations
```

If Codex exposes capabilities that OpenCode or Claude do not, preserve those capabilities rather than hiding them.

If OpenCode exposes capabilities that Codex or Claude do not, preserve those capabilities rather than hiding them.

Likewise, do not break useful Claude-specific capabilities merely for abstraction purity.

Shared interfaces should describe genuine shared concepts.

Provider extensions should expose genuine provider-specific concepts.

Avoid fake uniformity.

---

# Claude Harness Improvements

You are explicitly allowed to develop and improve the Claude harness.

If implementing Codex or OpenCode reveals problems in the Claude integration, fix them when justified.

Examples include:

* Duplicated lifecycle logic
* Incorrect abstractions
* Weak cancellation behavior
* Poor retry handling
* Missing observability
* Inefficient context handling
* Poor usage accounting
* Configuration inconsistencies
* Weak typing
* Error-handling gaps
* Concurrency bugs
* Resource leaks
* Provider-specific code that should be shared
* Weak graceful shutdown behavior
* Duplicate tool normalization
* Inconsistent telemetry
* Provider-specific configuration leaking into shared code

Do not change Claude solely for cosmetic parity.

Change it where the improvement has genuine engineering value.

---

# Global Harness Improvements

You are explicitly authorized to improve the global/shared harness.

This includes significant refactoring if you conclude it is worthwhile.

Potential areas include:

* Agent runtime
* Provider interfaces
* Provider registry
* Model registry
* Session manager
* Tool runtime
* Tool-result normalization
* Context pipeline
* Memory/context assembly
* Configuration system
* LLMOps policies
* Usage accounting
* Cost accounting
* Tracing
* Logging
* Metrics
* Event systems
* Console integration
* Plugin/provider registration
* Retry infrastructure
* Cancellation infrastructure
* State persistence
* Concurrency
* Process lifecycle
* Testing infrastructure
* Streaming event normalization
* Error taxonomy
* Graceful shutdown
* Capability negotiation
* Provider health diagnostics

Larger architectural changes are acceptable when justified by measurable improvements in:

* Correctness
* Maintainability
* Extensibility
* Reliability
* Performance
* Operational safety
* Developer experience
* Observability
* Reduction of duplication
* Testability
* Provider isolation

Do not perform large rewrites merely because another design is aesthetically preferable.

---

# Budget / Cost Management

There should NOT be a hard or arbitrary spending limit restricting Codex usage.

There should NOT be a hard or arbitrary spending limit restricting OpenCode usage solely because it is OpenCode.

Remove arbitrary provider-specific budget restrictions from:

* Codex integration
* OpenCode integration
* Shared harness
* Console/UI

where those restrictions represent simplistic spending caps rather than legitimate operational safeguards.

Instead of simplistic budget caps, implement intelligent cost-management and LLMOps principles based on:

* Context efficiency
* Token efficiency
* Prompt/context compaction
* Model selection
* Provider-aware execution
* Sensible retry policies
* Avoiding unnecessary duplicate calls
* Avoiding runaway loops
* Tool-call efficiency
* Session/context reuse
* Caching where appropriate
* Usage visibility
* Usage accounting
* Observability
* Professional operational safeguards
* Provider/model cost metadata where available
* Context utilization visibility
* Avoiding unnecessary provider switching

The philosophy should be:

> No arbitrary hard spending cap. Use intelligent engineering controls to minimize waste while preserving capability.

Do NOT remove legitimate operational safeguards such as:

* Runaway-loop protection
* Infinite recursion protection
* Cancellation
* Timeout protection
* Maximum retry counts
* Exponential backoff
* Concurrency protection
* Resource protection
* Abuse prevention
* Safety controls
* Process limits
* Session cleanup
* Memory protection

These are operational safeguards, not budget restrictions.

---

# Configuration Model

Similar to the provider/configuration architecture used in `oh-my-ctf`, support:

1. Built-in defaults
2. Global settings
3. Program/project-level settings
4. Explicit runtime overrides

A reasonable precedence model is:

```text
built-in defaults
<
global settings
<
program/project settings
<
explicit runtime overrides
```

Validate whether this precedence model fits the repository before adopting it blindly.

Configuration should be:

* Typed
* Validated
* Observable
* Easy to debug
* Backward-compatible where reasonable
* Extensible to additional providers
* Free from duplicated configuration logic
* Capable of representing provider-specific settings cleanly
* Capable of explaining the effective configuration
* Safe around credentials/secrets

Codex, OpenCode, Claude, and future providers should benefit from the same configuration architecture where appropriate.

Provider-specific options should still be representable without polluting unrelated providers.

The effective configuration should ideally be diagnosable so developers can understand:

* Which value is active
* Where it came from
* Which layer overrode it
* Whether it is a default
* Whether it came from global settings
* Whether it came from program settings
* Whether it came from a runtime override

Do not expose secrets in configuration diagnostics or logs.

---

# Learn From `oh-my-ctf`

Treat `../oh-my-ctf` as a serious engineering reference.

There is known prior experience integrating `codex-sdk` there.

Inspect it carefully for lessons involving:

* Codex initialization
* Session handling
* Context handling
* Tool execution
* Streaming
* Provider configuration
* Global configuration
* Program configuration
* Cancellation
* Retries
* Errors
* Edge cases
* Usage tracking
* Token management
* Model configuration
* SDK quirks
* LLMOps
* Operational problems
* Cleanup
* Concurrency
* Process lifecycle

Determine whether any of those lessons generalize to OpenCode or shared provider infrastructure.

Do not blindly copy `oh-my-ctf`.

Understand why decisions were made.

Identify:

```text
what worked
what failed
what was patched later
what became technical debt
what should be generalized
what should remain Codex-specific
what should be redesigned
what applies to OpenCode
what does not apply to OpenCode
```

Then build a better implementation here.

---

# Learn From the Existing Claude Integration

Treat the existing Claude implementation as both:

* A functioning provider implementation
* An architectural reference to evaluate critically

Inspect:

* Initialization
* Session lifecycle
* Context handling
* Tool integration
* Streaming
* Error handling
* Cancellation
* Retries
* Configuration
* Usage reporting
* Model selection
* Telemetry
* Provider-specific logic
* Shared logic

Identify:

```text
what Claude does well
what should become shared
what should remain Claude-specific
what should be redesigned
what Codex can improve upon
what OpenCode can improve upon
what the global harness should learn from
```

Do not assume the Claude implementation is either perfect or fundamentally wrong.

Evaluate it based on evidence.

---

# Learn From the Codex SDK

Study the actual Codex SDK version used by the repository.

Do not design against assumptions or memories of another version.

Investigate:

* Initialization
* Authentication
* Session semantics
* Session continuation
* Streaming
* Tool execution
* Native events
* Cancellation
* Interrupts
* Error behavior
* Retry behavior
* Usage reporting
* Token reporting
* Cached token reporting
* Context behavior
* Models
* Reasoning controls
* Native tools
* SDK lifecycle
* Process/resource cleanup
* Concurrency characteristics

Document important SDK quirks in code or architecture documentation where appropriate.

---

# Learn From the OpenCode SDK

Study the actual OpenCode SDK version used by the repository.

Do not design the integration based on assumptions about the OpenCode CLI or older SDK versions.

Investigate:

* SDK initialization
* Authentication
* Client/server architecture if applicable
* Session creation
* Session continuation
* Session destruction
* Streaming
* Event delivery
* Tool execution
* Native tools
* Agent execution
* Provider selection
* Model selection
* Cancellation
* Interrupt behavior
* Error behavior
* Usage reporting
* Token reporting
* Context behavior
* Configuration
* Process lifecycle
* Resource cleanup
* Concurrency behavior
* SDK quirks

Understand whether OpenCode manages certain responsibilities internally that the shared harness currently manages externally.

Avoid duplicating SDK-native behavior unnecessarily.

At the same time, do not surrender critical lifecycle, observability, or safety controls merely because the SDK abstracts them.

---

# Architecture Quality Standard

Treat this as production infrastructure, not a prototype.

The implementation should be:

* Clean
* Idiomatic
* Strongly typed
* Modular
* Extensible
* Observable
* Testable
* Debuggable
* Operationally safe
* Well documented
* Provider-aware without provider-name spaghetti
* Explicit about lifecycle ownership
* Explicit about error semantics
* Explicit about cancellation semantics

Avoid:

* Hacks
* Dead code
* Silent failures
* Swallowed exceptions
* Unbounded loops
* Unbounded retries
* Hidden token waste
* Duplicate context assembly
* Duplicate provider logic
* Provider-specific logic scattered throughout the codebase
* Excessive abstraction without practical benefit
* Temporary compatibility layers without justification
* Shelling out when a robust SDK API exists
* Leaking provider SDK objects unnecessarily through the whole application
* Pretending provider capabilities are identical when they are not
* Over-generalizing before actual commonality exists

---

# Provider Capability Model

Do not assume every provider supports the exact same capabilities.

Create or improve an explicit provider capability model when useful.

Capabilities may include:

```text
streaming
tool calls
parallel tool calls
structured output
reasoning controls
session continuation
native session IDs
context compaction
usage reporting
cached tokens
interrupt/cancellation
provider-native tools
native agent execution
event streaming
server-managed sessions
client-managed sessions
model discovery
provider discovery
structured errors
```

Shared infrastructure should adapt intelligently based on provider capabilities.

Avoid filling the codebase with provider-name conditionals such as:

```text
if codex ...
if opencode ...
if claude ...

if codex ...
if opencode ...
if claude ...
```

Prefer:

* Explicit interfaces
* Capability metadata
* Provider adapters
* Provider extensions
* Strategy objects
* Provider registration
* Well-defined runtime contracts

where practical.

Do not introduce capability abstractions merely to avoid three simple branches if the abstraction is less understandable than the branches.

Use engineering judgment.

---

# Context / Token / LLMOps Management

Give special attention to context efficiency.

Design professional policies around:

* What enters context
* What remains in context
* What gets compacted
* What gets summarized
* What gets discarded
* What should be cached
* What can be reconstructed
* What must be preserved exactly
* Tool-result retention
* Conversation history
* System prompts
* Repository context
* Agent scratch state
* Model-specific token limits
* Provider-native context/session reuse
* Cached tokens
* Context-window differences
* Large tool outputs
* Repeated repository content

The system should avoid blindly sending the entire available context on every request.

Take advantage of provider-native session/context behavior when doing so is reliable and observable.

Do not duplicate context unnecessarily when an SDK already maintains appropriate session state.

Conversely, do not assume SDK-managed context is sufficient without understanding its semantics.

Use observability so token and context behavior can be understood and optimized.

Where possible, expose:

* Estimated context size
* Actual input tokens
* Output tokens
* Cached tokens
* Context utilization percentage
* Compaction events
* Summarization events
* Dropped context
* Provider-native reuse

---

# Session Architecture

Treat sessions as a first-class architectural concern.

Investigate whether each provider supports:

* Native session IDs
* Session continuation
* Session restoration
* Session expiration
* Forking
* Resume semantics
* Persistent sessions
* Provider-managed history
* Client-managed history

Define clearly which layer owns:

* Session creation
* Session state
* Session restoration
* Session termination
* Provider session identifiers
* Application session identifiers
* Mapping between them
* Cleanup
* Expiration

Do not accidentally create duplicate conversations because application and provider session state become unsynchronized.

Ensure concurrent sessions cannot corrupt one another.

---

# Tool Execution

Treat tool execution as a first-class runtime.

Support shared tool behavior where appropriate while preserving provider-native tool capabilities.

Consider:

* Tool schema normalization
* Tool invocation validation
* Tool output validation
* Tool errors
* Tool timeouts
* Tool cancellation
* Parallel tool calls
* Tool call IDs
* Tool-result correlation
* Large tool-result handling
* Streaming tool events
* Provider-native tools
* Application-defined tools
* Tool observability

Do not silently retry tools that are not idempotent.

Do not allow provider-specific tool semantics to leak unpredictably throughout the application.

---

# Reliability

Explicitly handle:

* Network failures
* SDK failures
* Partial streams
* Interrupted streams
* Tool failures
* Invalid tool output
* Timeouts
* User cancellation
* Process cancellation
* Session expiry
* Session restoration
* Context overflow
* Invalid models
* Unsupported capabilities
* Rate limits
* Provider-side overload
* Malformed responses
* Authentication failures
* Connection failures
* Server lifecycle failures
* Resource cleanup failures
* Graceful shutdown
* Concurrent cancellation
* Application termination during active streams

Retry only when retries are safe and appropriate.

Do not retry blindly.

Classify errors where useful into concepts such as:

* Retryable
* Non-retryable
* Cancelled
* Timeout
* Authentication
* Rate-limited
* Invalid configuration
* Unsupported capability
* Provider overload
* Tool failure
* Context overflow

Preserve useful provider error information without tightly coupling the entire application to provider-specific exception types.

---

# Cancellation

Cancellation should work end-to-end.

Verify cancellation through:

```text
user action
    ↓
application runtime
    ↓
shared harness
    ↓
provider adapter
    ↓
SDK/provider request
    ↓
stream/session/tool execution
```

Cancellation must not merely stop UI rendering while leaving expensive provider work running.

Handle cancellation during:

* Connection establishment
* Streaming
* Tool execution
* Retry backoff
* Session initialization
* Context processing
* Shutdown

Verify Codex behavior independently.

Verify OpenCode behavior independently.

Verify Claude behavior if shared infrastructure changes.

---

# Retry Policy

Retries should be centralized where appropriate.

Use:

* Bounded retries
* Exponential backoff
* Jitter where appropriate
* Provider-aware classification
* Idempotency awareness
* Cancellation-aware waiting

Do not retry:

* User cancellations
* Clearly invalid requests
* Unsupported models
* Authentication failures that cannot recover
* Non-idempotent operations without a safe strategy

Avoid multiplying retries across layers.

For example:

```text
SDK retry
×
provider adapter retry
×
shared harness retry
×
agent retry
```

must not accidentally create a retry explosion.

Understand what retry behavior Codex and OpenCode SDKs already provide.

---

# Concurrency

Validate:

* Multiple simultaneous Codex sessions
* Multiple simultaneous OpenCode sessions
* Multiple simultaneous Claude sessions
* Mixed-provider concurrency
* Tool concurrency
* Cancellation races
* Shutdown races
* Session cleanup races
* Shared state
* Configuration isolation
* Event correlation
* Usage accounting under concurrency

Avoid mutable global provider state unless intentionally synchronized.

---

# Observability

Make provider operations easy to understand in production.

Where appropriate expose:

* Provider
* Model
* Session ID
* Native provider session ID
* Application session ID
* Request ID
* Native request ID where available
* Latency
* Time to first token/event
* Total duration
* Input tokens
* Output tokens
* Cached tokens
* Context utilization
* Tool-call count
* Retry count
* Errors
* Cancellation reason
* Completion reason
* Streaming status
* Provider capability metadata
* Configuration source
* Compaction events
* Session continuation
* Provider switching

Prefer structured telemetry over ad hoc logging.

Shared observability improvements should benefit:

* Codex
* OpenCode
* Claude
* Future providers

Do not log secrets.

Do not log excessive raw prompt/context data by default.

---

# Console / UI

Inspect any console/UI functionality related to:

* Provider selection
* Model selection
* Usage
* Token accounting
* Context usage
* Budgets
* Limits
* Configuration
* Sessions
* Cancellation
* Provider status

Update the console where required to properly support both Codex and OpenCode.

Do not expose arbitrary hard budget caps simply because previous provider code expected them.

Where useful expose:

* Active provider
* Active model
* Effective configuration
* Usage
* Context utilization
* Session status
* Cancellation
* Provider capabilities
* Relevant diagnostics

Preserve a clean user experience.

Do not dump low-level SDK complexity into the UI unnecessarily.

---

# Testing

Add or update tests covering important Codex, OpenCode, Claude, and shared-harness behavior.

At minimum investigate and test:

## Configuration

* Configuration precedence
* Built-in defaults
* Global settings
* Program-level settings
* Runtime overrides
* Provider-specific settings
* Invalid configuration
* Effective configuration resolution

## Codex

* Codex initialization
* Session initialization
* Session continuation
* Session cleanup
* Streaming
* Partial streaming failures
* Tool execution
* Tool failures
* Provider failures
* Cancellation
* Timeouts
* Retries
* Context/token management
* Usage accounting
* Concurrent sessions
* Invalid models
* Graceful shutdown
* Capability detection

## OpenCode

* OpenCode SDK initialization
* Client/server lifecycle if applicable
* Session initialization
* Session continuation
* Session cleanup
* Streaming/event handling
* Partial stream/event failures
* Tool execution
* Tool failures
* Provider/model selection
* Provider failures
* Cancellation
* Interrupts
* Timeouts
* Retries
* Context/token management
* Usage accounting
* Concurrent sessions
* Invalid models
* Invalid providers
* Graceful shutdown
* Capability detection
* Resource cleanup

## Shared Infrastructure

* Mixed-provider concurrency
* Provider registration
* Error normalization
* Tool-result normalization
* Usage aggregation
* Cancellation propagation
* Retry classification
* Timeout propagation
* Graceful shutdown
* Context management
* Telemetry
* Session mapping

## Compatibility

* Claude compatibility
* Existing provider compatibility
* Existing workflows
* Existing configuration compatibility where promised

If shared infrastructure is modified, expand tests accordingly.

Do not declare success merely because the project compiles.

---

# Integration Testing

Where practical, exercise realistic end-to-end workflows.

Examples:

```text
new session
→ prompt
→ streaming response
→ tool call
→ tool result
→ continued reasoning
→ final response
→ session continuation
```

Test this independently with:

* Codex
* OpenCode
* Claude where applicable

Also test:

```text
start request
→ receive partial stream
→ cancel
→ verify provider request stops
→ verify cleanup
→ verify session remains consistent
```

And:

```text
provider failure
→ classify error
→ safe retry if appropriate
→ successful recovery
```

And:

```text
session A + session B + session C
→ concurrent execution
→ independent telemetry
→ independent cancellation
→ no state corruption
```

---

# Benchmarking / Comparison

Where practical, compare:

* Codex
* OpenCode
* Claude

on representative workflows.

The objective is not to manipulate the comparison.

Measure useful engineering characteristics such as:

* Reliability
* Latency
* Time to first token/event
* Token usage
* Context efficiency
* Tool-call behavior
* Error recovery
* Session continuation
* Developer experience
* Observability
* Cancellation responsiveness
* Resource usage
* Concurrency behavior
* Integration complexity

Do not claim one provider is universally better from a small benchmark.

If Claude performs better in a particular architectural area, determine why and improve shared infrastructure or the relevant provider where appropriate.

If Codex performs better in an area, preserve the reason rather than hiding it through abstraction.

If OpenCode performs better in an area, preserve the reason rather than hiding it through abstraction.

If a shared improvement makes all providers better, that is an excellent outcome.

---

# Deep Review

After implementation, perform a serious second-pass review of your own work.

Assume the first implementation contains mistakes.

Review specifically for:

* Architectural mistakes
* Race conditions
* Resource leaks
* Broken cancellation
* Incorrect retry behavior
* Retry multiplication
* Token/context inefficiencies
* Unnecessary API calls
* Unnecessary SDK calls
* Duplicate context
* Configuration edge cases
* Provider abstraction leaks
* Error-handling gaps
* Logging gaps
* Tracing gaps
* Security issues
* Backward compatibility
* UX problems
* DX problems
* Missing tests
* Dead code
* Unnecessary complexity
* Incorrect assumptions about the Codex SDK
* Incorrect assumptions about the OpenCode SDK
* SDK lifecycle mistakes
* Session mapping mistakes
* Provider-specific behavior incorrectly generalized
* Shared behavior unnecessarily duplicated
* Failure to clean up resources
* Event correlation errors
* Usage accounting errors

Compare the final architecture against:

```text
.codex/
.opencode/ if present
.claude/
../oh-my-ctf
the global/shared harness
actual codex-sdk behavior
actual opencode-sdk behavior
```

Do not defend your first implementation.

If the review identifies something clearly better, change it.

---

# Validation

Before committing:

* Build the project.
* Run formatting.
* Run linting.
* Run type checking.
* Run relevant unit tests.
* Run integration tests where available.
* Exercise realistic Codex workflows.
* Exercise realistic OpenCode workflows.
* Exercise realistic Claude workflows if shared infrastructure changed.
* Verify existing providers were not accidentally broken.
* Test global configuration.
* Test program-level configuration.
* Test configuration overrides.
* Test provider-specific configuration.
* Test cancellation.
* Test retries.
* Test streaming.
* Test tool execution.
* Test session continuation.
* Test session cleanup.
* Test concurrency.
* Test graceful shutdown.
* Review token/context behavior.
* Review usage accounting.
* Review telemetry.
* Review resource cleanup.
* Review the final diff manually.

Remove:

* Temporary debugging code
* Temporary logging
* Unused compatibility code
* Dead code
* Experimental files that are no longer needed
* Temporary SDK investigation code
* Temporary benchmark artifacts that should not be committed

If something cannot be validated locally, clearly document exactly:

* What remains unverified
* Why it remains unverified
* What evidence was obtained
* What would be required to verify it

Do not describe unverified functionality as fully validated.

---

# Documentation

Document the architecture sufficiently for future maintainers.

Include where appropriate:

* Provider architecture
* Codex setup
* OpenCode setup
* Claude relationship
* Global configuration
* Program configuration
* Runtime overrides
* Configuration precedence
* Provider capabilities
* Session behavior
* Tool execution
* Context strategy
* Cancellation
* Retry policy
* Usage accounting
* Observability
* Known SDK quirks
* Troubleshooting

Avoid documentation that simply repeats type definitions.

Focus on architecture, behavior, operational guidance, and non-obvious decisions.

---

# Git / Commits

Once implementation and deep review are complete:

* Commit directly to `main`.
* Do NOT create a feature branch unless repository constraints make direct work on `main` impossible.
* Use multiple logical commits where appropriate.
* Do not create one giant vague commit.
* Keep each commit cohesive.
* Use detailed, descriptive commit messages.
* Do not rewrite unrelated history.
* Do not commit unrelated working-tree changes.

Before every commit:

* Inspect the working tree.
* Inspect staged changes.
* Inspect the diff.
* Verify unrelated changes are not included.
* Run the relevant validation for that commit.

A reasonable commit progression might resemble:

```text
refactor(harness): introduce shared provider runtime primitives

feat(config): add global and program-level provider configuration

feat(codex): add first-class Codex SDK provider

feat(opencode): add first-class OpenCode SDK provider

refactor(claude): migrate Claude onto improved shared harness

feat(llmops): add context and token management policies

feat(observability): add provider usage and execution telemetry

test(codex): cover sessions tools streaming and failures

test(opencode): cover sessions tools streaming and failures

test(harness): cover mixed-provider lifecycle and configuration

docs(providers): document Codex OpenCode and shared architecture
```

This is only an example.

Use the commit structure that best matches the actual work.

Do not create meaningless commits solely to match this example.

---

# Final Report

When finished, provide a detailed final report containing:

1. Initial architecture assessment
2. Problems discovered in the previous architecture
3. Architecture implemented
4. Codex SDK capabilities added
5. OpenCode SDK capabilities added
6. Improvements made to the global/shared harness
7. Improvements made to the Claude harness
8. Provider abstraction changes
9. Provider capability model
10. Global vs program-level configuration behavior
11. Configuration precedence
12. Codex-specific configuration behavior
13. OpenCode-specific configuration behavior
14. Context-management strategy
15. Token-management strategy
16. Session-management strategy
17. Tool-execution strategy
18. LLMOps/cost-management strategy
19. Retry strategy
20. Cancellation strategy
21. Concurrency strategy
22. Observability added
23. Usage accounting added or improved
24. Lessons incorporated from `.claude/`
25. Lessons incorporated from `.codex/`
26. Lessons incorporated from existing OpenCode code/configuration
27. Lessons incorporated from `../oh-my-ctf`
28. Codex SDK quirks discovered
29. OpenCode SDK quirks discovered
30. Tests performed
31. Integration workflows exercised
32. Benchmark/comparison results where performed
33. Validation performed
34. Bugs discovered during the deep review
35. Improvements made after the deep review
36. Remaining limitations or technical debt
37. Anything that could not be verified locally
38. Recommended future improvements
39. Exact commits created, with commit hashes and summaries

For benchmark or provider-comparison results, report the evidence fairly.

Do not selectively omit results because another provider performed better.

---

# Success Criteria

The work is successful only if Codex and OpenCode feel like genuine first-class providers rather than compatibility additions.

The resulting architecture should make it easier, not harder, to add another high-quality provider in the future.

Success should include:

```text
Codex works well
+
OpenCode works well
+
Claude remains strong
+
shared infrastructure improves
+
configuration is coherent
+
sessions are reliable
+
tools are reliable
+
cancellation works
+
usage is observable
+
context is efficient
+
tests cover important behavior
+
the architecture remains understandable
```

Compilation alone is not success.

A happy-path response alone is not success.

A provider appearing in a dropdown alone is not success.

---

# Core Principle

Optimize for the best architecture for the entire system, not merely the smallest Codex or OpenCode diff.

You are explicitly authorized to improve:

```text
Codex harness
OpenCode harness
Claude harness
global/shared harness
provider abstractions
provider capability model
configuration
session management
context management
token management
LLMOps
tool runtime
console/UI
observability
usage accounting
testing infrastructure
process lifecycle
related shared systems
```

when you determine those improvements are worthwhile.

Be ambitious, but disciplined.

Prefer meaningful architectural improvements over preserving weak existing design.

Prefer evidence and testing over assumptions.

Prefer shared improvements over unnecessary duplication.

Prefer provider capabilities over provider-name conditionals.

Prefer explicit lifecycle ownership over implicit behavior.

Prefer production engineering over superficial integration.

Make the Codex integration genuinely excellent.

Make the OpenCode integration genuinely excellent.

Keep Claude strong.

And leave the overall provider architecture significantly better than you found it.

