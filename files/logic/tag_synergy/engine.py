"""Tag synergy: which of your tags go together in real decks.

analyse() tags every card in ~1,750 official decks plus your own (your
tag rules, run with the app's own search, logic.card_search, plus the
tags you've put on each card name), then per deck how much of it each tag
makes up (share of its non-land cards), and measures:

  - two-way links: decks with a lot of A also have a lot of B — the
    correlation of the tags' shares across all decks (your own decks
    count my_weight times). Colour and deck type are taken out first
    (control): blue decks have both counterspells and bounce, Commander
    precons both rocks and wraths — that's not synergy.
  - one-way links, A → B: in decks built around A (at least 2 A cards and
    twice A's usual share), how many times more B than decks like them
    (same colours and type) usually have — B cards that are also A cards
    not counted. Blink needs ETB cards; ETB cards don't need blink.

How sure: near-copies of a deck (Jumpstart "Constellation 1" and "2")
share one deck's weight, and every link is re-measured on RESAMPLES
random resamplings of the decks — "sure" is the low end (5th percentile),
so a link resting on a handful of decks scores low. Links that come down
to one card (Sol Ring) are flagged.

Your parent tags count: a parent and its children are expected to go
together, so those pairs aren't links. A link between parents is folded
into one between their children when that's about as strong.

combined_links() then gives one row per linked pair with a strength
0–100 — what Upkeep uses (models.tag_synergy). DeckMaker's tag_synergy.py
writes its text reports from the same Analysis.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

MIN_HEAVY = 10  # one-way scores only for tags at least this many decks are built around
MIN_SUPPORT = 5  # ... and only links seen in at least this many of those decks
EXTRA_POINTS = 0.04  # ... or this much more of the deck (4 points), for common tags
FOLD_MARGIN = 0.03  # a more specific link this close (or stronger) takes the parent link's place
NEAR_COPY = 0.6  # decks sharing this much of their cards (Jaccard) count as copies of one deck
RESAMPLES = 300
COLORS = "WUBRG"
STEPS = 100  # analyse() reports progress in percent ...
# ... each stage worth its usual share of the time (tagging the cards is most of it):
# stage -> (percent done when it starts, when it ends)
STAGE_SPAN = {"tagging": (0, 72), "shares": (72, 76), "two-way": (76, 80), "one-way": (80, 96),
              "links": (96, 100)}


def strong(times: float, more: float) -> bool:
    """A one-way link worth showing: a big multiple, or many extra cards."""
    return times >= 1.5 or more >= EXTRA_POINTS


# ----------------------------------------------------------------- tagging
def card_tagger(oracle: dict, with_parents: bool):
    """A function name -> set of tags (lower-case): rule tags + your own.
    Also returns the compiled rules and the ones that couldn't be compiled."""
    from logic import card_search
    from models import card_tags
    rules, skipped = {}, {}
    for tag, rule in card_tags.tags_with_rules().items():
        try:
            rules[tag] = card_search.compile_query(rule)
        except card_search.SearchError as e:
            skipped[tag] = str(e)
    cache = {}

    def tags_of(name: str) -> set[str]:
        if name not in cache:
            found = set(card_tags.tags_for(name))
            card = oracle.get(name)
            if card is not None:
                entry = {"quantity": 1, "isFoil": False, "finish": "nonFoil", "card": card}
                for tag, match in rules.items():
                    try:
                        if match(entry):
                            found.add(tag)
                    except Exception:  # a rule that needs collection data (prices, ...)
                        pass
            if with_parents:
                found = {p for t in found for p in card_tags.with_parents(t)}
            cache[name] = {t.lower() for t in found}
        return cache[name]

    return tags_of, rules, skipped


def is_land(card: dict | None) -> bool:
    return card is not None and "Land" in (card.get("type_line") or "").split("//")[0]


# -------------------------------------------------------------------- stats
def weighted_corr(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Correlation matrix of the columns of x, rows weighted by w."""
    w = w / w.sum()
    mean = w @ x
    xc = x - mean
    cov = (xc * w[:, None]).T @ xc
    sd = np.sqrt(np.clip(np.diag(cov), 1e-12, None))
    return cov / np.outer(sd, sd)


def fold_into_specific(pairs: list[dict], tags: list[str], above: dict):
    """Marks each pair that a more specific pair stands for: same two tags
    or their children (either side, any depth), at least about as strong.
    Sets "folded_into" ("a ↔ b" of the most specific one) on those, and
    "covers" (how many child links it's stronger than) on the rest."""
    self_and_below = {a: {a} | {b for b in tags if a in above[b]} for a in tags}
    by_pair = {frozenset((r["a"], r["b"])): r for r in pairs}
    for r in pairs:
        r["folded_into"], r["covers"] = "", 0
        if r["family"]:
            continue
        best = None
        for a in self_and_below[r["a"]]:
            for b in self_and_below[r["b"]]:
                other = by_pair.get(frozenset((a, b)))
                if other is None or other is r or other["family"]:
                    continue
                if other["corr"] >= r["corr"] - FOLD_MARGIN:
                    depth = len(above[a]) + len(above[b])  # deeper = more specific
                    if best is None or depth > best[0] or (depth == best[0] and other["corr"] > best[1]["corr"]):
                        best = (depth, other)
                else:
                    r["covers"] += 1
        if best is not None:
            r["folded_into"] = f"{best[1]['a']} ↔ {best[1]['b']}"


def one_way(x, co, totals, expected, w):
    """oneway[a, b]: in decks built around a, how many times more b (not
    counting cards that are also a) than decks like them (same colours and
    type) are expected to have. A small buffer (a quarter of b's usual
    share) on both sides keeps rare tags from giving huge multiples out of
    a copy or two. support[a, b]: how many of those decks have b at all.
    heavy_n[a]: how many decks are built around a. extra[a, b]: how much
    more b, as a share of the deck (0.07 = 7 points more)."""
    n_tags = x.shape[1]
    mean = w @ x / w.sum()
    buffer = 0.25 * mean
    expected = np.maximum(expected, 0.0)
    oneway = np.ones((n_tags, n_tags))
    support = np.zeros((n_tags, n_tags), dtype=int)
    extra = np.zeros((n_tags, n_tags))
    heavy_n = np.zeros(n_tags, dtype=int)
    for a in range(n_tags):
        heavy = (x[:, a] >= 2 * mean[a]) & (x[:, a] * totals >= 2) & (w > 0)
        heavy_n[a] = heavy.sum()
        if heavy_n[a] < 3:
            continue
        b_without_a = x[heavy] - co[heavy, a, :]  # b cards that aren't also a cards
        hw = w[heavy] / w[heavy].sum()
        inside = hw @ b_without_a
        usual = hw @ expected[heavy]
        oneway[a] = (inside + buffer) / (usual + buffer)
        extra[a] = inside - usual
        support[a] = (b_without_a > 1e-9).sum(axis=0)
        oneway[a, a] = 1.0
        extra[a, a] = 0.0
    return oneway, support, heavy_n, extra


def near_copy_groups(decks: list[dict]) -> np.ndarray:
    """For each deck, how many near-copies it has (itself included): decks
    whose non-land cards overlap at least NEAR_COPY (Jaccard) are grouped."""
    sets = [set(d["nonland"]) for d in decks]
    parent = list(range(len(decks)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    by_card = defaultdict(list)
    for r, s in enumerate(sets):
        for name in s:
            by_card[name].append(r)
    for r, s in enumerate(sets):
        shared = Counter(o for name in s for o in by_card[name] if o > r)
        for o, k in shared.items():
            if k / (len(s) + len(sets[o]) - k) >= NEAR_COPY:
                parent[root(o)] = root(r)
    sizes = Counter(root(r) for r in range(len(decks)))
    return np.array([sizes[root(r)] for r in range(len(decks))], dtype=float)


def resampled_low(values: np.ndarray, w: np.ndarray, tick=None) -> np.ndarray:
    """The 5th percentile of each pair's correlation over RESAMPLES random
    resamplings of the decks (with replacement): how strong a link at
    least is, given which decks happen to be in the data."""
    rng = np.random.default_rng(0)
    n = len(values)
    runs = np.empty((RESAMPLES, values.shape[1], values.shape[1]), dtype=np.float32)
    for k in range(RESAMPLES):
        pick = rng.integers(0, n, n)
        runs[k] = weighted_corr(values[pick], w[pick])
        if tick:
            tick()
    return np.percentile(runs, 5, axis=0)


def one_way_low(x, co, totals, expected, w, tick=None):
    """The 5th percentile of each one-way multiple and extra over RESAMPLES
    random resamplings of the decks (same seed as the two-way "sure"): how
    strong a one-way link at least is. A deck drawn k times counts k times
    (its weight × k), one not drawn counts 0."""
    rng = np.random.default_rng(0)
    n = len(x)
    times = np.empty((RESAMPLES, x.shape[1], x.shape[1]), dtype=np.float32)
    more = np.empty_like(times)
    for k in range(RESAMPLES):
        drawn = np.bincount(rng.integers(0, n, n), minlength=n)
        times[k], _, _, more[k] = one_way(x, co, totals, expected, w * drawn)
        if tick:
            tick()
    return np.percentile(times, 5, axis=0), np.percentile(more, 5, axis=0)


def one_way_links(tags, family, overlap, oneway, heavy_n, support, extra, above, times_low, extra_low):
    """The one-way links worth showing, {(i, j): folded_into}: folded_into is
    the (i', j') of a more specific link that stands for this one (same
    tags or their children, either side, about as strong on both the
    multiple and the extra cards), or None. A link must stay strong at its
    low end over the resamplings (times_low / extra_low), not just on average."""
    shown = {(i, j) for i in range(len(tags)) if heavy_n[i] >= MIN_HEAVY for j in range(len(tags))
             if i != j and not family[i, j] and overlap[i, j] < 0.5 and strong(times_low[i, j], extra_low[i, j])
             and support[i, j] >= MIN_SUPPORT}
    below = {i: {i} | {k for k in range(len(tags)) if tags[i] in above[tags[k]]} for i in range(len(tags))}
    links = {}
    for i, j in shown:
        best = None
        for a in below[i]:
            for b in below[j]:
                if (a, b) == (i, j) or (a, b) not in shown:
                    continue
                # about as strong on both: the multiple and the extra cards
                if oneway[a, b] >= oneway[i, j] - 0.1 and extra[a, b] >= extra[i, j] - 0.01:
                    depth = len(above[tags[a]]) + len(above[tags[b]])
                    if best is None or depth > best[0] or (depth == best[0] and oneway[a, b] > oneway[best[1]]):
                        best = (depth, (a, b))
        links[(i, j)] = best[1] if best else None
    # follow chains: a link folded into one that's folded itself ends at the last
    for key, target in links.items():
        seen = {key}
        while target is not None and links.get(target) is not None and target not in seen:
            seen.add(target)
            target = links[target]
        links[key] = target
    return links


def controls(decks, oracle) -> np.ndarray:
    """Per deck: a constant, its colour shares (non-land cards of each
    colour identity) and its deck type (one column per type but the first)."""
    types = sorted({d["type"] for d in decks})
    z = np.zeros((len(decks), 1 + len(COLORS) + len(types) - 1))
    for r, d in enumerate(decks):
        z[r, 0] = 1
        total = sum(d["nonland"].values())
        for n, q in d["nonland"].items():
            for c in (oracle.get(n) or {}).get("color_identity") or []:
                if c in COLORS:
                    z[r, 1 + COLORS.index(c)] += q / total
        k = types.index(d["type"])
        if k:
            z[r, len(COLORS) + k] = 1
    return z


def residuals(x: np.ndarray, z: np.ndarray, w: np.ndarray) -> np.ndarray:
    """What's left of each column of x after a weighted least-squares fit on z."""
    sw = np.sqrt(w)[:, None]
    beta, *_ = np.linalg.lstsq(z * sw, x * sw, rcond=None)
    return x - z @ beta


def _rank(values: np.ndarray):
    """A function value -> its percentile (0–100) among `values`."""
    ordered = np.sort(values)

    def pct(v: float) -> float:
        if not len(ordered):
            return 0.0
        below = np.searchsorted(ordered, v, side="left")
        upto = np.searchsorted(ordered, v, side="right")
        return 100.0 * (below + upto) / 2 / len(ordered)
    return pct


# ------------------------------------------------------------------ analyse
@dataclass
class Analysis:
    """Everything analyse() measured — the links (combined) and what
    DeckMaker's reports are written from."""
    decks: list            # the decks measured, each with "nonland": {name: count}
    tags: list             # the tags measured (lower case), sorted
    tags_of: object        # name -> set of tags
    x: np.ndarray          # decks × tags: each tag's share of the deck
    tag_cards: dict        # tag -> the different cards with it (across the decks)
    copies: np.ndarray     # per deck: how many near-copies it has (itself included)
    corr: np.ndarray       # two-way strength (colour / type taken out)
    raw_corr: np.ndarray   # ... without taking them out
    overlap: np.ndarray    # share of the smaller tag's cards that also have the other
    family: np.ndarray     # parent / child pairs (any depth)
    above: dict            # tag -> its parents (all levels, lower case)
    pairs: list            # every pair: a, b, corr, sure, raw_corr, family, lift, ... folded_into, covers
    oneway: np.ndarray     # A → B multiples
    support: np.ndarray
    heavy_n: np.ndarray
    extra: np.ndarray
    times_low: np.ndarray  # one-way multiple at its low end
    extra_low: np.ndarray  # one-way extra share at its low end
    rules: dict            # tag -> compiled rule
    skipped: dict          # tag -> why its rule couldn't run
    unknown: Counter       # card names in the decks the card data doesn't know
    my_weight: float
    combined: list = field(default_factory=list)  # combined_links(), strongest first

    @property
    def clean(self) -> list[dict]:
        """Two-way pairs that are real links: not parent / child, not mostly
        the same cards, not folded into a more specific pair."""
        return [r for r in self.pairs if r["same_card_overlap"] < 0.5 and not r["family"] and not r["folded_into"]]

    def one_way_links(self) -> dict:
        return one_way_links(self.tags, self.family, self.overlap, self.oneway, self.heavy_n, self.support,
                             self.extra, self.above, self.times_low, self.extra_low)

    @property
    def kept(self) -> set:
        """One-way links (i, j) that stand for themselves (not folded)."""
        return {k for k, into in self.one_way_links().items() if into is None}

    def behind(self, a: str, b: str) -> dict:
        """The cards a link rests on: in decks with both tags, the different
        a-cards and b-cards (a card with both tags counts for neither), and
        whether one card makes up most of either side ("flag")."""
        index = {t: i for i, t in enumerate(self.tags)}
        sides = {a: Counter(), b: Counter()}
        n = 0
        for d, row in zip(self.decks, self.x):
            if row[index[a]] > 0 and row[index[b]] > 0:
                n += 1
                for name in d["nonland"]:
                    has = self.tags_of(name)
                    if (a in has) != (b in has):
                        sides[a if a in has else b][name] += 1
        result = {"decks": n, "flag": ""}
        for tag, counts in sides.items():
            if counts:
                top, k = counts.most_common(1)[0]
                if len(counts) <= 2 or k >= 0.5 * n:
                    result["flag"] = f"rests on {top} ({k} of {n} decks)"
        result["cards"] = (len(sides[a]), len(sides[b]))
        return result


def analyse(oracle: dict, precons: list[dict], mine: list[dict], *, with_parents: bool = True,
            control: bool = True, min_cards: int = 10, min_tag_cards: int = 10, my_weight: float = 3.0,
            report=None) -> Analysis:
    """Measures tag synergy over `precons` + your decks `mine` (see the
    module doc). report(text, done, total) — optional — hears how far it
    is, in percent (STEPS)."""
    last = [None]

    def say(text: str, stage: str, fraction: float = 0.0):
        """Reports `fraction` (0–1) of the way through `stage` (STAGE_SPAN) —
        only when the whole percent or the text changes."""
        start, end = STAGE_SPAN[stage]
        done = int(start + (end - start) * fraction)
        if report and (text, done) != last[0]:
            last[0] = (text, done)
            report(text, done, STEPS)

    def ticker(text: str, stage: str, count: int):
        """A tick() for a loop of `count` rounds through `stage`."""
        rounds = [0]

        def tick():
            rounds[0] += 1
            say(text, stage, rounds[0] / count)
        return tick

    say("Tagging the decks' cards", "tagging")
    tags_of, rules, skipped = card_tagger(oracle, with_parents)

    def known(name):
        """MTGJSON names some cards differently (meld pairs, "A // A"): fall back to the front face."""
        return name if name in oracle else name.split(" // ")[0]

    decks, unknown = [], Counter()
    for d in precons + mine:
        cards = Counter()
        for n, q in d["cards"].items():
            cards[known(n)] += q
        nonland = {n: q for n, q in cards.items() if not is_land(oracle.get(n))}
        for n in nonland:
            if n not in oracle:
                unknown[n] += 1
        if len(nonland) >= min_cards:
            decks.append({**d, "nonland": nonland})
    tag_cards = defaultdict(set)
    for done, d in enumerate(decks, 1):  # (tags_of runs the rules on each card the first time: slow)
        for n in d["nonland"]:
            for t in tags_of(n):
                tag_cards[t].add(n)
        say("Tagging the decks' cards", "tagging", done / len(decks))

    say("Measuring each tag's share of every deck", "shares")
    tags = sorted(t for t, names in tag_cards.items() if len(names) >= min_tag_cards)
    index = {t: i for i, t in enumerate(tags)}
    x = np.zeros((len(decks), len(tags)))
    co = np.zeros((len(decks), len(tags), len(tags)), dtype=np.float32)  # share of cards with both tags
    totals = np.zeros(len(decks))
    for r, d in enumerate(decks):
        totals[r] = total = sum(d["nonland"].values())
        for n, q in d["nonland"].items():
            idx = [index[t] for t in tags_of(n) if t in index]
            x[r, idx] += q
            if idx:
                co[r][np.ix_(idx, idx)] += q
        x[r] /= total
        co[r] /= total
    copies = near_copy_groups(decks)
    w = np.array([(my_weight if d["type"] == "Your deck" else 1.0) / copies[r] for r, d in enumerate(decks)])

    say("Finding two-way links", "two-way")
    raw_corr = weighted_corr(x, w)
    if control:
        fitted = x - residuals(x, controls(decks, oracle), w)
        corr = weighted_corr(x - fitted, w)
        expected = fitted
    else:
        corr = raw_corr
        expected = np.tile(w @ x / w.sum(), (len(decks), 1))
    sure = resampled_low(x - fitted if control else x, w,
                         tick=ticker("How sure: two-way links", "two-way", RESAMPLES))
    oneway, support, heavy_n, extra = one_way(x, co, totals, expected, w)
    times_low, extra_low = one_way_low(x, co, totals, expected, w,
                                       tick=ticker("How sure: one-way links", "one-way", RESAMPLES))

    say("Putting the links together", "links", 0.5)
    featured = x >= np.maximum(np.quantile(x, 0.75, axis=0), 1e-9)
    p = featured.mean(axis=0)
    both = (featured.T.astype(float) @ featured.astype(float)) / len(decks)
    lift = both / np.maximum(np.outer(p, p), 1e-12)
    # same-card overlap: two tags that are mostly on the SAME cards (mill +
    # self-mill) correlate because of card design, not deck building
    overlap = np.zeros_like(corr)
    for i, a in enumerate(tags):
        for j, b in enumerate(tags):
            if i < j:
                inter = len(tag_cards[a] & tag_cards[b])
                overlap[i, j] = overlap[j, i] = inter / max(1, min(len(tag_cards[a]), len(tag_cards[b])))
    from models import card_tags
    above = {tag: {p.lower() for p in card_tags.with_parents(tag)} - {tag} for tag in tags}
    family = np.zeros(corr.shape, dtype=bool)
    for i, a in enumerate(tags):
        for j, b in enumerate(tags):
            family[i, j] = a in above[b] or b in above[a]
    pairs = []
    for i in range(len(tags)):
        for j in range(i + 1, len(tags)):
            pairs.append({"a": tags[i], "b": tags[j], "corr": corr[i, j], "sure": sure[i, j],
                          "raw_corr": raw_corr[i, j], "family": bool(family[i, j]), "lift": lift[i, j],
                          "both_featured": int(round(both[i, j] * len(decks))),
                          "same_card_overlap": overlap[i, j]})
    pairs.sort(key=lambda r: r["corr"], reverse=True)
    fold_into_specific(pairs, tags, above)
    pairs.sort(key=lambda r: r["sure"], reverse=True)

    result = Analysis(decks=decks, tags=tags, tags_of=tags_of, x=x, tag_cards=tag_cards, copies=copies,
                      corr=corr, raw_corr=raw_corr, overlap=overlap, family=family, above=above, pairs=pairs,
                      oneway=oneway, support=support, heavy_n=heavy_n, extra=extra, times_low=times_low,
                      extra_low=extra_low, rules=rules, skipped=skipped, unknown=unknown, my_weight=my_weight)
    result.combined = combined_links(result)
    say("Putting the links together", "links", 1.0)
    return result


def combined_links(a: Analysis) -> list[dict]:
    """One row per linked pair, strongest first:
    - strength 0–100: its best evidence — a two-way link's "sure", or a
      one-way link's multiple or extra cards at their low end over the
      resamplings (how strong at least) — each ranked among the links
      that qualify on that measure (so 100 = the best link of its kind);
      halved when the link rests on one card (⚠);
    - type: "mutual" (a two-way link, neither side leaning much more),
      "A needs B" (only one way, or one way much stronger, with no real
      two-way link), or "mutual, A leans on B" (both);
    - evidence / note: what the strength comes from, and the ⚠."""
    tags, kept = a.tags, a.kept
    oneway, extra, times_low, extra_low = a.oneway, a.extra, a.times_low, a.extra_low
    index = {tag: k for k, tag in enumerate(tags)}
    two = {frozenset((index[r["a"]], index[r["b"]])): r["sure"] for r in a.clean if r["sure"] >= 0.05}
    two_rank = _rank(np.array(list(two.values())))
    times_rank = _rank(np.array([times_low[k] for k in kept]))
    extra_rank = _rank(np.array([extra_low[k] for k in kept]))

    def one_way_strength(i, j):
        if (i, j) not in kept:
            return 0.0, ""
        by_times, by_extra = times_rank(times_low[i, j]), extra_rank(extra_low[i, j])
        how = (f"×{oneway[i, j]:.1f} (at least ×{times_low[i, j]:.1f})" if by_times >= by_extra
               else f"{extra[i, j] * 100:+.0f} pts (at least {extra_low[i, j] * 100:+.0f})")
        return max(by_times, by_extra), f"{tags[i]} → {tags[j]} {how}"

    rows = []
    for key in set(two) | {frozenset(k) for k in kept}:
        i, j = sorted(key)
        ij, ji = one_way_strength(i, j), one_way_strength(j, i)
        found = [s for s in (ij, ji) if s[1]]
        sure = two.get(key)
        if sure is not None:
            found.append((two_rank(sure), f"two-way, sure {sure:.2f}"))
        found.sort(reverse=True)
        # which way it leans: one direction clearly stronger than the other
        lean = None
        if abs(ij[0] - ji[0]) >= 25:
            lean = (i, j) if ij[0] > ji[0] else (j, i)
        real_two_way = sure is not None and sure >= 0.1
        if lean is None:
            kind, ta, tb = "mutual", tags[i], tags[j]
        else:
            ta, tb = tags[lean[0]], tags[lean[1]]
            kind = "mutual, A leans on B" if real_two_way else "A needs B"
        why = a.behind(ta, tb)
        strength = found[0][0] * (0.5 if why["flag"] else 1.0)
        rows.append({"a": ta, "b": tb, "strength": strength, "type": kind,
                     "evidence": "; ".join(text for _, text in found),
                     "note": f"⚠ {why['flag']}" if why["flag"] else ""})
    rows.sort(key=lambda r: -r["strength"])
    return rows
