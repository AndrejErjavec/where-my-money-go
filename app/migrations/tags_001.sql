CREATE TABLE taxonomies (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    current_revision INTEGER NOT NULL CHECK (current_revision >= 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (owner_id, id)
);
CREATE TABLE categories (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (owner_id, taxonomy_id, id),
    FOREIGN KEY (owner_id, taxonomy_id) REFERENCES taxonomies(owner_id, id)
);
CREATE TABLE taxonomy_versions (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (owner_id, taxonomy_id, revision),
    UNIQUE (owner_id, taxonomy_id, id),
    UNIQUE (owner_id, taxonomy_id, id, fingerprint),
    FOREIGN KEY (owner_id, taxonomy_id) REFERENCES taxonomies(owner_id, id)
);
CREATE TABLE taxonomy_version_categories (
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 0),
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    definition TEXT NOT NULL,
    examples_json TEXT NOT NULL,
    PRIMARY KEY (owner_id, taxonomy_id, version_id, category_id),
    UNIQUE (version_id, name_key),
    UNIQUE (version_id, position),
    FOREIGN KEY (owner_id, taxonomy_id, version_id) REFERENCES taxonomy_versions(owner_id, taxonomy_id, id),
    FOREIGN KEY (owner_id, taxonomy_id, category_id) REFERENCES categories(owner_id, taxonomy_id, id)
);
CREATE TABLE ai_suggestions (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    taxonomy_fingerprint TEXT NOT NULL,
    description_key TEXT NOT NULL CHECK (length(description_key) > 0),
    category_id TEXT NOT NULL,
    model TEXT NOT NULL CHECK (length(trim(model)) > 0),
    prompt_version TEXT NOT NULL CHECK (length(trim(prompt_version)) > 0),
    normalization_version INTEGER NOT NULL CHECK (normalization_version > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (owner_id, taxonomy_id, taxonomy_fingerprint, description_key, model, prompt_version, normalization_version, version_id),
    FOREIGN KEY (owner_id, taxonomy_id, version_id, taxonomy_fingerprint) REFERENCES taxonomy_versions(owner_id, taxonomy_id, id, fingerprint),
    FOREIGN KEY (owner_id, taxonomy_id, version_id, category_id) REFERENCES taxonomy_version_categories(owner_id, taxonomy_id, version_id, category_id)
);
