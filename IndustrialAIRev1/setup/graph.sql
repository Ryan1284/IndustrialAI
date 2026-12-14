CREATE TABLE plc_graph.builds(
  revision_id text REFERENCES plc_program.revisions, graph_version integer,
  source_entries integer NOT NULL,node_count integer NOT NULL,edge_count integer NOT NULL,
  warnings jsonb NOT NULL, built_at timestamptz DEFAULT clock_timestamp(),
  PRIMARY KEY(revision_id,graph_version));
CREATE TABLE plc_graph.nodes(
  revision_id text,graph_version integer,node_id text,kind text NOT NULL,name text NOT NULL,
  location text NOT NULL,body text NOT NULL,meta jsonb NOT NULL,
  PRIMARY KEY(revision_id,graph_version,node_id),
  FOREIGN KEY(revision_id,graph_version) REFERENCES plc_graph.builds);
CREATE TABLE plc_graph.edges(
  revision_id text,graph_version integer,source text,target text,relation text,
  PRIMARY KEY(revision_id,graph_version,source,target,relation),
  FOREIGN KEY(revision_id,graph_version,source) REFERENCES plc_graph.nodes,
  FOREIGN KEY(revision_id,graph_version,target) REFERENCES plc_graph.nodes);
GRANT USAGE ON SCHEMA plc_program TO plc_graph_writer,plc_program_importer;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA plc_program TO plc_program_importer;
GRANT SELECT ON ALL TABLES IN SCHEMA plc_program TO plc_graph_writer;
GRANT USAGE ON SCHEMA plc_graph,plc_knowledge TO plc_graph_writer,plc_ai;
GRANT SELECT ON plc_knowledge.instruction_semantics TO plc_graph_writer,plc_ai;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA plc_graph TO plc_graph_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA plc_graph TO plc_ai;
GRANT SELECT ON public.tags TO plc_ai;
