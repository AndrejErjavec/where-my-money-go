-- Category colors live outside taxonomy versions so recoloring never creates a
-- revision or invalidates cached AI tags. Rows are filled lazily by the backend.
CREATE TABLE category_colors (
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    color TEXT NOT NULL CHECK (length(color)=7 AND color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    PRIMARY KEY (owner_id, taxonomy_id, category_id),
    FOREIGN KEY (owner_id, taxonomy_id, category_id) REFERENCES categories(owner_id, taxonomy_id, id)
);
-- A suggestion copied to a new taxonomy revision without a provider call keeps
-- the ID of the suggestion it was copied from. NULL means a fresh AI answer.
ALTER TABLE ai_suggestions ADD COLUMN carried_from TEXT;
-- Recovery record for category deletions: the human decisions cleared because
-- their category no longer exists, so they are never silently lost.
CREATE TABLE taxonomy_change_log (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    from_revision INTEGER NOT NULL,
    to_revision INTEGER NOT NULL,
    removed_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    FOREIGN KEY (owner_id, taxonomy_id) REFERENCES taxonomies(owner_id, id)
);
