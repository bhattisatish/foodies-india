"""Channels indexed by this project. Each keeps its data in data/<slug>/."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CHANNELS = {
    "foodloverstv": {
        "id": "UC-Lq6oBPTgTXT_K-ylWL6hg",
        "handle": "@FoodLoversTV",
        "name": "Food Lovers TV",
        "host": "Kripal Amanna",
        "site_country": None,  # publish everything
    },
    "markwiens": {
        "id": "UCyEd6QBSgat5kkC6svyjudA",
        "handle": "@MarkWiens",
        "name": "Mark Wiens",
        "host": "Mark Wiens",
        "site_country": "India",  # data kept for all countries, page shows India only
    },
    "dailymax": {
        "id": "UCS0tiaCChXRF_XpU5TmlWSQ",
        "handle": "@dailymax24",
        "name": "Daily Max",
        "host": "Max",
        "site_country": "India",
    },
    "chrislewis": {
        "id": "UCoqGJPtvsPpALlhtqB1lcHA",
        "handle": "@chrismixxlewis",
        "name": "Chris Lewis",
        "host": "Chris Lewis",
        "site_country": "India",
    },
}


def data_dir(slug: str) -> Path:
    return ROOT / "data" / slug


def add_channel_arg(ap) -> None:
    ap.add_argument("--channel", default="foodloverstv", choices=sorted(CHANNELS))
