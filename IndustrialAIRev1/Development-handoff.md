# IndustrialAI | Development handoff | 13 December 2026

Source checkpoint 31221da on feature/program-management. The kit is a separate distribution snapshot. The delivery scripts and documentation have not been committed to the application repository. No push, deployment or changes to the running stack. Seven original containers were running after the isolated checks.

## Verified in this packaging pass

- Docker Compose validation, shared image build and Windows command launcher preflight through generation of six local secrets. Host PowerShell script execution was restricted. The distribution uses CMD files.
- A fresh TimescaleDB named volume worked after a temporary memory mount failed on permissions. New role creation, history policy of 48 hours, dashboard health HTTP 200, snapshot and agent startup with permissions checks succeeded.
- Demo fixture f5c6f944271c produced 27 entries, 74 nodes, 62 edges and no graph warnings. Tested alias tracing upstream from B, downstream from A, separate Right instance upstream from Y and CTU lookup. Zero history rows. Settings initialization worked independently of acquisition.
- The lab had no model server. “What feeds B?” returned an incomplete connection error. Retest with the installed model before a live demonstration. No second GPU workload or connection to a PLC was started.
- Lab project iai-check-31221da is stopped. Its named volumes and private test files were preserved. No destructive cleanup performed.

## Resume here

1. Verify the ZIP and run the complete launcher on a clean second PC with GPU support. Confirm registry access, model load and 32K context. Run the SOP demonstration and compare the plain question with the deterministic trace.
2. Repeat a connected installation only with approval on a separate authorized host. Verify connection tests, health over five minutes, historian writes, settings acknowledgement and architecture-specific namespace compatibility. Do not mix demo and connected data.
3. Validate backup and restore on an isolated target. Pin remaining build dependencies and version the portable installer with the repository after review. Keep generated secrets, customer exports and backups out of Git.
4. Prioritize natural-language routing for short tag names and graceful fallback when inference is unavailable. Preserve evidence and show any unsupported assumptions.
