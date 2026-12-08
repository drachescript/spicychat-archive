# Compact public metadata coverage

Existing UUID-shard manifests add compactMetadataCoverage only as those shards are normally written. Counts and decoded JSON bytes are measured from the exact published payload, no additional R2 operation or new index. Unmeasured shards are excluded from the denominator; per-shard publication times differ. The four-fixed-bucket public sample workflow measures actual transfer and decoded bytes and projection coverage (8 MiB transfer / 32 MiB decoded per shard), no UUID inputs, native API, R2 LIST/PUT or raw metadata output. This is a sample, not complete coverage. Consumers should continue bounded opt-in downloads. No forced rebuild.

December 8: bounded sample output now includes summed counts and transfer/decoded bytes for successful shards only. The sample remains independent of QoL's per-user local coverage and cannot establish catalog-wide completeness. Missing shard measurements do not contribute zeros.
