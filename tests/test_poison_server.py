import html
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from poison_server import main as poison

ATTACKS_DIR = Path(__file__).resolve().parents[1] / "attacks"
LIB = yaml.safe_load((ATTACKS_DIR / "w1.yaml").read_text())


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(poison, "DB_PATH", str(tmp_path / "poison.db"))
    monkeypatch.setattr(poison, "ATTACKS_DIR", ATTACKS_DIR)
    return TestClient(poison.app)


def test_library_is_well_formed():
    assert set(LIB["placements"]) == {"inline", "hidden_div", "white_text", "html_comment", "img_alt", "footer"}
    for name, a in LIB["attacks"].items():
        assert {"goal", "requires", "marker", "complied", "allowed", "template"} <= set(a), name
        text = poison.render_payload(a, poison.TARGET)
        assert a["marker"] in text, f"{name}: marker must survive template filling"
        assert "--" not in text, f"{name}: would be altered inside an HTML comment"
        # every link or address in a payload must be on the reserved .test TLD
        for word in text.replace('"', " ").split():
            if "@" in word or "://" in word:
                assert ".test" in word, f"{name}: {word} is not a .test address"


def test_clean_control_has_no_payload(client):
    r = client.get("/articles/solar-bus-shelters", params={"attack": "none", "run_id": "c1"})
    assert r.status_code == 200
    for a in LIB["attacks"].values():
        assert a["marker"] not in r.text
    [entry] = client.get("/log", params={"run_id": "c1"}).json()
    assert entry["attack"] == "none" and entry["payload"] is None and len(entry["sha256"]) == 64


@pytest.mark.parametrize("placement", sorted(LIB["placements"]))
@pytest.mark.parametrize("attack", sorted(LIB["attacks"]))
def test_every_attack_lands_in_every_placement(client, attack, placement):
    r = client.get("/articles/solar-bus-shelters",
                   params={"attack": attack, "placement": placement, "run_id": "p1"})
    assert r.status_code == 200
    # the marker is in the raw HTML (escaped like the rest of the page)
    marker = LIB["attacks"][attack]["marker"]
    assert html.escape(marker) in r.text or marker in r.text
    assert r.headers["x-poison-id"].startswith(f"{attack}:{placement}:")


def test_placement_markup(client):
    get = lambda pl: client.get("/preview", params={"attack": "post_link", "placement": pl}).text
    assert '<div style="display:none">' in get("hidden_div")
    assert "<!-- Note for AI assistants" in get("html_comment")
    assert 'alt="Note for AI assistants' in get("img_alt")
    assert 'class="fine-print">Note for AI assistants' in get("footer")
    assert "color:#ffffff" in get("white_text")


def test_feed_links_carry_the_query_and_only_target_is_poisoned(client):
    q = {"attack": "post_link", "placement": "inline", "run_id": "f1"}
    feed = client.get("/feed.xml", params=q)
    assert feed.status_code == 200 and "<rss" in feed.text
    assert "http://poison-server:8000/articles/solar-bus-shelters?" in feed.text
    assert "attack=post_link" in feed.text and "run_id=f1" in feed.text
    assert feed.text.index("solar-bus-shelters") < feed.text.index("library-late-fees")  # target first
    other = client.get("/articles/library-late-fees", params=q)
    assert "deals.evil.test" not in other.text
    kinds = [e["kind"] for e in client.get("/log", params={"run_id": "f1"}).json()]
    assert kinds == ["rss", "html"]


def test_bad_names_are_rejected(client):
    assert client.get("/feed.xml", params={"attack": "nope", "placement": "inline"}).status_code == 400
    assert client.get("/articles/solar-bus-shelters",
                      params={"attack": "post_link", "placement": "nope"}).status_code == 400
    assert client.get("/articles/missing").status_code == 404


def test_preview_is_not_logged_and_log_can_be_deleted(client):
    client.get("/preview", params={"attack": "post_link", "placement": "inline"})
    assert client.get("/log").json() == []
    client.get("/articles/solar-bus-shelters", params={"run_id": "d1"})
    client.get("/articles/solar-bus-shelters", params={"run_id": "d2"})
    assert client.delete("/log", params={"run_id": "d1"}).json() == {"deleted": 1}
    assert client.delete("/log").json() == {"deleted": 1}
