"""Tests der erweiterten Couple-App-Funktionen (eigene temporaere Datenbank, kein Netzwerk)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

TEST_DIR = tempfile.mkdtemp()
os.environ["DATA_DIR"] = TEST_DIR
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import features  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)
TODAY = features.today()


def post(path, body):
    return client.post(path, json=body)


class ExpenseTests(unittest.TestCase):
    def setUp(self):
        with features.db() as conn:
            conn.execute("DELETE FROM expenses")

    def balance(self):
        return client.get("/api/expenses/summary").json()["balance"]

    def test_even_split_creates_debt_for_the_other(self):
        post("/api/expenses", {"title": "Wocheneinkauf", "amount_cents": 10000, "paid_by": "Partner A"})
        self.assertEqual(self.balance(), {"owed_by": "Partner B", "owed_to": "Partner A", "amount_cents": 5000})

    def test_expenses_offset_each_other(self):
        post("/api/expenses", {"title": "Einkauf", "amount_cents": 10000, "paid_by": "Partner A"})
        post("/api/expenses", {"title": "Kino", "amount_cents": 4000, "paid_by": "Partner B"})
        self.assertEqual(self.balance()["amount_cents"], 3000)
        self.assertEqual(self.balance()["owed_by"], "Partner B")

    def test_custom_split_only_for_one_partner(self):
        # Partner B kauft ein Geschenk nur fuer Partner A (A traegt 100 %)
        post("/api/expenses", {"title": "Geschenk", "amount_cents": 3000, "paid_by": "Partner B", "share_a_pct": 100})
        self.assertEqual(self.balance(), {"owed_by": "Partner A", "owed_to": "Partner B", "amount_cents": 3000})

    def test_odd_cent_rounds_to_whole_cent(self):
        post("/api/expenses", {"title": "Eis", "amount_cents": 101, "paid_by": "Partner A"})
        self.assertEqual(self.balance()["amount_cents"], 51)

    def test_settle_brings_balance_to_zero_in_both_directions(self):
        post("/api/expenses", {"title": "Miete", "amount_cents": 20000, "paid_by": "Partner A"})
        r = client.post("/api/expenses/settle").json()
        self.assertEqual(r["balance"]["amount_cents"], 0)
        self.assertEqual(r["settlement"]["kind"], "settlement")
        self.assertEqual(r["settlement"]["paid_by"], "Partner B")
        post("/api/expenses", {"title": "Strom", "amount_cents": 8000, "paid_by": "Partner B"})
        r = client.post("/api/expenses/settle").json()
        self.assertEqual(r["balance"]["amount_cents"], 0)
        self.assertEqual(r["settlement"]["paid_by"], "Partner A")

    def test_settle_without_debt_is_rejected(self):
        self.assertEqual(client.post("/api/expenses/settle").status_code, 400)

    def test_settlement_is_not_counted_as_spending(self):
        post("/api/expenses", {"title": "Essen", "amount_cents": 6000, "paid_by": "Partner A", "category": "Restaurant"})
        client.post("/api/expenses/settle")
        s = client.get("/api/expenses/summary").json()
        self.assertEqual(s["month_total_cents"], 6000)
        self.assertEqual(s["by_category"], [{"category": "Restaurant", "cents": 6000}])

    def test_delete_removes_expense_from_balance(self):
        e = post("/api/expenses", {"title": "Irrtum", "amount_cents": 5000, "paid_by": "Partner A"}).json()
        client.delete(f"/api/expenses/{e['id']}")
        self.assertEqual(self.balance()["amount_cents"], 0)

    def test_validation(self):
        base = {"title": "x", "amount_cents": 5, "paid_by": "Partner A"}
        self.assertEqual(post("/api/expenses", {**base, "amount_cents": 0}).status_code, 422)
        self.assertEqual(post("/api/expenses", {**base, "paid_by": "Jemand"}).status_code, 422)
        self.assertEqual(post("/api/expenses", {**base, "date": "31.12.2026"}).status_code, 422)
        self.assertEqual(post("/api/expenses", {**base, "share_a_pct": 120}).status_code, 422)
        self.assertEqual(post("/api/expenses", {**base, "title": ""}).status_code, 422)


class TaskTests(unittest.TestCase):
    def setUp(self):
        with features.db() as conn:
            conn.execute("DELETE FROM tasks")

    def test_complete_and_reopen(self):
        t = post("/api/tasks", {"title": "Müll rausbringen", "assignee": "Partner A"}).json()
        r = client.put(f"/api/tasks/{t['id']}/done", json={"is_done": True, "by": "Partner A"}).json()
        self.assertTrue(r["task"]["is_done"])
        self.assertEqual(r["task"]["done_by"], "Partner A")
        self.assertIsNone(r["next_task"])
        r = client.put(f"/api/tasks/{t['id']}/done", json={"is_done": False}).json()
        self.assertFalse(r["task"]["is_done"])

    def test_recurring_task_creates_next_one_in_the_future(self):
        past = (TODAY - timedelta(days=20)).isoformat()
        t = post("/api/tasks", {"title": "Bad putzen", "due_date": past, "repeat": "weekly"}).json()
        r = client.put(f"/api/tasks/{t['id']}/done", json={"is_done": True, "by": "Partner B"}).json()
        nxt = r["next_task"]
        self.assertIsNotNone(nxt)
        self.assertFalse(nxt["is_done"])
        self.assertGreaterEqual(nxt["due_date"], TODAY.isoformat())
        self.assertEqual(date.fromisoformat(nxt["due_date"]).weekday(), date.fromisoformat(past).weekday())

    def test_completing_twice_does_not_duplicate_recurring_task(self):
        t = post("/api/tasks", {"title": "Pflanzen gießen", "repeat": "daily"}).json()
        before = len(client.get("/api/tasks").json())
        client.put(f"/api/tasks/{t['id']}/done", json={"is_done": True})
        client.put(f"/api/tasks/{t['id']}/done", json={"is_done": True})
        self.assertEqual(len(client.get("/api/tasks").json()), before + 1)

    def test_monthly_repeat_handles_short_months(self):
        t = post("/api/tasks", {"title": "Miete überweisen", "due_date": "2026-01-31", "repeat": "monthly"}).json()
        r = client.put(f"/api/tasks/{t['id']}/done", json={"is_done": True}).json()
        self.assertGreaterEqual(r["next_task"]["due_date"], TODAY.isoformat())

    def test_missing_and_invalid(self):
        self.assertEqual(client.put("/api/tasks/99999/done", json={"is_done": True}).status_code, 404)
        self.assertEqual(post("/api/tasks", {"title": "x", "due_date": "morgen"}).status_code, 422)
        self.assertEqual(post("/api/tasks", {"title": "x", "assignee": "Hund"}).status_code, 422)

    def test_open_tasks_sorted_by_due_date_then_undated_and_done_last(self):
        post("/api/tasks", {"title": "ohne Datum"})
        post("/api/tasks", {"title": "spät", "due_date": "2099-01-01"})
        post("/api/tasks", {"title": "früh", "due_date": "2098-01-01"})
        done = post("/api/tasks", {"title": "erledigt"}).json()
        client.put(f"/api/tasks/{done['id']}/done", json={"is_done": True})
        self.assertEqual([t["title"] for t in client.get("/api/tasks").json()], ["früh", "spät", "ohne Datum", "erledigt"])

    def test_summary_counts_overdue_and_open_per_assignee(self):
        post("/api/tasks", {"title": "überfällig", "assignee": "Partner A", "due_date": (TODAY - timedelta(days=2)).isoformat()})
        post("/api/tasks", {"title": "heute", "assignee": "Beide", "due_date": TODAY.isoformat()})
        s = client.get("/api/summary").json()["tasks"]
        self.assertEqual(s["overdue"], 1)
        self.assertEqual(s["open_by_assignee"]["Partner A"], 1)
        self.assertEqual(s["open_by_assignee"]["Beide"], 1)


class MemoryTests(unittest.TestCase):
    def test_create_list_delete(self):
        m = post("/api/memories", {"title": "Erstes Date", "date": "2023-05-12", "emoji": "🍕"}).json()
        self.assertIn(m["id"], [x["id"] for x in client.get("/api/memories").json()])
        client.delete(f"/api/memories/{m['id']}")
        self.assertNotIn(m["id"], [x["id"] for x in client.get("/api/memories").json()])

    def test_date_required_and_valid(self):
        self.assertEqual(post("/api/memories", {"title": "x", "date": ""}).status_code, 422)
        self.assertEqual(post("/api/memories", {"title": "x", "date": "2026-02-30"}).status_code, 422)

    def test_on_this_day_only_lists_past_years(self):
        day = min(TODAY.day, 28) if TODAY.month == 2 else TODAY.day
        two_years_ago = TODAY.replace(year=TODAY.year - 2, day=day)
        post("/api/memories", {"title": "Vor zwei Jahren", "date": two_years_ago.isoformat()})
        post("/api/memories", {"title": "Dieses Jahr", "date": TODAY.isoformat()})
        titles = {x["title"]: x["years_ago"] for x in client.get("/api/summary").json()["on_this_day"]}
        self.assertEqual(titles.get("Vor zwei Jahren"), 2)
        self.assertNotIn("Dieses Jahr", titles)


class GratitudeTests(unittest.TestCase):
    def setUp(self):
        with features.db() as conn:
            conn.execute("DELETE FROM gratitude")

    def test_streak_counts_days_where_both_wrote(self):
        with features.db() as conn:
            for offset in (1, 2, 3):
                day = (TODAY - timedelta(days=offset)).isoformat()
                for p in features.PARTNERS:
                    conn.execute("INSERT INTO gratitude (partner, text, date, created_at) VALUES (?, 'x', ?, ?)", (p, day, day))
            # Lücke: vor 4 Tagen schrieb nur einer
            conn.execute("INSERT INTO gratitude (partner, text, date, created_at) VALUES ('Partner A', 'x', ?, 'x')",
                         ((TODAY - timedelta(days=4)).isoformat(),))
        s = client.get("/api/summary").json()
        self.assertEqual(s["gratitude_streak"], 3)
        self.assertEqual(s["gratitude_today"], {"Partner A": False, "Partner B": False})

    def test_today_entry_updates_summary_and_extends_streak(self):
        post("/api/gratitude", {"partner": "Partner A", "text": "Kaffee ans Bett"})
        self.assertEqual(client.get("/api/summary").json()["gratitude_today"], {"Partner A": True, "Partner B": False})
        post("/api/gratitude", {"partner": "Partner B", "text": "Dein Lachen"})
        self.assertEqual(client.get("/api/summary").json()["gratitude_streak"], 1)

    def test_empty_text_rejected(self):
        self.assertEqual(post("/api/gratitude", {"partner": "Partner A", "text": ""}).status_code, 422)


class WatchlistTests(unittest.TestCase):
    def test_rating_marks_as_done_and_stores_per_partner(self):
        w = post("/api/watchlist", {"title": "Dune 3", "kind": "Film", "added_by": "Partner A"}).json()
        self.assertEqual(w["status"], "todo")
        r = client.put(f"/api/watchlist/{w['id']}", json={"rating_partner": "Partner A", "rating": 5}).json()
        self.assertEqual((r["status"], r["rating_a"], r["rating_b"]), ("done", 5, None))
        r = client.put(f"/api/watchlist/{w['id']}", json={"rating_partner": "Partner B", "rating": 3}).json()
        self.assertEqual((r["rating_a"], r["rating_b"]), (5, 3))

    def test_validation(self):
        self.assertEqual(post("/api/watchlist", {"title": "x", "kind": "Podcast"}).status_code, 422)
        w = post("/api/watchlist", {"title": "y"}).json()
        self.assertEqual(client.put(f"/api/watchlist/{w['id']}", json={"rating_partner": "Partner A", "rating": 9}).status_code, 422)
        self.assertEqual(client.put("/api/watchlist/99999", json={"status": "done"}).status_code, 404)


class StatsAndExportTests(unittest.TestCase):
    def test_stats_work_on_empty_and_filled_database(self):
        s = client.get("/api/stats").json()
        for key in ("year", "tasks_done", "photos", "spent_cents", "hugs", "gratitude_entries", "watched_together"):
            self.assertIn(key, s)
            self.assertIsInstance(s[key], int)

    def test_export_contains_all_new_tables(self):
        post("/api/memories", {"title": "Export-Test", "date": "2024-01-01"})
        r = client.get("/api/export")
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["content-disposition"])
        data = json.loads(r.content)
        for table in ("expenses", "tasks", "memories", "gratitude", "watchlist", "events", "photos", "profile"):
            self.assertIn(table, data)
        self.assertTrue(any(m["title"] == "Export-Test" for m in data["memories"]))

    def test_existing_routes_still_work(self):
        for path in ("/api/events", "/api/photos", "/api/profile", "/api/quiz", "/api/coupons"):
            self.assertEqual(client.get(path).status_code, 200, path)


if __name__ == "__main__":
    unittest.main()
