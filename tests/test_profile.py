"""Games from phones (models.game_tracker.receive), the profile kept for
Upkeep's server (models.profile) and the requests to it. Nothing here
touches the network."""

import json

import pytest

from models import game_tracker as gt
from models.profile import Profile
from core import paths
from services import upkeep_server

ME = "account-me"


@pytest.fixture
def tracker(tmp_path):
    return gt.GameTracker(tmp_path / "game_tracker.json")


def account(id, name, moxfield="", was=()):
    return {"id": f"account-{id}", "name": name, "moxfield": moxfield, "was": list(was)}


ANN = account("me", "Ann")


def game(*seats, winner=0, id="game-1", date="2026-12-17", **extra):
    """A game as the server sends it. seats: (phone player id, name, account
    or None[, deck])."""
    return {
        "id": id, "deleted": False, "date": date, "created_at": f"{date}T20:00:00", "notes": "",
        "hub": {"id": "hub-1", "name": "Table phone"},
        "players": [{"id": s[0], "name": s[1]} for s in seats],
        "winner_id": None if winner is None else seats[winner][0],
        "seats": [{"player_id": s[0], "account": s[2], "deck_owner_id": "",
                   "deck": {"name": s[3] if len(s) > 3 else f"{s[1]}'s deck", "source": "custom", "deck_id": "",
                            "commander": "", "colors": []}} for s in seats],
        **extra}


def names(tracker, game_index=0):
    return [tracker.players[s.player_id].full_name for s in tracker.games[game_index].seats]


def test_seats_find_the_players_already_here(tracker):
    me = tracker.add_moxfield("AnnMox")
    bob = tracker.add_guest("Bob")
    kim = tracker.add_moxfield("KimMox")
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-b", "bob", None),
                              ("player-k", "K", account("k", "Kimmy", "kimmox")), ("player-n", "New", None))],
               ME, "AnnMox")
    seats = tracker.games[0].seats
    assert [s.player_id for s in seats[:3]] == [me.id, bob.id, kim.id]
    assert tracker.players[seats[3].player_id].name == "New"
    assert tracker.games[0].winner_id == me.id
    assert tracker.games[0].shared == {"phone": "Table phone", "players": ["player-a", "player-b", "player-k", "player-n"]}
    again = gt.GameTracker(tracker._path)  # all of it is saved
    assert again.games == tracker.games and again.players == tracker.players


def test_a_player_stays_the_same_after_renaming_and_merging(tracker):
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-b", "Bob", None))], ME, "AnnMox")
    bob = tracker.find_guest("Bob")
    tracker.add_moxfield("BobMox")
    merged = tracker.link_to_moxfield(bob.id, "BobMox")
    tracker.set_nickname(merged.id, "Robert")
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-b", "Bob", None), id="game-2")], ME, "AnnMox")
    assert names(tracker, 1) == ["AnnMox", "Robert (BobMox)"]
    # and when they're connected to a profile later
    gt.receive(tracker, [game(("player-x", "Bobby", account("b", "Bobby")), ("player-a", "Ann", ANN), id="game-3"),
                         game(("player-a", "Ann", ANN), ("player-b", "Bob", account("c", "Bob C")), id="game-4")],
               ME, "AnnMox")
    assert names(tracker, 3)[1] == "Robert (BobMox)"
    assert names(tracker, 2)[0] == "Bobby"


def test_two_people_with_one_name_stay_two_players(tracker):
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-1", "Bob", account("b1", "Bob")),
                              ("player-2", "Bob", None))], ME, None)
    assert names(tracker) == ["Ann", "Bob", "Bob (2)"]
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-9", "Bob", account("b9", "Bob")), id="game-2")],
               ME, None)
    first = tracker.find_by_server_id("account-b1")
    assert tracker.games[1].seats[1].player_id != first.id


def test_nobody_else_can_be_you(tracker):
    me = tracker.add_moxfield("AnnMox")
    gt.receive(tracker, [game(("player-e", "AnnMox", account("evil", "AnnMox", "AnnMox")), ("player-a", "x", ANN)),
                         game(("player-f", "annmox", None), ("player-a", "x", ANN), id="game-2")], ME, "AnnMox")
    for g in tracker.games:
        assert g.seats[1].player_id == me.id
        assert g.seats[0].player_id != me.id


def test_logging_in_later_makes_the_profile_player_you(tracker):
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-b", "Bob", None))], ME, None)
    assert names(tracker) == ["Ann", "Bob"]
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-b", "Bob", None), id="game-2")], ME, "AnnMox")
    assert names(tracker, 0) == names(tracker, 1) == ["Ann (AnnMox)", "Bob"]


def test_a_guest_with_their_own_profile_is_the_same_player(tracker):
    gus = account("gus", "Gus")
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-g", "Gus", gus))], ME, "AnnMox")
    before = tracker.find_guest("Gus").id
    own = account("own", "Gustav", was=["account-gus"])
    gt.receive(tracker, [game(("player-a", "Ann", ANN), ("player-g", "Gus", own))], ME, "AnnMox")
    assert [s.player_id for s in tracker.games[0].seats][1] == before
    assert len(tracker.players) == 2


def test_corrections_and_deletions(tracker):
    first = game(("player-a", "Ann", ANN), ("player-b", "Bob", None))
    gt.receive(tracker, [first], ME, "AnnMox")
    tracker.games[0].seats[0].deck = gt.DeckRef("Elves", "moxfield", "x1", "Ezuri")
    fixed = game(("player-a", "Ann", ANN), ("player-b", "Bob", None), winner=1)
    fixed["notes"] = "Bob won"
    fixed["seats"][0]["deck"] = {"name": "Elves", "source": "moxfield", "deck_id": "x1", "commander": "", "colors": []}
    gt.receive(tracker, [fixed], ME, "AnnMox")
    assert len(tracker.games) == 1
    assert tracker.games[0].notes == "Bob won"
    assert tracker.players[tracker.games[0].winner_id].name == "Bob"
    assert tracker.games[0].seats[0].deck.commander == "Ezuri"  # looked up here: kept
    gt.receive(tracker, [{"id": "game-1", "deleted": True}, {"id": "game-x", "deleted": True}], ME, "AnnMox")
    assert tracker.games == []


def test_decks_nobody_named_are_left_out_of_the_deck_stats(tracker):
    gt.receive(tracker, [game(("player-a", "Ann", ANN, ""), ("player-b", "Bob", None, "Elves")),
                         game(("player-a", "Ann", ANN, "Cats"), ("player-b", "Bob", None, ""), winner=1, id="game-2")],
               ME, "AnnMox")
    stats = tracker.deck_stats()
    assert sorted(s.deck.name for s in stats) == ["Cats", "Elves"]
    assert all(s.elo == gt.ELO_START for s in stats)
    for s in stats:
        assert tracker.deck_matchups(s.key) == []
        assert tracker.deck_elo_history(s.key)
        assert len(tracker.deck_pilots(s.key)) == 1
    assert tracker.decks_owned_by(tracker.find_guest("Bob").id)[0].name == "Elves"
    assert {round(s.elo) for s in tracker.player_stats()} == {1499, 1501}


# ------------------------------------------------------------------ profile

@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "GAME_TRACKER_PATH", tmp_path / "game_tracker.json")
    monkeypatch.setattr(paths, "PROFILE_PATH", tmp_path / "profile.json")
    monkeypatch.setattr(paths, "PROFILE_KEY_PATH", tmp_path / "profile_key.bin")
    monkeypatch.setattr(upkeep_server, "_key_cache", [])
    return tmp_path


def test_news_is_saved_and_gives_global_ratings(data):
    profile = Profile()
    profile.start({"id": ME, "name": "Ann", "moxfield": ""})
    news = {
        "games": [game(("player-a", "Ann", ANN, "Elves"), ("player-b", "Bob", None))], "next": 7,
        "me": {"id": ME, "name": "Ann", "moxfield": ""}, "guests": [],
        "offers": [{"id": "account-g", "name": "A", "offered_by": "Bob", "games": 3}],
        "hubs": [{"id": "h", "name": "P", "status": "pending", "waiting": 0, "examples": []}],
        "ratings": {"players": [{"id": ME, "name": "Ann", "elo": 1516.0, "games": 1, "wins": 1}],
                    "decks": [{"owner_id": ME, "source": "custom", "deck_id": "", "name": "elves", "elo": 1510.0,
                               "games": 1, "wins": 1}]}}
    profile.take_in(news, None)
    saved, tracker = Profile(), gt.GameTracker()
    assert (saved.last_seen, saved.questions, len(tracker.games)) == (7, 2, 1)
    me, bob = (tracker.players[s.player_id] for s in tracker.games[0].seats)
    assert saved.player_rating(me)["elo"] == 1516 and saved.player_rating(bob) is None
    by_name = {s.deck.name: saved.deck_rating(s) for s in tracker.deck_stats()}
    assert by_name["Elves"]["elo"] == 1510 and by_name["Bob's deck"] is None
    gt.release(tracker)
    assert not gt.GameTracker().games[0].shared
    saved.forget()
    assert not Profile().exists


class _Answer:
    def __init__(self, status, data=None):
        self.status_code, self.ok = status, status < 400
        self.content = b"" if data is None else json.dumps(data).encode()

    def json(self):
        return json.loads(self.content)


def test_requests(data, monkeypatch):
    sent, bodies, key = [], [], "ab" * 32

    def answer(method, url, json, headers, timeout):
        sent.append((method, url.removeprefix(upkeep_server.url()), headers.get("Authorization")))
        bodies.append(json)
        if method == "POST":
            return _Answer(201, {"id": ME, "name": "Ann", "moxfield": "", "key": key})
        since = int(url.split("since=")[1]) if "since" in url else 0
        if "/me/games" in url:
            return _Answer(200, {"games": [{"id": since}], "next": since + 1, "more": since < 2})
        return _Answer(200, {"guests": [], "offers": []} if "guests" in url else {"hubs": []} if "hubs" in url else {})
    monkeypatch.setattr(upkeep_server.requests, "request", answer)

    with pytest.raises(upkeep_server.ServerError):
        upkeep_server.delete_profile()  # no key yet: nothing is even sent
    assert sent == []
    assert "key" not in upkeep_server.sign_up("Ann", "correct horse", "")
    assert bodies[0]["password"] == "correct horse" and bodies[0]["device"] == upkeep_server.DEVICE
    assert upkeep_server.key() == key and not paths.PROFILE_KEY_PATH.read_bytes().count(b"correct horse")
    news = upkeep_server.fetch_news(0)
    assert [g["id"] for g in news["games"]] == [0, 1, 2] and news["next"] == 3  # every page
    assert all(auth == f"Bearer {key}" for _m, _u, auth in sent[1:])

    sent.clear()
    upkeep_server.sign_out()
    assert sent == [("DELETE", "/me/sessions/current", f"Bearer {key}")] and upkeep_server.key() is None
    assert upkeep_server.sign_in("ann", "correct horse")["id"] == ME
    assert sent[-1][:2] == ("POST", "/sessions") and sent[-1][2] is None and upkeep_server.key() == key


def test_a_wrong_password_says_so_and_signing_out_works_offline(data, monkeypatch):
    monkeypatch.setattr(upkeep_server.requests, "request",
                        lambda *a, **k: _Answer(401, {"error": "Wrong username or password"}))
    with pytest.raises(upkeep_server.ServerError, match="Wrong username or password"):
        upkeep_server.sign_in("Ann", "nope")
    upkeep_server.set_key("ab" * 32)
    with pytest.raises(upkeep_server.ServerError, match="signed out"):
        upkeep_server.fetch_news(0)  # the server forgot this PC's key

    def offline(*_a, **_k):
        raise upkeep_server.requests.ConnectionError("no")
    monkeypatch.setattr(upkeep_server.requests, "request", offline)
    with pytest.raises(upkeep_server.ServerError):
        upkeep_server.sign_out()
    assert upkeep_server.key() is None  # signed out here all the same


def test_failures_say_what_to_do(data, monkeypatch):
    upkeep_server.set_key("ab" * 32)
    monkeypatch.setattr(upkeep_server.requests, "request", lambda *a, **k: _Answer(409, {"error": "That name is taken"}))
    with pytest.raises(upkeep_server.ServerError, match="That name is taken") as e:
        upkeep_server.add_guest("Bob")
    assert e.value.status == 409

    def offline(*_a, **_k):
        raise upkeep_server.requests.ConnectionError("no")
    monkeypatch.setattr(upkeep_server.requests, "request", offline)
    with pytest.raises(upkeep_server.ServerError, match="can't be reached") as e:
        upkeep_server.add_guest("Bob")
    assert e.value.status == 0
    with pytest.raises(ValueError):
        upkeep_server.set_key("nonsense")


class _Deck:
    def __init__(self, name, deck_id, active=True, commander=None):
        self.name, self.deck_id, self.active = name, deck_id, active
        self.commanders = [commander] if commander else []


class _Card:
    name, color_identity = "Ezuri", {"G"}


def test_active_decks_are_sent_once(data):
    profile = Profile()
    decks = [_Deck("zombies", "z1"), _Deck("Elves", "e1", commander=_Card()), _Deck("Old", "o1", active=False)]
    listed = profile.decks_to_send(decks)
    assert listed == [{"name": "Elves", "deck_id": "e1", "commander": "Ezuri", "colors": ["G"]},
                      {"name": "zombies", "deck_id": "z1", "commander": "", "colors": []}]
    profile.start({"id": ME, "name": "Ann", "moxfield": ""})
    profile.take_in({"games": [], "next": 0, "me": {"id": ME, "name": "Ann", "moxfield": ""}, "guests": [],
                     "offers": [], "hubs": [], "ratings": {}, "decks_sent": listed}, None)
    assert Profile().decks_to_send(decks) is None  # unchanged: not sent again
    decks.pop(1)
    assert len(Profile().decks_to_send(decks)) == 1


def test_a_linked_guest_shares_their_moxfield_decks_and_their_games_count_for_them(data, monkeypatch):
    from models.profile import guest_deck_list
    from ui import profile_sync

    tracker = gt.GameTracker()
    gus = tracker.add_moxfield("gusmox")
    gus.server_ids.append("account-gus")  # linked in Profile → Guests
    tracker.save()
    guest = {"id": "account-gus", "name": "Gus", "moxfield": "", "offered_to": None}
    profile = Profile()
    profile.start({"id": ME, "name": "Ann", "moxfield": ""})
    profile.take_in({"games": [], "next": 0, "me": {"id": ME, "name": "Ann", "moxfield": ""}, "guests": [guest],
                     "offers": [], "hubs": [], "ratings": {}}, None)
    assert Profile.guest_player(guest, gt.GameTracker()).username == "gusmox"

    public = [gt.DeckRef("zombies", gt.DECK_MOXFIELD, "z1", colors=["B"]),
              gt.DeckRef("Goblins", gt.DECK_MOXFIELD, "g1", colors=["R"])]
    assert guest_deck_list(public) == [{"name": "Goblins", "deck_id": "g1", "commander": "", "colors": ["R"]},
                                       {"name": "zombies", "deck_id": "z1", "commander": "", "colors": ["B"]}]
    calls = []
    monkeypatch.setattr(gt, "fetch_moxfield_decks", lambda username: public)
    monkeypatch.setattr(upkeep_server, "set_guest_moxfield", lambda *a: calls.append(("label", *a)))
    monkeypatch.setattr(upkeep_server, "send_guest_decks", lambda g, d: calls.append(("decks", g, len(d))))
    guest_id, decks, relabelled, error = profile_sync._share_guest(guest, "gusmox", None)
    assert (error, relabelled, calls) == (None, True, [("label", "account-gus", "gusmox"), ("decks", "account-gus", 2)])
    profile.sent_guest_decks(guest_id, decks)
    calls.clear()
    profile_sync._share_guest({**guest, "moxfield": "gusmox"}, "gusmox", Profile().guest_decks(guest_id))
    assert calls == []  # nothing changed: nothing sent

    # Gus plays his Goblins at the table: the game comes in as his Moxfield deck
    seat = {"player_id": "player-g", "account": account("gus", "Gus"), "deck_owner_id": "",
            "deck": {"name": "Goblins", "source": "moxfield", "deck_id": "g1", "commander": "", "colors": ["R"]}}
    change = game(("player-a", "Ann", ANN, "Elves"), ("player-g", "Gus", account("gus", "Gus")), winner=1)
    change["seats"][1] = seat
    profile.take_in({"games": [change], "next": 1, "me": {"id": ME, "name": "Ann", "moxfield": ""},
                     "guests": [guest], "offers": [], "hubs": [],
                     "ratings": {"decks": [{"owner_id": "account-gus", "source": "moxfield", "deck_id": "g1",
                                            "name": "Goblins", "elo": 1516.0, "games": 1, "wins": 1}]}}, None)
    tracker = gt.GameTracker()
    goblins = next(s for s in tracker.deck_stats() if s.deck.deck_id == "g1")
    assert goblins.owner.username == "gusmox" and goblins.wins == 1
    assert Profile().deck_rating(goblins)["elo"] == 1516
    assert Profile().guest_decks("account-gus") is not None  # kept through take_in


def test_your_players_go_to_your_phone_and_come_back_as_themselves(data):
    tracker = gt.GameTracker()
    gus = tracker.add_moxfield("gusmox")
    vera = tracker.add_guest("Vera")
    me = tracker.add_moxfield("annmox")
    tracker.save()
    profile = Profile()
    profile.start({"id": ME, "name": "Ann", "moxfield": "annmox"})
    public = {"gusmox": [gt.DeckRef("Goblins", gt.DECK_MOXFIELD, "g1", colors=["R"])]}
    players = profile.players_to_send(gt.GameTracker(), public, lambda p: p.id == me.id)
    assert players == [
        {"id": gus.id, "name": "gusmox", "moxfield": "gusmox",
         "decks": [{"name": "Goblins", "source": "moxfield", "deck_id": "g1", "commander": "", "colors": ["R"]}]},
        {"id": vera.id, "name": "Vera", "moxfield": "", "decks": []}]
    profile.sent_players(players)
    assert Profile().players_to_send(gt.GameTracker(), public, lambda p: p.id == me.id) is None  # not sent again

    # Vera and Gus picked on the phone keep this Upkeep's ids: no new players
    change = game(("player-a", "Ann", ANN, "Elves"), (gus.id, "gusmox", None), (vera.id, "Vera", None), winner=2)
    change["seats"][1]["deck"] = {"name": "Goblins", "source": "moxfield", "deck_id": "g1", "commander": "",
                                  "colors": ["R"]}
    gt.receive(tracker := gt.GameTracker(), [change], ME, "annmox")
    tracker = gt.GameTracker()
    assert len(tracker.players) == 3
    seats = tracker.games[0].seats
    assert [s.player_id for s in seats] == [me.id, gus.id, vera.id]
    assert tracker.games[0].winner_id == vera.id
    assert not tracker.players[gus.id].server_ids  # nothing extra to remember
    goblins = next(s for s in tracker.deck_stats() if s.deck.deck_id == "g1")
    assert goblins.owner.id == gus.id
