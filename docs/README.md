# ITL ControlPlane SDK — Documentation

Numbered `x.y-title.md` files, grouped into one subfolder per section (`x-section-name/`). `x` is the section, `y` is order within it — same convention used across the other ITL repos. `archive/` is untouched: superseded docs kept for historical reference, not part of the active numbering.

---

## 1 — Getting Started
| | |
|---|---|
| [1.0-quick-start.md](./1-getting-started/1.0-quick-start.md) | 5-minute setup and your first resource |
| [1.1-quick-reference.md](./1-getting-started/1.1-quick-reference.md) | `ScopedResourceHandler` cheat-sheet |
| [1.2-getting-started.md](./1-getting-started/1.2-getting-started.md) | Installation, key concepts |

## 2 — Architecture
| | |
|---|---|
| [2.0-architecture.md](./2-architecture/2.0-architecture.md) | Complete system architecture, components, design principles |
| [2.1-core-concepts.md](./2-architecture/2.1-core-concepts.md) | Scoped handlers, resource ID strategy (ARM/GUID/ARN/URN), modular architecture |

## 3 — Features
| | |
|---|---|
| [3.0-resource-groups.md](./3-features/3.0-resource-groups.md) | Resource group creation, scoped uniqueness, extensibility |
| [3.1-handler-mixins.md](./3-features/3.1-handler-mixins.md) | The "Big 3": Timestamped / ProvisioningState / Validated resource handlers |
| [3.2-location-validation.md](./3-features/3.2-location-validation.md) | `LocationsHandler`, 30+ Azure regions, 24 ITL custom locations |
| [3.3-api-endpoints.md](./3-features/3.3-api-endpoints.md) | FastAPI integration, `AppFactory`, middleware, HTTP routing |
| [3.4-async-patterns.md](./3-features/3.4-async-patterns.md) | Service Bus, async provider modes, message queuing |
| [3.5-worker-roles.md](./3-features/3.5-worker-roles.md) | Job queue, worker lifecycle, async offloading, scaling |
| [3.6-plugin-ecosystem.md](./3-features/3.6-plugin-ecosystem.md) | `Plugin` base classes, `cli_name`/`usage`, event naming, passthrough commands, `Plugin.token()`, secrets, table rendering |
| [3.7-auth-scopes-registry.md](./3-features/3.7-auth-scopes-registry.md) | `auth.scopes.REGISTRY` — resource/action/Keycloak-client mapping, identifier forms, RFC 8707 resource indicators |

## 4 — Guides
| | |
|---|---|
| [4.0-common-patterns.md](./4-guides/4.0-common-patterns.md) | Common development patterns |
| [4.1-advanced-patterns.md](./4-guides/4.1-advanced-patterns.md) | Advanced handler patterns and composition |
| [4.2-data-modeling-and-schemas.md](./4-guides/4.2-data-modeling-and-schemas.md) | Data modeling and schema design |
| [4.3-concurrency-and-async.md](./4-guides/4.3-concurrency-and-async.md) | Concurrency and async execution patterns |
| [4.4-error-handling.md](./4-guides/4.4-error-handling.md) | Error handling patterns and best practices |
| [4.5-rest-api-reference.md](./4-guides/4.5-rest-api-reference.md) | REST API conventions and reference |
| [4.6-testing-guide.md](./4-guides/4.6-testing-guide.md) | Unit & integration testing strategies |
| [4.7-seeding-guide.md](./4-guides/4.7-seeding-guide.md) | Seeding test/demo data |
| [4.8-tenant-realm-id-integration.md](./4-guides/4.8-tenant-realm-id-integration.md) | Tenant/realm ID integration |
| [4.9-monitoring.md](./4-guides/4.9-monitoring.md) | Observability, metrics, health checks |
| [4.10-troubleshooting.md](./4-guides/4.10-troubleshooting.md) | Common issues and solutions |
| [4.11-deployment.md](./4-guides/4.11-deployment.md) | Kubernetes, Docker, environment configuration |
| [4.12-migration-and-upgrades.md](./4-guides/4.12-migration-and-upgrades.md) | Migration and upgrade paths |
| [4.13-full-documentation-reference.md](./4-guides/4.13-full-documentation-reference.md) | Full reference, all handlers/options in one place |
| [4.14-lifecycle-hooks-overview.md](./4-guides/4.14-lifecycle-hooks-overview.md) | Lifecycle hooks — complete overview |
| [4.15-lifecycle-hooks-quick-reference.md](./4-guides/4.15-lifecycle-hooks-quick-reference.md) | Lifecycle hooks — one-page signature reference |

## 5 — CI/CD
| | |
|---|---|
| [5.0-ci-cd-pipelines.md](./5-ci-cd/5.0-ci-cd-pipelines.md) | CI/CD pipelines & versioning |

## 6 — Roadmap
| | |
|---|---|
| [6.0-resource-id-scopes.md](./6-roadmap/6.0-resource-id-scopes.md) | Resource ID scopes — planned work |
| [6.1-iam-implementation.md](./6-roadmap/6.1-iam-implementation.md) | IAM implementation roadmap |
| [6.2-lifecycle-hooks-integration.md](./6-roadmap/6.2-lifecycle-hooks-integration.md) | Lifecycle hooks integration roadmap |
| [6.3-mixin-design-roadmap.md](./6-roadmap/6.3-mixin-design-roadmap.md) | Mixin design roadmap |
| [6.4-pulumi-integration.md](./6-roadmap/6.4-pulumi-integration.md) | Pulumi integration roadmap (the `itl_controlplane_sdk.pulumi` ARM/Azure component layer) |
| [6.5-pulumi-state-backend-login.md](./6-roadmap/6.5-pulumi-state-backend-login.md) | Pulumi-*stack* login/roles/token-exchange open points (a different "Pulumi" than 6.4 — see the doc's own note) |

---

## What changed in this restructure

- Flattened `getting-started/`, `architecture/`, `features/`, `guides/`, `ci-cd/`, `roadmap/` into numbered files directly under `docs/`.
- Removed `11-WORKER_ROLES.md` (root) — a near-duplicate of `features/worker-roles.md`, now `3.5-worker-roles.md`.
- Removed `10-GUIDES/12-TESTING_GUIDE.md` — a stray pre-migration leftover, near-duplicate of `4.6-testing-guide.md`.
- Removed `guides/INDEX.md` — a stale index referencing old numbered filenames (`09-QUICK_START.md`, `01-GETTING_STARTED.md`, ...) from a prior, never-finished renumbering. This file replaces it.
- `guides/README.md` was not actually a guides index — it was a lifecycle-hooks overview doc that had been dropped into the index's filename slot. Renamed to `4.14-lifecycle-hooks-overview.md` and given its own entry.
- `docs/quick-reference.md` (root, `ScopedResourceHandler` cheat-sheet) and `docs/guides/quick-reference.md` (lifecycle-hooks cheat-sheet) are different documents despite the identical filename — kept both, disambiguated as `1.1-quick-reference.md` and `4.15-lifecycle-hooks-quick-reference.md`.
- `docs/archive/` was left untouched — it's already explicitly "superseded docs, historical reference" and renumbering 39 archived files adds no value.
