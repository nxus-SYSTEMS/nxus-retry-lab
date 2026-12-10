# Inventory observation timeline

Recorded replay of the source-bound A01/A02 comparison.

## Naive

Source revision `475ad6765cebfe0b34fc11038c0c02c443143c84` · run `45d5c91fdb38494099e87ee40de6bdb7`.

[Observed sequence](../evidence/inventory/naive.jsonl)

| Observation | Elapsed ms | Evidence |
| ---: | ---: | --- |
| 3 | 73 | publish confirmed |
| 5 | 271 | delivery received · original delivery |
| 7 | 285 | delivery result · applied |
| 8 | 285 | checkpoint observed |
| 9 | 294 | readback observed · at_checkpoint: stock 9, 1 reservation(s) |
| 10 | 296 | worker exited |
| 12 | 494 | delivery received · broker redelivery |
| 14 | 508 | delivery result · applied |
| 16 | 516 | readback observed · after_recovery: stock 8, 2 reservation(s) |
| 17 | 530 | worker exited |

## Protected

Source revision `475ad6765cebfe0b34fc11038c0c02c443143c84` · run `1e24c7ddbfae435f8d8b11cef31dc79d`.

[Observed sequence](../evidence/inventory/protected.jsonl)

| Observation | Elapsed ms | Evidence |
| ---: | ---: | --- |
| 3 | 70 | publish confirmed |
| 5 | 265 | delivery received · original delivery |
| 7 | 280 | delivery result · applied |
| 8 | 280 | checkpoint observed |
| 9 | 288 | readback observed · at_checkpoint: stock 9, 1 reservation(s) |
| 10 | 289 | worker exited |
| 12 | 493 | delivery received · broker redelivery |
| 14 | 506 | delivery result · replayed |
| 16 | 516 | readback observed · after_recovery: stock 9, 1 reservation(s) |
| 17 | 529 | worker exited |

