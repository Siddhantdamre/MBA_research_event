import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import app as event  # noqa: E402


class App(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = str(Path(self.dir.name) / "event.db")
        self.db = event.open_db(self.path)
        for name, role in (("boss", "admin"), ("jo", "judge"), ("mo", "judge"), ("red", "team"), ("blue", "team")):
            event.add_user(self.db, name, role, "pw")
        self.app = event.create_app(self.path)

    def tearDown(self):
        self.db.close()
        self.dir.cleanup()

    def client(self, name=None):
        c = self.app.test_client()
        if name:
            r = self.post(c, "/login", username=name, password="pw")
            self.assertEqual(r.status_code, 302)
        return c

    def post(self, c, url, page=None, **data):
        """Sends a form the way a browser would: with the token from a page the user can see."""
        html = c.get(page or "/", follow_redirects=True).get_data(as_text=True)
        return c.post(url, data={"csrf": re.search(r'name="csrf" value="(\w+)"', html)[1], **data})

    def test_a_whole_event(self):
        boss, red, blue, jo, mo = (self.client(n) for n in ("boss", "red", "blue", "jo", "mo"))
        self.assertEqual(self.post(boss, "/admin/round", round="1", deadline="2099-01-01T10:00").status_code, 302)
        self.assertEqual(self.post(boss, "/admin/announce", message="Welcome <b>all</b>").status_code, 302)
        for c, text in ((red, "Red idea"), (blue, "Blue idea")):
            self.assertEqual(self.post(c, "/team/submit", round="1", proposal=text).status_code, 302)
        self.assertIn("Welcome &lt;b&gt;all", red.get("/team").get_data(as_text=True))
        self.assertEqual(self.post(boss, "/admin/panels", round="1", per_team="2").status_code, 302)
        for c, (r, b) in ((jo, (90, 70)), (mo, (60, 50))):
            self.assertEqual(self.post(c, "/judge/score/1", score=str(r), feedback="Clear").status_code, 302)
            self.assertEqual(self.post(c, "/judge/score/2", score=str(b), feedback="Vague").status_code, 302)
        page = boss.get("/admin?round=1").get_data(as_text=True)
        self.assertLess(page.index("<td>red"), page.index("<td>blue"))
        self.assertLess(page.index("<td>mo"), page.index("<td>jo"))  # harshest first
        self.assertNotIn("Clear", red.get("/team").get_data(as_text=True))  # feedback waits for the deadline
        self.post(boss, "/admin/round", round="1", deadline="2020-01-01T10:00")
        self.assertIn("Clear", red.get("/team").get_data(as_text=True))
        self.assertEqual(self.post(red, "/team/submit", round="1", proposal="late").status_code, 400)

    def test_the_score_sheet_page_needs_no_login(self):
        c = self.app.test_client()
        page = c.get("/sheet")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"score sheet", page.data)
        js = c.get("/sheet.mjs")
        self.assertEqual(js.status_code, 200)
        self.assertIn("javascript", js.content_type)
        page.close(); js.close()

    def test_forms_need_their_token(self):
        boss = self.client("boss")
        self.assertEqual(boss.post("/admin/announce", data={"message": "forged"}).status_code, 400)

    def test_roles_are_kept_apart(self):
        red, jo = self.client("red"), self.client("jo")
        self.assertEqual(red.get("/admin").status_code, 403)
        self.assertEqual(jo.get("/admin").status_code, 403)
        self.assertEqual(self.post(red, "/judge/score/1", score="100", feedback="me").status_code, 403)
        self.assertEqual(self.client().get("/admin").status_code, 302)

    def test_a_judge_cannot_score_what_is_not_assigned(self):
        boss, red, jo = self.client("boss"), self.client("red"), self.client("jo")
        self.post(boss, "/admin/round", round="1", deadline="2099-01-01T10:00")
        self.post(red, "/team/submit", round="1", proposal="x")
        self.assertEqual(self.post(jo, "/judge/score/1", score="1", feedback="x").status_code, 403)

    def test_bad_values_get_a_clear_answer(self):
        boss = self.client("boss")
        for data in ({"round": "0", "deadline": "2099-01-01T10:00"}, {"round": "1", "deadline": "soon"}, {"round": "x", "deadline": ""}):
            self.assertEqual(self.post(boss, "/admin/round", **data).status_code, 400)

    def test_wrong_password(self):
        r = self.post(self.client(), "/login", username="boss", password="no")
        self.assertIn("Wrong name or password", r.get_data(as_text=True))

    def test_demo_event_shows_corrected_places(self):
        db = event.open_db(":memory:")
        event.fill_demo(db)
        r = event.results(db, 1)
        self.assertEqual(len(r["teams"]), 12)
        self.assertEqual(r["judges"][0]["name"], "judge2")  # the harsh one
        self.assertEqual(r["judges"][-1]["name"], "judge4")  # the generous one
        db.close()


if __name__ == "__main__":
    unittest.main()
