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
- Application result at observation 8 (applied, reserved, reservation `19ad2ddfba874edb9ddcf7cf9a8ef652`).
- Application result at observation 15 (applied, reserved, reservation `9332af766adc49b49d78c60b3ed48261`).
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
- Application result at observation 8 (applied, reserved, reservation `e29874cbbc5f4335a7d55f22cdd78f3e`).
- Application result at observation 15 (replayed, reserved, reservation `e29874cbbc5f4335a7d55f22cdd78f3e`).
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
- Application result at observation 8 (applied, reserved, reservation `049cf6f78a324b339077e8aa3fd4ea79`).
- Application result at observation 15 (applied, reserved, reservation `bb9a243afe5f40e6afe1d48314a20f29`).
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
- Application result at observation 8 (applied, reserved, reservation `011d08e139ee4104a6aea53a9fd2e25d`).
- Application result at observation 15 (replayed, reserved, reservation `011d08e139ee4104a6aea53a9fd2e25d`).
- Replacement acknowledgment attempt at observation 16. Broker receipt confirmed at observation 17.

