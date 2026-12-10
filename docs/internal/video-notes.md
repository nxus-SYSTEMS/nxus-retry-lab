# Video production notes

Reviewed 2026-12-10 against clean integrated source `15772f7664d7c6c2379a2f0809b01a95932b2aae`. The local 3:30 producer package contains a [script](../../media/script.md), [captions](../../media/captions.vtt), [shot list and specific capture cues](../../media/shot-list.md), [editable diagram and text equivalent](../../media/architecture.md), and [observed timeline](../../media/observed-timeline.md).

- Open with inventory. The broker marked the original message redelivered in each leg. Independent readback ended with two naïve reservations and one protected reservation. The protected path returned the original ID. [Inventory replay](../../evidence/inventory/report.md)
- Continue with scheduling. Each leg retained one appointment and four allocations. Naïve replay returned a resource conflict and protected replay recovered the original appointment. Real contention tests retained zero losing allocations. [Scheduling replay](../../evidence/scheduling/report.md) · [Capacity controls](../../evidence/scheduling/capacity-verification.json)
- Close with offline verification. Both complete comparisons verified after reset. The separate partial run with a withheld checkpoint returned 2. [Clean-checkout result](../../evidence/qualification/clean-checkout.json) · [Partial report](../../evidence/qualification/incomplete/report.md)
- Keep the scene classifications and the synthetic-only framing. Each still is a recorded replay. The [scene manifest](../../media/scene-evidence.json) binds the stills to their source revisions and actual observations. See the [runbook](../demo-runbook.md) for a live insert and the [as-built architecture](as-built/architecture.md) for the transaction boundary.

A rendered video, external distribution and audience acceptance remain pending. [Local review handoff](../product/next-steps.md)
