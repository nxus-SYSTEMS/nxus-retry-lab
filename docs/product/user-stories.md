# User stories

## Cross-broker scheduling

| Story | Intended role and origin | Cases |
| --- | --- | --- |
| [US1 · Protected recovery](../../specs/003-compare-scheduling-recovery/spec.md#user-story-1--verify-protected-booking-recovery-p1) | Scheduling engineer pending. Supplied four-trial brief and existing A07 control. | AC-01 and AC-02 |
| [US2 · Naïve control](../../specs/003-compare-scheduling-recovery/spec.md#user-story-2--set-the-naïve-control-alongside-protected-recovery-p2) | Application engineer pending. Inferred from the scheduling negative control and supported RabbitMQ controls. | AC-03–AC-05 |
| [US3 · Reproduce and review](../../specs/003-compare-scheduling-recovery/spec.md#user-story-3--reproduce-and-review-the-result-p3) | Reviewer and Support/Admin pending. Inferred from offline replay and scoped recovery requirements. | AC-06–AC-08 |

AC-05 reuses the RabbitMQ capacity and slot-change walkthroughs. AC-08 reuses archived inventory review. [Contention](../user/walkthroughs/a08-resource-contention.md) · [Changed slot](../user/walkthroughs/a09-changed-slot.md) · [Inventory replay](../user/walkthroughs/ac-05-offline-review.md)

## Broker comparison

The native scope and acceptance detail are in the [broker comparison specification](../../specs/002-compare-broker-recovery/spec.md). Story origin records where each need came from. Named Persona selection and human validation remain pending. [Persona and test trace](../internal/persona-story-test-index.md)

| Native story | Origin | Persona mapping | Case evidence |
| --- | --- | --- | --- |
| [US1 · Protected recovery](../../specs/002-compare-broker-recovery/spec.md#user-story-1--verify-protected-recovery-across-both-brokers-p1) | Supplied broker comparison goal, using the Alpha inventory story | Integration engineer pending | [AC-01 · Shared checkpoint](../user/walkthroughs/ac-01-shared-checkpoint.md) · [AC-02 · Protected replay](../user/walkthroughs/ac-02-protected-recovery.md) · [Live comparison record](../../evidence/broker-comparison/complete/comparison.json) |
| [US2 · Duplicate effect](../../specs/002-compare-broker-recovery/spec.md#user-story-2--show-the-duplicate-effect-in-the-control-p2) | Inferred from the Alpha inventory negative control | Application engineer pending | [AC-03 · Naïve control](../user/walkthroughs/ac-03-naive-control.md) · [AC-04 · Four-slot comparison](../user/walkthroughs/ac-04-four-slot-report.md) · [Live report](../../evidence/broker-comparison/complete/report.md) |
| [US3 · Reproduction and review](../../specs/002-compare-broker-recovery/spec.md#user-story-3--reproduce-or-review-the-comparison-p2) | Inferred from the Alpha evidence and reproduction story | Reviewer or demo producer pending | AC-05 and AC-08 · [Clean-checkout replay and scoped reset](../../evidence/broker-comparison/qualification.json). AC-06 · [Real incomplete JetStream trial](../../evidence/broker-comparison/incomplete/comparison.json). AC-07 · [Deterministic contradiction test](../../tests/test_broker_comparison_evidence.py). |

Support/Admin mapping is inferred from US3’s reset and incomplete-run review. The workflow and evidence were exercised on the qualified host. Confirm the instructions, ownership refusals and recovery cues with the intended role once a Persona is selected. [Persona placeholders](personas.md) · [US3 recovery acceptance](../../specs/002-compare-broker-recovery/spec.md#user-story-3--reproduce-or-review-the-comparison-p2)

[Requirements checklist](../../specs/002-compare-broker-recovery/checklists/requirements.md) · [Native implementation tasks](../../specs/002-compare-broker-recovery/tasks.md)

## Earlier Alpha

The native feature specification holds the supplied stories and acceptance detail. Persona selection remains pending. [Specification](../../specs/001-retry-recovery-lab/spec.md) · [Persona and test trace](../internal/persona-story-test-index.md)

| Native story | Intake origin | Persona mapping | Exercised cases |
| --- | --- | --- | --- |
| [ST-01 · Inventory redelivery](../../specs/001-retry-recovery-lab/spec.md#user-story-1--reproduce-a-committed-change-before-acknowledgment-p1) | Supplied | Integration engineer pending | [A01–A02](../../evidence/inventory/report.md) |
| [ST-02 · Request identity and recovery](../../specs/001-retry-recovery-lab/spec.md#user-story-2--distinguish-replay-changed-input-and-new-intent-p1) | Supplied | Application engineer pending | [A03–A06](../../evidence/inventory/identity-verification.json) |
| [ST-03 · Scheduling replay and contention](../../specs/001-retry-recovery-lab/spec.md#user-story-3--distinguish-booking-replay-from-resource-contention-p2) | Supplied | Scheduling engineer pending | [A07](../../evidence/scheduling/report.md) · [A08–A09](../../evidence/scheduling/capacity-verification.json) |
| [ST-04 · Reproduction and evidence](../../specs/001-retry-recovery-lab/spec.md#user-story-4--rerun-the-proof-or-review-its-recorded-evidence-p3) | Supplied | Reviewer or demo producer pending | [A10](../../evidence/qualification/clean-checkout.json) |

Support/Admin is an inferred and deferred Persona mapping. [Native pending entry](../../specs/001-retry-recovery-lab/spec.md#edge-cases) · [Persona placeholders](personas.md)

See the [local intake index](RFP/README.md) and [native implementation tasks](../../specs/001-retry-recovery-lab/tasks.md).
