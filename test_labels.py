import contextlib
import io
import os
import tempfile
import unittest

import labels as L


def item(i, title="Черевики чорні", color="Black", size="36", stock=True, group="g1", gender="female"):
    s = "<size>%s</size>" % size if size else ""
    return ("<item><id>%s</id><title>%s</title><color>%s</color><gender>%s</gender>%s<item_group_id>%s</item_group_id>"
            "<availability>%s</availability></item>") % (i, title, color, gender, s, group, "in stock" if stock else "out of stock")


def feed(*items):
    return ("<rss><channel>%s</channel></rss>" % "".join(items)).encode()


def shoe(n, sizes, all_sizes=("36", "37", "38", "39", "40", "41"), **kw):
    return [item("%s-%s" % (n, s), size=s, stock=s in sizes, **kw) for s in all_sizes]


def labels(*items):
    return {d["id"]: L.decide(c) for c in L.by_colour(L.parse(feed(*items))).values() for d in c}


class Rules(unittest.TestCase):
    def test_owner_table(self):
        for sizes, want in [("36", "malo"), ("36 41", "malo"), ("37 38", "malo"), ("36 37 38", "ok"),
                            ("37 38 39 40", "ok"), ("36 37 38 39 40 41", "ok"), ("36 40 41", "ok"), ("", "malo")]:
            with self.subTest(sizes=sizes):
                self.assertEqual(set(labels(*shoe("a", sizes.split())).values()), {want})

    def test_colour_does_not_pull_another(self):
        r = labels(*shoe("black", ["36"]), *shoe("brown", ["36", "37", "38", "39"], title="Черевики коричневі", color="Brown"))
        self.assertEqual({v for k, v in r.items() if k.startswith("black")}, {"malo"})
        self.assertEqual({v for k, v in r.items() if k.startswith("brown")}, {"ok"})

    def test_same_title_different_colour(self):
        r = labels(*shoe("a", ["36"]), *shoe("b", ["36", "37", "38"], color="Brown"))
        self.assertEqual((r["a-36"], r["b-36"]), ("malo", "ok"))

    def test_no_size_always_stays(self):
        self.assertEqual(labels(item("bag", size=None), item("cream", size=None, stock=False, group="g2")),
                         {"bag": "ok", "cream": "ok"})

    def test_men_same_rule(self):
        men = ("40", "41", "42", "43", "44", "45")
        self.assertEqual(labels(*shoe("m", ["40", "41"], men, gender="male"))["m-40"], "malo")
        self.assertEqual(labels(*shoe("m", ["40", "41", "42"], men, gender="male"))["m-40"], "ok")

    def test_duplicate_size_counts_once(self):
        self.assertEqual(labels(item("1", size="36"), item("2", size="36"), item("3", size="37"))["1"], "malo")


class Protection(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.out = os.path.join(self.dir.name, "labels.csv")

    def run_feed(self, data, *extra):
        path = os.path.join(self.dir.name, "f.xml")
        with open(path, "wb") as f:
            f.write(data)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return L.main(["--feed", path, "--out", self.out, *extra])

    def saved(self):
        with open(self.out) as f:
            return f.read()

    def full(self, n):
        return [x for k in range(n) for x in shoe("s%d" % k, ["36", "37", "38"], group="g%d" % k)]

    def test_bad_feeds_keep_old_file(self):
        self.assertEqual(self.run_feed(feed(*self.full(10))), 0)
        before = self.saved()
        dead = [x for k in range(10) for x in shoe("s%d" % k, [], group="g%d" % k)]
        for name, bad in [("empty", feed()), ("cut", feed(*self.full(10))[:-40]), ("html", b"<html>error</html>"),
                          ("shrunk", feed(*self.full(2))), ("all out of stock", feed(*dead)),
                          ("duplicate id", feed(item("1"), item("1")))]:
            with self.subTest(name):
                self.assertEqual(self.run_feed(bad), 1)
                self.assertEqual(self.saved(), before)

    def test_season_off_passes(self):
        self.assertEqual(self.run_feed(feed(*self.full(10))), 0)
        self.assertEqual(self.run_feed(feed(*self.full(5))), 0)

    def test_reads_old_column_name(self):
        self.assertEqual(self.run_feed(feed(*self.full(10))), 0)
        body = self.saved().split("\n", 1)
        self.assertEqual(body[0], "g:id,internal_label")
        with open(self.out, "w") as f:
            f.write("g:id,g:custom_label_0\n" + body[1])
        self.assertEqual(len(L.read_old(self.out)), 60)
        self.assertEqual(self.run_feed(feed(*self.full(2))), 1)
        self.assertEqual(self.run_feed(feed(*self.full(10))), 0)
        self.assertEqual(self.saved().split("\n")[0], "g:id,internal_label")

    def test_force(self):
        self.assertEqual(self.run_feed(feed(*self.full(10))), 0)
        self.assertEqual(self.run_feed(feed(*self.full(2)), "--force"), 0)


if __name__ == "__main__":
    unittest.main()
