# Command control captures

The original PNGs preserve the local rendered CLI excerpts. Numbered SVG layers are separate so the text in each original remains visible. Positions are measured on the 1000 by 560 originals. [Visual manifest](../../../assets/ui/walkthroughs/manifest.json)

## Launch and compare

For the local operator, target 1 marks the list of commands. `start` sets up the owned lab, `run` runs one mode, and `compare` runs paired modes. Use the original output path for each completed bundle. [Start and compare](../../demo-runbook.md#start-the-lab-and-run-both-comparisons)

![Recorded help output listing start, run, compare, reset and report](../../../assets/ui/walkthroughs/run-controls.png)
![Separate numbered annotation targeting the list of available commands](../../../assets/ui/walkthroughs/run-controls-annotation.svg)

## Inspect observations

For the reviewer, targets 1 and 2 mark independent checkpoint and completion observations in the verified inventory and scheduling reports. The capture is a recorded replay. Follow the sidecar reports and raw traces to read the durable rows. [Inventory](../../../evidence/inventory/report.md) · [Scheduling](../../../evidence/scheduling/report.md)

![Recorded offline terminal output with verified status and independent readback references 9 and 16 for both scenarios](../../../assets/ui/walkthroughs/record-inspection.png)
![Separate numbered annotations targeting the two independent readback rows](../../../assets/ui/walkthroughs/record-inspection-annotation.svg)

## Reset and recover

For the local operator, target 1 marks exact project confirmation. Target 2 covers the incomplete status, the reported missing observations, and exit code 2. The excerpt records an actual executed partial run. [Reproduction and recovery](a10-clean-checkout-evidence.md)

![Recorded exact project confirmation and incomplete replay exit code 2](../../../assets/ui/walkthroughs/reset-recovery.png)
![Separate numbered annotations targeting reset confirmation and incomplete report outcome](../../../assets/ui/walkthroughs/reset-recovery-annotation.svg)
