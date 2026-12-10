# Recovery and cleanup

Keep the export whenever a run fails or times out. The last observed phase shows where to investigate. A missing checkpoint, broker redelivery, or independent readback leaves a comparison incomplete. Diagnose the original run before retrying an ambiguous publish or commit. [A10 incomplete run](walkthroughs/a10-clean-checkout-evidence.md)

Use the same checkout and local Docker context to reset. Type the exact project name in both arguments. Review the announced scope before removing the owned lab.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

If ownership is refused, keep the ignored ownership file and investigate the original project and engine context. A future attempt gets a fresh output directory and new run namespaces. When requesting help, share the command name, phase, exit code, revision, and a reviewed synthetic trace excerpt. [Runbook diagnostics](../demo-runbook.md#diagnose-startup-run-or-cleanup-failures)

Run the report against the retained bundle after teardown. Exit 0 indicates verified evidence, exit 1 an observed contradiction, and exit 2 insufficient or unusable evidence. [Offline review](../demo-runbook.md#review-the-evidence-offline)
