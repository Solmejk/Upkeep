"""Your Upkeep account on Upkeep's server, as last heard from it: who you
are, your guests, the phones that record games for you, the devices signed
in to the account and the global ratings. Saved
as data/profile.json, so it shows without a connection; the games go into
the Game Tracker (models.game_tracker.receive). The secret key is kept
apart (services.upkeep_server).
"""

from core import cache_io, paths
from models import game_tracker as gt

MAX_SENT_DECKS = 300  # the server takes at most this many decks per profile


class Profile:
    def __init__(self):
        self._data = cache_io.read_json(paths.PROFILE_PATH) or {}

    def _save(self):
        cache_io.write_json(paths.PROFILE_PATH, self._data, indent=1)

    @property
    def exists(self) -> bool:
        return "id" in self._data

    @property
    def id(self) -> str:
        return self._data.get("id", "")

    @property
    def name(self) -> str:
        return self._data.get("name", "")

    @property
    def moxfield(self) -> str:
        """The Moxfield username shown to others, "" for none."""
        return self._data.get("moxfield", "")

    @property
    def has_password(self) -> bool:
        """False for a profile from before passwords, until it sets one."""
        return self._data.get("password", True)

    @property
    def devices(self) -> list:
        """The devices signed in to the account:
        [{"id", "device", "created_at", "used_at", "current"}]"""
        return self._data.get("sessions", [])

    @property
    def last_seen(self) -> int:
        """Where the server's list of changed games continues."""
        return self._data.get("next", 0)

    @property
    def guests(self) -> list:
        """[{"id", "name", "moxfield", "offered_to" (a profile's name or None)}]"""
        return self._data.get("guests", [])

    @staticmethod
    def guest_player(guest: dict, tracker) -> gt.Player | None:
        """The Game Tracker player a guest is, if they're linked."""
        return tracker.find_by_server_id(guest["id"])

    def guest_decks(self, guest_id: str) -> list | None:
        """The decks last sent for a guest, None if none were."""
        return self._data.get("guest_decks", {}).get(guest_id)

    def sent_guest_decks(self, guest_id: str, decks: list):
        sent = {g: d for g, d in self._data.get("guest_decks", {}).items()
                if any(guest["id"] == g for guest in self.guests)}  # deleted guests are dropped
        self._data["guest_decks"] = {**sent, guest_id: decks}
        self._save()

    @property
    def offers(self) -> list:
        """Guests that friends say are you: [{"id", "name", "offered_by", "games"}]"""
        return self._data.get("offers", [])

    @property
    def phones(self) -> list:
        """[{"id", "name", "status", "waiting" (games), "examples": [{"date", "players"}]}]"""
        return self._data.get("hubs", [])

    @property
    def questions(self) -> int:
        """How many phones and offers wait for your answer."""
        return sum(phone["status"] == "pending" for phone in self.phones) + len(self.offers)

    def start(self, me: dict):
        """A profile was made or signed in to ({"id", "name", "moxfield"})."""
        self._data = {k: me[k] for k in ("id", "name", "moxfield")}
        self._save()

    def forget(self):
        self._data = {}
        paths.PROFILE_PATH.unlink(missing_ok=True)

    def take_in(self, news: dict, my_username: str | None):
        """Saves what upkeep_server.fetch_news brought. The games first: if
        this is cut short, they're simply fetched again."""
        if news["games"]:
            gt.receive(gt.GameTracker(), news["games"], news["me"]["id"], my_username)
        kept = ("next", "guests", "offers", "hubs", "ratings", "sessions")
        decks = news["decks_sent"] if news.get("decks_sent") is not None else self._data.get("decks_sent")
        self._data = {**news["me"], **{k: news[k] for k in kept if k in news}, "decks_sent": decks,
                      "guest_decks": self._data.get("guest_decks", {}),
                      "players_sent": self._data.get("players_sent")}
        self._save()

    def decks_to_send(self, decks: list) -> list | None:
        """decks ([Deck], your loaded ones) as the server takes them — your
        active decks — or None if the server already has that list."""
        listed = [{"name": d.name, "deck_id": d.deck_id,
                   "commander": d.commanders[0].name if d.commanders else "",
                   "colors": sorted(getattr(d.commanders[0], "color_identity", None) or []) if d.commanders else []}
                  for d in sorted(decks, key=lambda d: d.name.lower()) if d.active and d.deck_id]
        return None if listed == self._data.get("decks_sent") else listed

    def players_to_send(self, tracker, public_decks: dict, is_me) -> list | None:
        """Your Game Tracker players as the server keeps them for your
        devices (not you: is_me(player), or your profile), each with their
        decks — a Moxfield player's public ones (public_decks: username in
        lower case -> [DeckRef]) and those seen in games — or None if the
        server already has that list."""
        listed = []
        for player in tracker.players_sorted():
            if is_me(player) or self.id in player.server_ids:
                continue
            seen = public_decks.get(player.username.lower(), []) if player.kind == gt.MOXFIELD else []
            decks, keys = [], set()
            for deck in [*seen, *tracker.decks_owned_by(player.id)]:
                if deck.name and deck.key not in keys and len(decks) < MAX_SENT_DECKS:
                    keys.add(deck.key)
                    decks.append({"name": deck.name, "source": deck.source, "deck_id": deck.deck_id,
                                  "commander": deck.commander, "colors": sorted(deck.colors or [])})
            listed.append({"id": player.id, "name": player.display_name,
                           "moxfield": player.username if player.kind == gt.MOXFIELD else "", "decks": decks})
        return None if listed == self._data.get("players_sent") else listed

    def sent_players(self, players: list):
        self._data["players_sent"] = players
        self._save()

    # -------------------------------------------------------- global Elo
    def player_rating(self, player: gt.Player) -> dict | None:
        """{"elo", "games", "wins"} over everyone's games, None for players
        without a profile or a rated game."""
        ratings = self._data.get("ratings", {}).get("players", [])
        return next((r for r in ratings if r["id"] in player.server_ids and r["games"]), None)

    def deck_rating(self, stats: gt.DeckStats) -> dict | None:
        """The same for a deck (owner + deck, as in stats.deck_key_function)."""
        name = stats.deck.name.strip().lower()
        theirs = [r for r in self._data.get("ratings", {}).get("decks", []) if r["owner_id"] in stats.owner.server_ids]
        same = [r for r in theirs if r["deck_id"] and r["deck_id"] == stats.deck.deck_id]
        named = [r for r in theirs if r["name"].strip().lower() == name
                 and not (r["deck_id"] and stats.deck.deck_id)]
        return next(iter(same + named), None)


def guest_deck_list(decks: list) -> list:
    """A friend's public Moxfield decks ([DeckRef], gt.fetch_moxfield_decks)
    as the server takes them, by name, at most MAX_SENT_DECKS."""
    listed = [{"name": d.name, "deck_id": d.deck_id, "commander": d.commander, "colors": sorted(d.colors or [])}
              for d in sorted(decks, key=lambda d: d.name.lower()) if d.name and d.deck_id]
    return listed[:MAX_SENT_DECKS]
