"""Games recorded on a phone (Upkeep Mobile), as Upkeep's server hands them
out. Each is stored like any other game, with Game.shared saying where it
came from. The phone has its own player ids, so every seat is matched to a
player here (_player_in) — and Player.server_ids remembers the match, so it
survives renaming, nicknames and merging on either side:

    "account-…"  a profile on the server: an Upkeep user, or a guest of one
    "player-…"   somebody saved on a phone

A phone you're signed in on also offers your players from here (sent by
ui.profile_sync); those keep this Upkeep's own player id on the phone.
"""

from .data import GUEST, MOXFIELD, DeckRef, Game, GameTrackerError, Player, Seat, _new_id

ACCOUNT = "account-"
UNNAMED = "guest-"  # a seat nobody was picked for: this id is only used in that one game


def receive(tracker, changes: list, my_id: str, my_username: str | None):
    """Takes in the server's changes, oldest first: new and corrected games,
    and deleted ones ({"id", "deleted": True}); then saves. my_id: your
    profile; my_username: your Moxfield username if you're logged in."""
    for change in changes:
        old = next((g for g in tracker.games if g.id == change["id"]), None)
        if change["deleted"]:
            if old:
                tracker.games.remove(old)
            continue
        game = _to_game(tracker, change, my_id, my_username)
        if old:
            _keep_commanders(old, game)
            tracker.games[tracker.games.index(old)] = game
        else:
            tracker.games.append(game)
    tracker.save()


def _to_game(tracker, change: dict, my_id: str, my_username: str | None) -> Game:
    names = {p["id"]: p["name"] for p in change["players"]}
    players = {}  # the phone's player id -> Player
    # those with a profile are certain, so they choose first
    for seat in sorted(change["seats"], key=lambda s: s["account"] is None):
        phone_id, account = seat["player_id"], seat["account"]
        if account and account["id"] == my_id:
            player = _me(tracker, account, my_username)
        else:
            taken = {p.id for p in players.values()}
            player = _player_in(tracker, phone_id, account, names.get(phone_id, ""), taken, my_id, my_username)
        _remember(tracker, player, phone_id, account)
        players[phone_id] = player

    def local(phone_id):
        return players[phone_id].id if phone_id in players else ""
    seats = [Seat(local(s["player_id"]), DeckRef.from_dict(s["deck"]),
                  local(s["deck_owner_id"]) if s["deck_owner_id"] != s["player_id"] else "")
             for s in change["seats"]]
    return Game(id=change["id"], date=change["date"], seats=seats, winner_id=local(change["winner_id"]) or None,
                notes=change["notes"], created_at=change["created_at"],
                shared={"phone": change["hub"]["name"], "players": [s["player_id"] for s in change["seats"]]})


def _me(tracker, account: dict, my_username: str | None) -> Player:
    """You: your Moxfield player when logged in, else a player named as
    your profile (which becomes your Moxfield player once you log in)."""
    known = tracker.find_by_server_id(account["id"])
    if not my_username:
        return known or tracker.find_guest(account["name"]) or _add(tracker, account["name"])
    if known is None:
        return tracker.add_moxfield(my_username)
    if known.kind == GUEST:
        try:
            return tracker.link_to_moxfield(known.id, my_username)
        except GameTrackerError:  # both sat in one game: then they stay two players
            pass
    return known


def _player_in(tracker, phone_id: str, account: dict | None, name: str, taken: set,
               my_id: str, my_username: str | None) -> Player:
    """The player in a seat: known by their profile, then by their phone
    player, then by Moxfield username, then by name — else a new one."""
    def suits(player: Player | None) -> bool:
        if player is None or player.id in taken or my_id in player.server_ids:
            return False
        if player.kind == MOXFIELD and player.username.lower() == (my_username or "").lower():
            return False  # you: only your own profile is you
        # somebody else's profile already: another person with the same name
        return not account or not any(i.startswith(ACCOUNT) and i not in theirs for i in player.server_ids)

    # their profile, and the guests they were before they had it
    theirs = [account["id"], *account.get("was", [])] if account else []

    name = (account["name"] if account else name).strip() or "Player"
    moxfield = account["moxfield"] if account else ""
    candidates = [
        *(tracker.find_by_server_id(i) for i in theirs),
        tracker.players.get(phone_id),  # one of your players, picked on your phone
        tracker.find_by_server_id(phone_id),
        moxfield and tracker.find_moxfield(moxfield),
        *(p for p in tracker.players.values() if p.display_name.lower() == name.lower()),
    ]
    found = next((p for p in candidates if p and suits(p)), None)
    if found:
        return found
    if moxfield and tracker.find_moxfield(moxfield) is None:
        return _add(tracker, name, moxfield)
    return _add(tracker, name)


def _add(tracker, name: str, moxfield: str = "") -> Player:
    """A new player; a name somebody here already has gets a number."""
    used = {p.display_name.lower() for p in tracker.players.values()}
    shown, n = name, 1
    while shown.lower() in used:
        n += 1
        shown = f"{name} ({n})"
    if moxfield:
        player = Player(id=_new_id("p"), kind=MOXFIELD, username=moxfield,
                        nickname="" if shown.lower() == moxfield.lower() else shown)
    else:
        player = Player(id=_new_id("p"), kind=GUEST, name=shown)
    tracker.players[player.id] = player
    return player


def _remember(tracker, player: Player, phone_id: str, account: dict | None):
    for server_id in (account["id"] if account else "", "" if phone_id == player.id else phone_id):
        if server_id and not server_id.startswith(UNNAMED) and tracker.find_by_server_id(server_id) is None:
            player.server_ids.append(server_id)


def _keep_commanders(old: Game, new: Game):
    """Commanders looked up here (GameTracker.set_commander) aren't on the server."""
    known = {s.deck.deck_id: s.deck.commander for s in old.seats if s.deck.deck_id}
    for seat in new.seats:
        seat.deck.commander = seat.deck.commander or known.get(seat.deck.deck_id, "")


def release(tracker):
    """Your profile is gone: its games stay, as games of your own."""
    for game in tracker.games:
        game.shared = {}
    tracker.save()
