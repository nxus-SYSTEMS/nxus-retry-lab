# Retry lab producer script

Target runtime **3:30**. Read the narration at a steady pace and leave the remaining cue time for the screen. The diagram is an illustration. All presented outcomes are recorded replay of synthetic lab runs. Use the [shot list and capture instructions](shot-list.md), [WebVTT captions](captions.vtt), and [scene evidence](scene-evidence.json).

## 00:00–00:28 · The commit and acknowledgment boundary

Scene `architecture` · illustration

A worker can commit a business change and stop before it acknowledges the message.

RabbitMQ can then redeliver that message. The database already has the committed change.

The lab uses RabbitMQ, PostgreSQL and a supervisor that stops the worker at this exact boundary.

An independent PostgreSQL connection checks what committed before and after recovery.

## 00:28–01:00 · One inventory request and a real worker stop

Scene `inventory-checkpoint` · recorded replay

The inventory fixture starts with ten units. Each mode gets one request to reserve one unit.

The broker confirms one persistent publish. The first worker commits, then parks before ack.

At the checkpoint, each independent read shows nine units and one reservation.

The supervisor confirms the forced exit. A replacement receives the same event, intent and body, with the broker’s redelivery flag.

## 01:00–01:36 · Inventory effects after redelivery

Scene `inventory-outcome` · recorded replay

The naïve worker applies the request again. Stock drops to eight with two reservation IDs.

The protected run ends at nine with one reservation and returns its original ID.

One transaction committed its receipt, stable result and reservation together.

The second delivery reuses that result. The independent rows show the difference.

The trace shows a client acknowledgment attempt. Broker receipt remains unknown.

## 01:36–02:00 · One synthetic slot and four allocations

Scene `scheduling-checkpoint` · recorded replay

The scheduling fixture books one synthetic slot. It reserves patient, provider, room and equipment.

At the checkpoint, each mode has one appointment and four allocations in the committed database.

The supervisor repeats the same worker stop. The broker marks the replacement delivery as a redelivery of the original message.

## 02:00–02:35 · The same booking and two different answers

Scene `scheduling-outcome` · recorded replay

After recovery, each mode still has its original appointment and the same four allocations.

The naïve retry returns a resource conflict. The slots it asks for are already occupied.

Protected replay returns the original success and the original appointment ID.

The record count tells us the booking survived. The returned result tells us what the caller learns.

## 02:35–02:57 · Capacity contention and changed intent

Scene `scheduling-controls` · recorded replay

Separate capacity tests start two workers together for independent, competing requests.

A shared slot admits one booking. An otherwise valid adjacent slot can still book.

Reusing an operation ID for a changed slot records an identity conflict and preserves the original appointment and allocations.

## 02:57–03:30 · Review after reset and a deliberately incomplete run

Scene `offline-review` · recorded replay

The clean-checkout run resets its owned project. The offline reader verifies both saved comparisons.

A separate live test withholds the checkpoint. It records the publish and the worker exit.

There is no independent readback in that trace. The reader reports incomplete and exits with two.

Review the trace, source revision and committed rows to see what each run actually established.
