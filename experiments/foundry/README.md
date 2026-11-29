# Phase 5.1 — Microsoft Foundry Provider Independence

## Implementation checkpoint

Application revision: 60b4b68.

- 885 automated tests passed.
- Statement coverage: 1891/1891.
- Branch coverage: 448/448.
- Secret detection and privacy validation: PASS.
- Linux container vulnerability policy: PASS.
- macOS ARM64 runtime: PASS.

## Azure deployment

- Region: Spain Central.
- Account kind: OpenAI.
- Account SKU: S0.
- Model: gpt-5.4-mini.
- Model revision: 2026-03-17.
- Deployment SKU: DataZoneStandard.
- Capacity: 10 units.
- Upgrade policy: NoAutoUpgrade.
- Local authentication disabled.
- Network default action: Deny.
- Network bypass: None.
- Authentication: Microsoft Entra ID.

## EXP-037 — Real Provider Independence

Result: PASS.

The same application revision was validated against two
real inference providers:

- Local GPU Lab: vLLM and Qwen3.5-4B.
- Microsoft Azure: Azure OpenAI and GPT-5.4 mini.

Both V1 and V2 response contracts were validated.

### V2 comparison

| Metric | vLLM | Foundry |
|---|---:|---:|
| HTTP status | 200 | 200 |
| Input tokens | 268 | 242 |
| Output tokens | 29 | 44 |
| Inference latency (ms) | 350.482 | 905.484 |
| Pre-persistence latency (ms) | 352.115 | 906.708 |
| Cache status | DISABLED | DISABLED |

Generation identities and fingerprints were distinct.
The prompt version and application response contracts
were preserved.

These are individual observations, not representative
performance benchmarks or model quality evaluations.

Configured model revisions and provider-reported model
identities are recorded separately from independently
verified revision evidence.

## EXP-038 — Hybrid Persistence

Result: PASS.

A real Azure OpenAI generation was persisted using the
existing PostgreSQL repositories and database schema.

Validation included:

- Private temporary SSH tunnel.
- Database access and schema compatibility.
- Application readiness.
- Successful V2 generation.
- Original generation persistence.
- Delivery persistence.
- Database and response reconciliation.
- Matching generation fingerprint.
- SSH tunnel cleanup.

No database schema changes were required.

## FinOps

Public retail prices retrieved on 2026-11-28:

| Data Zone Standard meter | EUR per million tokens |
|---|---:|
| Input | 0.7406 |
| Cached input | 0.0741 |
| Output | 4.4436 |

Three successful cloud inference requests were confirmed.

Estimated cumulative inference cost: EUR 0.00112423.

Cloud inference was performed under an explicitly authorized spending limit.


The estimate uses reported token usage and public retail
prices without cached-input discounts or taxes.

Actual Azure billing reconciliation remains pending.

## Architectural requirements

Real provider independence is demonstrated for vLLM and
Microsoft Foundry within the tested V1 and V2 contracts.

Provider-independent persistence is demonstrated through
the successful hybrid deployment.

The Ollama adapter remains implemented and tested offline.
Its real deployment remains blocked by image security.

## Security and limitations

- API image: 222 findings, zero blocking findings.
- Residual HIGH findings: 53 without available fixes.
- Azure CLI authentication validated against the real service.
- Managed Identity implementation not yet validated in Azure.
- Foundry application caching intentionally disabled.
- Azure endpoint protected by network restrictions and Entra ID.
- Private Endpoint not deployed.
- Application execution remains local.
- Managed PostgreSQL and Redis not yet deployed.
- Cloud performance and sustained-load validation pending.
- No production certification is claimed.

Raw experimental responses remain outside the repository.

## Next phase

Azure Container Registry and Azure App Service.

Validate deployment of the application container in Azure,
registry access through Managed Identity, service-to-service
authentication and controlled cloud operating costs.

## V1 closure retrospective

The subsequent Azure infrastructure experiment provisioned
Container Registry, App Service and virtual network
integration.

The validated application image was published to the
registry using a digest-pinned reference.

System-assigned Managed Identity and the required role
assignments were configured.

EXP-039 and EXP-040 were cancelled before functional
execution. Hosted application readiness and Managed
Identity inference were therefore not demonstrated.

The experimental Azure resource group and its resources
were subsequently removed.

Further cloud provisioning is suspended pending a
provider-neutral architecture review.

Infrastructure portability and reproducible IaC remain
explicit requirements for the next architectural iteration.
