import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.cache import CategoryCache
from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.migrations.runner import MIGRATIONS
from app.review import ReviewStore, group_id
from app.tag_store import TagStore
from app.taxonomy import CategoryDraft
from tests.test_ledger_api import CAFE, HEADER, INCOME, SHOP, Provider


class LedgerReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "synthetic.sqlite3"
        self.store = TagStore(self.path)
        self.provider = Provider()
        self.service = LedgerService(self.store, self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.upload(SHOP + SHOP + CAFE)

    def upload(self, rows):
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", (HEADER + rows).encode(), "text/csv")},
            data={"classify": "false"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        return response.json()

    def groups(self, **params):
        response = self.client.get("/api/ledger/review/groups", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def group(self, name="SHOP"):
        return next(g for g in self.groups()["entries"] if g["namen"] == name)

    def save(self, edits):
        return self.client.post(
            "/api/ledger/review/changes",
            json={"taxonomy_version": self.groups()["taxonomy_version"], "edits": edits},
        )

    def edit(self, name="SHOP", **changes):
        group = self.group(name)
        return {"id": group["id"], "revision": group["revision"], **changes}

    def undo(self, batch):
        return self.client.post(f"/api/ledger/review/changes/{batch}/undo")

    def test_transaction_category_context_previews_exact_group_and_saves_with_undo(self):
        snapshot = self.service.taxonomy(None)
        group = self.group()
        tx = self.service.review().members(snapshot, group["id"], 25, 0).entries[0]
        response = self.client.get(f"/api/ledger/transactions/{tx.id}/category-context")
        self.assertEqual(response.status_code, 200, response.text)
        context = response.json()
        self.assertEqual(context["group"], group)
        self.assertEqual(context["group"]["count"], 2)
        self.assertEqual(context["taxonomy_version"], snapshot.id)
        self.assertIn("Bank fees", context["categories"])
        change = self.save(
            [{"id": group["id"], "revision": group["revision"], "category": "Bank fees"}]
        )
        self.assertEqual(change.status_code, 200, change.text)
        changed = [e for e in self.service.history().entries if e.namen == "SHOP"]
        self.assertTrue(all(e.tag.category_name == "Bank fees" for e in changed))
        self.assertEqual(self.group("CAFE")["category"], "Unknown")
        self.assertEqual(self.undo(change.json()["batch_id"]).status_code, 200)
        self.assertEqual(self.group()["category"], "Unknown")
        self.assertEqual(self.provider.calls, [])

    def test_category_context_missing_or_foreign_transactions_are_not_visible(self):
        self.assertEqual(
            self.client.get("/api/ledger/transactions/missing/category-context").status_code, 404
        )
        tx = self.service.history().entries[0]
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("INSERT INTO owners (id) VALUES ('other')")
            db.execute(
                "INSERT INTO accounts (id,owner_id,name,currency) VALUES ('foreign','other','Other','EUR')"
            )
            foreign = dict(db.execute("SELECT * FROM transactions WHERE id=?", (tx.id,)).fetchone())
            foreign.update(id="foreign-transaction", owner_id="other", account_id="foreign")
            db.execute(
                f"INSERT INTO transactions ({','.join(foreign)}) VALUES ({','.join('?' for _ in foreign)})",
                tuple(foreign.values()),
            )
        self.assertEqual(
            self.client.get(
                "/api/ledger/transactions/foreign-transaction/category-context"
            ).status_code,
            404,
        )

    def test_groups_use_ledger_counts_without_csv_observations(self):
        self.assertEqual(self.group()["count"], 2)
        self.upload(SHOP + SHOP + CAFE)
        self.assertEqual(self.group()["count"], 2)
        self.assertEqual(self.groups(search="merchant")["total"], 1)
        self.assertEqual(self.groups(direction="income")["total"], 0)
        self.assertEqual(self.groups(limit=1, offset=1)["entries"][0]["namen"], "CAFE")
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM review_observations").fetchone()[0], 0
            )
        self.assertNotIn("filename", str(self.groups()))
        self.assertEqual(self.provider.calls, [])

    def test_atomic_category_cache_transfer_save_future_import_and_undo(self):
        response = self.save([self.edit(category="Bank fees", transfer=True)])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(self.group()["transfer"])
        self.assertTrue(self.group()["reviewed"])
        self.assertEqual(self.group()["category"], "Bank fees")
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "2.50")
        # A different export imports a new exact-context transaction. Category memory
        # applies without AI; the explicit transfer choice does not become a rule.
        self.upload(SHOP.replace("22.04.2026", "25.04.2026"))
        entries = self.client.get("/api/ledger/transactions").json()["entries"]
        latest = next(e for e in entries if e["transaction_date"] == "2026-04-25")
        self.assertEqual(latest["tag"]["category_name"], "Bank fees")
        self.assertEqual(latest["tag"]["source"], "exact_rule")
        self.assertFalse(latest["is_internal_transfer"])
        self.assertIsNone(self.group()["transfer"])
        undo = self.undo(response.json()["batch_id"])
        self.assertEqual(undo.status_code, 200, undo.text)
        self.assertFalse(self.group()["transfer"])
        self.assertEqual(self.group()["category"], "Unknown")
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "3.37")
        self.assertEqual(self.provider.calls, [])

    def test_membership_or_decision_conflicts_reject_complete_batch(self):
        stale = self.edit(transfer=True)
        self.upload(SHOP.replace("22.04.2026", "25.04.2026"))
        response = self.save([self.edit("CAFE", category="Bank fees"), stale])
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.group("CAFE")["category"], "Unknown")
        self.assertFalse(self.group()["transfer"])
        first = self.save([self.edit(category="Bank fees")]).json()["batch_id"]
        self.save([self.edit(category="Unknown")])
        self.assertEqual(self.undo(first).status_code, 409)

    def test_individual_transfers_mixed_groups_and_safe_undo(self):
        group = self.group()
        members = self.client.get(f"/api/ledger/review/groups/{group['id']}/transactions").json()
        self.assertEqual(members["total"], 2)
        tx = members["entries"][0]
        response = self.save([self.edit(transfers=[{"transaction_id": tx["id"], "value": True}])])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(self.group()["transfer"])
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "2.79")
        # An independent edit must prevent review Undo.
        changed = self.client.put(
            f"/api/ledger/transactions/{tx['id']}/transfer",
            json={"is_internal_transfer": False, "expected_revision": 1},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.undo(response.json()["batch_id"]).status_code, 409)
        bad = self.save([self.edit(transfers=[{"transaction_id": "foreign", "value": True}])])
        self.assertEqual(bad.status_code, 422)

    def test_unknown_is_human_memory_and_durable_after_restart(self):
        response = self.save([self.edit(category="Unknown", transfer=True)])
        self.assertEqual(response.status_code, 200, response.text)
        reopened = LedgerService(TagStore(self.path), self.provider)
        self.assertEqual(
            reopened.review().page(reopened.taxonomy(None)).entries[0].category, "Unknown"
        )
        self.assertEqual(self.groups(needs_review=True)["total"], 1)
        with closing(self.store.ledger.connect()) as db:
            rule = db.execute(
                "SELECT * FROM review_rules WHERE group_id=?",
                (group_id("SHOP", "expense", "Merchant"),),
            ).fetchone()
            self.assertEqual((rule["category"], rule["reviewed"]), ("Unknown", 1))

    def test_audit_error_rolls_back_rules_tags_transfers_and_history(self):
        with closing(self.store.ledger.connect()) as db:
            db.execute(
                "CREATE TRIGGER synthetic_failure BEFORE INSERT ON ledger_review_changes BEGIN SELECT RAISE(ABORT,'synthetic failure'); END"
            )
        response = self.save([self.edit(category="Bank fees", transfer=True)])
        self.assertEqual(response.status_code, 503)
        self.assertFalse(self.group()["transfer"])
        self.assertEqual(self.group()["category"], "Unknown")
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM ledger_review_batches").fetchone()[0], 0
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM transfer_changes").fetchone()[0], 0)

    def test_new_migration_preserves_tags_markers_rules_and_existing_history(self):
        path = self.path.parent / "previous.sqlite3"
        with patch.dict(MIGRATIONS, tags=MIGRATIONS["tags"][:2]):
            old = TagStore(path)
            service = LedgerService(old, self.provider)
            service.upload((HEADER + SHOP).encode(), classify=False)
            tx = service.history().entries[0]
            service.set_transfer(tx.id, True, 0)
            cache = CategoryCache(path)
            cache.confirm({"CAFE": "Bank fees"})
            cache.store_ai({"AI synthetic": "Unknown"}, "synthetic-fingerprint")
            rules = ReviewStore(cache)
            with closing(rules.connect()) as db, db:
                identity = rules._ensure_group(db, "SHOP", "expense", "Merchant")
            rules.save(
                [{"id": identity, "category": "Bank fees", "reviewed": True, "revision": 0}],
                {"Bank fees", "Unknown"},
            )
        with closing(old.ledger.connect()) as db:
            tables = [
                r[0]
                for r in db.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table' AND name!='schema_migrations'"
                )
            ]
            before = {
                table: [tuple(row) for row in db.execute(f"SELECT * FROM {table}")]
                for table in tables
            }
        TagStore(path)
        with closing(old.ledger.connect()) as db:
            for table, rows in before.items():
                self.assertEqual([tuple(row) for row in db.execute(f"SELECT * FROM {table}")], rows)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_filters_find_full_groups_and_input_errors_do_not_write(self):
        self.upload(SHOP.replace("22.04.2026", "25.04.2026"))
        filtered = self.groups(account_id="default", date_from="2026-04-25")
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["entries"][0]["count"], 3)
        self.assertEqual(self.groups(date_to="2026-04-21")["total"], 0)
        self.assertEqual(
            self.client.get("/api/ledger/review/groups?account_id=foreign").status_code, 404
        )
        self.assertEqual(
            self.client.get(
                "/api/ledger/review/groups?date_from=2026-04-25&date_to=2026-04-22"
            ).status_code,
            422,
        )
        bad = self.edit(transfer=True)
        bad["transfer"] = "true"
        self.assertEqual(self.save([bad]).status_code, 422)
        self.assertFalse(self.group()["transfer"])

    def test_groups_can_be_scoped_to_one_import_and_to_unreviewed_decisions(self):
        import_id = self.upload(INCOME)["status"]["id"]
        scoped = self.groups(import_id=import_id)
        self.assertEqual([g["namen"] for g in scoped["entries"]], ["PAY"])
        self.assertEqual(self.groups()["total"], 3)
        self.assertEqual(
            self.client.get("/api/ledger/review/groups?import_id=missing").status_code, 404
        )
        self.assertEqual(self.groups(unreviewed="true")["total"], 3)
        self.assertEqual(self.save([self.edit(category="Bank fees")]).status_code, 200)
        remaining = self.groups(unreviewed="true")["entries"]
        self.assertEqual(sorted(g["namen"] for g in remaining), ["CAFE", "PAY"])
        self.assertEqual(self.groups(unreviewed="true", import_id=import_id)["total"], 1)
        self.assertEqual(self.provider.calls, [])

    def import_with_ai_tags(self):
        """Import PAY (Income), FEE (Bank fees) and MYSTERY (Unknown) as unconfirmed AI tags."""
        tags = {"PAY": "Income", "FEE": "Bank fees", "MYSTERY": "Unknown"}
        self.provider.classify_batch = lambda names, categories, usage: {n: tags[n] for n in names}
        rows = (
            INCOME
            + "TEST-ACCOUNT;26.04.2026;;5,00;FEE;EUR;Bank\n"
            + "TEST-ACCOUNT;27.04.2026;;1,00;MYSTERY;EUR;Somebody\n"
        )
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": ("ai.csv", (HEADER + rows).encode(), "text/csv")},
            data={"classify": "true"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        return response.json()["status"]["id"]

    def preview(self, import_id):
        response = self.client.get(
            "/api/ledger/review/accept-preview", params={"import_id": import_id}
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def accept(self, import_id, digest):
        return self.client.post(
            "/api/ledger/review/accept",
            json={
                "taxonomy_version": self.groups()["taxonomy_version"],
                "import_id": import_id,
                "digest": digest,
            },
        )

    def test_accepting_ai_tags_is_distinct_atomic_undoable_and_leaves_unknown(self):
        import_id = self.import_with_ai_tags()
        calls = len(self.provider.calls)
        preview = self.preview(import_id)
        self.assertEqual((preview["groups"], preview["transactions"]), (2, 2))
        self.assertEqual(preview["left_for_review"], 1)
        self.assertEqual({c["category"] for c in preview["categories"]}, {"Income", "Bank fees"})
        self.assertEqual(preview["taxonomy_version"], self.groups()["taxonomy_version"])
        response = self.accept(import_id, preview["digest"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["saved"], 2)
        accepted = {g["namen"]: g for g in self.groups(accepted_from_ai="true")["entries"]}
        self.assertEqual(set(accepted), {"PAY", "FEE"})
        self.assertTrue(all(g["reviewed"] for g in accepted.values()))
        self.assertFalse(self.group("MYSTERY")["reviewed"])
        self.assertFalse(self.group("SHOP")["accepted_from_ai"])
        self.assertEqual(self.preview(import_id)["groups"], 0)
        self.assertEqual(len(self.provider.calls), calls)
        undone = self.undo(response.json()["batch_id"])
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(self.groups(accepted_from_ai="true")["total"], 0)
        self.assertFalse(self.group("PAY")["reviewed"])

    def test_stale_preview_is_rejected_without_partial_saves(self):
        import_id = self.import_with_ai_tags()
        preview = self.preview(import_id)
        self.assertEqual(self.save([self.edit("FEE", category="Groceries")]).status_code, 200)
        stale = self.accept(import_id, preview["digest"])
        self.assertEqual(stale.status_code, 409, stale.text)
        self.assertFalse(self.group("PAY")["reviewed"])
        self.assertEqual(self.groups(accepted_from_ai="true")["total"], 0)
        self.assertEqual(self.accept("missing", preview["digest"]).status_code, 404)

    def test_later_person_edit_replaces_ai_acceptance_provenance(self):
        import_id = self.import_with_ai_tags()
        response = self.accept(import_id, self.preview(import_id)["digest"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(self.group("PAY")["accepted_from_ai"])
        self.assertEqual(self.save([self.edit("PAY", category="Income")]).status_code, 200)
        self.assertFalse(self.group("PAY")["accepted_from_ai"])
        self.assertTrue(self.group("FEE")["accepted_from_ai"])
        # Undoing the earlier acceptance must not override the newer person decision.
        self.assertEqual(self.undo(response.json()["batch_id"]).status_code, 409)

    def test_category_rule_preserves_existing_transaction_override(self):
        snapshot = self.service.taxonomy(None)
        group = self.group()
        members = self.service.review().members(snapshot, group["id"], 25, 0)
        category_id = next(c.id for c in snapshot.categories if c.definition.name == "Groceries")
        with closing(self.store.ledger.connect()) as db, db:
            db.execute(
                "INSERT INTO transaction_overrides VALUES (?,?,?,?,?,?,?)",
                (
                    "local",
                    "default",
                    members.entries[0].id,
                    snapshot.taxonomy_id,
                    category_id,
                    1,
                    1,
                ),
            )
        self.store.resolve_transactions(
            "local", snapshot.id, [e.id for e in members.entries], self.service.classifier
        )
        response = self.save([self.edit(category="Bank fees", transfer=True)])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(self.group()["category"])
        rows = self.service.review().members(snapshot, group["id"], 25, 0).entries
        self.assertEqual({r.tag.category_name for r in rows}, {"Groceries", "Bank fees"})
        self.assertTrue(all(r.is_internal_transfer for r in rows))

    def test_undo_preserves_stable_category_identity_after_legacy_label_rename(self):
        self.assertEqual(self.save([self.edit(category="Bank fees")]).status_code, 200)
        old = self.service.taxonomy(None)
        snapshot = self.store.revise_taxonomy(
            "local",
            old.taxonomy_id,
            old.revision,
            [
                CategoryDraft(
                    replace(c.definition, name="Renamed fees")
                    if c.definition.name == "Bank fees"
                    else c.definition,
                    category_id=c.id,
                )
                for c in old.categories
            ],
        )
        ids = [row.id for row in self.service.history().entries]
        self.store.resolve_transactions("local", snapshot.id, ids, self.service.classifier)
        self.assertEqual(self.group()["category"], "Renamed fees")
        response = self.save([self.edit(category="Groceries")])
        self.assertEqual(response.status_code, 200, response.text)
        undone = self.undo(response.json()["batch_id"])
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(self.group()["category"], "Renamed fees")
        self.assertEqual(self.provider.calls, [])
