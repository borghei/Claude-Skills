[layout: title]

# Quarterly Platform Review

---

## Everything we learned about storage, networking, observability and cost during the third quarter of the year

- We migrated all of the standard-tier object storage buckets to the new lifecycle policy engine over six weeks
- The networking team replaced the legacy load balancers with managed gateways that terminate TLS at the edge
- Observability costs doubled because every service started emitting debug-level traces to the shared collector
- Incident response times improved after we rewrote the escalation runbook and trained every on-call engineer
- Finance asked for a per-team cost breakdown, which we produced by hand from three separate billing exports
- Security required new audit logging on every bucket, and that logging now accounts for a visible share of spend
- The data team asked for longer retention on analytics tables, which pushed storage growth above forecast

![x](chart.png)

---

## Code

```
line 1
line 2
line 3
line 4
line 5
line 6
line 7
line 8
line 9
line 10
line 11
line 12
line 13
line 14
line 15
line 16
line 17
line 18
line 19
line 20
line 21
line 22
```

???
Walk through the code slowly, one block at a time, and explain why each stage of the pipeline exists before moving on to the next stage, because the audience has not seen this system before and will need the context to follow the later slides about cost and reliability. Then take questions on the pipeline design for as long as the room needs, and make sure to cover retries, backoff, dead-letter handling, idempotency keys, ordering guarantees, and what happens when the downstream consumer is slower than the producer for an extended period.
