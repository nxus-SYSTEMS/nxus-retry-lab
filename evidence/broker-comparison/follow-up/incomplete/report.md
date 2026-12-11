# Retry Lab broker comparison

Verdict · incomplete

- rabbitmq naive · The checkpoint-loss exercise runs only protected JetStream.
- rabbitmq protected · The checkpoint-loss exercise runs only protected JetStream.
- jetstream naive · The checkpoint-loss exercise runs only protected JetStream.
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

- Publisher attempt at observation 3. Broker acceptance at observation 4.
- Independent initial readback at observation 2. Stock 10 with 0 reservation records.
- Final committed effect unknown.

