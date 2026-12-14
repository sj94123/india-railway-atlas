# Historical #51 compact anchor geometry
OSM contributors (ODbL), Geofabrik india-261211.osm.pbf, replication 2026-12-11T21:21:20Z. Source SHA256 fbd21e8861de6493c272eda37e4c0d821321c1af4477b86201468cdede283b1e. Artifact 16661993277 archive SHA256 d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455; binding 64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b. See ../track_anchor_alternatives_51.md for selection and limitations.

Four bounded, self-contained zlib-compressed JSON payloads encoded in base64. Decode using Python standard library: json.loads(zlib.decompress(base64.b64decode(path.read_text()))). Each range or incidence row is [wayId, run, original extracted way tags, vertices]; vertices are [original vertexIndex, exact nodeId string, latitude in integer microdegrees, longitude in integer microdegrees]. Snapshot geometry is six-decimal coordinate precision. Path ranges are directed; incidence includes every consecutive source edge touching any exact nearest or alternative endpoint node across the 67,917 deduplicated ways (no eligibility filter for incidence). Station rows are preserved extracted records, not raw OSM relations. No raw node tag inventory, versions or stop-area membership is implied. No new synthetic edges or official attachment claims.

| pair | edges | incidence rows | station rows | decoded SHA256 |
|---|---:|---:|---:|---|
| CHOK-KJT | 97 | 6 | 2 | 641539ba03ebb0981e2264f3ebbcf34c99edabadc4db97b2bd39069750ee5c96 |
| BBN-BYX | 116 | 5 | 2 | 6223911887cc20dc1b11a7a6945d4703821bac4406838487916ef367cf10ce61 |
| MNE-SHC | 186 | 6 | 10 | 4f1fc877182b55cffaa82539e944d027a1651353e1ececf80721f909666d64d0 |
| KCN-BEP | 12 | 6 | 2 | f43a0f924c29b006c933366f1908d8266f8d620e701cfc399885c32ad4ef0d9e |

Archive, binding, manifest, stations and all 308 tiles checked against pinned hashes. Locally decoded all four payloads, reconstructed 411 edges and matched prior ordered edge hashes, continuity, and distances (11428.29, 5989.33, 42399.04, 9112.27 metres respectively). Remote Git blob IDs matched local computed Git blob IDs. This subset can reconstruct the four selected paths after expiry but not independently replay nationwide graph searches or prove source completeness. No app or workflow integration.
