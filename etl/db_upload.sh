#!/bin/bash
# Restore local_database.dump (made by etl/db_dump.sh) into the Render
# database at $RENDER_DATABASE_URL, replacing its contents, then rebuild the
# planner statistics. See "Updating the Render database" in AGENTS.md.

pg_restore \
  --verbose \
  --clean \
  --if-exists \
  --no-owner \
  --no-acl \
  --dbname="$RENDER_DATABASE_URL" \
  local_database.dump
restore_status=$?

# pg_restore does not copy planner statistics, so the restored tables start
# with none and Postgres can pick slow plans that skip the indexes (e.g.
# ix_gene_gene_name_lower) until autovacuum gets to them. --analyze-in-stages
# gives usable statistics within seconds, then refines them. It runs even if
# pg_restore reported errors, since --clean often reports harmless ones.
vacuumdb --dbname="$RENDER_DATABASE_URL" --analyze-in-stages
analyze_status=$?

if [ "$restore_status" -ne 0 ]; then
  exit "$restore_status"
fi
exit "$analyze_status"
