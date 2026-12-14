# Historical #51 along-route geometry screening (2026-12-14 UTC)

**Not a track-count oracle, production routing result, or acceptance test.** No inference was fitted or promoted. OSM contributors (ODbL), Geofabrik India extract india-261211.osm.pbf, replication 2026-12-11T21:21:20Z, source SHA256 fbd21e8861de6493c272eda37e4c0d821321c1af4477b86201468cdede283b1e. Artifact 16661993277, archive SHA256 d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455, binding SHA256 64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b, staged commit e34e145a015b074c03fdc745c3bcda95c163e0fe. Independently checksum-verified manifest, stations and all 308 cells; 67,917 unique way/run rows. Reproduce using python tests/track_benchmark_51.py ORIGINAL.zip (stdlib only, no network). Full local JSON report SHA256 ad6359ec4aed61a19b70e60e96c8a6dd3d9cc678f314b2dc12ba4fbfe711214e; rerun depends on historical ZIP availability. Do not substitute a new source silently.

References: lead's reviewed [pilot](https://github.com/sj94123/india-railway-atlas/issues/1#issuecomment-7684676897), Indian Railways Year Book 2024-25 printed pp69/71, commissioning through 2025-03-31 (CGON–MRZA, MBA–KLAR, HKL–MLG, PKD–MKJ double; GDK–CLJ, DMO–ANA, KCN–BEP third line). [Year Book](https://rb.indianrailways.gov.in/public/cms/pdf/reports/Indian_Railways_Annual_Statistical_Statements%2C_2024-25_%28Bilingual%29/Indian_Railways_Year_Book%2C_2024-25_%28English%29/2026/06/1782386987161INDIAN_RAILWAYS_YEAR_BOOK%2C_2024-25_%28English%29.pdf) was not retrievable independently during this run; those historical lower bounds are attributed to lead's page-image review. Independently reread Ministry releases identifying then-single stretches: [CHOK–KJT, 2026-09-18](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2311826), [MAKM–ALLP, 2026-06-08](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2270368), [BBN–BYX, 2026-09-28](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2316066), [MNE–SHC, 2026-06-30](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2279464). Later commissioning not checked; historical labels not contemporary ground truth.

Method fixed before this replay: exact station IDs (SHC duplicate ref resolved to Saharsa Junction, 7629243507, not High Court); local metric rectangle 12 km around chord; exact node-ID graph of operational rail, excluding service, lifecycle, explicit DFC and non-1676 tagged gauges. Nearest vertex <=500 m each end, no automatic ownership claim; shortest graph path, reject path/chord outside 0.8–1.8. Sample 25/50/75% along path; reject within 600m of endpoints. Perpendicular +/-35m, angle within 30 degrees of tangent, collapse intersections <1m by category. Unknown network/gauge not proven conventional; explicit DFC separated, not counted toward conventional tracks. Fixed reserve BBN–BYX, CGON–MRZA, PKD–MKJ, DMO–ANA before calculation, but NOT blind because lead already published screening/reference labels. No tuning on reserve; future genuinely blind corridor set required before inference promotion.

| Corridor | dated reference | split | anchor offsets m | candidate km | crossings 25/50/75% | disposition |
|---|---:|---|---|---:|---|---|
| CHOK–KJT | 1 | pilot | 36.9/26.4 | — | — | no exact-node path |
| MAKM–ALLP | 1 | pilot | 24.6/64.8 | 12.875 | 1/1/1 | provisional; release 10.65 km, inspect section identity |
| BBN–BYX | 1 | reserve | 63.8/59.8 | — | — | no exact-node path |
| MNE–SHC | 1 | pilot | 5.0/32.1 | 59.096 | 2/1/1 | reject for interpretation: release 44.40 km; likely detour, not verified intended section |
| CGON–MRZA | >=2 | reserve | 359.4/177.8 | 16.027 | 2/2/2 | provisional |
| MBA–KLAR | >=2 | pilot | 219.0/22.7 | 21.830 | 1/1/1 | below reference |
| HKL–MLG | >=2 | pilot | 27.4/49.8 | 12.175 | 1/1/1 | below reference |
| PKD–MKJ | >=2 | reserve | 61.6/30.8 | 11.918 | 1/1/1 | below reference |
| GDK–CLJ | >=3 | pilot | 0/0 | 24.003 | 2/2/2 | below reference |
| DMO–ANA | >=3 | reserve | 61.4/41.0 | 12.442 | 2/2/2 | below reference; two construction hits excluded |
| KCN–BEP | >=3 | pilot | 0/50.0 | 25.192 | — | path/chord rejection; separate lead fixture retains DFC evidence |

24 of 33 requested cross-sections geometrically sampled; 9 not sampled. MNE detour makes 3 more unsuitable for comparison; MAKM section length needs review. 15 of 18 sampled commissioned-double/triple cross-sections below historical lower bound, 3 match; not an accuracy rate, cannot prove omissions without intended route and source checks. All 36 raw intersections lack tracks tag, including 2 construction ways (34 operational candidate hits); unknown count stays unknown. KCN–BEP DFC separation remains in tests/track_source_51.cjs, not an accepted along-route result. Next inspect nearest-vertex failures, reference route alignment and upstream omissions versus extraction; then genuinely independent holdout. No new UI counts, topology edges, or production data.

## Preserved source edge tuples
Rows are pair|fraction|sample lat|sample lon|hits. Each hit is OSM way:run:starting vertex index:signed offset m:category:original vertex node@lat@lon,node@lat@lon. C = operational conventional candidate (network not proven); L = railway=construction, construction=rail. All tracks tags absent. Partial edges never usable as a network.

MAKM–ALLP|0.25|9.5693023|76.3182059|97246730:0:39:0.0:C:6036598483@9.568254@76.318362,5023852306@9.570168@76.318077
MAKM–ALLP|0.5|9.5406114|76.3208849|97246730:0:21:0.0:C:707728473@9.539971@76.320917,5847857938@9.541587@76.320836
MAKM–ALLP|0.75|9.5119239|76.3207173|97246730:0:5:-0.0:C:356643918@9.510832@76.320088,707728413@9.513053@76.321368
MNE–SHC|0.25|25.5086682|86.5361139|1268001862:0:100:-5.528:C:8010175086@25.508785@86.541347,8010175085@25.508536@86.533525;371865095:0:43:0.0:C:6251365673@25.50858@86.533506,6132277750@25.508845@86.541345
MNE–SHC|0.5|25.6081855|86.6057691|339586863:0:9:0.0:C:1774717150@25.608178@86.605768,1774717156@25.608901@86.605874
MNE–SHC|0.75|25.740488|86.5971039|499378090:0:6:-0.0:C:4906535453@25.73728@86.597178,4906582741@25.743083@86.597044
CGON–MRZA|0.25|26.0659523|91.4037875|762955571:0:2:0.0:C:5787686854@26.071658@91.419427,7129320234@26.065862@91.40354;762955580:0:6:6.321:C:7129320238@26.065912@91.403509,7129385694@26.071714@91.419404
CGON–MRZA|0.5|26.0744172|91.4420373|762539662:0:25:0.0:C:720735193@26.078732@91.460537,2369273044@26.073841@91.439567;762539659:0:10:7.333:C:720735325@26.073905@91.439539,7124960909@26.078775@91.460506
CGON–MRZA|0.75|26.0763646|91.4810592|762539682:0:34:0.0:C:7124932334@26.076539@91.483262,720735230@26.076182@91.478753;762534123:0:1:6.155:C:7124886208@26.076232@91.478753,7129423132@26.0766@91.483263
MBA–KLAR|0.25|25.3077386|79.7982088|933771131:0:98:0.0:C:6251365748@25.307738@79.797933,729879736@25.307741@79.799425
MBA–KLAR|0.5|25.3075728|79.7439254|933771131:0:87:0.0:C:6255335551@25.30757@79.743847,7955913196@25.307573@79.743932
MBA–KLAR|0.75|25.3019771|79.6900026|933771131:0:76:0.0:C:7906108946@25.301769@79.688095,729879729@25.302961@79.69902
HKL–MLG|0.25|24.3386247|74.932121|207590770:0:0:0.0:C:2178446369@24.342824@74.92931,2178446368@24.335791@74.934018
HKL–MLG|0.5|24.3157383|74.9485059|207590770:0:9:0.0:C:6524049250@24.318329@74.946775,1422068212@24.315313@74.94879
HKL–MLG|0.75|24.2912506|74.9618344|207590757:0:2:0.0:C:2178446359@24.29358@74.9607,2178446358@24.290126@74.962382
PKD–MKJ|0.25|14.1219149|77.6040788|372940394:0:201:-0.0:C:6070034130@14.123238@77.604029,389475375@14.119495@77.60417
PKD–MKJ|0.5|14.1483005|77.6050212|372940394:0:182:0.0:C:6070034142@14.148567@77.605075,389475379@14.146272@77.604612
PKD–MKJ|0.75|14.1720522|77.6171616|372940394:0:172:0.0:C:389475382@14.176044@77.619819,6070034149@14.158831@77.60836
GDK–CLJ|0.25|27.1432302|81.8750129|491971267:0:6:0.0:C:4840594448@27.143558@81.872578,4840594449@27.142688@81.87904;492215493:0:7:5.491:C:4842660934@27.142639@81.879033,4842660935@27.143509@81.872571
GDK–CLJ|0.5|27.1444318|81.8147036|491975734:0:7:-0.0:C:4840594426@27.144402@81.814129,9152233387@27.144538@81.816754;492210047:0:9:5.376:C:9152233386@27.144492@81.816751,4842586198@27.144353@81.814132
GDK–CLJ|0.75|27.1410555|81.7541815|492207843:0:4:0.0:C:4842554441@27.141013@81.753439,4842554443@27.141573@81.763229;492207846:0:2:5.205:C:4842554442@27.141517@81.763215,4842554440@27.140967@81.753443
DMO–ANA|0.25|23.8350544|79.4055045|207743509:0:8:0.0:C:2179932432@23.837142@79.400246,2179932431@23.833989@79.408188;207759673:0:1:7.608:C:2180086603@23.833768@79.408531,2180086634@23.838533@79.396629;1343168776:0:0:14.957:L:12427521870@23.832358@79.411929,2180086898@23.838304@79.396947
DMO–ANA|0.5|23.8462735|79.3774897|207743509:0:2:0.0:C:2179932438@23.847303@79.37524,2179932437@23.846191@79.37767;207759673:0:6:13.093:C:2180086732@23.846166@79.377438,2180086742@23.846632@79.376188
DMO–ANA|0.75|23.856828|79.3492262|207743513:0:38:-0.0:C:907764976@23.85683@79.349212,2180086839@23.856771@79.34962;207759714:0:16:5.664:C:2180086833@23.856773@79.349256,14114690093@23.856818@79.348882;1343168753:0:12:13.013:L:2179835101@23.856688@79.349392,2179835100@23.856742@79.34898
