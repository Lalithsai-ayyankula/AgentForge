# V1.0 architecture

## System and Gateway boundary

```mermaid
flowchart LR
  Operator --> UI[React dashboard]
  UI --> API[FastAPI operator API]
  API --> DB[(SQLite tasks and audit history)]
  Worker[Host worker] <--> DB
  Worker --> Direct[Direct model provider]
  Worker -. optional .-> Gateway[AI Gateway]
  Gateway --> Models[Allowed upstream models]
  Worker --> Docker[Restricted Docker evaluator]
  Worker --> GitHub[GitHub draft PR API]
```

## Ticket flow and approval lifecycle

```mermaid
flowchart TD
  Ticket --> Spec[Pin source and generate specification]
  Spec --> A{Approve exact specification?}
  A -->|Approve| Route[Select workflow]
  Route --> Code[Produce scoped patch]
  Code --> Verify[Run independent checks]
  Verify --> Review[Required review when selected]
  Review -->|Provider unavailable| Resume[Verified checkpoint awaiting review]
  Resume --> Review
  Review --> B{Approve exact artifact?}
  B -->|Approve| Publish[Optional GitHub draft]
  B -->|Demo repository| Download[Download local patch]
```

## Adaptive orchestration

```mermaid
flowchart LR
  Inputs[Scope, source, risk, checks and budget] --> Rules{Deterministic rules}
  Rules --> Fast[Coding and checks]
  Rules --> Selective[Coding, checks and grounded review]
  Rules --> Full[Planning, coding, checks and grounded review]
  Fast -. bounded escalation .-> Full
  Selective -. bounded escalation .-> Full
```

## Sandbox and verification

```mermaid
flowchart LR
  Worker[Trusted worker and evaluator] -->|Read-only candidate mount| Container[Non-root Docker candidate]
  Cases[Host-held expected results] --> Compare[Host-side comparison]
  Container -->|Untrusted responses and log output| Compare
  Compare --> Evidence[Checks, evaluator fingerprint and candidate digest]
```

The benchmark probe still shares a process with the candidate. The Gateway is optional. Host credentials remain outside the candidate container. [Threat model](THREAT_MODEL.md) · [Gateway boundary](GATEWAY_INTEGRATION.md)

## Failure learning

```mermaid
flowchart LR
  Failure --> Trace[Durable evidence]
  Trace --> Proposal[Pending versioned proposal]
  Proposal --> Decision{Operator decision}
  Decision --> Rejected
  Decision --> Approved[Approved with regression evidence]
  Approved --> Review[Separate version-controlled review and deployment]
```
