"""Upkeep's own server (the UpkeepServer project): where phones with Upkeep
Mobile send finished games, for the Upkeep of everyone who played. Every
request to it is made here.

You are known there by a secret key, made with your profile. It is stored
like the Moxfield access (secret_store.py: encrypted for your account on
this PC). The server only keeps a fingerprint of it, so a lost key can't be
recovered. Nothing about Moxfield's private user-agent ever goes here, and
the server never contacts Moxfield.

Where the server is: SERVER_URL, unless the UPKEEP_SERVER_URL environment
variable says otherwise — e.g. http://127.0.0.1:8787 for `npm run dev` in
UpkeepServer, to try changes without touching the real profiles.
"""

import os
import re

import requests

from core import paths
from services import secret_store

SERVER_URL = "https://upkeep-server.upkeep-server.workers.dev"  # the UpkeepServer project, on Cloudflare
TIMEOUT = 15
_KEY = re.compile(r"[0-9a-f]{64}")
_key_cache: list = []  # [] = not read yet, [str | None] = read (see key)


class ServerError(Exception):
    """A request that failed, with a message meant for the user. status:
    the server's answer, or 0 if it couldn't be reached."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def url() -> str:
    """The server's address, "" if there is none."""
    address = os.environ.get("UPKEEP_SERVER_URL") or SERVER_URL
    return address.rstrip("/")


def available() -> bool:
    return bool(url())


# ---------------------------------------------------------------- the key
def key() -> str | None:
    if not _key_cache:
        _key_cache.append(secret_store.load(paths.PROFILE_KEY_PATH))
    return _key_cache[0]


def set_key(value: str):
    """Saves (encrypted) your key. Raises ValueError if it isn't one."""
    value = value.strip()
    if not _KEY.fullmatch(value):
        raise ValueError("That isn't a secret key: it should be 64 letters and digits.")
    secret_store.save(paths.PROFILE_KEY_PATH, value)
    _key_cache[:] = [value]


def clear_key():
    secret_store.delete(paths.PROFILE_KEY_PATH)
    _key_cache[:] = [None]


# --------------------------------------------------------------- requests
def _send(method: str, path: str, data: dict | None = None, with_key: str | None = None):
    """One request. Returns the answer's JSON, None if it has none."""
    headers = {"Authorization": f"Bearer {with_key}"} if with_key else {}
    try:
        response = requests.request(method, url() + path, json=data, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise ServerError("Upkeep's server can't be reached. Check your internet connection and try again.") from e
    if response.ok:
        return response.json() if response.content else None
    try:
        message = response.json()["error"]
    except (ValueError, KeyError, TypeError):  # not from our server
        message = f"Upkeep's server had a problem ({response.status_code})."
    if response.status_code == 401:
        message = "Upkeep's server doesn't know this profile's secret key."
    raise ServerError(message, response.status_code)


def _as_me(method: str, path: str, data: dict | None = None):
    if not key():
        raise ServerError("This profile's secret key can't be read on this PC.", 401)
    return _send(method, path, data, key())


def sign_up(name: str, moxfield: str) -> dict:
    """Makes a profile and saves its key. Returns {"id", "name", "moxfield"}."""
    profile = _send("POST", "/accounts", {"name": name, "moxfield": moxfield})
    set_key(profile.pop("key"))
    return profile


def sign_in(existing_key: str) -> dict:
    """Uses a profile made earlier: checks its key and saves it."""
    existing_key = existing_key.strip()
    if not _KEY.fullmatch(existing_key):
        raise ServerError("That isn't a secret key: it should be 64 letters and digits.")
    profile = _send("GET", "/me", with_key=existing_key)
    set_key(existing_key)
    return profile


def fetch_news(since: int, decks: list | None = None) -> dict:
    """Everything that may have changed: the games after `since` (the last
    "next"), your profile, guests, phones and the global ratings. decks:
    sent first (send_decks), if given."""
    if decks is not None:
        send_decks(decks)
    games, more = [], True
    while more:
        page = _as_me("GET", f"/me/games?since={since}")
        games += page["games"]
        since, more = page["next"], page["more"]
    return {"games": games, "next": since, "me": _as_me("GET", "/me"), "ratings": _as_me("GET", "/me/ratings"),
            "decks_sent": decks, **_as_me("GET", "/me/guests"), **_as_me("GET", "/me/hubs")}


def send_decks(decks: list):
    """Your decks ([{"name", "deck_id", "commander", "colors"}]), offered on
    the phones you approved when you sit down. Replaces the list sent before."""
    _as_me("PUT", "/me/decks", {"decks": decks})


def update_profile(**change):
    """change: name and / or moxfield."""
    _as_me("PATCH", "/me", change)


def delete_profile():
    _as_me("DELETE", "/me")


def add_guest(name: str) -> dict:
    return _as_me("POST", "/me/guests", {"name": name})


def rename_guest(guest_id: str, name: str):
    _as_me("PATCH", f"/me/guests/{guest_id}", {"name": name})


def delete_guest(guest_id: str):
    _as_me("DELETE", f"/me/guests/{guest_id}")


def offer_guest(guest_id: str, profile_name: str):
    """Hands the guest to a friend's own profile, if they accept."""
    _as_me("PUT", f"/me/guests/{guest_id}/offer", {"name": profile_name})


def take_back_offer(guest_id: str):
    _as_me("DELETE", f"/me/guests/{guest_id}/offer")


def accept_offer(guest_id: str):
    _as_me("POST", f"/me/offers/{guest_id}/accept")


def decline_offer(guest_id: str):
    _as_me("DELETE", f"/me/offers/{guest_id}")


def approve_phone(phone_id: str):
    _as_me("POST", f"/me/hubs/{phone_id}/approve")


def decline_phone(phone_id: str):
    _as_me("DELETE", f"/me/hubs/{phone_id}")


def change_game(game_id: str, change: dict):
    """change: winner_id (the phone's player id or None), notes and / or
    deck (your own)."""
    _as_me("PATCH", f"/me/games/{game_id}", change)


def delete_game(game_id: str):
    _as_me("DELETE", f"/me/games/{game_id}")
