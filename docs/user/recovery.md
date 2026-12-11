# Recovery and cleanup

Keep the export whenever a run fails or times out. The last observed phase shows where to investigate. A missing checkpoint, broker redelivery, or independent readback leaves a comparison incomplete. Diagnose the original run before retrying an ambiguous publish or commit. [A10 incomplete run](walkthroughs/a10-clean-checkout-evidence.md)

In the broker comparison, a JetStream replacement can wait for the original 30-second acknowledgment deadline. A recorded replacement acknowledgment attempt can still have an unknown broker receipt. Use the independent committed readbacks to assess inventory. Keep any supported contradiction visible when another trial lacks proof. [Incomplete trial walkthrough](walkthroughs/ac-06-incomplete-trial.md) · [Recorded partial result](../../evidence/broker-comparison/incomplete/report.md)

Use the same checkout and local Docker context to reset. Type the exact project name in both arguments. Review the announced scope before removing the owned lab.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

If ownership is refused, keep the ignored ownership file and investigate the original project and engine context. A future attempt gets a fresh output directory and new run namespaces. When requesting help, share the command name, phase, exit code, revision, and a reviewed synthetic trace excerpt. [Runbook diagnostics](../demo-runbook.md#diagnose-startup-run-or-cleanup-failures)

Run the report after teardown. For the broker comparison, pass the export directory or its `comparison.json` file. The offline command runs with the base locked install. Use this command for a retained example.

```sh
.venv/bin/retry-lab report --input evidence/broker-comparison/complete
```

For a valid report invocation, exit `0` indicates verified evidence, `1` an observed contradiction in complete matched evidence, and `2` missing, unmatched, or unusable proof. [Broker comparison replay](../demo-runbook.md#replay-the-broker-comparison) · [Alpha offline review](../demo-runbook.md#review-the-evidence-offline)
