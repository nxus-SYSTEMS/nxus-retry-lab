# User stories

The native feature specification holds the supplied stories and acceptance detail. Persona selection remains pending. [Specification](../../specs/001-retry-recovery-lab/spec.md) · [Persona and test trace](../internal/persona-story-test-index.md)

| Native story | Intake origin | Persona mapping | Exercised cases |
| --- | --- | --- | --- |
| [ST-01 · Inventory redelivery](../../specs/001-retry-recovery-lab/spec.md#user-story-1--reproduce-a-committed-change-before-acknowledgment-p1) | Supplied | Integration engineer pending | [A01–A02](../../evidence/inventory/report.md) |
| [ST-02 · Request identity and recovery](../../specs/001-retry-recovery-lab/spec.md#user-story-2--distinguish-replay-changed-input-and-new-intent-p1) | Supplied | Application engineer pending | [A03–A06](../../evidence/inventory/identity-verification.json) |
| [ST-03 · Scheduling replay and contention](../../specs/001-retry-recovery-lab/spec.md#user-story-3--distinguish-booking-replay-from-resource-contention-p2) | Supplied | Scheduling engineer pending | [A07](../../evidence/scheduling/report.md) · [A08–A09](../../evidence/scheduling/capacity-verification.json) |
| [ST-04 · Reproduction and evidence](../../specs/001-retry-recovery-lab/spec.md#user-story-4--rerun-the-proof-or-review-its-recorded-evidence-p3) | Supplied | Reviewer or demo producer pending | [A10](../../evidence/qualification/clean-checkout.json) |

Support/Admin is an inferred and deferred Persona mapping. [Native pending entry](../../specs/001-retry-recovery-lab/spec.md#edge-cases) · [Persona placeholders](personas.md)

See the [local intake index](RFP/README.md) and [native implementation tasks](../../specs/001-retry-recovery-lab/tasks.md).
