# Retry Lab broker comparison

Verdict · verified

## rabbitmq · naive

Status · verified

[Manifest](trials/rabbitmq/naive.manifest.json) · [Trace](trials/rabbitmq/naive.jsonl)

- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (channel tag 1, redelivered false).
- Delivery 2 at observation 13 (channel tag 1, redelivered true).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. Stock 10 with 0 reservation records.
- Independent at checkpoint readback at observation 10. Stock 9 with 1 reservation records.
- Independent after recovery readback at observation 18. Stock 8 with 2 reservation records.
- Application result at observation 8 (applied, reserved, reservation `fee8e3ba618d44fabcd0a5f1c85fbf00`).
- Application result at observation 15 (applied, reserved, reservation `1a9268ebca024366815c68a90dfbbbb3`).
- Replacement acknowledgment attempt at observation 16. Broker receipt unknown at observation 17.

## rabbitmq · protected

Status · verified

[Manifest](trials/rabbitmq/protected.manifest.json) · [Trace](trials/rabbitmq/protected.jsonl)

- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (channel tag 1, redelivered false).
- Delivery 2 at observation 13 (channel tag 1, redelivered true).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. Stock 10 with 0 reservation records.
- Independent at checkpoint readback at observation 10. Stock 9 with 1 reservation records.
- Independent after recovery readback at observation 18. Stock 9 with 1 reservation records.
- Application result at observation 8 (applied, reserved, reservation `fd1cad94f7a94ff8a77a3c7b139af67a`).
- Application result at observation 15 (replayed, reserved, reservation `fd1cad94f7a94ff8a77a3c7b139af67a`).
- Replacement acknowledgment attempt at observation 16. Broker receipt unknown at observation 17.

## jetstream · naive

Status · verified

[Manifest](trials/jetstream/naive.manifest.json) · [Trace](trials/jetstream/naive.jsonl)

- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (stream sequence 1, consumer sequence 1, delivery count 1).
- Delivery 2 at observation 13 (stream sequence 1, consumer sequence 2, delivery count 2).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. Stock 10 with 0 reservation records.
- Independent at checkpoint readback at observation 10. Stock 9 with 1 reservation records.
- Independent after recovery readback at observation 18. Stock 8 with 2 reservation records.
- Application result at observation 8 (applied, reserved, reservation `f70a32996db04103ab7920a899ebc918`).
- Application result at observation 15 (applied, reserved, reservation `10f4b3ac41cb4ac18a1117745cb7a915`).
- Replacement acknowledgment attempt at observation 16. Broker receipt confirmed at observation 17.

## jetstream · protected

Status · verified

[Manifest](trials/jetstream/protected.manifest.json) · [Trace](trials/jetstream/protected.jsonl)

- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Delivery 1 at observation 6 (stream sequence 1, consumer sequence 1, delivery count 1).
- Delivery 2 at observation 13 (stream sequence 1, consumer sequence 2, delivery count 2).
- Postcommit checkpoint at observation 9.
- Original worker exit at observation 11.
- Independent initial readback at observation 2. Stock 10 with 0 reservation records.
- Independent at checkpoint readback at observation 10. Stock 9 with 1 reservation records.
- Independent after recovery readback at observation 18. Stock 9 with 1 reservation records.
- Application result at observation 8 (applied, reserved, reservation `0e93e278738b4d68bb5ed0d688158861`).
- Application result at observation 15 (replayed, reserved, reservation `0e93e278738b4d68bb5ed0d688158861`).
- Replacement acknowledgment attempt at observation 16. Broker receipt confirmed at observation 17.

