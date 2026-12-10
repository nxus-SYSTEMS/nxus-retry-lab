# Key decisions

Reviewed 2026-12-10 against the [Alpha plan](../../specs/001-retry-recovery-lab/plan.md).

- The lab uses one headless Python runner with RabbitMQ and PostgreSQL. Inventory is the first proof and scheduling reuses the same harness. [Architecture and scope](../../specs/001-retry-recovery-lab/plan.md#summary)
- Protected paths persist the receipt, stable result and business effect in one outer transaction. The supervisor witnesses the crash before acknowledgment and the verifier reads committed effects independently. [Storage and delivery design](../../specs/001-retry-recovery-lab/data-model.md#protected-delivery-lifecycle)
- Changed semantics under a reused identity end that delivery, preserve prior state, and allow valid later work. Uncertain experiments retain diagnostics for review. [Clarified behavior](../../specs/001-retry-recovery-lab/spec.md#clarifications)
- Both scenarios use invented fixtures, owned local resources and scoped reset. [Research decisions](../../specs/001-retry-recovery-lab/research.md)

The inherited `poc_demo` uses an in-memory synthetic adapter for scaffold compatibility. The native [task list](../../specs/001-retry-recovery-lab/tasks.md) tracks Alpha implementation work.
