PRAGMA foreign_keys = ON;

CREATE TABLE documents (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    collection TEXT NOT NULL,
    format TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    language_hint TEXT,
    revision_hint TEXT,
    status TEXT NOT NULL,
    canonical_id INTEGER REFERENCES documents(id)
);

CREATE TABLE evidence (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    kind TEXT NOT NULL,
    locator TEXT NOT NULL,
    part INTEGER NOT NULL,
    text TEXT NOT NULL,
    UNIQUE (document_id, kind, locator, part)
);

CREATE TABLE extraction_issues (
    document_id INTEGER NOT NULL REFERENCES documents(id),
    locator TEXT,
    issue TEXT NOT NULL
);

CREATE TABLE product_variants (
    evidence_id INTEGER PRIMARY KEY REFERENCES evidence(id),
    family TEXT NOT NULL,
    normalized_family TEXT NOT NULL,
    code TEXT NOT NULL,
    normalized_code TEXT NOT NULL,
    material_number TEXT NOT NULL,
    length_mm REAL,
    pack_quantity INTEGER
);

CREATE INDEX product_by_material_number ON product_variants(material_number);
CREATE INDEX product_by_code ON product_variants(normalized_code);
CREATE INDEX product_by_family ON product_variants(normalized_family);

CREATE TABLE product_materials (
    evidence_id INTEGER PRIMARY KEY REFERENCES evidence(id),
    family TEXT NOT NULL,
    material_group TEXT NOT NULL,
    grade TEXT,
    source_label TEXT NOT NULL
);

CREATE INDEX product_by_material ON product_materials(material_group, grade);

CREATE TABLE pull_through_tests (
    evidence_id INTEGER PRIMARY KEY REFERENCES evidence(id),
    membrane_type TEXT NOT NULL,
    product_name TEXT NOT NULL,
    manufacturer TEXT,
    thickness_mm REAL,
    lab_order TEXT,
    tensile_mean_n REAL,
    tensile_stddev_n REAL,
    k_value REAL,
    tensile_fractile_n REAL,
    characteristic_value_n REAL,
    safety_factor REAL,
    calculated_design_n REAL,
    limited_design_n REAL,
    comments TEXT
);

CREATE VIRTUAL TABLE evidence_search USING fts5(
    text, source, tokenize='unicode61'
);

CREATE VIEW cited_evidence AS
SELECT e.*, d.path AS source, d.collection, d.language_hint, d.revision_hint
FROM evidence e JOIN documents d ON d.id = e.document_id;
