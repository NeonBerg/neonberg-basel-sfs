# Data processing (SFS documents → knowledge base)

Everything related to processing the SFS dataset is in this folder.
The dataset itself, extracted text, images and embeddings are **never** stored in the repo.
Point to them with environment variables (`SFS_DATASET_DIR`, `SFS_PRIVATE_OUT`, `SFS_KB_DIR`).

| Path | What it is |
|---|---|
| `investigation/` | Phase 1: read-only dataset investigation scripts (inventory, PDF/image/Office analysis, category report) |
| `kb_output_schema.md` | Output contract Part 1: records, Nitish's chunk keys, IDs, chunking, verification, engine interface, OCR |
| `kb_category_profiles.md` | Output contract Part 2: category-specific features, evidence rules, checks, delivery tiers |
| `../../docs/NeonBerg_Data_Workflow.md` | Team handover: findings, ownership, milestones, start instructions |
| `common/ schema/ pdf_engine/ profiles/ nonpdf/ verify/` | Phase 2 extraction code (planned layout, Part 1 §6; not started) |
