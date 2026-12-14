CREATE SCHEMA IF NOT EXISTS plc_program AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA plc_program FROM PUBLIC, plc_memory, plc_collector;
CREATE TABLE IF NOT EXISTS plc_program.revisions (
  revision_id text PRIMARY KEY CHECK (length(revision_id)=64),
  source_name text NOT NULL,
  controller text NOT NULL,
  processor text NOT NULL,
  firmware text NOT NULL,
  software text NOT NULL,
  export_date text NOT NULL,
  imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  activated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  counts jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS plc_program.entries (
  revision_id text NOT NULL REFERENCES plc_program.revisions(revision_id),
  entry_id integer NOT NULL,
  kind text NOT NULL,
  section text NOT NULL,
  location text NOT NULL,
  name text NOT NULL,
  body text NOT NULL,
  PRIMARY KEY (revision_id,entry_id)
);
CREATE INDEX IF NOT EXISTS program_section_idx ON plc_program.entries(revision_id,section,entry_id);
REVOKE ALL ON ALL TABLES IN SCHEMA plc_program FROM PUBLIC, plc_ai, plc_memory, plc_collector;
GRANT USAGE ON SCHEMA plc_program TO plc_ai;
GRANT SELECT ON plc_program.revisions, plc_program.entries TO plc_ai;
