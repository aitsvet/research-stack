# Peer library reconciliation — preserve identity and every peer's work

Read before reconciling or recovering Zotero peers or their separate corpus
worktrees. Run from the research-stack root with `./.venv/bin/python`.

## Invariants

- Item, note, attachment and collection keys are immutable identities. Never
  recreate objects through MCP or introduce a key map to hide reassignment.
- Install a winning SQLite snapshot whole. `merge_replica.py plan` classifies
  snapshots by keys and logical payloads, not SQLite integer IDs or file hashes.
  `union` is limited to its supported additive case, preserves original keys,
  and must prove the result is a fast-forward of both inputs.
- Keep library backups, each peer's fresh rollback snapshot, and the common base
  separate and outside the checkout. The base is a comparison ancestor, not a
  substitute for either peer's later work. An inherited base is usable only when
  its provenance is established; never guess a winner between divergent peers.
- Transfer verified offline snapshots through a shared channel. Never cloud-sync
  a live SQLite file as a multi-writer database. Keep account names, credentials
  and routing in ignored local configuration; keep `.sync/` ignored.
- Preserve attachment storage. A second permanent local attachment tree is a
  host-specific choice, not a requirement; never delete the only verified copy.
- Touch only the exact Zotero instance/container. Do not start or stop sibling
  services or use stack-wide Compose up/down. Record initial running states.

## Preflight and capture

1. Read `AGENTS.md`; for source files also read `READING.md` and the corpus's rules.
   Gather scoped transfer, write and exact-instance permissions up front.
2. Check participating worktrees and inventory peer-only changes. Untracked files
   are inputs, not cleanup targets. Check ignored originals explicitly when authorized.
3. Record Zotero/schema compatibility, container states, snapshot provenance and
   checksums. Serialize reconciliation so two operations cannot overwrite each other.
4. Preserve a fresh pre-operation snapshot for every peer. The local container
   helper `scripts/snapshot_db.sh` creates and integrity-checks a crash-consistent
   copy under `$ZOTERO_HOME/Zotero/.snapshot/`; copy it to durable staging before
   another capture replaces it. Other installations need a supported consistent
   snapshot procedure, normally with Zotero stopped.
5. Transfer immutable snapshots to staging. Wait for uploads/downloads to finish;
   compare SHA-256 at the receiving side and run SQLite integrity checks. A transport
   success response is not enough. Transfer attachments separately and verify them.

## Compare, install and acknowledge

```bash
./.venv/bin/python scripts/merge_replica.py plan \
  --origin "$ORIGIN" --replica "$REPLICA" --base "$BASE" --out "$PLAN"
```

Variables name verified offline files. Keep the plan and stop before mutation on
conflict. When the tool establishes its supported additive case:

```bash
./.venv/bin/python scripts/merge_replica.py union \
  --origin "$ORIGIN" --replica "$REPLICA" --base "$BASE" --out "$CANDIDATE"
```

Do not broaden this into an arbitrary row merger. For unsupported changes, resolve
outside the automated path, preserving both inputs; prefer Zotero native sync where
appropriate. First fill is valid only for a genuinely absent library: a nearly
empty newly created DB must not overwrite a populated peer.

Transfer the selected snapshot and required storage without directory-wide delete.
Immediately before installation, ensure no unaccounted writes occurred after the
captured checkpoint. Stop the receiving Zotero instance explicitly. Stage only the
intended databases under `$ZOTERO_HOME/Zotero/.snapshot/`, then run locally:

```bash
./scripts/place_snapshot.sh "$EXPECTED_ITEM_COUNT"
```

The helper assumes Zotero is stopped; it does not enforce that precondition. It
keeps `.prev` only until its integrity/count check passes. Independent pre-install
backups must survive subsequent verification. On failure leave the peer stopped
and restore its verified pre-operation snapshot; do not blindly restore the base.

Advance the common base only after all participating peers pass the gate below.
Restore their recorded initial running states. Do not apply a two-peer acceptance
claim to other peers that have not yet received and accepted the result.

## Optional trash cleanup

`scripts/empty_trash.py --db "$CANDIDATE"` performs destructive maintenance on an
offline copy: trash and dependent/orphaned data are removed, and attachment keys
whose storage folders become removable are reported. Do this only when requested,
preserve the pre-cleanup candidate, review the report, and install the result whole.
Do not combine it with unreviewed attachment deletion.

## If keys were already reassigned

Stop normal reconciliation. Preserve timestamped, hash-verified authoritative and
current peer snapshots, journals needed for consistency, the trustworthy base,
affected storage, plans and manifests. Equal item counts do not prove identity.

Prove old-only keys, generated replacements, changed shared payloads, parents,
memberships and attachment directories. Take a fresh peer checkpoint immediately
before final stop: genuine additions may have occurred during investigation.

Build from the whole last authoritative snapshot with original keys. Reintroduce
only proven later additions under their existing keys. Prefer native sync for
complex objects. A one-time SQLite transplant is acceptable only on disposable
same-schema copies with the entire dependency graph understood; do not generalize
it into a merger. Notes, attachments, annotations, creators, tags, relations,
publications, retractions, collections and memberships have dependent/shared tables.

Require integrity, all authoritative keys, absence of generated replacements,
exactly the enumerated additions/relations, payload agreement with the final peer
checkpoint, verified attachment directories under authoritative keys, and the
expected classifier result. Install and verify like any other candidate.

## Corpus boundary and verification gate

Library reconciliation does not move the corpus worktree. Preserve peer-only
sources before updating manifests. Copy explicit paths, never directory-wide
delete. Verify text/captures and ignored originals referenced in Zotero `extra`
separately. Keep payloads ignored; never force-add PDFs or weaken ignore rules.
Update the corpus manifest only after library verification, following its commit rules.

Verify three independent views:

1. **Stopped snapshots:** exact installed SHA-256 where applicable, SQLite
   integrity and item count; compare relevant keys/payloads and attachment hashes.
2. **Live API:** old and newly added keys, metadata, tags, parents, memberships
   and children. A live DB may legitimately change; do not require its file hash.
3. **Manifests:** run `scripts/library_manifest.sh "$MANIFEST"` on each peer and
   compare. Non-trash plus trash counts must match the DB count. The rendered
   manifest corroborates checks; it is not every field or attachment's checksum.

Only after acceptance remove operation-owned transient staging files. Preserve
backups, bases and recovery evidence until explicit retention decisions permit
pruning. Report end states, conflicts, modified/untracked files, backups and removals.
For toolkit changes run shell syntax checks, merge tests, Python checks and
`git diff --check`; never operate on live libraries just to test documentation.
