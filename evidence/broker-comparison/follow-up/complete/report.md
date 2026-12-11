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
- Application result at observation 8 (applied, reserved, reservation `d9032d34a81c407f971eacae46b35152`).
- Application result at observation 15 (applied, reserved, reservation `68f96207c88246cdb5057616c559f20c`).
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
- Application result at observation 8 (applied, reserved, reservation `aefb684e806c439fa3ae9edfd86509b1`).
- Application result at observation 15 (replayed, reserved, reservation `aefb684e806c439fa3ae9edfd86509b1`).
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
- Application result at observation 8 (applied, reserved, reservation `201c2064d6d344978d5ff38f530a4b15`).
- Application result at observation 15 (applied, reserved, reservation `1df7c35d10b74050a541a8b25541374d`).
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
- Application result at observation 8 (applied, reserved, reservation `4b1f5a3d915d49548f9cd011c8a1e810`).
- Application result at observation 15 (replayed, reserved, reservation `4b1f5a3d915d49548f9cd011c8a1e810`).
- Replacement acknowledgment attempt at observation 16. Broker receipt confirmed at observation 17.

