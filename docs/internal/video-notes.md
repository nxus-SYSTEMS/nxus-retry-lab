# Video production notes

## Scheduling comparison demo script

Updated 2026-12-12 for clean execution revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. Use the terminal excerpts and the retained evidence to keep the walkthrough within five minutes. [Scheduling runbook](../demo-runbook.md#compare-scheduling-on-rabbitmq-and-jetstream) · [Qualification](../../evidence/scheduling-broker-comparison/qualification.json)

| Time | Show |
| --- | --- |
| 0:00–0:40 | Introduce the synthetic A07 appointment, four resources, and the shared post-commit crash point. Show local startup and the scheduling selector. |
| 0:40–2:10 | Use all four verified slots. Compare the RabbitMQ flag with JetStream delivery count. Show one protected replay ID and a naïve capacity conflict. |
| 2:10–3:20 | Show the same appointment and four allocation rows at the parked checkpoint and after recovery. Reset the owned project and replay the complete bundle. |
| 3:20–4:40 | Show the real partial capture and exit 2. Identify what was observed, which checkpoint was withheld, and why the final effect is unknown. Link the separately labeled synthetic exit 1 case. |

For a short team exercise, copy the synthetic payload in memory and change the timestamp from ``2030-01-15T14:00:00Z`` to ``2030-01-15T09:00:00-05:00``. Compare ``Envelope.to_bytes()`` and ``Envelope.operation_semantics()``. The wire bytes differ while the canonical booking intent is the same. [Executable verifier case](../../tests/test_broker_comparison_evidence.py) · [Setup and review controls](../user/walkthroughs/controls.md#scheduling-comparison-controls)

Reviewed 2026-12-10 against clean integrated source `15772f7664d7c6c2379a2f0809b01a95932b2aae`. The local 3:30 producer package contains a [script](../../media/script.md), [captions](../../media/captions.vtt), [shot list and specific capture cues](../../media/shot-list.md), [editable diagram and text equivalent](../../media/architecture.md), and [observed timeline](../../media/observed-timeline.md).

- Open with inventory. The broker marked the original message redelivered in each leg. Independent readback ended with two naïve reservations and one protected reservation. The protected path returned the original ID. [Inventory replay](../../evidence/inventory/report.md)
- Continue with scheduling. Each leg retained one appointment and four allocations. Naïve replay returned a resource conflict and protected replay recovered the original appointment. The refreshed A08 evidence binds twelve executed cases to their run IDs and shows zero losing allocations in contested cases. The original changed-slot replay keeps its recorded revision. [Scheduling replay](../../evidence/scheduling/report.md) · [A08 run identities](../../evidence/qualification/scheduling-controls-a08.json) · [Changed-slot record](../../evidence/scheduling/capacity-verification.json)
- Close with offline verification. Both complete comparisons verified after reset. The separate partial run with a withheld checkpoint returned 2. [Clean-checkout result](../../evidence/qualification/clean-checkout.json) · [Partial report](../../evidence/qualification/incomplete/report.md)
- Keep the scene classifications and the synthetic-only framing. Each still is a recorded replay. The [scene manifest](../../media/scene-evidence.json) binds the stills to their source revisions and actual observations. See the [runbook](../demo-runbook.md) for a live insert and the [as-built architecture](as-built/architecture.md) for the transaction boundary.

A rendered video, external distribution and audience acceptance remain pending. [Local review handoff](../product/next-steps.md)


## Broker comparison demo script

Updated 2026-12-10 from clean execution revision `087694e380544bde45a803f9e8055bc105ba52ff`. Target length is 4:30. Use the [runbook](../demo-runbook.md#compare-rabbitmq-and-jetstream), [complete recorded result](../../evidence/broker-comparison/complete/report.md) and [checkpoint-loss result](../../evidence/broker-comparison/incomplete/report.md).

| Time | On screen and narration |
| --- | --- |
| 0:00–0:40 | Show the reviewed revision, CPython 3.11.13 and the three pinned local images. Start the comparison profile on its own project and show the Ready output. “Each of four trials starts with ten units and a single one-unit request.” |
| 0:40–1:25 | Show `compare-brokers` and its first progress. Open the recorded checkpoint and exit observations. “The original worker committed stock nine and one reservation, then stopped before acknowledging the delivery. PostgreSQL readback is independent of the worker.” |
| 1:25–2:25 | Show the RabbitMQ redelivery flag and JetStream stream sequence and delivery counts. Label the cut **Recorded replay**. “The full clean command took 62.6 seconds. Two JetStream trials waited for their 30-second acknowledgment deadlines before redelivery.” |
| 2:25–3:15 | Open the four-slot report. “Both naïve trials ended with eight units and two reservations. Both protected trials kept nine units and returned the original reservation ID. The acknowledgment attempt is a separate observation from the database result.” |
| 3:15–4:00 | Show the exact-name reset and run `report --input` on the export after the owned services stop. “The reader recomputes the verified result from the retained observations.” |
| 4:00–4:30 | Replay the incomplete bundle. “Exit two identifies the missing checkpoint and leaves the final effect unknown.” Close with the link to the [synthetic modification exercise](../demo-runbook.md#team-exercise-with-a-synthetic-request). |

The comparison clip uses the qualified local macOS ARM64 capture. Keep the live invocation, recorded replay and synthetic verifier exercise visibly labeled. Exported paths and credentials stay out of frame. [Clean capture timings and results](../../evidence/broker-comparison/qualification.json)
