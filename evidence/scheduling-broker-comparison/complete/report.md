# Retry Lab scheduling broker comparison

Verdict · verified

Failure boundary · `postcommit-preack`

Fixture SHA-256 · `cfb8776866de2b07552a09964bf3f3b2c045d17fc1177252f274d0d9e0506cf9`

## rabbitmq · naive

Status · verified

[Manifest](trials/rabbitmq/naive.manifest.json) · [Trace](trials/rabbitmq/naive.jsonl)

- Booking intent `booking-intent` at `2030-01-15T14:00:00Z` in `location-1` with resources patient-1, provider-1, room-1, equipment-1.
- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (channel tag 1, redelivered false).
- Delivery 2 at observation 13 (channel tag 1, redelivered true).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. 0 appointment records and 0 resource allocation records.
- Independent at checkpoint readback at observation 10. 1 appointment records and 4 resource allocation records. Appointment `fb2bb1d9c1884064bdabd2171e993631`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Independent after recovery readback at observation 18. 1 appointment records and 4 resource allocation records. Appointment `fb2bb1d9c1884064bdabd2171e993631`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Application result at observation 8 (applied, booked, appointment `fb2bb1d9c1884064bdabd2171e993631`).
- Application result at observation 15 (applied, resource_conflict).
- Replacement acknowledgment attempt at observation 16. Broker receipt unknown at observation 17.

## rabbitmq · protected

Status · verified

[Manifest](trials/rabbitmq/protected.manifest.json) · [Trace](trials/rabbitmq/protected.jsonl)

- Booking intent `booking-intent` at `2030-01-15T14:00:00Z` in `location-1` with resources patient-1, provider-1, room-1, equipment-1.
- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (channel tag 1, redelivered false).
- Delivery 2 at observation 13 (channel tag 1, redelivered true).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. 0 appointment records and 0 resource allocation records.
- Independent at checkpoint readback at observation 10. 1 appointment records and 4 resource allocation records. Appointment `61e9cea3739a4f018a0b2cd240f7f577`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Independent after recovery readback at observation 18. 1 appointment records and 4 resource allocation records. Appointment `61e9cea3739a4f018a0b2cd240f7f577`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Application result at observation 8 (applied, booked, appointment `61e9cea3739a4f018a0b2cd240f7f577`).
- Application result at observation 15 (replayed, booked, appointment `61e9cea3739a4f018a0b2cd240f7f577`).
- Replacement acknowledgment attempt at observation 16. Broker receipt unknown at observation 17.

## jetstream · naive

Status · verified

[Manifest](trials/jetstream/naive.manifest.json) · [Trace](trials/jetstream/naive.jsonl)

- Booking intent `booking-intent` at `2030-01-15T14:00:00Z` in `location-1` with resources patient-1, provider-1, room-1, equipment-1.
- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (stream sequence 1, consumer sequence 1, delivery count 1).
- Delivery 2 at observation 13 (stream sequence 1, consumer sequence 2, delivery count 2).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. 0 appointment records and 0 resource allocation records.
- Independent at checkpoint readback at observation 10. 1 appointment records and 4 resource allocation records. Appointment `c54fb0fb9a2e4b979c3d4ba3bf07897f`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Independent after recovery readback at observation 18. 1 appointment records and 4 resource allocation records. Appointment `c54fb0fb9a2e4b979c3d4ba3bf07897f`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Application result at observation 8 (applied, booked, appointment `c54fb0fb9a2e4b979c3d4ba3bf07897f`).
- Application result at observation 15 (applied, resource_conflict).
- Replacement acknowledgment attempt at observation 16. Broker receipt confirmed at observation 17.

## jetstream · protected

Status · verified

[Manifest](trials/jetstream/protected.manifest.json) · [Trace](trials/jetstream/protected.jsonl)

- Booking intent `booking-intent` at `2030-01-15T14:00:00Z` in `location-1` with resources patient-1, provider-1, room-1, equipment-1.
- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (stream sequence 1, consumer sequence 1, delivery count 1).
- Delivery 2 at observation 13 (stream sequence 1, consumer sequence 2, delivery count 2).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. 0 appointment records and 0 resource allocation records.
- Independent at checkpoint readback at observation 10. 1 appointment records and 4 resource allocation records. Appointment `348da6ed62db418398b65448e5eeb588`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Independent after recovery readback at observation 18. 1 appointment records and 4 resource allocation records. Appointment `348da6ed62db418398b65448e5eeb588`. Allocations equipment equipment-1, patient patient-1, provider provider-1, room room-1.
- Application result at observation 8 (applied, booked, appointment `348da6ed62db418398b65448e5eeb588`).
- Application result at observation 15 (replayed, booked, appointment `348da6ed62db418398b65448e5eeb588`).
- Replacement acknowledgment attempt at observation 16. Broker receipt confirmed at observation 17.

