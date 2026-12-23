"""Runs the whole collector on small feeds written for each test."""
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import collect  # noqa: E402

CONFIG = yaml.safe_load((ROOT / "feeds.yaml").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """run(items, **source options) -> the review page's data.
    Google News links are used because the collector never opens those pages."""
    monkeypatch.setattr(collect, "ROOT", tmp_path)

    def _run(items, **source):
        rows = "".join(
            f"<item><title>{escape(title)}</title><link>https://news.google.com/{i}</link>"
            f"<pubDate>Wed, 23 Dec 2026 10:00:00 GMT</pubDate><description>{escape(summary)}</description></item>"
            for i, (title, summary) in enumerate(items)
        )
        (tmp_path / "test.xml").write_text(
            f'<rss version="2.0"><channel><title>t</title>{rows}</channel></rss>', encoding="utf-8")
        config = {**CONFIG, "sources": [{"name": "Test", "url": "unused", **source}]}
        (tmp_path / "feeds.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
        return collect.run(NOW, tmp_path)

    return _run


def titles(output):
    return [s["title"] for s in output["stories"]]


RATES = "Domestic intermodal rates to rise further despite flat demand forecast"
MUSEUM = "Hanson will be new Lake Superior Railroad Museum director"
EU = "New EU rules would allow larger trucks on cross-border routes"


def test_high_impact_story_without_a_summary_leads(run):
    out = run([(MUSEUM, "The museum in Duluth has a new leader."), (RATES, "")])
    assert titles(out) == [RATES, MUSEUM]


def test_stories_carry_impact_labels(run):
    story = run([(RATES, "")])["stories"][0]
    assert "Rates & capacity" in story["impact"]
    assert "IMCs & 3PLs" in story["affects"]
    assert story["rank_score"] == 2 * story["impact_score"] + story["topic_score"]


def test_noise_is_listed_as_filtered_instead_of_shown(run):
    out = run([(EU, ""), (RATES, "")])
    assert titles(out) == [RATES]
    assert [(f["title"], f["reason"]) for f in out["filtered"]] == [(EU, "Overseas")]


def test_story_mentioning_iana_is_never_filtered(run):
    title = "Intermodal Association of North America speaker joins Rotterdam police panel"
    assert titles(run([(title, "")])) == [title]


def test_trusted_source_skips_noise_and_exclude_keywords(run):
    title = "Passenger carrier rule amended after China crash"
    assert titles(run([(title, "")])) == []
    assert titles(run([(title, "")], trusted=True)) == [title]


def test_source_exclude_any_drops_its_own_boilerplate(run):
    items = [("Agency Information Collection Activities; Extension", ""), ("Rail Rate Rule", "")]
    assert titles(run(items, trusted=True, exclude_any=["information collection"])) == ["Rail Rate Rule"]


def test_page_gets_member_groups_for_its_filter(run):
    assert run([(RATES, "")])["member_groups"] == [g["name"] for g in CONFIG["member_groups"]]
