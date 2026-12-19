# Bounded canonical portal routing — design checkpoint (not deployed)

Lead assignment issue #1 comment 7872346279; frozen parent 161908b2346985774caebe7f9bec53f12935f782. This branch adds only this design, a synthetic reference test and its own deployment guard. No generated graph, routing/UI implementation or workflow dispatch.

## Retained evidence, Dec 19 audit

Exact parent tree and manifest blob f8c8abbd2b648331ba376fc1473bf80074a1f5e9: all 308 listed cells have matching named tile files, 308 total; 40,097,577 raw Git tile bytes, largest 717,850. This checks the inventory, not source coverage. Sampled 12 exact tile blobs (returned blob SHAs matched tree entries; not independent byte hash), intentionally eight adjacent central cells and four other locations, not random or nationwide incidence coverage:

| Cell | Blob SHA | Way copies |
|---|---|---:|
|22_75|942f28300989aa35c2c36ad4b5787ddc5a038d41|214|
|22_76|acd097d83363ca5ed058cac46d8f03c75c7c7279|72|
|23_75|0c39cff8c8197a97e4a1ac1c5dadcbf1519a5717|256|
|23_76|16430472b2fad94ef87611b76fc6b961ccb0d614|137|
|21_75|30a50be7f3c500b15e7d72f70006f20378d2044d|175|
|21_76|63c1e9c52a289e857b35a6d0e7b81235e15c98b4|231|
|24_75|d43fc1ab4c69bbe0dbc0ceb9aebbc26ea78ecd5c|103|
|24_76|8098a58e5a3757aa3b7463f27756911825aa4eaf|158|
|28_77|483ac60c6b74aaefa09fd02ffa8567e08a3f4a2a|1379|
|18_72|983a1ed1a8d053099634e6e78438217391cdee7c|159|
|25_91|85634ee2de479964e17641dedbebcb53e870356c|45|
|27_95|c3c42092468700504d154f3041e4292df6cad016|135|

3,064 copies, 3,035 distinct way IDs, 29 repeated copies (JSON payload comparison found zero conflicts). 35,335 unique-way vertices; all 3,035 unique ways lacked explicit node IDs. 106 ways span multiple bbox-indexed cells. No missing expected bbox copies within sampled cells or absent manifest cell found for these sampled ways; unsampled file contents not verified. Closed-box segment clipping found two actual false positives: ways 392431384 and 1032864409 in 22_75 have a bounding box covering the cell but no polyline intersection. A tile listing is not an incidence directory, and a bbox overlap is not a connection. The legacy extractor indexes entire way bounding boxes. Manifest is dated Dec 11; no source epoch/official track or station claims inferred. Preserve strict restriction-evidence-unverified on legacy data.

## Canonical identity and complete incidence

Use snapshot digest + schema version + extraction/filter policy. For v2 use exact decimal-string OSM node IDs and canonical edge identity (way ID, run start original vertex index, consecutive edge original index, direction); retain full ordered geometry, gauge set, mode/lifecycle/grade tags, cost, direction, restrictions and provenance. Verify copy equality, reject conflicting node coordinates, duplicate edge payloads and missing intervals. Split invalid gaps; never infer node identity from coordinate proximity, tile overlap or crossing. Legacy coordinate graph stays separate, explicitly provisional, with no official or exact shortest claim. Do not infer official stations from stop areas.

Index actual line-cell intersections (including boundary ties and long segments traversing cells without vertices), not bbox membership; preserve edge ownership and all cross-shard incidence using stable canonical IDs. Geometric crossings of boundaries are index locations only; if virtual split points are needed their identity is edge ID + ordered fraction and they cannot connect unrelated edges. Index every incident shard for each graph state, reconcile each expected incidence against canonical edge inventory in both directions and verify completeness independently of queried shards. Hash-bound index and shard manifests, explicit zero-incidence vs missing, coverage provenance and rejected/unsupported counts. No complete flag unless all inventories, restrictions, grade/gauge and station attachments satisfy schema/coverage gates. Exact gauge/restriction state may require previous edge and relation history; do not use node-only compression where these affect allowed transitions.

## Bounded detour-capable search

Use Dijkstra first (zero admissible heuristic); later use geodesic lower bound only for compatible distance costs. Lazy expansion must see all outgoing incidence for each state or stop incomplete. A portal graph may replace within-shard subpaths only with exact transfer costs and witnesses for each relevant state, including directional restrictions; do not collapse ambiguous nodes or prune off-corridor frontier. If exact local transfer costs unavailable, retain a conservative lower bound and refine until no unexplored state could beat a verified incumbent. No shortest assertion for a capped or partially indexed search, even if a candidate path is found. Only exhaustive complete graph can prove no-path. Verified shortest means shortest in the validated graph/metric, not official operating mileage. Cancel on snapshot/route version changes, reject stale results before drawing, never reuse mixed snapshot caches. Keep provisional legacy result distinct from strict v2 result and station-section selection distinct from segment geometry.

Design budgets for review: at most 48 loaded detail shards, 32 MiB fetched bytes, 150 MiB incremental heap, 2 simultaneous fetches, 100,000 expanded states, 300,000 edge evaluations and 5s monotonic search deadline; cap before allocation/read using declared and streamed actual bytes, cap all cache/index/frontier storage, abort fetches and worker; unknown byte/heap bounds => incomplete, not silent overflow. Portal metadata has its own bounded loading budget charged to same total. These values are proposed limits, not performance measurements. Retained 308-tile raw total alone is ~38.2 MiB; 48 times largest is ~32.9 MiB, so byte cap can bind before count. Repeated desktop/mobile cold/warm tests and real detour cases required before change to current UI. No national portal graph authorized.

## Executed fixture evidence

Run `node tests/portal_routing_design.cjs`. This checkpoint executed the exact runChecks function body in a JS isolate: 22/22 assertions passed. Synthetic graph has off-corridor cost 6 vs corridor 16; tests include missing incidence, unproved directory, shard/state/edge/byte caps, deadline, cancellation before/after read, stale/missing shard, duplicate conflicts, identical duplicate dedup, incomplete vs exhaustive no-path, segment/bbox false positive and boundary, negative cost and capped incumbent. Reference model uses synchronous reads, explicit fixture coverage flags and simple directed nonnegative costs, not actual portal compression, v2 stateful gauge/restriction transitions, transport byte enforcement or asynchronous worker cancellation. Fixture-only statuses cannot certify actual railway data. Node wrapper and full browser/native Safari not executed in this checkpoint. No production acceptance.

Next review: verify independent incidence completeness and canonical edge schema against actual source when ingestion is separately authorized, add explicit stateful restriction/gauge and async cancellation tests, measure resource budgets before implementing, maintain P0 freeze pending approved browser dispatch.
