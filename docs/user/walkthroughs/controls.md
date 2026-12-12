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

## Broker comparison controls

These excerpts come from the reviewed local inventory comparison. The original captures and numbered SVG layers are separate. The rendered text retains the observed values and replaces machine-specific arguments with placeholders. [Qualification and provenance](../../../evidence/broker-comparison/qualification.json)

### Run and review four slots

Target 1 marks the comparison command. The four statuses identify RabbitMQ and JetStream in both modes, with the stock sequence for each trial. [Comparison walkthrough](ac-04-four-slot-report.md)

![Recorded four-slot inventory verdict and each stock sequence](../../../assets/ui/walkthroughs/broker-comparison/ac-04.png)
![Separate target marking the comparison command](../../../assets/ui/walkthroughs/broker-comparison/ac-04-annotation.svg)

### Read recorded observations offline

Target 1 marks the report command used after teardown. Trace the status and independent readback references to the original artifacts. [Offline review](ac-05-offline-review.md)

![Recorded offline command and four verified trial outcomes](../../../assets/ui/walkthroughs/broker-comparison/ac-05.png)
![Separate target marking the offline report command](../../../assets/ui/walkthroughs/broker-comparison/ac-05-annotation.svg)

### Confirm exact reset

Target 1 marks the reset command. The recorded result identifies the removed test project and the verified status of its retained export. [Scoped reset](ac-08-scoped-reset.md)

![Recorded opt-in start, exact reset and successful replay of the preserved export](../../../assets/ui/walkthroughs/broker-comparison/ac-08.png)
![Separate target marking the exact-name reset command](../../../assets/ui/walkthroughs/broker-comparison/ac-08-annotation.svg)

## Scheduling comparison controls

### Setup and selection

Control 1 highlights the scheduling selector in the owned three-service profile.

![Recorded startup and verified four-slot scheduling result](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-04.png)
![Separate control 1 annotation marking the scheduling comparison command](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-04-annotation.svg)

### Inspect the retained report

Control 1 marks the report command. The recorded view replays the comparison after scoped reset and labels the verdict as verified.

![Recorded reset and service-free report with a verified result](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-06.png)
![Separate control 1 annotation marking the retained report command](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-06-annotation.svg)

### Reset and recover

Control 1 marks the two matching project-name arguments required before removal. Keep the complete or incomplete export outside the project.

![Separate control 1 annotation marking exact-name reset in the original above](../../../assets/ui/walkthroughs/scheduling/scheduling-reset-annotation.svg)
