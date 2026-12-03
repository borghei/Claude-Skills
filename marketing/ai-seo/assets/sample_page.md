---
author: Dana Whitfield
dateModified: 2026-09-14
---
# Cloud Cost Optimization

By Dana Whitfield, FinOps lead. Last updated: September 2026.

Cloud cost optimization is the practice of matching cloud spend to the workloads that need it. It covers rightsizing instances, removing idle resources and buying commitments only for stable usage. Teams usually start with visibility, because a bill nobody can break down by team cannot be reduced.

<script type="application/ld+json">{"@context":"https://schema.org","@type":"Article","headline":"Cloud Cost Optimization","author":{"@type":"Person","name":"Dana Whitfield"},"dateModified":"2026-09-14"}</script>

## What is rightsizing?

Rightsizing means moving a workload to the smallest instance type that still meets its latency target. According to the FinOps Foundation State of FinOps report (2024), reducing waste is the top priority for practitioners. Check CPU and memory use over 14 days before changing anything.

## How do you remove idle resources?

1. Export a list of unattached volumes and stopped instances.
2. Tag each item with an owner and a delete-by date.
3. Delete items nobody claims after the date.
4. Re-run the export monthly.

## Which commitment option fits which workload?

| Option | Best for | Risk |
|---|---|---|
| On-demand | Spiky workloads | Highest unit price |
| Savings plan | Steady compute | Locks spend for 1-3 years |
| Spot | Batch jobs | Can be interrupted |

Source: provider pricing pages, accessed September 2026. Reported by AWS documentation (2025), spot capacity can be reclaimed with short notice.

## Why do tags matter?

Tags let you split a shared bill by team. Published by the FinOps Foundation (2024), the allocation capability is a core part of the framework.
