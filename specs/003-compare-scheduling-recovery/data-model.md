# Data model · Cross-broker scheduling recovery

[Clarified specification](spec.md) · [Evidence contract](contracts/comparison-evidence.md) · [Existing booking store](../../src/retry_lab/store.py)

| Entity | Identity and fields | Validation |
| --- | --- | --- |
| Scheduling comparison | Fresh comparison ID, scenario `scheduling`, fixture SHA-256, source revision and state, `postcommit-preack`, four broker/mode slot keys, evidence references and verdict | Exactly RabbitMQ and JetStream, each with naïve and protected slots. Match the fixture, canonical booking intent, checkpoint and common runtime across trials. Run IDs and transport destinations are distinct. |
| Trial | Comparison ID, run ID, broker, mode, broker-native destination, event and operation IDs, observed timeline and independent readbacks | Bind all observations to the same trial and match producer acceptance, original delivery and replacement delivery to their actual transport destination. An unstarted slot has a reason and carries no run or artifact references. |
| Booking intent | Existing versioned envelope. Operation type `book_appointment` with patient, provider, location, room, equipment and slot start. The scheduling seed is `{}`. | Use the A07 fixture and its single fixed 30-minute aligned, half-open UTC slot. Normalize the slot for semantic comparison. Preserve the exact validated request used for the wire-body hash. Within a trial the event, operation and wire bytes match across deliveries. |
| Appointment | Appointment ID, operation ID, patient ID, location ID, slot start | One independently read appointment at the checkpoint and after recovery. Compare the ID to the original within the trial. Compare booking attributes across trials without comparing their generated record IDs. |
| Resource allocation | Appointment ID, resource kind, resource ID, slot start | Exactly one each for patient, provider, room and equipment. Every record refers to the original appointment, fixture resource and slot. The recovered allocation set equals the checkpoint set. Capacity identity stays resource-and-slot scoped across locations in legacy controls. |
| Delivery result and durable metadata | Worker disposition and application result. Existing receipts, operation results and conflict observations from the store. | First delivery books the original appointment. Protected replay returns `booked` with the original `appointment_id` and disposition `replayed`. Naïve replay reports `resource_conflict` with disposition `applied` and adds no appointment or allocation. The expected protected receipt and stored successful result remain the same. The naïve booking has no protected receipt or operation result. |
| Independent snapshot | Sequence and phase, run namespace, independent PostgreSQL provenance, `appointments`, `allocations`, `receipts`, `results`, `conflicts` | Use the existing read-only repeatable-read store path. All five lists are empty in the initial snapshot. At the checkpoint and after recovery compare full booking and allocation values as well as counts. |

## Lifecycle

1. Validate the fixture and its source identity. Initialize each run with an empty scheduling seed and independently confirm there are zero appointment, allocation, receipt, result and conflict rows.
2. Publish once, observe acceptance and the first delivery, wait for the commit and checkpoint, and read the committed state while the original worker is paused. Confirm the original worker's exit before permitting the replacement.
3. Observe the matched redelivery, result, and acknowledgment attempt. Capture any separately observed broker confirmation. Independently read the recovered record set under the original trial identity.
4. Classify the slot and the four-slot result from attributed observations. Write a contained export before teardown. Reset releases only the confirmed owned project, and offline replay verifies the stored artifacts.

The approved incomplete exercise uses a separate protected JetStream trial and deliberately withholds the checkpoint observation. Its evidence retains only attributable facts. The other three slots are explicitly unstarted, and the final committed outcome for the affected trial is unknown.
