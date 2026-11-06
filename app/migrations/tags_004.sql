-- Preserve the original tags_003 history and add the later ownership/category
-- identity fields through an ordered, atomic upgrade.
CREATE UNIQUE INDEX ledger_review_batches_scope
    ON ledger_review_batches(owner_id,id,taxonomy_id);

CREATE TABLE ledger_review_changes_v4 (
    id TEXT PRIMARY KEY NOT NULL,
    batch_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('rule','transaction')),
    group_id TEXT NOT NULL,
    account_id TEXT,
    transaction_id TEXT,
    before_category TEXT,
    before_category_id TEXT,
    before_reviewed INTEGER CHECK (before_reviewed IN (0,1)),
    after_rule_revision INTEGER,
    after_tag_revision INTEGER,
    transfer_change_id TEXT REFERENCES transfer_changes(batch_id),
    FOREIGN KEY (owner_id,batch_id,taxonomy_id) REFERENCES ledger_review_batches(owner_id,id,taxonomy_id),
    FOREIGN KEY (owner_id,taxonomy_id,before_category_id) REFERENCES categories(owner_id,taxonomy_id,id),
    FOREIGN KEY (owner_id,account_id,transaction_id) REFERENCES transactions(owner_id,account_id,id),
    CHECK ((kind='rule' AND transaction_id IS NULL AND account_id IS NULL
            AND after_rule_revision IS NOT NULL AND after_rule_revision > 0 AND before_reviewed IS NOT NULL)
        OR (kind='transaction' AND transaction_id IS NOT NULL AND account_id IS NOT NULL
            AND (after_tag_revision IS NOT NULL OR transfer_change_id IS NOT NULL)))
);

INSERT INTO ledger_review_changes_v4
    (id,batch_id,owner_id,taxonomy_id,kind,group_id,account_id,transaction_id,
     before_category,before_category_id,before_reviewed,after_rule_revision,
     after_tag_revision,transfer_change_id)
SELECT c.id,c.batch_id,c.owner_id,b.taxonomy_id,c.kind,c.group_id,c.account_id,c.transaction_id,
    c.before_category,
    COALESCE(
        (SELECT category_id FROM legacy_decision_categories d
         WHERE d.owner_id=c.owner_id AND d.taxonomy_id=b.taxonomy_id
           AND d.source='exact_rule' AND d.source_id=c.group_id
           AND d.source_revision=CAST(c.after_rule_revision-1 AS TEXT)
           AND d.source_category=c.before_category),
        (SELECT category_id FROM taxonomy_version_categories v
         WHERE v.owner_id=c.owner_id AND v.taxonomy_id=b.taxonomy_id
           AND v.version_id=b.version_id AND v.name=c.before_category)
    ),
    c.before_reviewed,c.after_rule_revision,c.after_tag_revision,c.transfer_change_id
FROM ledger_review_changes c
JOIN ledger_review_batches b ON b.owner_id=c.owner_id AND b.id=c.batch_id;

DROP TABLE ledger_review_changes;
ALTER TABLE ledger_review_changes_v4 RENAME TO ledger_review_changes;
CREATE INDEX ledger_review_changes_batch ON ledger_review_changes(owner_id,batch_id);
