# Read-only promotion preflight (not a production gate)

This separate branch preserves frozen candidate 7b5f050db23a4587cd58c41e522631df961badff and main. It does not authorize staging, copying, merging, clearing prototype, releasing, or rollback. The main legacy-only publication lock must stay in place pending compatible release verification and lead review in issue #1.

## Dispatch feasibility

The official [GitHub CLI manual](https://cli.github.com/manual/gh_workflow_run) documents selecting the workflow version using --ref and passing inputs with -f or JSON. The [GitHub manual workflow guide](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) likewise documents a branch ref and inputs for CLI/API dispatch. The active browser.yml workflow exists on main and the frozen branch has stage inputs. The CLI is absent in the development environment and no dispatch endpoint is available through the connector; branch-input server acceptance remains untested. Do not change credentials or access. No dispatch was sent.

Read-only owner check, using existing CLI login if already available:
    gh workflow view browser.yml -R sj94123/india-railway-atlas --ref dev-raw-stop-incidence --yaml

Lead-approved test only (one run if still absent; the previously requested GitHub UI route is sufficient):
    gh workflow run browser.yml -R sj94123/india-railway-atlas --ref dev-raw-stop-incidence -f mode=test

Do NOT run the following until exact test success, source filename/checksum/timestamp, head and no overlapping runs are reviewed in issue #1 and lead expressly approves one stage. SOURCE_NAME must be the reviewed dated file, not a guessed latest alias:
    gh workflow run browser.yml -R sj94123/india-railway-atlas --ref dev-raw-stop-incidence -f mode=stage -f source_name="$SOURCE_NAME" -F free_storage_confirmed=true -f candidate_sha=7b5f050db23a4587cd58c41e522631df961badff

If rejected for unexpected inputs, record the actual error in issue #1; do not retry blindly. A minimal owner-reviewed bootstrap would add matching dispatch input declarations to main while preserving the main workflow's test-only behavior and explicit failure for stage on main. No such change is authorized or included.

## Preflight workflow

First independently establish the exact GitHub run/job/artifact provenance (manual stage success on frozen SHA, artifact identity, archive digest and externally reviewed binding digest); download and securely unpack outside the checkout using an existing authorized channel. Reject expired/unavailable, fixture, mixed, oversized or untrusted bundles. Artifact archive and run provenance verification are not implemented by this planner. Keep immutable copies and no concurrent writers. Fetch origin's main and frozen candidate and the pinned baseline before running; check remote tips again before any separate reviewed PR. Local tracking refs can be stale and are not remote leases.

Run from this branch with candidate dependencies available (Python 3.11+, Git, existing Osmium dependencies). Use exact reviewed base and freshly fetched main SHA:
    python tools/promotion_preflight.py --bundle /outside/bundle --binding-sha256 "$REVIEWED_BINDING_SHA" --reviewed-main "$REVIEWED_MAIN_SHA" --candidate 7b5f050db23a4587cd58c41e522631df961badff --latest-main "$LATEST_MAIN_SHA"

The stdout plan identifies only exact data/ file additions, replacements and obsolete tile removals, with old Git blob IDs and new SHA-256 digests. It revalidates bound inventory and pinned baseline bytes, derives the overview from emitted run geometry and checks exact legacy tree/worktree identity. Unexpected main drift is rejected except top-level README or flat docs Markdown changes; no unrelated files are copied. The prototype manifest remains intact. The plan has no write or deployment capability, does not independently replay upstream PBF, and is not acceptance, an executable migration, or a merge authorization. The full v2 production gate, accepted transformed manifest, source-bound fresh acceptance reports, independent route/track/section and browser oracles, deployed exact byte validation and rollback remain outstanding.

Local unit command: python tests/test_promotion_preflight.py -v (temporary Git repository and synthetic files, not nationwide evidence).
