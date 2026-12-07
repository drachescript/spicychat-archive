# December 7, 2026 — reviewed native generation observations

Source: owner-supplied Inspector recording and saved rendered HTML, reviewed privately. Only aggregates are published. The strict spicychat-api-version-observations-v1 manifest in catalog.json was reconstructed from the recording because the standalone exporter JSON was not among the supplied attachments. Producer version remains null: the recording metadata and observed runtime markers do not agree.

## Independent version signals

All 2,122 retained eligible native HTTP POST /chat responses have a valid x-api-version header; 2,122 distinct local page/request/start-time identities, no duplicate eligible representations observed. Incomplete and non-HTTP responses excluded. Header comparison is restricted to the retained normalized headers; raw network header multiplicity cannot be reconstructed from a normalized map.

| Service-reported version | Count | First retained response (UTC) | Last retained response (UTC) |
|---|---:|---|---|
| 4.13.9 | 994 | 2026-12-06 11:03:54.086 | 2026-12-07 03:28:38.549 |
| 4.13.10 | 1128 | 2026-12-07 05:17:24.301 | 2026-12-07 12:26:39.352 |

Request x-app-version 4.13.8 paired with API 4.13.9 in 994 responses and API 4.13.10 in 1122 responses; six API 4.13.10 responses have no retained request app-version header. Saved HTML separately confirms app-version 4.13.8. Request header is not direct DOM evidence for each response. No release dates, fleet-wide deployment claims or frontend entries inferred from service headers. Independent samples must not be summed into platform traffic.

## Generation slowdown (observational, not causal)

Within this retained test sample, 4.13.10 responses whose requests began before 12:14 UTC on December 7: 1121 responses, median observed duration 3.081 seconds, maximum 8.873 seconds (includes two HTTP 429). Requests beginning at or after 12:14 UTC: seven retained eligible responses, median 65.087 seconds, maximum 122.787 seconds; six lasted over 60 seconds (approximately 63.2–122.8 seconds), including one HTTP 500 with SC-001-1403, observed at 12:16:38.547 UTC (duration 122.31 seconds). Earliest retained >60-second request started 12:14:36.236 UTC. Overall sample status counts: HTTP 200 2108, HTTP 429 13, HTTP 500 1.

Durations are observed client-side request/response measurements, not isolated server inference time. Small late sample; incomplete responses excluded; no conclusion about affected accounts, regions, platform-wide outage, deployment causality or recovery. Both comparison groups already report API 4.13.10. No extra live requests were made.

No private recording, HTML, request identifiers, conversation identifiers, messages, payloads, raw header maps, credentials or account details are included.
