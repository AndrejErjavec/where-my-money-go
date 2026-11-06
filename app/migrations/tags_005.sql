-- Distinguish bulk "accept AI suggestions" review batches from person-made ones.
-- A group counts as accepted from AI only while its current rule revision was
-- written by such a batch that has not been undone; any later write bumps the
-- revision, so no other writer has to maintain this provenance.
ALTER TABLE ledger_review_batches
    ADD COLUMN origin TEXT NOT NULL DEFAULT 'person' CHECK (origin IN ('person','ai_accept'));
CREATE INDEX ledger_review_changes_rule
    ON ledger_review_changes(group_id,after_rule_revision) WHERE kind='rule';
