-- apb-catalog's tables in SQLite: sets, keys, key_locations, fields, versions.
--
-- This file is the one description of the catalog tables: their columns, the rules on them,
-- and what each column means, as the comment ending the column's first line. The bundle ships
-- it; apb-catalog-ts, apbCatalogR and Studio's viewer take table names, columns and
-- descriptions from it and check nothing.
--
-- How the Python loader uses it (stdlib sqlite3, in-memory database):
--   1. run this file
--   2. check each CSV header against PRAGMA table_info(<table>), which lists the CSV columns
--      and leaves out the generated ones
--   3. insert every CSV row of the packaged and plugin sets, empty cells as NULL; a row
--      breaking NOT NULL, a key or a CHECK is refused and reported with its CSV line and the
--      rule's name
--   4. PRAGMA foreign_key_check: every foreign-key violation at once
--   5. SELECT * FROM each check_* view: any row is an error
--   6. SELECT * FROM each notice_* view: logged as warnings
-- Plugin sets load into the same database, so set names and prefixes stay unique across
-- packages without extra code.
--
-- Conventions:
--   - Empty cells are NULL; SQLite skips a foreign key when one of its columns is NULL
--   - Patterns use GLOB, not REGEXP: the file runs in any SQLite >= 3.37 (STRICT), the
--     sqlite3 shell included
--   - Generated columns (software, version, level, slot) split source and location; they are
--     not CSV columns
--   - "set" and "key" are SQL keywords and stay quoted
--   - Every CHECK is named, so a refused row reports the rule, not the expression


-- The tables' format version: apb-catalog-ts reports it as the vocabulary version.
CREATE VIEW format AS SELECT '0.37' AS version;


-- Tables -----------------------------------------------------------------------

CREATE TABLE sets (
    "set"       TEXT NOT NULL PRIMARY KEY,  -- The set.
    prefix      TEXT NOT NULL UNIQUE        -- What a lookup writes before ':' to ask this set alone, as c:q_value; v is reserved for the vendor's own column.
        CONSTRAINT prefix_pattern CHECK (prefix GLOB '[a-z]*' AND prefix NOT GLOB '*[^a-z0-9_]*')
        CONSTRAINT prefix_not_v CHECK (prefix <> 'v'),
    definition  TEXT NOT NULL,              -- What the set's fields are.
    purpose     TEXT NOT NULL,              -- What the set is for.
    used_by     TEXT NOT NULL,              -- Who uses the set, separated by ';'.
    producer    TEXT,                       -- The app that writes fields of the set, as fields name it in source; empty when vendors and annotations write them all.
    requires    TEXT,                       -- The result metadata path, joined by '.', that records the producer's run.
    instruction TEXT,                       -- What to run before the producer's fields exist.
    CONSTRAINT producer_complete CHECK ((producer IS NULL) = (requires IS NULL)
                                        AND (producer IS NULL) = (instruction IS NULL))
) STRICT;

CREATE TABLE keys (
    "set"        TEXT NOT NULL REFERENCES sets,  -- The set.
    "key"        TEXT NOT NULL,                  -- The name callers ask by, as q_value.
    cv_accession TEXT,                           -- Controlled-vocabulary accessions for the key's meaning, such as PSI-MS terms, separated by ';'; may be empty.
    definition   TEXT NOT NULL,                  -- What the key means, in words.
    evidence_url TEXT                            -- Where the consumer defines or uses this key. Leave empty if undocumented.
        CONSTRAINT key_reference CHECK ((evidence_url GLOB 'https://?*' OR evidence_url GLOB 'http://?*')
                                        AND evidence_url NOT GLOB '* *'),
    PRIMARY KEY ("set", "key")
) STRICT;

CREATE TABLE key_locations (
    "set"       TEXT NOT NULL,  -- The set.
    "key"       TEXT NOT NULL,  -- The key.
    location    TEXT NOT NULL   -- Where the key may appear, as <level>/<slot>: peptidoform_ion/layers. level: the quantification level, or * for every level, which only annotation and app fields use. slot: obs, var, layers or varm.
        CONSTRAINT location_pattern CHECK (level <> '' AND slot IN ('obs', 'var', 'layers', 'varm')),
    requirement TEXT NOT NULL   -- How strongly the set's consumers need the key here: required, recommended or optional; every location states one.
        CONSTRAINT requirement_level CHECK (requirement IN ('required', 'recommended', 'optional')),
    level TEXT GENERATED ALWAYS AS (substr(location, 1, instr(location, '/') - 1)) VIRTUAL,
    slot  TEXT GENERATED ALWAYS AS (substr(location, instr(location, '/') + 1)) VIRTUAL,
    PRIMARY KEY ("set", "key", location),
    FOREIGN KEY ("set", "key") REFERENCES keys
) STRICT;

CREATE TABLE fields (
    "set"        TEXT NOT NULL,  -- The set.
    source       TEXT NOT NULL   -- Who writes the field and for which versions, as <software>/<version>: DIA-NN/2.x. software: the quantification software, the set's producer, or annotation:<convention>. version: one versions.csv label, or * for every version.
        CONSTRAINT source_pattern CHECK (software <> '' AND version <> '' AND version NOT GLOB '*/*'),
    location     TEXT NOT NULL   -- Where in the result, as <level>/<slot>: protein/var; a location key_locations gives the key.
        CONSTRAINT location_pattern CHECK (level <> '' AND slot IN ('obs', 'var', 'layers', 'varm')),
    name         TEXT NOT NULL   -- The field's name, as <layer or table>/<column>: -/Lib_PG_Q_Value, a var column; PG_MaxLFQ/-, a layer; fasta_validation/is_proteotypic, a varm table's column. A trailing * matches every column with that prefix, in annotation fields only.
        CONSTRAINT name_pattern CHECK (name GLOB '?*/?*' AND name NOT GLOB '*/*/*'),
    "key"        TEXT NOT NULL,  -- The key the field answers.
    basis        TEXT,           -- Optional note explaining this specific mapping. Vendor documentation belongs in the parse rule.
    software TEXT GENERATED ALWAYS AS (substr(source, 1, instr(source, '/') - 1)) VIRTUAL,
    version  TEXT GENERATED ALWAYS AS (substr(source, instr(source, '/') + 1)) VIRTUAL,
    level    TEXT GENERATED ALWAYS AS (substr(location, 1, instr(location, '/') - 1)) VIRTUAL,
    slot     TEXT GENERATED ALWAYS AS (substr(location, instr(location, '/') + 1)) VIRTUAL,
    -- the name by slot: <layer>/-, <varm table>/<column>, -/<column> (rules.entry_id)
    CONSTRAINT name_by_slot CHECK (CASE slot
               WHEN 'layers' THEN name GLOB '*/-' AND name NOT GLOB '-/*'
               WHEN 'varm'   THEN name NOT GLOB '-/*' AND name NOT GLOB '*/-'
               ELSE               name GLOB '-/*' AND name NOT GLOB '*/-'
           END),
    -- nothing left open: no - as software, version or level; no * as software, layer or column
    CONSTRAINT nothing_open CHECK (software NOT IN ('-', '*') AND version <> '-' AND level <> '-'
               AND name NOT GLOB '[*]/*' AND name NOT GLOB '*/[*]'),
    -- annotation fields: every version, obs columns (AnnotationEntries)
    CONSTRAINT annotation_scope CHECK (software NOT GLOB 'annotation:*' OR (version = '*' AND slot = 'obs')),
    -- only annotation fields match columns by prefix, a trailing * (ProducerEntries, VendorEntries)
    CONSTRAINT prefix_names_annotation_only CHECK (name NOT GLOB '*[*]' OR software GLOB 'annotation:*'),
    PRIMARY KEY ("set", source, location, name, "key"),
    FOREIGN KEY ("set", "key", location) REFERENCES key_locations
) STRICT;

-- Written by apb-catalog's scripts/versions.py from APB2's parse rules; never edited by hand.
CREATE TABLE versions (
    software                 TEXT NOT NULL,  -- The software name APB2's rule declares.
    version                  TEXT NOT NULL,  -- The version range's label, as fields name it.
    software_version_pattern TEXT NOT NULL,  -- The rule's software version pattern, as a converted result stores it.
    PRIMARY KEY (software, version)
) STRICT;


-- Views ------------------------------------------------------------------------

-- fields with who writes them: annotation (annotation:<convention>), app (the set's
-- producer) or vendor
CREATE VIEW field_writers AS
SELECT f.*,
       CASE
           WHEN f.software GLOB 'annotation:*' THEN 'annotation'
           WHEN f.software = s.producer THEN 'app'
           ELSE 'vendor'
       END AS writer
FROM fields f
JOIN sets s USING ("set");

-- one readable row per field, its key's CV terms, definition and requirement joined in;
-- what the catalog viewer shows reviewers
CREATE VIEW catalog_rows AS
SELECT f."set", f.source, f.location, f.name, f."key",
       k.cv_accession, k.definition AS key_definition, l.requirement,
       f.basis
FROM fields f
JOIN keys k USING ("set", "key")
JOIN key_locations l USING ("set", "key", location);


-- Checks: each lists the rows that break one rule ----------------------------------

-- a key appears somewhere: it has a row in key_locations
CREATE VIEW check_key_has_location AS
SELECT k."set", k."key"
FROM keys k
WHERE NOT EXISTS (SELECT 1 FROM key_locations l WHERE l."set" = k."set" AND l."key" = k."key");

-- a vendor field names a software and version of versions.csv, or * for every version of a
-- software there (_vendors, rules.version_patterns)
CREATE VIEW check_vendor_version AS
SELECT DISTINCT w."set", w.source
FROM field_writers w
WHERE w.writer = 'vendor'
  AND NOT EXISTS (SELECT 1 FROM versions v
                  WHERE v.software = w.software AND (w.version = '*' OR v.version = w.version));

-- app fields apply to every version; vendor fields name their level
-- (ProducerEntries, VendorEntries)
CREATE VIEW check_field_scope AS
SELECT "set", source, location, name, writer
FROM field_writers
WHERE (writer = 'app' AND version <> '*')
   OR (writer = 'vendor' AND level = '*');

-- a set's producer writes fields of the set (_load)
CREATE VIEW check_producer_has_fields AS
SELECT s."set", s.producer
FROM sets s
WHERE s.producer IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM fields f WHERE f."set" = s."set" AND f.software = s.producer);


-- Notices: logged as warnings ---------------------------------------------------

-- key locations no field maps yet; a field of every level (*) maps its slot on each level
-- (_check_mapped)
CREATE VIEW notice_unmapped_key_locations AS
SELECT l."set", l."key", l.location
FROM key_locations l
WHERE NOT EXISTS (SELECT 1 FROM fields f
                  WHERE f."set" = l."set" AND f."key" = l."key"
                    AND (f.location = l.location OR (f.level = '*' AND f.slot = l.slot)));
