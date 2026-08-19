# 0001 — SQLite for V1

**Status:** accepted · **Date:** 2026-08-19

## Context

MediaFlow AI is a private single-user tool running on one machine. It needs
persistence for news, opportunities, packages, artifacts, jobs and an AI run
ledger. Write volume is on the order of a few hundred rows a day, from one
API process and one worker.

## Decision

Use **SQLite in WAL mode** for V1, accessed through SQLAlchemy 2.0 async with
Alembic migrations.

## Reasons

- The single-writer limitation never bites: one user, one worker, low write
  volume. WAL gives concurrent readers alongside the single writer, which
  covers the API reading while the worker writes.
- Zero operational surface — no server, no port, no credentials, no container.
  Backup is copying one file.
- JSON1 and FTS5 are built in. Artifact payloads need the first; package
  search and news deduplication need the second. Neither requires an
  extension.
- For local single-digit-millisecond queries it is genuinely faster than a
  networked PostgreSQL.

## Costs, stated plainly

- No native JSONB indexing.
- Weak concurrent-write story.
- No `pgvector`, so semantic deduplication is not available without migrating.

## Mitigation

Nothing in the codebase depends on SQLite specifically:

- All access goes through SQLAlchemy with portable column types.
- Alembic manages the schema from the first commit.
- FTS5 usage is confined to the news deduplication and package search
  repositories, each documented with its PostgreSQL equivalent.

## Migration trigger

Move to PostgreSQL when any of these becomes true:

1. Multiple concurrent writers.
2. Semantic or vector deduplication is required.
3. The application needs to be reachable from another machine.

The migration is then an Alembic run plus a connection-string change, with
FTS5 swapped for `tsvector` and `pgvector` inside two files.

**Do not migrate before one of those triggers fires.**
