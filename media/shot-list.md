# Producer shot list — inventory kickoff

1. Introduce the synthetic ten-unit fixture and one-unit reservation.
2. Show the recorded postcommit checkpoint, then the worker exit and actual broker redelivery.
3. Compare independent readbacks for naïve stock 8 with two reservations and protected stock 9 with one.
4. Show that protected replay returned the original reservation identifier.

Use [the observed timeline](observed-timeline.md) and [scene references](scene-evidence.json) as recorded replay. Add scheduling and the full package after the remaining cases are verified.
