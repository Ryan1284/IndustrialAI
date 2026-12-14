# IndustrialAI V4.5.3 | Engineering preview 31221da

Read IndustrialAI-SOP.pdf before installing. Use IndustrialAI-Brief.pdf for a five-minute presentation. Install.cmd is for a clean Windows Docker Desktop Linux engine with NVIDIA GPU access. The install downloads images, dependencies and gpt-oss:20b. It starts six services. The collector requires separate authorization and activation. Prepare-Settings.cmd is for the connected procedure on SOP page 4 only.

Use only the original archive for redistribution with permission. Generated files in secrets, exports, .env and Docker volumes are private. Do not upload a configured directory. The dashboard is local at http://127.0.0.1:8765 and has no sign-in. Use one project per trusted host. Never run this installer over another deployment.

## Implementation map

- compose.yaml and Dockerfile define a separate project and a common application image. setup/bootstrap.py creates a new database and initializes limited roles. setup/program.sql and setup/graph.sql define the revision and graph stores. setup/references.json contains nine curated instruction definitions from the local library. Manufacturer references can span firmware versions.
- apps/collector.py polls, buffers and batches quality-stamped OPC UA values. apps/site_config.py implements validation and settings exchange. dashboard/manage.py tests connections and submits reviewed changes to the collector. The dashboard has no Docker socket.
- dashboard/server.py serves local pages, handles questions and calls agent tools in process. ui.js handles navigation and settings. program.js and apps/program_portal.py coordinate L5X review and transfer to watch_import.py. plc_auto_import.py stores revisions indexed by plc_l5x_import.py.
- graph_worker.py builds a revision with the graph modules. They resolve scoped names, aliases, members, AOI bindings and candidate instruction relationships. graph_reader.py traverses dependencies. logic_search.py locates source. scan_analysis.py examines static sequencing. A candidate edge cannot prove execution.
- agent.py supplies the CLI, data access, diagnostic tools and answer routing. dialogue.py retains limited browser context. model_request.py handles local inference requests. instruction_catalog.py, instruction_library.py and instruction_guard.py handle reference matching and evidence checks. pid_review.py evaluates loop evidence when available.
- Demo.txt contains only synthetic test XML. Copy it as directed on SOP page 3. No actual program, historian, model weights, saved conversations, database backups or login material are included.

## Build notes

Source snapshot 31221da with packaging-only changes including a loopback default instead of a site endpoint, a fresh-cluster installer and portable Compose definitions. No production migration. Docker base and indirect Python dependencies may change. Record resolved versions before approving a site build. MANIFEST.sha256 covers the packaged files except the manifest itself.
