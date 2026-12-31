from __future__ import annotations

import json
import os
from collections import Counter
from typing import Optional
from datetime import datetime as dt

from flask import Flask, render_template, jsonify
from flask.wrappers import Response

app = Flask(__name__)

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
RELEASES_PATH = os.path.join(DATA_DIR, "releases.txt")

Scrobble = dict[str, str]
AlbumEntry = dict[str, object]


def _album_key(scrobble: Scrobble) -> str:
    artist = scrobble.get("artist", "Unknown Artist")
    album = scrobble.get("album", "Unknown Album")
    return f"{artist} \u2014 {album}"


def _load_releases() -> dict[str, dict[str, int]]:
    """Load releases.txt, returning {artist: {album: year}}."""
    if not os.path.exists(RELEASES_PATH):
        return {}
    with open(RELEASES_PATH, encoding="utf-8") as f:
        return json.load(f)


def _build_alltime_counts() -> Counter[str]:
    """Build a Counter of all-time play counts keyed by 'Artist — Album'."""
    counts: Counter[str] = Counter()
    for year in sorted(os.listdir(DATA_DIR)) if os.path.isdir(DATA_DIR) else []:
        year_dir = os.path.join(DATA_DIR, year)
        if not os.path.isdir(year_dir):
            continue
        for filename in sorted(os.listdir(year_dir)):
            if not filename.endswith("-tracks.json"):
                continue
            path = os.path.join(year_dir, filename)
            with open(path, encoding="utf-8") as f:
                for s in json.load(f):
                    counts[_album_key(s)] += 1
    return counts


# Loaded once at startup
RELEASES: dict[str, dict[str, int]] = _load_releases()
ALLTIME_COUNTS: Counter[str] = _build_alltime_counts()


def get_available_months() -> list[tuple[int, int]]:
    """Return sorted list of (year, month) tuples that have data files."""
    months: list[tuple[int, int]] = []
    if not os.path.isdir(DATA_DIR):
        return months
    for year in sorted(os.listdir(DATA_DIR)):
        year_dir = os.path.join(DATA_DIR, year)
        if not os.path.isdir(year_dir):
            continue
        for filename in sorted(os.listdir(year_dir)):
            if filename.endswith("-tracks.json"):
                parts = filename.split("-")
                if len(parts) >= 2:
                    months.append((int(year), int(parts[1])))
    return months


def get_available_years() -> list[int]:
    """Return sorted list of years that have at least one data file."""
    if not os.path.isdir(DATA_DIR):
        return []
    return sorted(
        int(y) for y in os.listdir(DATA_DIR)
        if os.path.isdir(os.path.join(DATA_DIR, y)) and y.isdigit()
    )


def load_month_data(year: int, month: int) -> Optional[list[Scrobble]]:
    """Load and return scrobbles for a given year/month."""
    path = os.path.join(DATA_DIR, str(year), f"{year}-{month:02d}-tracks.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def load_this_month_data() -> Counter[str]:
    """Load and return scrobbles for today.
       Enhance me to get the current year and current month properly
    """

    this_year = dt.now().year
    this_month = dt.now().month 
    scrobbles = load_month_data(this_year, this_month)
    if scrobbles is None:
        return Counter()
    
    counts: Counter[str] = Counter()
    for s in scrobbles:
        counts[_album_key(s)] += 1
    return counts

def load_a_month_data(year: int, month: int) -> Counter[str]:
    """Load and return scrobbles for today.
       Enhance me to get the current year and current month properly
    """
    scrobbles = load_month_data(year, month)
    if scrobbles is None:
        return Counter()
    
    counts: Counter[str] = Counter()
    for s in scrobbles:
        counts[_album_key(s)] += 1
    return counts


def _split_label(label: str) -> tuple[str, str]:
    """Split 'Artist — Album' label into (artist, album)."""
    parts = label.split(" \u2014 ", 1)
    return (parts[0], parts[1]) if len(parts) == 2 else (label, "")


def _enrich(counts: Counter[str], this_month: Counter[str] = Counter()) -> list[AlbumEntry]:
    """Convert a play-count Counter into a sorted list of enriched album entries.
       Allows for optional this_month counts to identify rank changes."""
    
    entries: list[AlbumEntry] = []
    for label, count in counts.most_common():
        artist, album = _split_label(label)
        new_entry = {
            "label": label,
            "artist": artist,
            "album": album,
            "count": count,
            "has_releases": artist in RELEASES,
            "rank_change": 0,  # Will be filled in if this album is in this_month
        }
        if label in this_month:
            new_entry["rank_change"] = 1

        entries.append(new_entry)

    return entries


@app.route("/")
def index() -> Response | tuple[str, int]:
    available = get_available_months()
    if not available:
        return "No data found.", 404
    latest_year, latest_month = available[-1]
    return render_template(
        "index.html",
        available=available,
        available_years=get_available_years(),
        default_year=latest_year,
        default_month=latest_month,
    )


@app.route("/api/albums/<int:year>/<int:month>")
def api_albums(year: int, month: int) -> tuple[Response, int] | Response:
    scrobbles = load_month_data(year, month)
    if scrobbles is None:
        return jsonify({"error": "No data for this month"}), 404

    counts: Counter[str] = Counter()
    for s in scrobbles:
        counts[_album_key(s)] += 1

    return jsonify({"year": year, "month": month, "albums": _enrich(counts)})


@app.route("/api/albums/<int:year>")
def api_albums_year(year: int) -> tuple[Response, int] | Response:
    months = get_available_months()
    year_months = [m for y, m in months if y == year]
    if not year_months:
        return jsonify({"error": "No data for this year"}), 404

    counts: Counter[str] = Counter()
    for month in year_months:
        scrobbles = load_month_data(year, month)
        if scrobbles:
            for s in scrobbles:
                counts[_album_key(s)] += 1

    return jsonify({"year": year, "albums": _enrich(counts, load_this_month_data())})


def aggregate_albums(from_year: Optional[int] = None) -> list[AlbumEntry]:
    """Aggregate album play counts across all months, optionally filtering by from_year."""
    counts: Counter[str] = Counter()
    for year, month in get_available_months():
        if from_year is not None and year < from_year:
            continue
        scrobbles = load_month_data(year, month)
        if scrobbles:
            for s in scrobbles:
                counts[_album_key(s)] += 1

    return _enrich(counts, load_this_month_data())


def aggregate_artists(from_year: Optional[int] = None, only_year: Optional[int] = None) -> list[AlbumEntry]:
    """Aggregate total play counts per artist, optionally filtered by year range."""
    counts: Counter[str] = Counter()
    for year, month in get_available_months():
        if from_year is not None and year < from_year:
            continue
        if only_year is not None and year != only_year:
            continue
        scrobbles = load_month_data(year, month)
        if scrobbles:
            for s in scrobbles:
                artist = s.get("artist", "Unknown Artist")
                counts[artist] += 1

    return [
        {"label": artist, "artist": artist, "count": count, "has_releases": artist in RELEASES}
        for artist, count in counts.most_common()
    ]


def _rolling12_counts(year: int, month: int) -> Counter[str]:
    """Return a Counter of album play counts for the 12 months ending at year/month."""
    counts: Counter[str] = Counter()
    for i in range(12):
        m = month - i
        y = year
        while m < 1:
            m += 12
            y -= 1
        scrobbles = load_month_data(y, m)
        if scrobbles:
            for s in scrobbles:
                counts[_album_key(s)] += 1
    return counts


@app.route("/api/albums/rolling12/<int:year>/<int:month>")
def api_albums_rolling12(year: int, month: int, use_rank:  bool = False) -> Response:
    """Aggregate the 12 months ending at (and including) the given year/month.

       Optionally identifies changes using either:
    
    - their rank in the charts of the last 12 months compared with their
      rank in the charts from the previous 12 months
    Or:
    - If the number of listens in the current 12 months is greater than the
      number of listens in the previous 12 months.

    Currently the web page cannot select this.    
    """

    current = _rolling12_counts(year, month)

    #
    # print(f"Rolling 12 counts for {year}-{month:02d}: {len(current)} albums")
    # Previous window = rolling 12 ending one month before the current end
    prev_end_m = month - 1
    prev_end_y = year
    if prev_end_m < 1:
        prev_end_m = 12
        prev_end_y -= 1
    prev = _rolling12_counts(prev_end_y, prev_end_m)

    prev_ranks: dict[str, int] = {
        label: rank for rank, (label, _) in enumerate(prev.most_common(), 1)
    }

    this_month = load_this_month_data()
    new_month = load_a_month_data(year, month)

    albums: list[AlbumEntry] = []
    for rank, (label, count) in enumerate(current.most_common(), 1):
        artist, album = _split_label(label)

        if use_rank:
            # Old code, based on ranking position.  New code based on the number of listens.
            prev_rank = prev_ranks.get(label)
            rank_change: Optional[int] = (prev_rank - rank) if prev_rank is not None else None
        else:
            # rank_change = calculate_rank_change(current, prev, label, year, month)
            # rank_change = calculate_rank_change2(current, prev, this_month, label, year, month)
            rank_change = calculate_rank_change3(current[label], prev[label], this_month, new_month, label, year, month)

        albums.append({
            "label": label,
            "artist": artist,
            "album": album,
            "count": count,
            "has_releases": artist in RELEASES,
            "rank_change": rank_change,
        })

    return jsonify({"year": year, "month": month, "albums": albums})


def calculate_rank_change(current: Counter[str], prev: Counter[str], label: str, year: int, month: int) -> int:
        """
         For the rolling 12 month we determine the following rank_changes
         rank_change = 0 Count has not changed
         rank_change = 1 Count has increased
         rank-change = 2 Count has decreased
         rank_change = 3 there has been a net increase (not coded)
         rank_change = 4 there has been a net decrease

         The API between this and the display code is based on a single integer value.  This is not very clear 
         and maintainable.  It would be better to have a more structured data type that indicates the change 
         in a more clear way.  maybe this code could directly decide the formatting.
        """
        rank_change = 0
        if  current[label] > prev[label]:
            # Simple case of the count going up.  This could be a net up (more listens 
            # this month, than dropped off the twelth month ago), but currently we are
            # not distinguishing that.
            rank_change = 1

        elif current[label] < prev[label]:
            # The count has gone down.  note that this_month cannot be None, because the
            # rolling 12 month code is only called when there is data for the current month.  
            this_month = load_a_month_data(year, month)
            # this_month = load_this_month_data()
            if label not in this_month:
                # Simple case, the number of listens has gone down and it hasn't been listened 
                # to this month.  
                rank_change = 2
                # print(f"Decrease for {label}")
            else:
                # We have listened to it this month, but the count as still gone down. So this
                # is a net down.    
                rank_change = 4
        # rank_change: Optional[int] = (current[label] - prev[label]) if label in prev else 1
        return rank_change

def calculate_rank_change2(current: Counter[str], prev: Counter[str], this_month: Counter[str],  label: str, year: int, month: int) -> int:
        """
        Just for the rolling 12 month view, compared to the previous 12 months we rank as follows.

           rank_change = 0 Count has not changed
           rank_change = 1 Count has increased
           rank-change = 2 Count has decreased
           rank-change = 4 is still used to indicate that count has decreased if it has been played in the 
           current viewing month (so when viewing the last 12 months that end in July and it has been played
           in july but the count has till gone down then we identify that specifically).


        But then when compared with the actual current month we indicate whether that album has been played.
        in the current month.  We do this by adding 10 to the rank.
        """
        rank_change = 0
        if  current[label] > prev[label]:
            # Simple case of the count going up.  This could be a net up (more listens 
            # this month, than dropped off the twelth month ago), but currently we are
            # not distinguishing that.
            rank_change = 1

        elif current[label] < prev[label]:
            # The count has gone down.  note that this_month cannot be None, because the
            # rolling 12 month code is only called when there is data for the current month.  
            latest_month = load_a_month_data(year, month)
            # this_month = load_this_month_data()
            if label not in latest_month:
                # Simple case, the number of listens has gone down and it hasn't been listened 
                # to this month.  
                rank_change = 2
                # print(f"Decrease for {label}")
            else:
                # We have listened to it this month, but the count as still gone down. So this
                # is a net down.    
                rank_change = 4
        # rank_change: Optional[int] = (current[label] - prev[label]) if label in prev else 1

        # Determine if it has been played in the current month.            
        if label in this_month:
            rank_change += 10

        return rank_change

def calculate_rank_change3(current_count: int, previous_count: int, this_month: Counter[str], new_month: Counter[str], label: str, year: int, month: int) -> int:
        """
        Exactly like the second version, except that we are not passing in a counter for the current and previous months, but just the counts for this album.  This is a bit more efficient, as we don't have to look up the count in the counter again.

        Just for the rolling 12 month view, compared to the previous 12 months we rank as follows.

           rank_change = 0 Count has not changed
           rank_change = 1 Count has increased
           rank-change = 2 Count has decreased
           rank-change = 4 is still used to indicate that count has decreased if it has been played in the 
           current viewing month (so when viewing the last 12 months that end in July and it has been played
           in july but the count has till gone down then we identify that specifically).


        But then when compared with the actual current month we indicate whether that album has been played.
        in the current month.  We do this by adding 10 to the rank.
        """
        rank_change = 0
        if  current_count > previous_count:
            # Simple case of the count going up.  This could be a net up (more listens 
            # this month, than dropped off the twelth month ago), but currently we are
            # not distinguishing that.
            rank_change = 1

        elif current_count < previous_count:
            # The count has gone down.  note that this_month cannot be None, because the
            # rolling 12 month code is only called when there is data for the current month.  

            if label not in new_month:
                # Simple case, the number of listens has gone down and it hasn't been listened 
                # to this month.  
                rank_change = 2
            else:
                # We have listened to it this month, but the count as still gone down. So this
                # is a net down.    
                rank_change = 4

        # Determine if it has been played in the current month.            
        if label in this_month:
            rank_change += 10

        return rank_change


@app.route("/api/albums/all")
def api_albums_all() -> Response:
    return jsonify({"albums": aggregate_albums()})


@app.route("/api/albums/since/<int:from_year>")
def api_albums_since(from_year: int) -> Response:
    return jsonify({"from_year": from_year, "albums": aggregate_albums(from_year=from_year)})


@app.route("/api/artists/all")
def api_artists_all() -> Response:
    return jsonify({"artists": aggregate_artists()})


@app.route("/api/artists/since/<int:from_year>")
def api_artists_since(from_year: int) -> Response:
    return jsonify({"from_year": from_year, "artists": aggregate_artists(from_year=from_year)})


@app.route("/api/artists/<int:year>")
def api_artists_year(year: int) -> tuple[Response, int] | Response:
    artists = aggregate_artists(only_year=year)
    if not artists:
        return jsonify({"error": "No data for this year"}), 404
    return jsonify({"year": year, "artists": artists})


@app.route("/api/artist/<path:artist>")
def api_artist(artist: str) -> tuple[Response, int] | Response:
    """Return discography for an artist from releases.txt, sorted by year."""
    discography = RELEASES.get(artist)
    if discography is None:
        return jsonify({"error": "Artist not found"}), 404

    albums: list[dict[str, object]] = sorted(
        [
            {
                "album": album,
                "year": year,
                "plays": ALLTIME_COUNTS.get(f"{artist} \u2014 {album}", 0),
            }
            for album, year in discography.items()
        ],
        key=lambda x: (x["year"] == -1, x["year"]),  # unknowns last
    )
    return jsonify({"artist": artist, "albums": albums})


if __name__ == "__main__":
    app.run(debug=True)
