# December 14–28: paced maintenance expansion

Latest published provider snapshot at decision: 750,951 Class A; 2,645,613 Class B; 5.502 GB. Remaining to the 900,000 Class A planning target: 149,049. This is headroom, not a spending requirement.

Extend the existing temporary policy, with the same December 28 UTC expiry, writer lock, fresh provider status, linear pacing, 900k target and 950k hard pause. No new cron, no image work, no additional deep Typesense scans, no higher request concurrency. Increase the rolling verification maximum from 7,500 to 12,000, priority ceiling to 2,000 and time cap to 60 minutes only when the fresh paced budget can support more than 7,500 checks. Per-run estimated-op cap rises from 16,500 to 26,000, with existing reserve and estimated 2 operations/check. Actual provider counts vary; normal quotas and pacing remain authoritative.

The existing read-only file audit can refresh a stale (48h) inventory when at least 5,500 paced Class A operations remain. The existing daily coverage recovery still requires a complete fresh audit, actual missing-file candidates and cooldown, and remains capped at 1,200 checks in the window. No arithmetic-gap-based deletion or full live-membership claim.

Character optimization research may read up to 45,000 stored records and use a 40-minute corpus window only with fresh paced room and Class B headroom. Existing shard checkpoints, concurrency, aggregate-only publication and Class B budget calculation remain. Ordinary defaults return after the window. A planned check/read is not a recovered record or a Class A operation.

Collection recommendation catalogue first publication already confirmed by run 49429031811: 240 text themes, 91 official palette tags, 60 pairs, 1,510,713 eligible indexed rows. Quality validation remains separate from successful publication. Historical metadata preservation runs through existing public observation logic, not a new private or hidden-data retrieval campaign.

## December 18 policy update
The calendar target and green slowdown threshold are superseded by a single configured Class A cutoff of 995,000. Temporary expanded maintenance uses remaining headroom minus the existing per-run reserve, not a time-based trajectory. Expansion expires December 28; the cutoff remains. Reporting lag means this is not a guaranteed billing cap.
