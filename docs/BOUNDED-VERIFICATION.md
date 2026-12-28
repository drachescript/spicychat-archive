# Bounded Archive verification and billing window safety

The manual/push-triggered verification workflow shares the Archive writer
concurrency group. Manual runs default to both samples; ordinary push-triggered runs recheck only Lorebooks to avoid duplicate bot reads; the explicit billing-resume trigger runs both samples with targeted restriction enabled. A full sample uses eight fixed UUID prefixes, at most 128 bot and 48
Lorebook records, using at most eight logical LIST calls plus bounded SDK retries. Lorebooks are sampled across the existing public index, including historical records, rather than relying on UUID prefixes.
Default verification does not write R2 objects. Explicit legacy restriction mode rewrites only matching sampled mixed-provenance records with the restricted public projection and minimal review evidence. No private text is copied into diagnostics or new objects. Neither mode contacts native private endpoints or exports record identifiers or definition text. Counts are nonrandom sample observations; they
are not estimates of full catalog coverage or proof of historical exposure.
Legacy provenance restrictions are counted without publishing source values.
The workflow checks current account-wide usage before and after the sample
and updates the Git usage snapshot only when newer measured data is available.

The 995,000 Class A ceiling and 10,000 planning reserve remain. Broad
publication is suspended near the ceiling when extra maintenance has no
safe budget. Ordinary guarded maintenance continues when permitted.

The 28th UTC date boundary was confirmed by the owner on December 28, 2026: the Cloudflare dashboard showed December 28–January 28 usage and the December 28 invoice was paid at $0. Prior provisional-window restrictions remain historical evidence. A fresh provider measurement remains mandatory before writes resume. The request-attempt guard also
blocks Class A attempts across that boundary. An administrator should compare
R2 billing invoice line-item dates and the account reporting period, correct
the configured billing day if necessary, and set billing_cycle_verified only
when the actual recurring boundary is established. Do not infer a reset merely
from smaller counters in a newly selected analytics date range. The next
normal guard observation automatically restores R2 if verified and healthy.
Analytics is not a real-time invoice ledger; the buffer remains necessary.
