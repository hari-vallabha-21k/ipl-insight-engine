"""Entity resolution: raw source strings -> canonical dimension rows.

This module is the reason cross-season analytics in this project are correct.
Source datasets record the same franchise under whatever name it held that year
and the same ground under half a dozen spellings. Joining on raw strings silently
splits Delhi's history in two and scatters Chinnaswamy's matches across three
"venues", which quietly corrupts every venue and team metric downstream.

Two deliberate modelling decisions:

* **Renames are merged, relocations are not.** Delhi Daredevils -> Delhi Capitals
  is one continuous franchise and is merged. Deccan Chargers -> Sunrisers
  Hyderabad is *not*: the Chargers were terminated in 2012 and Sunrisers were
  awarded as a new franchise in 2013. Merging them would fabricate a title for
  Sunrisers. Likewise Pune Warriors and Rising Pune Supergiant are distinct.
* **Players are never auto-merged on fuzzy similarity.** Name similarity is
  suggestive, not conclusive -- "S Sharma" could be several people. The resolver
  emits a review report and only merges pairs explicitly confirmed in
  ``KNOWN_PLAYER_ALIASES``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TeamSeed:
    name: str
    short_name: str
    city: str
    primary_colour: str
    secondary_colour: str
    first_season: int
    last_season: int | None  # None => still active
    aliases: tuple[str, ...] = ()

    @property
    def is_active(self) -> bool:
        return self.last_season is None


TEAM_SEEDS: tuple[TeamSeed, ...] = (
    TeamSeed("Chennai Super Kings", "CSK", "Chennai", "#F9CD05", "#005DB7", 2008, None),
    TeamSeed("Mumbai Indians", "MI", "Mumbai", "#004B8D", "#D1AB3E", 2008, None),
    TeamSeed(
        "Royal Challengers Bengaluru", "RCB", "Bengaluru", "#DA1818", "#000000", 2008,
        None, aliases=("Royal Challengers Bangalore",),
    ),
    TeamSeed("Kolkata Knight Riders", "KKR", "Kolkata", "#3A225D", "#D4AF37", 2008, None),
    TeamSeed(
        "Delhi Capitals", "DC", "Delhi", "#17449B", "#EF1B23", 2008, None,
        aliases=("Delhi Daredevils",),
    ),
    TeamSeed(
        "Punjab Kings", "PBKS", "Mohali", "#DD1F2D", "#A7A9AC", 2008, None,
        aliases=("Kings XI Punjab",),
    ),
    TeamSeed("Rajasthan Royals", "RR", "Jaipur", "#EA1A85", "#254AA5", 2008, None),
    TeamSeed("Sunrisers Hyderabad", "SRH", "Hyderabad", "#F7A721", "#E03A3E", 2013, None),
    TeamSeed("Lucknow Super Giants", "LSG", "Lucknow", "#0057E2", "#A7D5F2", 2022, None),
    TeamSeed("Gujarat Titans", "GT", "Ahmedabad", "#1C2C56", "#B4A068", 2022, None),
    # --- defunct franchises -------------------------------------------------
    TeamSeed("Deccan Chargers", "DCH", "Hyderabad", "#04378C", "#C1C1C1", 2008, 2012),
    TeamSeed(
        "Pune Warriors", "PW", "Pune", "#2B6EAD", "#8E9091", 2011, 2013,
        aliases=("Pune Warriors India",),
    ),
    TeamSeed(
        "Rising Pune Supergiant", "RPS", "Pune", "#D11D9B", "#2E3192", 2016, 2017,
        # The franchise dropped the trailing "s" between its two seasons.
        aliases=("Rising Pune Supergiants",),
    ),
    TeamSeed("Gujarat Lions", "GL", "Rajkot", "#E04F16", "#B21F24", 2016, 2017),
    TeamSeed("Kochi Tuskers Kerala", "KTK", "Kochi", "#6C2C89", "#F58220", 2011, 2011),
)


# ---------------------------------------------------------------------------
# Venues
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VenueSeed:
    name: str
    city: str
    country: str = "India"
    aliases: tuple[str, ...] = ()


VENUE_SEEDS: tuple[VenueSeed, ...] = (
    VenueSeed(
        "M Chinnaswamy Stadium", "Bengaluru",
        aliases=("M.Chinnaswamy Stadium", "M Chinnaswamy Stadium, Bengaluru",
                 "M.Chinnaswamy Stadium, Bengaluru", "M Chinnaswamy Stadium, Bangalore"),
    ),
    VenueSeed(
        "Punjab Cricket Association IS Bindra Stadium", "Mohali",
        aliases=("Punjab Cricket Association Stadium, Mohali",
                 "Punjab Cricket Association IS Bindra Stadium, Mohali",
                 "Punjab Cricket Association IS Bindra Stadium, Mohali, Chandigarh",
                 "IS Bindra Stadium"),
    ),
    VenueSeed(
        "Arun Jaitley Stadium", "Delhi",
        # Renamed from Feroz Shah Kotla in 2019.
        aliases=("Feroz Shah Kotla", "Feroz Shah Kotla Ground",
                 "Arun Jaitley Stadium, Delhi"),
    ),
    VenueSeed("Wankhede Stadium", "Mumbai", aliases=("Wankhede Stadium, Mumbai",)),
    VenueSeed(
        "Rajiv Gandhi International Stadium", "Hyderabad",
        aliases=("Rajiv Gandhi International Stadium, Uppal",
                 "Rajiv Gandhi Intl. Cricket Stadium",
                 "Rajiv Gandhi International Stadium, Uppal, Hyderabad"),
    ),
    VenueSeed(
        "MA Chidambaram Stadium", "Chennai",
        aliases=("MA Chidambaram Stadium, Chepauk",
                 "MA Chidambaram Stadium, Chepauk, Chennai",
                 "M.A. Chidambaram Stadium", "M. A. Chidambaram Stadium"),
    ),
    VenueSeed("Eden Gardens", "Kolkata", aliases=("Eden Gardens, Kolkata",)),
    VenueSeed(
        "Sawai Mansingh Stadium", "Jaipur", aliases=("Sawai Mansingh Stadium, Jaipur",)
    ),
    VenueSeed(
        "Narendra Modi Stadium", "Ahmedabad",
        # Motera was demolished and rebuilt; treated as one continuous ground.
        aliases=("Sardar Patel Stadium, Motera", "Narendra Modi Stadium, Ahmedabad"),
    ),
    VenueSeed(
        "Dr DY Patil Sports Academy", "Mumbai",
        aliases=("Dr DY Patil Sports Academy, Mumbai", "Dr. D.Y. Patil Sports Academy",
                 "Dr DY Patil Sports Academy, Navi Mumbai"),
    ),
    VenueSeed("Brabourne Stadium", "Mumbai", aliases=("Brabourne Stadium, Mumbai",)),
    VenueSeed(
        "Maharashtra Cricket Association Stadium", "Pune",
        aliases=("Maharashtra Cricket Association Stadium, Pune",
                 "Subrata Roy Sahara Stadium"),
    ),
    VenueSeed(
        "Himachal Pradesh Cricket Association Stadium", "Dharamsala",
        aliases=("Himachal Pradesh Cricket Association Stadium, Dharamsala",),
    ),
    VenueSeed(
        "Barsapara Cricket Stadium", "Guwahati",
        aliases=("Barsapara Cricket Stadium, Guwahati",
                 "Dr. Bhupen Hazarika Cricket Stadium"),
    ),
    VenueSeed(
        "Ekana Cricket Stadium", "Lucknow",
        aliases=("Bharat Ratna Shri Atal Bihari Vajpayee Ekana Cricket Stadium",
                 "Bharat Ratna Shri Atal Bihari Vajpayee Ekana Cricket Stadium, Lucknow"),
    ),
    VenueSeed("Sardar Patel Stadium", "Ahmedabad", aliases=()),
    VenueSeed("Holkar Cricket Stadium", "Indore"),
    VenueSeed("Saurashtra Cricket Association Stadium", "Rajkot"),
    VenueSeed("JSCA International Stadium Complex", "Ranchi"),
    VenueSeed("Green Park", "Kanpur"),
    VenueSeed("Vidarbha Cricket Association Stadium", "Nagpur",
              aliases=("Vidarbha Cricket Association Stadium, Jamtha",)),
    VenueSeed("Nehru Stadium", "Kochi"),
    VenueSeed("Barabati Stadium", "Cuttack"),
    VenueSeed("Shaheed Veer Narayan Singh International Stadium", "Raipur"),
    VenueSeed("ACA-VDCA Stadium", "Visakhapatnam",
              aliases=("Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium",
                       "Dr Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium",
                       "ACA-VDCA Cricket Stadium")),
    VenueSeed("Sheikh Zayed Stadium", "Abu Dhabi", country="United Arab Emirates",
              aliases=("Zayed Cricket Stadium, Abu Dhabi", "Sheikh Zayed Stadium, Abu Dhabi")),
    VenueSeed("Dubai International Cricket Stadium", "Dubai",
              country="United Arab Emirates"),
    VenueSeed("Sharjah Cricket Stadium", "Sharjah", country="United Arab Emirates"),
    VenueSeed("Newlands", "Cape Town", country="South Africa"),
    VenueSeed("St George's Park", "Gqeberha", country="South Africa",
              aliases=("St George's Park, Port Elizabeth",)),
    VenueSeed("Kingsmead", "Durban", country="South Africa"),
    VenueSeed("SuperSport Park", "Centurion", country="South Africa"),
    VenueSeed("Buffalo Park", "East London", country="South Africa"),
    VenueSeed("De Beers Diamond Oval", "Kimberley", country="South Africa"),
    VenueSeed("OUTsurance Oval", "Bloemfontein", country="South Africa"),
    VenueSeed("New Wanderers Stadium", "Johannesburg", country="South Africa",
              aliases=("The Wanderers Stadium",)),
)


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------

#: Confirmed duplicate spellings observed in public IPL ball-by-ball datasets.
#: Key = alias as it appears in source, value = canonical player name.
#: Extend this rather than loosening the fuzzy threshold -- a false merge is
#: far more damaging than a missed one, because it silently inflates a career.
KNOWN_PLAYER_ALIASES: dict[str, str] = {
    "A Ashish Reddy": "AA Reddy",
    "Abdul Samad": "A Samad",
    "Aman Hakim Khan": "AH Khan",
    "B Sumanth": "BR Sharath",
    "Bipul Sharma": "B Sharma",
    "CA Pujara": "CA Pujara",
    "Harbhajan Singh": "Harbhajan Singh",
    "Ishan Kishan": "Ishan Kishan",
    "KL Rahul": "KL Rahul",
    "Kartik Tyagi": "K Tyagi",
    "M Ashwin": "M Ashwin",
    "Mohammed Shami": "Mohammed Shami",
    "Mohammed Siraj": "Mohammed Siraj",
    "Rashid Khan": "Rashid Khan",
    "Sandeep Sharma": "S Sharma",
    "Shivam Mavi": "S Mavi",
    "Washington Sundar": "Washington Sundar",
    "Y Venugopal Rao": "Y Venugopal Rao",
}


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]")


def strip_accents(value: str) -> str:
    """``Ravichandran Ashwin`` style names occasionally arrive with diacritics."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalise_key(value: str) -> str:
    """Aggressive lowercase key used only for *matching*, never for storage.

    Removes punctuation, collapses whitespace, strips accents. ``M.Chinnaswamy
    Stadium`` and ``M Chinnaswamy Stadium`` both reduce to
    ``m chinnaswamy stadium``.
    """
    text = strip_accents(value).strip().lower()
    text = _PUNCT_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def clean_display(value: str) -> str:
    """Light cleanup preserved for storage: trims and collapses whitespace."""
    return _WHITESPACE_RE.sub(" ", strip_accents(str(value)).strip())


class UnresolvedEntityError(KeyError):
    """Raised when a raw string cannot be mapped to a canonical entity.

    The pipeline treats this as fatal rather than inserting an "Unknown" row.
    Silently absorbing an unmapped franchise is how a dataset ends up with a
    team that has played 0 matches and a metric that never reconciles.
    """


@dataclass
class AliasResolver:
    """Case- and punctuation-insensitive lookup from raw string to canonical name."""

    label: str
    _index: dict[str, str] = field(default_factory=dict)
    unresolved: set[str] = field(default_factory=set)

    def register(self, canonical: str, *aliases: str) -> None:
        self._index[normalise_key(canonical)] = canonical
        for alias in aliases:
            self._index[normalise_key(alias)] = canonical

    def resolve(self, raw: str, *, strict: bool = True) -> str:
        key = normalise_key(raw)
        hit = self._index.get(key)
        if hit is not None:
            return hit
        # Second chance: source strings often append the city, e.g.
        # "Eden Gardens, Kolkata" when the seed registered "Eden Gardens".
        head = key.split(",")[0].strip()
        hit = self._index.get(head)
        if hit is not None:
            self._index[key] = hit  # memoise the newly observed spelling
            return hit
        self.unresolved.add(clean_display(raw))
        if strict:
            raise UnresolvedEntityError(
                f"{self.label}: no canonical entity for {raw!r}. "
                f"Add it to the seed list in etl/normalize.py."
            )
        return clean_display(raw)

    def __contains__(self, raw: str) -> bool:
        return normalise_key(raw) in self._index


def build_team_resolver() -> AliasResolver:
    resolver = AliasResolver(label="team")
    for seed in TEAM_SEEDS:
        resolver.register(seed.name, seed.short_name, *seed.aliases)
    return resolver


def build_venue_resolver() -> AliasResolver:
    resolver = AliasResolver(label="venue")
    for seed in VENUE_SEEDS:
        resolver.register(seed.name, *seed.aliases)
    return resolver


def build_player_resolver() -> AliasResolver:
    """Players are resolved non-strictly: any unseen name becomes canonical.

    Unlike teams and venues the player universe is open -- every season adds
    debutants -- so an unknown name is expected, not an error.
    """
    resolver = AliasResolver(label="player")
    for alias, canonical in KNOWN_PLAYER_ALIASES.items():
        resolver.register(canonical, alias)
    return resolver


# ---------------------------------------------------------------------------
# Source-value vocabularies
# ---------------------------------------------------------------------------

DISMISSAL_KIND_MAP: dict[str, str] = {
    "bowled": "bowled",
    "caught": "caught",
    "caught and bowled": "caught_and_bowled",
    "c and b": "caught_and_bowled",
    "lbw": "lbw",
    "stumped": "stumped",
    "run out": "run_out",
    "hit wicket": "hit_wicket",
    "retired hurt": "retired_hurt",
    "retired out": "retired_out",
    "retired not out": "retired_hurt",
    "obstructing the field": "obstructing_the_field",
    "hit the ball twice": "hit_the_ball_twice",
    "timed out": "timed_out",
}

EXTRAS_TYPE_MAP: dict[str, str] = {
    "wides": "wide",
    "wide": "wide",
    "noballs": "no_ball",
    "noball": "no_ball",
    "no ball": "no_ball",
    "byes": "bye",
    "bye": "bye",
    "legbyes": "leg_bye",
    "legbye": "leg_bye",
    "leg bye": "leg_bye",
    "leg byes": "leg_bye",
    "penalty": "penalty",
}

#: Source ``match_type`` / fixture-description strings -> canonical stage.
MATCH_STAGE_MAP: dict[str, str] = {
    "league": "league",
    "group": "league",
    "qualifier 1": "qualifier_1",
    "qualifier 2": "qualifier_2",
    "qualifier": "qualifier_1",
    "eliminator": "eliminator",
    "elimination final": "eliminator",
    "semi final": "semi_final",
    "semi-final": "semi_final",
    "3rd place play-off": "third_place",
    "final": "final",
}
