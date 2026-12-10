# Observed retry lab timelines

All observations below are recorded replay. Elapsed milliseconds are relative to each run’s supervisor trace. Use the sequence numbers to find raw observations in the linked JSON Lines files.

## Inventory A01–A02

- [naive trace](../evidence/inventory/naive.jsonl) · revision `475ad6765cebfe0b34fc11038c0c02c443143c84` · run `45d5c91fdb38494099e87ee40de6bdb7`.
- [protected trace](../evidence/inventory/protected.jsonl) · revision `475ad6765cebfe0b34fc11038c0c02c443143c84` · run `1e24c7ddbfae435f8d8b11cef31dc79d`.

| Observation | Event | Naïve ms | Protected ms |
| ---: | --- | ---: | ---: |
| 3 | RabbitMQ confirmed the persistent publish | 73 | 70 |
| 5 | Original delivery | 271 | 265 |
| 6 | Outer commit | 285 | 280 |
| 8 | Post-commit, pre-acknowledgment checkpoint | 285 | 280 |
| 9 | Independent readback at the checkpoint | 294 | 288 |
| 10 | First worker exited after forced stop | 296 | 289 |
| 11 | Replacement worker ready | 494 | 493 |
| 12 | Broker-marked redelivery of the same identities and body digest | 494 | 493 |
| 14 | Application result after redelivery | 508 | 506 |
| 15 | Client acknowledgment attempted. Broker receipt unknown | 508 | 506 |
| 16 | Independent readback after recovery | 516 | 516 |
| 18 | Run finished | 530 | 529 |

Independent readback at observation 9 showed stock 9 and one reservation in both modes. At observation 16, naïve ended with stock 8 and two reservation IDs. Protected ended with stock 9 and the original reservation ID, which the replacement returned at observation 14.

## Scheduling A07

- [naive trace](../evidence/scheduling/naive.jsonl) · revision `42ac32f31dd16eca922a5083f90c039b86df95b8` · run `8d371da323024145b853c7adfc378437`.
- [protected trace](../evidence/scheduling/protected.jsonl) · revision `42ac32f31dd16eca922a5083f90c039b86df95b8` · run `88748d8649cf4273a716b771ed321fea`.

| Observation | Event | Naïve ms | Protected ms |
| ---: | --- | ---: | ---: |
| 3 | RabbitMQ confirmed the persistent publish | 75 | 65 |
| 5 | Original delivery | 273 | 268 |
| 6 | Outer commit | 289 | 286 |
| 8 | Post-commit, pre-acknowledgment checkpoint | 289 | 286 |
| 9 | Independent readback at the checkpoint | 298 | 297 |
| 10 | First worker exited after forced stop | 299 | 299 |
| 11 | Replacement worker ready | 489 | 509 |
| 12 | Broker-marked redelivery of the same identities and body digest | 489 | 509 |
| 14 | Application result after redelivery | 505 | 523 |
| 15 | Client acknowledgment attempted. Broker receipt unknown | 505 | 523 |
| 16 | Independent readback after recovery | 515 | 533 |
| 18 | Run finished | 525 | 546 |

Observations 9 and 16 showed one appointment and its four original allocations in each mode. At observation 14, the naïve redelivery returned `resource_conflict`. Protected returned its original successful appointment ID.

## Clean checkout and incomplete run A10

The clean checkout at `9425cabb99d1cda3738346fcef20d8e5d617b65f` completed both comparisons, reset the owned project, and verified the saved results offline. [Qualification record](../evidence/qualification/clean-checkout.json)

The separate incomplete run `f5f6177dc7fc4cfab9982be6246a939d` confirmed publication at observation 3, recorded the worker’s commit report at observation 6, and confirmed forced exit at observation 8. At observation 9, the run recorded `Timed out awaiting checkpoint_observed.` The trace contains no independent readback, and the offline report returned `2`. [Incomplete trace](../evidence/qualification/incomplete/naive.jsonl) · [Partial comparison](../evidence/qualification/incomplete/comparison.json)
