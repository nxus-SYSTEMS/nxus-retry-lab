# Retry Lab scheduling broker comparison

Verdict · incomplete

Failure boundary · `postcommit-preack`

Fixture SHA-256 · `cfb8776866de2b07552a09964bf3f3b2c045d17fc1177252f274d0d9e0506cf9`

- rabbitmq naive · The scheduling checkpoint-loss exercise runs only protected JetStream.
- rabbitmq protected · The scheduling checkpoint-loss exercise runs only protected JetStream.
- jetstream naive · The scheduling checkpoint-loss exercise runs only protected JetStream.
- jetstream protected · Expected exactly one postcommit checkpoint observation.
- jetstream protected · Timed out awaiting checkpoint_observed. Inspect the retained evidence before retrying.

## rabbitmq · naive

Status · unstarted

- Final committed effect unknown.

## rabbitmq · protected

Status · unstarted

- Final committed effect unknown.

## jetstream · naive

Status · unstarted

- Final committed effect unknown.

## jetstream · protected

Status · incomplete

[Manifest](trials/jetstream/protected.manifest.json) · [Trace](trials/jetstream/protected.jsonl)

- Booking intent `booking-intent` at `2030-01-15T14:00:00Z` in `location-1` with resources patient-1, provider-1, room-1, equipment-1.
- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (stream sequence 1, consumer sequence 1, delivery count 1).
- Original worker exit at observation 9.
- Independent initial readback at observation 2. 0 appointment records and 0 resource allocation records.
- Application result at observation 8 (applied, booked, appointment `25e10d71211e41f8ba560da6736a87c1`).
- Final committed effect unknown.

