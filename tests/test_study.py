"""Tests for src/study.py. Run: python -m unittest discover -s tests"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("study", REPO / "src" / "study.py")
study = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(study)

CONFIG = """# Study config: BIO101

## Content folders
| Folder | Role | Units |
|---|---|---|
| lectures | material | week01, week02 |
| psets | both | psets |
| exams/practice.md (this file only) | style-reference | — |

## Preferences
- Question formats: short answer
"""

TOPICS = """# Topics: BIO101

## Unit: week01 (lectures/week01/)

### week01-ph — pH and buffers
Sources: `lectures/week01/notes.md` §1; `lectures/week01/slides deck.pptx` slide 2
Concepts:
- pH is the negative log of hydrogen ion concentration
- A buffer resists pH change near its pKa

### week01-water — Properties of water
Sources: lectures/week01/notes.md §2
Concepts:
- Hydrogen bonding gives water a high heat capacity

## Unit: week02 (lectures/week02/)

### week02-enzyme-kinetics — Michaelis-Menten kinetics
Sources: lectures/week02/notes.md p.1 (intro); psets/pset1.tex Problem 2
Concepts:
- Km is the substrate concentration at half Vmax
- Competitive inhibition raises apparent Km
"""


def make_course(tmp: Path) -> Path:
    root = tmp / "BIO101"
    for rel, text in {
        "lectures/week01/notes.md": "# pH\n",
        "lectures/week02/notes.md": "# Enzymes\n",
        "psets/pset1.tex": "\\section{Problem 2}\n",
        "psets/pset1.pdf": "%PDF compiled from tex",
        "psets/build/pset1.aux": "aux",
        "psets/figures/plot.pdf": "%PDF figure",
        "psets/.hidden.md": "hidden",
        "exams/practice.md": "Q1. Why ...\n",
        "exams/other.md": "not configured",
        "lectures/week01/image.png": "png",
    }.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    with zipfile.ZipFile(root / "lectures/week01/slides deck.pptx", "w") as z:
        z.writestr("ppt/slides/slide10.xml", "<p:sld><a:p><a:t>Ten</a:t></a:p></p:sld>")
        z.writestr("ppt/slides/slide2.xml", "<p:sld><a:p><a:t>Two &amp; more</a:t></a:p></p:sld>")
    (root / "study").mkdir()
    (root / "study/config.md").write_text(CONFIG, encoding="utf-8")
    (root / "study/topics.md").write_text(TOPICS, encoding="utf-8")
    return root

SUPP_CONFIG = CONFIG.replace("| Folder | Role | Units |\n|---|---|---|\n", "| Folder | Role | Units | Kind |\n|---|---|---|---|\n")
SUPP_CONFIG = SUPP_CONFIG.replace("| lectures | material | week01, week02 |", "| lectures | material | week01, week02 | — |")
SUPP_CONFIG = SUPP_CONFIG.replace("| psets | both | psets |", "| psets | both | psets | — |")
SUPP_CONFIG = SUPP_CONFIG.replace("| exams/practice.md (this file only) | style-reference | — |",
                                  "| exams/practice.md (this file only) | style-reference | — | — |\n"
                                  "| deep-dives | material | deep-dives | supplementary |")

SUPP_TOPICS = TOPICS + """
### week02-allosteric-deep-dive — Allosteric regulation deep-dive
Sources: `lectures/week02/notes.md` §3
Kind: supplementary
Concepts:
- Allosteric inhibitors lower Vmax instead of raising apparent Km

## Unit: deep-dives (deep-dives/)

### deep-dives-climbing-fiber-timing — Climbing fiber timing
Sources: `deep-dives/cerebellum.md` §1
Kind: supplementary
Concepts:
- Climbing fiber input arrives with the same fixed delay
"""


def make_supp_course(tmp: Path) -> Path:
    root = make_course(tmp)
    (root / "deep-dives").mkdir()
    (root / "deep-dives/cerebellum.md").write_text("# Cerebellum\n", encoding="utf-8")
    (root / "study/config.md").write_text(SUPP_CONFIG, encoding="utf-8")
    (root / "study/topics.md").write_text(SUPP_TOPICS, encoding="utf-8")
    run(root, "manifest", "--write")
    run(root, "init-progress")
    return root


def run(root: Path, *args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = study.main(["--root", str(root), *args])
    return code, out.getvalue(), err.getvalue()


class TierRules(unittest.TestCase):
    def rec(self, **kw):
        r = study.fresh_record()
        r.update(kw)
        return r

    def test_promote_at_three_points_with_partials(self):
        r = self.rec()
        for res in ("correct", "partial", "correct"):
            study.apply_result(r, 1, res, "c")
        self.assertEqual(r["tier"], 1)
        self.assertEqual(r["points"], 2.5)
        msg = study.apply_result(r, 1, "partial", "c")
        self.assertEqual((r["tier"], r["points"], r["consecutive_misses"]), (2, 0, 0))
        self.assertIn("promoted T1 → T2", msg)
        self.assertEqual(r["last_tier_change"]["from"], 1)

    def test_t3_promotes_to_mastered(self):
        r = self.rec(tier=3, points=2)
        study.apply_result(r, 3, "correct", "c")
        self.assertEqual(r["tier"], "mastered")

    def test_demote_after_two_consecutive_misses(self):
        r = self.rec(tier=2, points=1.5)
        study.apply_result(r, 2, "incorrect", "c")
        self.assertEqual(r["tier"], 2)
        study.apply_result(r, 2, "incorrect", "c")
        self.assertEqual((r["tier"], r["points"], r["consecutive_misses"]), (1, 0, 0))

    def test_partial_does_not_reset_misses_but_correct_does(self):
        r = self.rec(tier=2)
        study.apply_result(r, 2, "incorrect", "c")
        study.apply_result(r, 2, "partial", "c")
        self.assertEqual(r["consecutive_misses"], 1)
        study.apply_result(r, 2, "incorrect", "c")
        self.assertEqual(r["tier"], 1)
        r = self.rec(tier=2)
        study.apply_result(r, 2, "incorrect", "c")
        study.apply_result(r, 2, "correct", "c")
        study.apply_result(r, 2, "incorrect", "c")
        self.assertEqual(r["tier"], 2)

    def test_never_below_t1(self):
        r = self.rec()
        for _ in range(3):
            study.apply_result(r, 1, "incorrect", "c")
        self.assertEqual(r["tier"], 1)

    def test_mastered_miss_drops_to_t3_and_correct_changes_nothing(self):
        r = self.rec(tier="mastered")
        study.apply_result(r, 3, "correct", "c")
        self.assertEqual((r["tier"], r["points"]), ("mastered", 0))
        study.apply_result(r, 3, "incorrect", "c")
        self.assertEqual(r["tier"], 3)

    def test_forced_above_counts_at_current_tier_and_never_skips(self):
        r = self.rec(tier=1, points=2)
        study.apply_result(r, 3, "correct", "c", forced=True)
        self.assertEqual(r["tier"], 2)  # not 3: one tier at a time
        r = self.rec(tier=1, points=1)
        study.apply_result(r, 3, "incorrect", "c", forced=True)
        study.apply_result(r, 3, "incorrect", "c", forced=True)
        self.assertEqual((r["tier"], r["points"], r["consecutive_misses"]), (1, 1, 0))
        self.assertTrue(r["attempts"][-1]["forced"])

    def test_forced_below_is_logged_only(self):
        r = self.rec(tier=3, points=1, consecutive_misses=1)
        study.apply_result(r, 1, "incorrect", "c", forced=True)
        self.assertEqual((r["tier"], r["points"], r["consecutive_misses"]), (3, 1, 1))
        self.assertEqual(len(r["attempts"]), 1)

    def test_weak_concepts_added_on_miss_and_cleared_on_correct(self):
        r = self.rec()
        study.apply_result(r, 1, "partial", "Km meaning", source="mock-exam")
        self.assertEqual(r["weak_concepts"][0]["source"], "mock-exam")
        study.apply_result(r, 1, "incorrect", "km MEANING")
        self.assertEqual(len(r["weak_concepts"]), 1)
        study.apply_result(r, 1, "correct", "Km meaning ")
        self.assertEqual(r["weak_concepts"], [])

    def test_attempts_and_stems_are_capped(self):
        r = self.rec()
        for i in range(25):
            study.apply_result(r, 1, "incorrect", "c", stem=f"q{i}")
        self.assertEqual(len(r["attempts"]), study.MAX_ATTEMPTS)
        self.assertEqual(r["recent_stems"], [f"q{i}" for i in range(17, 25)])

    def test_bad_input_rejected(self):
        with self.assertRaises(study.StudyError):
            study.apply_result(self.rec(), 1, "maybe", "c")
        with self.assertRaises(study.StudyError):
            study.parse_tier("4")
        self.assertEqual(study.parse_tier("hard"), 3)
        self.assertEqual(study.parse_tier("T2"), 2)


class Buckets(unittest.TestCase):
    today = dt.date(2026, 10, 21)

    def b(self, **kw):
        r = study.fresh_record()
        r.update(kw)
        return study.bucket(r, today=self.today)[0]

    def test_buckets(self):
        miss = [{"date": "2026-10-20 10:00", "tier": 1, "result": "incorrect", "concept": "c", "source": "quiz"}]
        ok = [{"date": "2026-10-20 10:00", "tier": 1, "result": "correct", "concept": "c", "source": "quiz"}]
        self.assertEqual(self.b(attempts=miss, last_quizzed="2026-10-20 10:00"), 1)
        self.assertEqual(self.b(attempts=ok, last_quizzed="2026-10-20 10:00",
                                last_tier_change={"date": "2026-10-18 09:00", "from": 2, "to": 1}), 1)
        self.assertEqual(self.b(attempts=ok, last_quizzed="2026-10-20 10:00",
                                last_tier_change={"date": "2026-10-01 09:00", "from": 2, "to": 1}), 3)
        self.assertEqual(self.b(weak_concepts=[{"concept": "c", "added": "2026-10-20", "source": "teach"}]), 2)
        self.assertEqual(self.b(last_quizzed="2026-10-20 10:00", attempts=ok,
                                weak_concepts=[{"concept": "c", "added": "2026-10-20 11:00", "source": "teach"}]), 2)
        self.assertEqual(self.b(last_quizzed="2026-10-20 10:00", attempts=ok,
                                weak_concepts=[{"concept": "c", "added": "2026-10-19 11:00", "source": "teach"}]), 3)
        self.assertEqual(self.b(), 4)
        self.assertEqual(self.b(tier="mastered", last_quizzed="2026-10-01 10:00", attempts=ok), 5)
        self.assertIsNone(self.b(tier="mastered", last_quizzed="2026-10-15 10:00", attempts=ok))
        r = study.fresh_record()
        r.update(tier="mastered", last_quizzed="2026-10-15 10:00", attempts=ok)
        self.assertEqual(study.bucket(r, all_mastered=True, today=self.today)[0], 5)


class CourseFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = make_course(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_parse_topics_and_sources(self):
        topics, _ = study.parse_topics(TOPICS)
        self.assertEqual([t.id for t in topics], ["week01-ph", "week01-water", "week02-enzyme-kinetics"])
        self.assertEqual(topics[0].sources[1], ("lectures/week01/slides deck.pptx", "slide 2"))
        self.assertEqual([s for s, _ in topics[2].sources], ["lectures/week02/notes.md", "psets/pset1.tex"])
        self.assertEqual(len(topics[2].concepts), 2)
        self.assertEqual(topics[2].unit, "week02")

    def test_parse_config_strips_notes(self):
        folders = study.parse_config(CONFIG)
        self.assertEqual(folders[2], {"folder": "exams/practice.md", "role": "style-reference",
                                      "units": [], "kind": "core"})
        self.assertEqual(folders[0]["units"], ["week01", "week02"])

    def test_scan_exclusions(self):
        files = [p for p, _ in study.scan(self.root, "psets")]
        self.assertEqual(files, ["psets/pset1.tex"])  # compiled pdf, build/, figures/, hidden skipped
        files = [p for p, _ in study.scan(self.root, "lectures")]
        self.assertEqual(files, ["lectures/week01/notes.md", "lectures/week01/slides deck.pptx",
                                 "lectures/week02/notes.md"])

    def test_extract_pptx_orders_slides_numerically(self):
        text = study.extract(self.root / "lectures/week01/slides deck.pptx")
        self.assertLess(text.index("Two & more"), text.index("Ten"))
        self.assertIn("--- slide 1 ---", text)

    def test_extract_docx_and_ipynb(self):
        docx = self.root / "a.docx"
        with zipfile.ZipFile(docx, "w") as z:
            z.writestr("word/document.xml", "<w:document><w:p><w:r><w:t>Hello</w:t></w:r></w:p>"
                                            "<w:p><w:r><w:t>World</w:t></w:r></w:p></w:document>")
        self.assertEqual(study.extract(docx).split(), ["Hello", "World"])
        nb = self.root / "n.ipynb"
        nb.write_text(json.dumps({"cells": [
            {"cell_type": "markdown", "source": ["# Title"]},
            {"cell_type": "code", "source": "x = 1", "outputs": [{"text": ["1\n"]}]}]}), encoding="utf-8")
        text = study.extract(nb)
        self.assertIn("# Title", text)
        self.assertIn("[output]\n1", text)
        with self.assertRaises(study.StudyError):
            study.extract(self.root / "lectures/week01/image.png")

    def test_manifest_write_then_diff(self):
        code, out, _ = run(self.root, "manifest", "--write")
        self.assertEqual(code, 0, out)
        course = study.Course(self.root)
        self.assertEqual(course.manifest["exams/practice.md"][1], "(style)")
        self.assertEqual(course.manifest["lectures/week02/notes.md"][1], "week02")
        self.assertNotIn("exams/other.md", course.manifest)
        self.assertEqual(study.diff_manifest(course), {"new": [], "modified": [], "deleted": []})
        (self.root / "lectures/week02/extra.md").write_text("new", encoding="utf-8")
        (self.root / "lectures/week01/notes.md").unlink()
        d = study.diff_manifest(study.Course(self.root))
        self.assertEqual(d["new"], ["lectures/week02/extra.md"])
        self.assertEqual(d["deleted"], ["lectures/week01/notes.md"])
        # rewriting keeps the topics and replaces the old table
        run(self.root, "manifest", "--write")
        text = (self.root / "study/topics.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("## Manifest"), 1)
        self.assertIn("### week02-enzyme-kinetics", text)

    def test_init_progress_is_idempotent_and_keeps_progress(self):
        self.assertEqual(run(self.root, "init-progress")[0], 0)
        run(self.root, "record", "--topic", "week01-ph", "--tier", "1", "--result", "correct", "--concept", "c")
        code, out, _ = run(self.root, "init-progress")
        self.assertIn("added 0", out)
        data = json.loads((self.root / "study/progress.json").read_text(encoding="utf-8"))
        self.assertEqual(data["topics"]["week01-ph"]["points"], 1)
        lines = (self.root / "study/progress.json").read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[3].startswith('"week01-ph": {'))  # one topic per line

    def test_record_add_weak_mark_taught(self):
        run(self.root, "init-progress")
        code, out, _ = run(self.root, "record", "--topic", "week01-ph", "--tier", "easy",
                           "--result", "partial", "--concept", "buffers", "--stem", " ".join(["w"] * 30))
        self.assertEqual(code, 0)
        self.assertIn("points 0 → 0.5 of 3", out)
        run(self.root, "add-weak", "--topic", "week01-water", "--concept", "heat capacity")
        run(self.root, "mark-taught", "--topic", "week01-water")
        recs = study.load_progress(self.root)["topics"]
        self.assertEqual(len(recs["week01-ph"]["recent_stems"][0].split()), 15)
        self.assertEqual(recs["week01-water"]["weak_concepts"][0]["source"], "teach")
        self.assertIsNotNone(recs["week01-water"]["taught"])
        code, _, err = run(self.root, "record", "--topic", "nope", "--tier", "1", "--result", "correct", "--concept", "c")
        self.assertEqual(code, 1)
        self.assertIn("unknown topic ID", err)

    def test_scope_resolution(self):
        run(self.root, "init-progress")
        course = study.Course(self.root)
        ids = lambda toks: [t.id for t in study.resolve_scope(course, toks)[0]]  # noqa: E731
        self.assertEqual(ids(["lectures/week01"]), ["week01-ph", "week01-water"])
        self.assertEqual(ids(["week01"]), ["week01-ph", "week01-water"])  # inside a content folder
        self.assertEqual(ids(["psets"]), ["week02-enzyme-kinetics"])
        self.assertEqual(ids(["week01-water"]), ["week01-water"])
        self.assertEqual(ids(["competitive inhibition"]), ["week02-enzyme-kinetics"])
        self.assertEqual(len(ids([])), 3)
        with self.assertRaises(study.StudyError):
            ids(["photosynthesis"])
        (self.root / "lectures/week02/new.md").write_text("x", encoding="utf-8")
        run(self.root, "manifest", "--write")
        (self.root / "lectures/week02/newer.md").write_text("x", encoding="utf-8")
        _, notes = study.resolve_scope(study.Course(self.root), ["lectures/week02"])
        self.assertTrue(any("aren't indexed" in n and "newer.md" in n for n in notes))

    def test_priority_order(self):
        run(self.root, "init-progress")
        run(self.root, "record", "--topic", "week02-enzyme-kinetics", "--tier", "1", "--result", "incorrect", "--concept", "Km")
        run(self.root, "add-weak", "--topic", "week01-water", "--concept", "heat capacity")
        code, out, _ = run(self.root, "priority", "--json")
        ranked = json.loads(out)
        self.assertEqual([r["id"] for r in ranked], ["week02-enzyme-kinetics", "week01-water", "week01-ph"])
        self.assertEqual([r["bucket"] for r in ranked], [1, 2, 4])

    def test_status_and_validate(self):
        run(self.root, "manifest", "--write")
        self.assertEqual(run(self.root, "validate")[0], 1)  # no progress yet
        run(self.root, "init-progress")
        code, out, _ = run(self.root, "validate")
        self.assertEqual((code, out.strip()), (0, "ok"))
        code, out, _ = run(self.root, "status")
        self.assertEqual(code, 0)
        self.assertIn("BIO101: 3 topic(s) in scope", out)
        self.assertIn("Next up for quiz-me", out)
        self.assertNotIn("Unindexed", out)

    def test_not_set_up(self):
        shutil.rmtree(self.root / "study")
        code, _, err = run(self.root, "status")
        self.assertEqual(code, 1)
        self.assertIn("isn't set up", err)

    def test_survey(self):
        rows = {r["name"]: r for r in study.survey(self.root)}
        self.assertNotIn("study", rows)
        self.assertEqual(rows["lectures"]["readable"], {".md": 2, ".pptx": 1})
        self.assertEqual(rows["lectures"]["other"], 1)

    # Topic `Kind:` line (#1, #2): parse + validate.
    def _topics_with_kind(self, kind_line, after="Sources: lectures/week01/notes.md §2\n"):
        self.assertEqual(TOPICS.count(after), 1)
        return TOPICS.replace(after, after + kind_line + "\n")

    def test_topic_kind_defaults_to_core(self):
        topics, _ = study.parse_topics(TOPICS)
        self.assertEqual([t.kind for t in topics], ["core"] * 3)
        self.assertEqual([t.kind_raw for t in topics], [None] * 3)

    def test_kind_line_sets_supplementary(self):
        topics, _ = study.parse_topics(self._topics_with_kind("Kind: supplementary"))
        self.assertEqual([t.kind for t in topics], ["core", "supplementary", "core"])

    def test_kind_value_case_and_spaces(self):
        topics, _ = study.parse_topics(self._topics_with_kind("Kind:   Supplementary  "))
        water = topics[1]
        self.assertEqual((water.kind, water.kind_raw), ("supplementary", "Supplementary"))

    def test_unknown_kind_parses_as_core(self):
        topics, _ = study.parse_topics(self._topics_with_kind("Kind: optional"))
        water = topics[1]
        self.assertEqual((water.kind, water.kind_raw), ("core", "optional"))

    def test_kind_line_ends_concepts(self):
        concept = "- Hydrogen bonding gives water a high heat capacity\n"
        self.assertEqual(TOPICS.count(concept), 1)
        text = TOPICS.replace(concept, concept + "Kind: supplementary\n- stray bullet\n")
        water = study.parse_topics(text)[0][1]
        self.assertEqual(water.kind, "supplementary")
        self.assertEqual(water.concepts, ["Hydrogen bonding gives water a high heat capacity"])

    def test_validate_reports_unknown_topic_kind(self):
        (self.root / "study/topics.md").write_text(self._topics_with_kind("Kind: optional"), encoding="utf-8")
        run(self.root, "manifest", "--write")
        run(self.root, "init-progress")
        code, out, _ = run(self.root, "validate")
        self.assertEqual(code, 1)
        self.assertIn("problem: week01-water: unknown Kind 'optional' (use core or supplementary)", out)

    # Config `Kind` column (#1, #2): parse + validate.
    def test_config_kind_missing_or_empty_is_core(self):
        text = ("## Content folders\n"
                "| Folder | Role | Units | Kind |\n|---|---|---|---|\n"
                "| a | material | u1 |  |\n"
                "| b | material | u2 | — |\n"
                "| c | material | u3 | - |\n")
        self.assertEqual([f["kind"] for f in study.parse_config(text)], ["core"] * 3)
        self.assertEqual([f["kind"] for f in study.parse_config(CONFIG)], ["core"] * 3)

    def test_config_kind_supplementary(self):
        text = ("## Content folders\n"
                "| Folder | Role | Units | Kind |\n|---|---|---|---|\n"
                "| deep-dives | material | deep-dives | Supplementary |\n")
        folder = study.parse_config(text)[0]
        self.assertEqual((folder["kind"], folder["units"], folder["role"]),
                         ("supplementary", ["deep-dives"], "material"))

    def test_validate_reports_folder_kind_problems(self):
        config = CONFIG.replace("| Folder | Role | Units |\n|---|---|---|",
                                "| Folder | Role | Units | Kind |\n|---|---|---|---|")
        config = config.replace("| lectures | material | week01, week02 |",
                                "| lectures | material | week01, week02 | optional |")
        config = config.replace("| psets | both | psets |", "| psets | both | psets | |")
        config = config.replace("| exams/practice.md (this file only) | style-reference | — |",
                                "| exams/practice.md (this file only) | style-reference | — | supplementary |")
        (self.root / "study/config.md").write_text(config, encoding="utf-8")
        run(self.root, "manifest", "--write")
        run(self.root, "init-progress")
        code, out, _ = run(self.root, "validate")
        self.assertEqual(code, 1)
        self.assertIn("problem: config: folder lectures has unknown kind 'optional'", out)
        self.assertIn("problem: config: folder exams/practice.md is a style-reference "
                      "and can't be supplementary", out)


# Characterization tests (#2): the expected strings were captured from the helper before the
# supplementary kind (#1) existed, so they pin the text output of a course without Kind data.
GOLDEN_FRESH = {
    'status': 'BIO101: 3 topic(s) in scope · last quiz never\n\nweek01 (2 topics)\n  ID                      Tier  Pts  Taught      Quizzed     Recent  Weak concepts\n  week01-ph               new   —    —           —           —       —\n  week01-water            new   —    —           —           —       —\n\nweek02 (1 topic)\n  ID                      Tier  Pts  Taught      Quizzed     Recent  Weak concepts\n  week02-enzyme-kinetics  new   —    —           —           —       —\n\nTiers: new 3 · T1 0 · T2 0 · T3 0 · mastered 0   Taught 0/3   Weak concepts 0\n\nNext up for quiz-me:\n  week01-ph — new, not taught yet\n  week01-water — new, not taught yet\n  week02-enzyme-kinetics — new, not taught yet\nNext up for teach-me:\n  week01-ph — pH and buffers\n  week01-water — Properties of water\n  week02-enzyme-kinetics — Michaelis-Menten kinetics\n',
    'topics --untaught': 'week01-ph — pH and buffers [week01] T1, untaught · lectures/week01/notes.md §1; lectures/week01/slides deck.pptx slide 2\nweek01-water — Properties of water [week01] T1, untaught · lectures/week01/notes.md §2\nweek02-enzyme-kinetics — Michaelis-Menten kinetics [week02] T1, untaught · lectures/week02/notes.md p.1 (intro); psets/pset1.tex Problem 2\n',
    'priority': '1. week01-ph [new] new, not taught yet\n2. week01-water [new] new, not taught yet\n3. week02-enzyme-kinetics [new] new, not taught yet\n',
}

GOLDEN_SEEDED = {
    'status': 'BIO101: 3 topic(s) in scope · last quiz 2026-10-21\n\nweek01 (2 topics)\n  ID                      Tier  Pts  Taught      Quizzed     Recent  Weak concepts\n  week01-ph               T2    1    2026-10-18  2026-10-20  ✓       —\n  week01-water            new   —    2026-10-18  —           —       Hydrogen bonding gives water a high heat capacity\n\nweek02 (1 topic)\n  ID                      Tier  Pts  Taught      Quizzed     Recent  Weak concepts\n  week02-enzyme-kinetics  T1    0    —           2026-10-21  ✗       Km is the substrate concentration at half Vmax\n\nTiers: new 1 · T1 1 · T2 1 · T3 0 · mastered 0   Taught 2/3   Weak concepts 2\n\nNext up for quiz-me:\n  week02-enzyme-kinetics — T1, missed 1 of last 1\n  week01-water — T1, weak from teaching: Hydrogen bonding gives water a high heat capacity\n  week01-ph — T2, 1 of 3 points, last quizzed 2026-10-20\nNext up for teach-me:\n  week02-enzyme-kinetics — Michaelis-Menten kinetics\n',
    'topics --untaught': 'week02-enzyme-kinetics — Michaelis-Menten kinetics [week02] T1, untaught · lectures/week02/notes.md p.1 (intro); psets/pset1.tex Problem 2\n',
    'priority': '1. week02-enzyme-kinetics [struggling] T1, missed 1 of last 1\n2. week01-water [flagged in teaching] T1, weak from teaching: Hydrogen bonding gives water a high heat capacity\n3. week01-ph [in progress] T2, 1 of 3 points, last quizzed 2026-10-20\n',
}


def seed_progress(root: Path) -> None:
    """Overwrite study/progress.json with fixed-date records (no dependence on today's date)."""
    records = {'version': 1,
     'topics': {'week01-ph': {'tier': 2,
                              'points': 1,
                              'taught': '2026-10-18 09:00',
                              'last_quizzed': '2026-10-20 10:00',
                              'attempts': [{'date': '2026-10-20 10:00',
                                            'tier': 2,
                                            'result': 'correct',
                                            'concept': 'pH is the negative log of hydrogen ion '
                                                       'concentration',
                                            'source': 'quiz'}],
                              'last_tier_change': {'date': '2026-10-19 10:00', 'from': 1, 'to': 2}},
                'week01-water': {'taught': '2026-10-18 09:00',
                                 'weak_concepts': [{'concept': 'Hydrogen bonding gives water a high '
                                                               'heat capacity',
                                                    'added': '2026-10-18 09:30',
                                                    'source': 'teach'}]},
                'week02-enzyme-kinetics': {'last_quizzed': '2026-10-21 11:00',
                                           'consecutive_misses': 1,
                                           'attempts': [{'date': '2026-10-21 11:00',
                                                         'tier': 1,
                                                         'result': 'incorrect',
                                                         'concept': 'Km is the substrate concentration '
                                                                    'at half Vmax',
                                                         'source': 'quiz'}],
                                           'weak_concepts': [{'concept': 'Km is the substrate '
                                                                         'concentration at half Vmax',
                                                              'added': '2026-10-21 11:00',
                                                              'source': 'quiz'}]}}}
    (root / "study" / "progress.json").write_text(json.dumps(records, indent=2), encoding="utf-8")


class BackwardCompat(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.fresh = make_course(self.tmp / "fresh")
        self.seeded = make_course(self.tmp / "seeded")
        for root in (self.fresh, self.seeded):
            run(root, "manifest", "--write")
            run(root, "init-progress")
        seed_progress(self.seeded)

    def test_fresh_status_text_unchanged(self):
        code, out, _ = run(self.fresh, "status")
        self.assertEqual((code, out), (0, GOLDEN_FRESH["status"]))

    def test_fresh_untaught_text_unchanged(self):
        code, out, _ = run(self.fresh, "topics", "--untaught")
        self.assertEqual((code, out), (0, GOLDEN_FRESH["topics --untaught"]))

    def test_fresh_priority_text_unchanged(self):
        code, out, _ = run(self.fresh, "priority")
        self.assertEqual((code, out), (0, GOLDEN_FRESH["priority"]))

    def test_seeded_status_text_unchanged(self):
        code, out, _ = run(self.seeded, "status")
        self.assertEqual((code, out), (0, GOLDEN_SEEDED["status"]))

    def test_seeded_untaught_text_unchanged(self):
        code, out, _ = run(self.seeded, "topics", "--untaught")
        self.assertEqual((code, out), (0, GOLDEN_SEEDED["topics --untaught"]))

    def test_seeded_priority_text_unchanged(self):
        code, out, _ = run(self.seeded, "priority")
        self.assertEqual((code, out), (0, GOLDEN_SEEDED["priority"]))

    def test_validate_still_ok(self):
        code, out, _ = run(self.fresh, "validate")
        self.assertEqual((code, out), (0, "ok\n"))

    # `kind` in JSON outputs (#1, #2).
    def test_topics_json_ids_order_and_kind(self):
        code, out, _ = run(self.fresh, "topics", "--json")
        entries = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([e["id"] for e in entries], ["week01-ph", "week01-water", "week02-enzyme-kinetics"])
        self.assertEqual([e.get("kind") for e in entries], ["core"] * 3)

    def test_topics_untaught_json_ids_match_text_order_and_kind(self):
        _, text, _ = run(self.seeded, "topics", "--untaught")
        text_ids = [line.split(" ")[0] for line in text.splitlines()]
        code, out, _ = run(self.seeded, "topics", "--untaught", "--json")
        entries = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([e["id"] for e in entries], text_ids)
        self.assertEqual([e.get("kind") for e in entries], ["core"] * len(text_ids))

    def test_priority_json_ids_order_and_kind(self):
        code, out, _ = run(self.seeded, "priority", "--json")
        entries = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([e["id"] for e in entries], ["week02-enzyme-kinetics", "week01-water", "week01-ph"])
        self.assertEqual([e["bucket"] for e in entries], [1, 2, 3])
        self.assertEqual([e.get("kind") for e in entries], ["core"] * 3)

    def test_json_kind_for_supplementary_topic(self):
        after = "Sources: lectures/week01/notes.md §2\n"
        self.assertEqual(TOPICS.count(after), 1)
        (self.fresh / "study/topics.md").write_text(
            TOPICS.replace(after, after + "Kind: supplementary\n"), encoding="utf-8")
        run(self.fresh, "manifest", "--write")
        code, out, _ = run(self.fresh, "topics", "--json",
                        "week01-ph", "week01-water", "week02-enzyme-kinetics")
        self.assertEqual(code, 0)
        kinds = {e["id"]: e.get("kind") for e in json.loads(out)}
        self.assertEqual(kinds, {"week01-ph": "core", "week01-water": "supplementary",
                                 "week02-enzyme-kinetics": "core"})


class SupplementaryScope(unittest.TestCase):
    """Scope rule for supplementary topics (#1, #3)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = make_supp_course(self.tmp)

    def ids(self, toks):
        return [t.id for t in study.resolve_scope(study.Course(self.root), toks)[0]]

    def notes(self, toks):
        return study.resolve_scope(study.Course(self.root), toks)[1]

    def prio_ids(self, *args):
        code, out, _ = run(self.root, "priority", "--json", *args)
        self.assertEqual(code, 0)
        return [e["id"] for e in json.loads(out)]

    def test_empty_scope_is_core_only(self):
        self.assertEqual(self.ids([]), ["week01-ph", "week01-water", "week02-enzyme-kinetics"])
        self.assertEqual(self.notes([]), [])

    def test_id_names_supplementary(self):
        self.assertEqual(self.ids(["week02-allosteric-deep-dive"]), ["week02-allosteric-deep-dive"])
        self.assertEqual(self.notes(["week02-allosteric-deep-dive"]), [])

    def test_supplementary_only_path(self):
        self.assertEqual(self.ids(["deep-dives"]), ["deep-dives-climbing-fiber-timing"])
        self.assertFalse(any("also matches" in n for n in self.notes(["deep-dives"])))

    def test_supplementary_only_name(self):
        self.assertEqual(self.ids(["climbing fiber"]), ["deep-dives-climbing-fiber-timing"])

    def test_mixed_path_keeps_core_with_note(self):
        self.assertEqual(self.ids(["lectures/week02"]), ["week02-enzyme-kinetics"])
        self.assertIn("'lectures/week02' also matches 1 supplementary topic(s): "
                      "week02-allosteric-deep-dive; name them to include", self.notes(["lectures/week02"]))

    def test_mixed_name_keeps_core_with_note(self):
        self.assertEqual(self.ids(["vmax"]), ["week02-enzyme-kinetics"])
        self.assertIn("'vmax' also matches 1 supplementary topic(s): "
                      "week02-allosteric-deep-dive; name them to include", self.notes(["vmax"]))

    def test_matched_note_counts_kept_topics(self):
        self.assertEqual(self.notes(["the"]), [
            "'the' matched 2 topics: week01-ph, week02-enzyme-kinetics",
            "'the' also matches 1 supplementary topic(s): deep-dives-climbing-fiber-timing; name them to include"])

    def test_root_path_is_mixed(self):
        self.assertEqual(self.ids(["."]), ["week01-ph", "week01-water", "week02-enzyme-kinetics"])
        self.assertIn("'.' also matches 2 supplementary topic(s): "
                      "week02-allosteric-deep-dive, deep-dives-climbing-fiber-timing; name them to include",
                      self.notes(["."]))

    def test_union_with_id(self):
        self.assertEqual(self.ids(["lectures/week02", "week02-allosteric-deep-dive"]),
                         ["week02-enzyme-kinetics", "week02-allosteric-deep-dive"])

    def test_covered_supplementary(self):
        course = study.Course(self.root)
        cov = lambda toks: [t.id for t in study.covered_supplementary(course, toks)]
        self.assertEqual(cov([]), ["week02-allosteric-deep-dive", "deep-dives-climbing-fiber-timing"])
        self.assertEqual(cov(["lectures/week02"]), [])
        self.assertEqual(cov(["deep-dives"]), ["deep-dives-climbing-fiber-timing"])

    def test_topics_cli_empty_scope(self):
        code, out, _ = run(self.root, "topics")
        lines = out.splitlines()
        self.assertEqual(len(lines), 3)
        for line, tid in zip(lines, ["week01-ph", "week01-water", "week02-enzyme-kinetics"]):
            self.assertTrue(line.startswith(tid + " — "), line)
        self.assertFalse(any(l.startswith("note:") for l in lines))

    def test_topics_cli_prints_mixed_note(self):
        code, out, _ = run(self.root, "topics", "lectures/week02")
        lines = out.splitlines()
        self.assertEqual(lines[0], "note: 'lectures/week02' also matches 1 supplementary topic(s): "
                                   "week02-allosteric-deep-dive; name them to include")
        self.assertFalse(any("week02-allosteric-deep-dive —" in l for l in lines))

    def test_priority_json_empty_scope_core_only(self):
        self.assertEqual(self.prio_ids(), ["week01-ph", "week01-water", "week02-enzyme-kinetics"])

    def test_priority_json_named_supplementary(self):
        code, out, _ = run(self.root, "priority", "--json", "deep-dives")
        data = json.loads(out)
        self.assertEqual([e["id"] for e in data], ["deep-dives-climbing-fiber-timing"])
        self.assertEqual(data[0]["kind"], "supplementary")

    def test_taught_supplementary_still_excluded(self):
        tid = "deep-dives-climbing-fiber-timing"
        run(self.root, "mark-taught", "--topic", tid)
        run(self.root, "record", "--topic", tid, "--tier", "1", "--result", "incorrect",
            "--concept", "Climbing fiber input arrives with the same fixed delay")
        self.assertEqual(self.prio_ids(), ["week01-ph", "week01-water", "week02-enzyme-kinetics"])

    def test_all_mastered_follows_rule(self):
        ids = self.prio_ids("--all-mastered")
        self.assertNotIn("week02-allosteric-deep-dive", ids)
        self.assertNotIn("deep-dives-climbing-fiber-timing", ids)
        self.assertEqual(self.prio_ids("--all-mastered", "week02-allosteric-deep-dive"),
                         ["week02-allosteric-deep-dive"])

    def untaught_lines(self, *args):
        code, out, _ = run(self.root, "topics", "--untaught", *args)
        self.assertEqual(code, 0)
        return out.splitlines()

    @staticmethod
    def line_ids(lines):
        return [l.split(" \u2014 ")[0] if l.strip() and not l.startswith("Supplementary") else l for l in lines]

    def test_untaught_block_empty_scope(self):
        # #3: untaught supplementary topics follow the core lines in an optional block
        self.assertEqual(self.line_ids(self.untaught_lines()), [
            "week01-ph", "week01-water", "week02-enzyme-kinetics", "",
            "Supplementary (optional):", "week02-allosteric-deep-dive", "deep-dives-climbing-fiber-timing"])

    def test_untaught_all_core_taught(self):
        for tid in ("week01-ph", "week01-water", "week02-enzyme-kinetics"):
            run(self.root, "mark-taught", "--topic", tid)
        self.assertEqual(self.line_ids(self.untaught_lines()), [
            "", "Supplementary (optional):", "week02-allosteric-deep-dive", "deep-dives-climbing-fiber-timing"])

    def test_untaught_no_block_when_all_supplementary_taught(self):
        # characterization: passes before Task 2 (guards against an empty block)
        for tid in ("week02-allosteric-deep-dive", "deep-dives-climbing-fiber-timing"):
            run(self.root, "mark-taught", "--topic", tid)
        self.assertEqual(self.line_ids(self.untaught_lines()),
                         ["week01-ph", "week01-water", "week02-enzyme-kinetics"])

    def test_untaught_mixed_scope_hides_dropped(self):
        # characterization: passes before Task 2 (Task 1 scope rule already hides dropped topics)
        lines = self.untaught_lines("lectures/week02")
        self.assertEqual(len(lines), 2)
        self.assertIn("'lectures/week02' also matches 1 supplementary topic(s): "
                      "week02-allosteric-deep-dive; name them to include", lines[0])
        self.assertEqual(self.line_ids(lines[1:]), ["week02-enzyme-kinetics"])

    def test_untaught_named_supplementary_only_in_block(self):
        self.assertEqual(self.line_ids(self.untaught_lines("deep-dives")), [
            "", "Supplementary (optional):", "deep-dives-climbing-fiber-timing"])

    def test_untaught_json_matches_text(self):
        code, out, _ = run(self.root, "topics", "--untaught", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([t["id"] for t in data], [
            "week01-ph", "week01-water", "week02-enzyme-kinetics",
            "week02-allosteric-deep-dive", "deep-dives-climbing-fiber-timing"])
        self.assertEqual([t["kind"] for t in data], ["core", "core", "core", "supplementary", "supplementary"])


class SupplementaryStatus(unittest.TestCase):
    """`status` counts core topics only and adds a supplementary section (#1, #4)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = make_supp_course(self.tmp)

    def status(self, *scope):
        code, out, _ = run(self.root, "status", *scope)
        self.assertEqual(code, 0)
        return out.split("\n")

    @staticmethod
    def after(lines, heading, stop=("Next up for teach-me:",)):
        i = lines.index(heading)
        res = []
        for line in lines[i + 1:]:
            if line == "" or line in stop:
                break
            res.append(line)
        return res

    def test_header_counts_core_plus_supplementary(self):
        self.assertEqual(self.status()[0], "BIO101: 3 topic(s) in scope + 2 supplementary · last quiz never")

    def test_unit_tables_core_only(self):
        lines = self.status()
        self.assertTrue(any("week01 (2 topics)" in l for l in lines))
        self.assertTrue(any("week02 (1 topic)" in l for l in lines))
        self.assertFalse(any(l.startswith("deep-dives (") for l in lines))
        self.assertIn("Supplementary (2 topic(s), optional)", lines)
        sec = lines.index("Supplementary (2 topic(s), optional)")
        for i, l in enumerate(lines):
            if "week02-allosteric-deep-dive" in l:
                self.assertGreater(i, sec)

    def test_tiers_line_core_only(self):
        self.assertIn("Tiers: new 3 · T1 0 · T2 0 · T3 0 · mastered 0   Taught 0/3   Weak concepts 0", self.status())

    def test_supplementary_section_layout(self):
        lines = self.status()
        self.assertIn("Supplementary (2 topic(s), optional)", lines)
        i = lines.index("Supplementary (2 topic(s), optional)")
        self.assertEqual(lines[i - 1], "")
        self.assertTrue(lines[i - 2].startswith("Tiers: "))
        self.assertTrue(lines[i + 1].startswith("  ID"))
        self.assertTrue(lines[i + 2].startswith("  week02-allosteric-deep-dive"))
        self.assertTrue(lines[i + 3].startswith("  deep-dives-climbing-fiber-timing"))
        self.assertEqual(lines[i + 4], "Supplementary: taught 0/2 · quizzed 0/2")
        self.assertEqual(lines[i + 5], "")
        self.assertEqual(lines[i + 6], "Next up for quiz-me:")

    def test_next_up_core_only(self):
        lines = self.status()
        self.assertEqual(self.after(lines, "Next up for quiz-me:"), [
            "  week01-ph — new, not taught yet",
            "  week01-water — new, not taught yet",
            "  week02-enzyme-kinetics — new, not taught yet"])
        self.assertEqual(self.after(lines, "Next up for teach-me:"), [
            "  week01-ph — pH and buffers",
            "  week01-water — Properties of water",
            "  week02-enzyme-kinetics — Michaelis-Menten kinetics"])

    def test_after_core_taught(self):
        for tid in ("week01-ph", "week01-water", "week02-enzyme-kinetics", "deep-dives-climbing-fiber-timing"):
            run(self.root, "mark-taught", "--topic", tid)
        run(self.root, "record", "--topic", "deep-dives-climbing-fiber-timing", "--tier", "1",
            "--result", "incorrect", "--concept", "Climbing fiber input arrives with the same fixed delay")
        lines = self.status()
        tiers = next(l for l in lines if l.startswith("Tiers: "))
        self.assertIn("Taught 3/3", tiers)
        self.assertIn("Supplementary: taught 1/2 · quizzed 1/2", lines)
        self.assertFalse(any("deep-dives-climbing-fiber-timing" in l
                             for l in self.after(lines, "Next up for quiz-me:")))
        self.assertEqual(self.after(lines, "Next up for teach-me:"),
                         ["  week02-allosteric-deep-dive — Allosteric regulation deep-dive (optional)"])

    def test_mixed_scope_hides_dropped(self):
        lines = self.status("lectures/week02")
        self.assertEqual(lines[0], "note: 'lectures/week02' also matches 1 supplementary topic(s): "
                                   "week02-allosteric-deep-dive; name them to include")
        self.assertEqual(lines[1], "BIO101: 1 topic(s) in scope · last quiz never")
        self.assertFalse(any(l.startswith("Supplementary") for l in lines))
        self.assertEqual([l for l in lines if "week02-allosteric-deep-dive" in l], [lines[0]])

    def test_named_supplementary_scope(self):
        lines = self.status("deep-dives")
        self.assertEqual(lines[0], "BIO101: 0 topic(s) in scope + 1 supplementary · last quiz never")
        self.assertIn("Tiers: new 0 · T1 0 · T2 0 · T3 0 · mastered 0   Taught 0/0   Weak concepts 0", lines)
        self.assertIn("Supplementary (1 topic(s), optional)", lines)
        self.assertIn("Supplementary: taught 0/1 · quizzed 0/1", lines)
        self.assertEqual(self.after(lines, "Next up for quiz-me:"),
                         ["  deep-dives-climbing-fiber-timing — new, not taught yet"])
        self.assertEqual(self.after(lines, "Next up for teach-me:"),
                         ["  deep-dives-climbing-fiber-timing — Climbing fiber timing (optional)"])


@unittest.skipUnless(os.environ.get("STUDY_TEST_PDF"), "set STUDY_TEST_PDF to a PDF path to test PDF extraction")
class Pdf(unittest.TestCase):
    def test_pdf_pages(self):
        text = study.extract(Path(os.environ["STUDY_TEST_PDF"]), "1")
        self.assertTrue(text.startswith("[pdf: "))
        self.assertIn("--- page 1 ---", text)


if __name__ == "__main__":
    unittest.main()
