# Upkeep

A desktop companion app for Magic: The Gathering, focused on **paper** collections and decks. It syncs your collection and decks from [Moxfield](https://moxfield.com), takes card data and prices from [Scryfall](https://scryfall.com), and adds tools Moxfield doesn't have: availability checks across your decks, value and price history, a game tracker with Elo ratings, purchase tracking and token printing.

Deck building and editing live in a separate app, Upkeep Builder (its own repo), so that Upkeep itself only reads your Moxfield data.

Built with Python and Qt (PySide6). Runs on Windows and macOS (Apple Silicon), from the same code and build recipe. It should also run from source on Linux, but that's untested.

---

## Download

From the [Releases page](https://github.com/Solmejk/Upkeep/releases), no Python needed.

### Windows (10/11)

Get either:

- **`Upkeep-Setup-<version>.exe`** (recommended): installs Upkeep to `%LOCALAPPDATA%\Programs\Upkeep` with a Start Menu entry, an optional desktop shortcut and an uninstaller under Windows Settings → Apps. No admin rights needed. **Updates itself:** when a new release is out, an **Update to vX** button appears in the sidebar (also under Settings → Updates); one click downloads it, and Upkeep closes, updates and reopens.
- **`Upkeep-<version>-portable.exe`**: no installation; put it anywhere and run it. It tells you about new versions too, but you download them yourself.

Either way:

- Windows may show a SmartScreen warning the first time, since the app isn't code-signed: click **More info → Run anyway**.
- The first start takes a few seconds (the single .exe unpacks itself).
- Your data is kept in `%APPDATA%\Upkeep`, separate from the program, so updating or uninstalling never touches it. (Data from before the rename, in `%APPDATA%\MTG Collection Manager`, is moved there automatically on the first start.)

### macOS (12 or newer, Apple Silicon: M1 and later)

1. Get **`Upkeep-<version>-macOS.dmg`**, open it and drag **Upkeep** onto **Applications**.
2. The first time, macOS says it can't check the app for malware, since it isn't signed with an Apple developer account. Click **Done**, then open **System Settings → Privacy & Security**, scroll down to "Upkeep was blocked" and click **Open Anyway**. After that it opens normally.
3. Updates: when a new release is out, Upkeep tells you (sidebar button, also under Settings → Updates) and opens the download page. Download the new .dmg and drag it over the old app.

Your data is kept in `~/Library/Application Support/Upkeep`, so replacing the app never touches it. The Moxfield access key goes into your login **Keychain**.

## Running from source

**Requirements:** Python 3.10 or newer (developed on 3.13). The same steps on Windows and macOS (on macOS, use `python3` if `python` isn't found):

```bash
pip install -r requirements.txt
python files/main.py
```

| Package | Used for |
|---|---|
| `PySide6` | The user interface |
| `requests` | Moxfield and Scryfall requests |
| `python-docx`, `pillow` | Token Printer (Word documents, image rotation) |
| `pdfplumber` | Reading Cardmarket purchase PDFs. Not needed if Poppler's `pdftotext` is installed. |
| `keyring` | macOS only (only installed there): keeps the Moxfield access key in the Keychain |

On first launch, add Moxfield's user-agent under **Settings → Moxfield access** (see below), then click the avatar in the sidebar and enter your **Moxfield username**. Your profile, collection and decks are fetched once and then cached. Your Moxfield collection and decks must be public.

---

## Features

### Home
- A welcome message and your **collection's value** over time, as a chart.
- **Commander of the day:** a legendary creature from your collection, a new one each day, with the three cards you own that go best with it by **tag synergy** (see Settings → Tag synergy). Each shows the tags that link it to the commander; cards that fit more of the commander's tags rank higher. Tag the commander to see them.

### Decks
- All your Moxfield decks, with filters for active decks and Commander decks.
- **Deck page:**
  - Your Game Tracker Elo for that deck, shown in the title and as a chart.
  - Mana curve, color balance and mana production.
  - Cards grouped by type.
  - The **tokens** the deck makes, each with which cards create it. You can set a **default printing per token**, which is then used in every deck.
  - Checks for which language of each card you use.

### Collection
- Your whole collection in a fast, searchable grid. Search uses Scryfall's syntax, e.g. `t:creature c:g mv<=3`; the full guide is under Settings.
- Sort by name, price or color.
- Stats: total value, rarities and color breakdown.
- **Collection value over time:** a chart with one point per price update.
- **Biggest movers:** the biggest riser and faller, by value (€) and by percentage (cards worth €1+), since the last price update or over the last week, month, year or all time.
- **Card popup:** the card at full size, which of your decks use it, and a **price history chart** for that printing.
- **Tags:** the tag button under Flip on any card popup lets you put your own tags on a card (several per card). It suggests the tags you've already used. Tags belong to the card name, so all printings share them. Search with `tag:ramp` (contains), `tag="to trade"` (exact) or `is:tagged`.

### Game Tracker
Track game results for your playgroup.

- **Players:**
  - **Guests** are players made in the app.
  - **Moxfield players** are linked to a Moxfield username and can have a **nickname**.
  - Link a guest to a Moxfield username later and all their games stay connected. If that username is already a player, the two are merged.
- **Recording a game:**
  - Pick 2–8 players (4 by default), each player's deck, and the winner (or no winner). Add notes if you like.
  - The deck suggestions follow the player: your active decks for you, a Moxfield player's public decks, or a guest's earlier decks.
  - **Borrowed decks:** set "Deck from" to the friend who owns the deck. The game then counts for the owner's deck.
- **Standings:**
  - A **Players** table and a **Decks** table, with games, wins, win % and **Elo**.
  - Both tables sort when you click a column.
- **Popouts:**
  - Click a **player** to see their Elo chart (one point per game), stats and best deck.
  - Click a **deck** to see its Elo chart, its **nemesis** (the deck that has beaten it most), its **prey** (the deck it has beaten most) and who has piloted it.
- **Elo:**
  - Everyone starts at 1500.
  - The winner takes points from every other player at the table. More points come from higher-rated opponents, so an upset counts for more.
  - The gain is split across the opponents, so a 4-player win is worth about as much as a 1v1 win.
  - Draws change nothing.
  - Player Elo and deck Elo are tracked separately, and both are recalculated from all games, so editing an old game updates everything.
- **Profile and phones** (Profile…, once Upkeep's server is online):
  - Create a profile, optionally showing your Moxfield username, and the Upkeep Mobile life tracker can find you by name. Games recorded on a phone then arrive here by themselves.
  - A phone asks once; its games wait until you approve it. **Guests** are profiles for friends without Upkeep. Hand one over when the friend makes their own profile, and the games follow.
  - Games from phones count for a **global Elo**, shown next to the Elo from the games in this Upkeep. Correcting or deleting such a game does it for everyone who played.
  - Your profile is protected by a secret key, stored encrypted like the Moxfield access. Keep a copy: it can't be recovered.

### Availability
- **Availability Checker** (its own sidebar tab): paste any Moxfield deck link to see which cards you own and have free, which are already in another active deck, and which you're missing. Missing cards are priced, and the result can be exported.

### Other Apps
- **Purchases:** import a **Cardmarket purchase PDF**.
  - Every card is looked up on Scryfall and the purchase is saved like a small collection, with the same grid, search and stats.
  - Mark a purchase **received** (a green ✓ in the list).
  - Remove cards the seller couldn't send (right-click a card).
  - Export a Moxfield CSV, or copy a card list for Moxfield's import.
  - If Cardmarket's `ArticlesFromShipment<order>.csv` is in the same folder as the PDF, card and foil counts are checked against it.
- **Token Printer:**
  - Pick a deck and how many copies of each token you want (2 by default).
  - You get an A4 Word document with the tokens at real card size (63.5 × 88.9 mm, turned sideways), two per row, with square corners and crop marks, using full-resolution Scryfall images and your default token printings.
  - A page preview shows exactly how it will print. Print at 100% ("Actual size").

### Settings
- **Sync → Refresh all:**
  - Fetches your profile, collection and decks from Moxfield, plus collection prices from Scryfall.
  - **Refresh prices** only asks Scryfall: your cards stay as last synced or imported. Prices also update on their own as soon as Scryfall publishes new ones (Upkeep checks at startup and every half hour), so you rarely need it. If Scryfall hasn't published new prices, it says when it last did.
  - **View log** shows when each was last synced.
  - While a sync runs, from any screen, the bottom of the sidebar shows what it's fetching (profile, deck list, collection pages, decks, prices), how far it has got and about how long is left.
- **Moxfield access:** paste the private user-agent Moxfield issued for Upkeep. It's stored encrypted for your Windows account (it can't be read on another PC or account) or, on macOS, in your Keychain. It's never shown again, logged or uploaded, and can be replaced or removed. Without it Upkeep doesn't contact Moxfield at all.
- **Import from Moxfield export:** the backup for when Moxfield's API can't be reached. Export your collection on moxfield.com (Collection → Export → CSV) and import the file; quantities, foil, language and condition come from the file, card data and prices from Scryfall.
- **Tagger:** go through your untagged cards one at a time. **All tags** lists every tag, where you can give each a parent tag and a description.
- **Tag synergy:** measures which of your tags go together in real decks (about 1,750 official precons plus your own Moxfield decks), for Home's commander of the day. The first run downloads Scryfall's card texts and MTGJSON's precons (about 430 MB, refreshed monthly); after that it takes under a minute, with progress in the sidebar.
- **Updates** (with the version you're running) and **Logs** (open the log folder).
- **Cache:** pick what to clear: collection, prices, decks, profile, images, set lists, saved decks, the sync log, downloaded updates and tag synergy downloads.
- **Reset Upkeep:** deletes everything Upkeep keeps (the cache and all your own data) after a warning, then closes, so it starts like the first time.
- **Search syntax:** the full guide to the search filters.
- **Custom card images:** use your own front and/or back image for a printing, such as an artist proof or a signed card.

---

## Data and online services

### What's stored where
The **downloaded app** keeps everything in `%APPDATA%\Upkeep` (Windows) or `~/Library/Application Support/Upkeep` (macOS); **running from source** keeps it next to the code, in `files/`. Either way:

| Folder | Contents | Cleared by "Clear cache"? |
|---|---|---|
| `cache/` | Moxfield data, card images, Scryfall prices, set lists, saved decks, the sync log, downloaded updates, tag synergy downloads | Yes, by category |
| `data/` | Things you made, plus the encrypted Moxfield user-agent (`moxfield_access.bin`): showcases, card tags, tag synergy links, custom card images, purchases, the game tracker, value and price history, default token printings | **Never** (only Reset Upkeep deletes it) |
| `logs/` | `current.log` (this session) and `previous.log` (the one before): everything the app prints, errors and crash tracebacks, timestamped. Settings → Logs → Open log folder | No — each start replaces `previous.log` |

To move from running the source to the downloaded app (or back), copy the `data/` folder across — the cache refills itself.

### Moxfield and Scryfall
- **Moxfield:** your profile, collection and decks, plus other players' public deck lists for the Game Tracker. Data is fetched only when you log in or refresh, and cached in between. Moxfield's terms for Upkeep's access, all enforced in `services/moxfield.py`:
  - its private user-agent, kept secret (Settings → Moxfield access; never in the code or the build);
  - **at most 1 request per second**, one at a time, across the whole app (Upkeep waits 1.5 s between requests, a deliberate safety margin);
  - a "too many requests" (429) or refused (403) answer pauses *all* Moxfield requests for 10 minutes instead of retrying, even across a restart;
  - only one Upkeep runs at a time, so two windows can't add up to more than the limit (starting it again brings the open window forward);
  - no deck building in Upkeep (that's the separate Upkeep Builder), and Upkeep stays free. If Moxfield can't be reached, import its CSV export instead (Settings → Import from Moxfield export).
- **Scryfall:**
  - **Collection prices** are separate from the collection: fetched automatically whenever Scryfall has new ones (about 45 batch requests for 3,000+ printings). Scryfall updates its prices once a day at no fixed time, so Upkeep asks when it last did (one small request, at startup and every half hour) and only fetches when that changed. If that check fails, it fetches once per calendar day instead. Moxfield's prices can lag a day or more behind, so Upkeep uses Scryfall's. Refreshing or importing the collection only fetches prices for cards that are new.
  - **Card lookups** for purchases and collection CSV imports use batch requests of 75 cards.
  - **Requests are throttled** to 2 per second across the whole app, and the big 75-card price lookups to 1 per second (about 45 seconds for 3,000+ printings). If Scryfall still answers "too many requests" (429), the app waits as long as Scryfall asks and retries.
  - **Card images** come from Scryfall's image servers, which aren't rate-limited like the API, and are cached on disk.

---

## Project structure

```
files/
├── main.py                entry point (--self-test checks a build)
├── app.py                 app state and the logged-in user
├── services/              talking to outside services
│   ├── moxfield.py        every Moxfield request (user-agent, 1/s limit, pauses)
│   ├── scryfall.py        every Scryfall request (search, prices, printings)
│   ├── scryfall_prices.py, sync.py   refreshing from Moxfield / Scryfall
│   ├── upkeep_server.py   every request to Upkeep's own server (profile, phones)
│   └── updater.py, secret_store.py, rate_limit.py
├── importers/             files in and out
│   ├── cardmarket.py      Cardmarket PDF → purchase (+ Moxfield export)
│   ├── collection_import.py   Moxfield collection CSV → collection
│   └── token_print.py     token sheets (.docx)
├── logic/                 card features that aren't screens
│   ├── availability.py    which of a deck's cards you own / have free
│   ├── tag_synergy/       which tags go together in real decks (downloads + engine)
│   ├── commander_synergy.py   the commander of the day's best partners
│   └── card_search.py, card_sort.py, deck_stats.py, daily_commander.py
├── core/                  app plumbing
│   ├── paths.py           all file locations
│   ├── image_cache.py     every image download (cached on disk)
│   ├── self_test.py       the build check: bundled files + libraries
│   ├── text_format.py     "3 cards", "€1 234.50", "17-12-2026" — the same everywhere
│   └── session.py, session_log.py, sync_log.py, cache_io.py, download.py, version.py, ...
├── models/                card.py (Printing, Copies: what a card is),
│   │                      collection, decks, purchases, card tags,
│   │                      value / price history, ...
│   └── game_tracker/      data, store (GameTracker), elo, stats, shared (games from phones)
└── ui/
    ├── main_window.py     builds the screens and wires them together
    ├── sidebar.py, theme.py, style.qss
    ├── screens/           one file per page (home, decks, collection,
    │                      game_tracker, availability, other_apps, ...)
    └── components/        shared widgets: card grid, card tiles,
                           clickable label, section card, popouts,
                           charts, dialogs, ...
tests/                     automated tests (pure logic — no network, no UI)
tools/make_icon.py         draws the app icon (files/assets/app_icon.*)
build.py                   builds the app and its installer / .dmg (tests first)
Upkeep.spec                what goes into the app, Windows and macOS (PyInstaller)
installer/upkeep.iss       the Setup.exe recipe (Inno Setup)
.github/workflows/         GitHub Actions: build + publish a Release
```

Each module starts with a docstring that explains what it does and how it connects to the rest.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the logic that's easiest to break: card search, sorting and printing keys, deck list parsing, Cardmarket PDF parsing and the Moxfield export, and the Game Tracker's rules, merging, borrowing and Elo. They never touch the network or your data.

## Building the app

```bash
pip install -r requirements-dev.txt
python build.py
```

This builds for the system you run it on: a Windows build is made on Windows, a Mac build on a Mac (or GitHub makes both, see below). It runs the tests, then PyInstaller with `Upkeep.spec` (one recipe for both), then:

- **Windows:** **`dist/Upkeep.exe`**, wrapped in the installer **`dist/Upkeep-Setup-<version>.exe`** with [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`installer/upkeep.iss`; install it with `winget install JRSoftware.InnoSetup`).
- **macOS:** **`dist/Upkeep.app`**, packed into **`dist/Upkeep-<version>.dmg`** with macOS's own `hdiutil` (nothing to install).

The version is the latest git tag, or `dev`. Options: `--skip-tests`, `--no-installer` (just the app), `--version 1.2.0`.

Check a build without opening a window:

```bash
dist/Upkeep.exe --self-test                      # Windows
dist/Upkeep.app/Contents/MacOS/Upkeep --self-test  # macOS
```

It confirms the bundled icons and stylesheet, the libraries features load only when used (pdfplumber, python-docx, Pillow) and a writable data folder, and writes the report to `self_test.txt` in the data folder (exit code 0 = all passed).

### Publishing a release

Push a version tag:

```bash
git tag v1.0.0
git push origin v1.0.0
```

GitHub Actions (`.github/workflows/release.yml`) then runs the tests and `python build.py` on a Windows and a Mac machine, self-tests both builds, and publishes one Release with `Upkeep-Setup-1.0.0.exe`, `Upkeep-1.0.0-portable.exe` and `Upkeep-1.0.0-macOS.dmg` attached. If either build fails, nothing is published. To try the builds without releasing, run the **Build app** workflow from the Actions tab; the files can then be downloaded from that run. You don't need a Mac to make the Mac version.

Every copy of Upkeep checks the latest Release on every start (`files/updater.py`), so publishing a release is all it takes to update everyone. Use a higher version number each time; the tag is also the version the app reports.

