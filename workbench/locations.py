"""Conservative grouping of source-reported intersection pairs."""

import hashlib
import math
import re
import unicodedata

DIRECTIONS = {"EAST": "E", "WEST": "W", "NORTH": "N", "SOUTH": "S"}
STREET_TYPES = {
    "STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "BOULEVARD": "BLVD",
    "PLACE": "PL", "DRIVE": "DR", "COURT": "CT", "LANE": "LN",
    "PARKWAY": "PKWY", "TERRACE": "TER", "CIRCLE": "CIR", "SQUARE": "SQ",
}
PLACEHOLDERS = {"", "UNKNOWN", "UNSPECIFIED", "NONE", "NA", "N A", "NO NAME"}


def street_key(value):
    if not value:
        return ""
    name = unicodedata.normalize("NFKC", value).upper()
    name = re.sub(r"[.,]", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    if name in PLACEHOLDERS:
        return ""
    # Normalize a numbered NYC street only. Named streets can contain directions
    # that are integral to the name, so they remain in their supplied position.
    match = re.fullmatch(
        r"(?:(EAST|WEST|NORTH|SOUTH|E|W|N|S) )?"
        r"(\d+)(?:ST|ND|RD|TH)? ([A-Z]+)"
        r"(?: (EAST|WEST|NORTH|SOUTH|E|W|N|S))?", name
    )
    if match:
        prefix, number, kind, suffix = match.groups()
        if not (prefix and suffix) and STREET_TYPES.get(kind, kind) in {"ST", "AVE"}:
            direction = DIRECTIONS.get(prefix or suffix, prefix or suffix)
            return " ".join(filter(None, (direction, str(int(number)), STREET_TYPES.get(kind, kind))))
    words = name.split()
    words[-1] = STREET_TYPES.get(words[-1], words[-1])
    return " ".join(words)


def reported_pair(record, kind):
    if kind == "complaint":
        first, second = (record.get("intersection_street_1"), record.get("intersection_street_2"))
    else:
        first, second = (record.get("on_street_name"), record.get("cross_street_name"))
    pair = tuple(sorted((street_key(first), street_key(second))))
    if all(pair) and pair[0] != pair[1]:
        # The label is the reported spelling in canonical pair order.
        label = " & ".join(str(name).strip() for name in sorted((first, second), key=street_key))
        return "matched", pair, label, ""
    if (kind == "complaint" and (first or second)) or (
        kind == "collision" and second
    ) or (first and second):
        return "ambiguous", (), "", "Incomplete, placeholder, or repeated intersection street."
    return "unmatched", (), "", "Source row has no explicit intersection pair."


def location_key(pair):
    return "mn-" + hashlib.sha256("\0".join(pair).encode()).hexdigest()[:24]


def coordinates(record):
    try:
        lat, lon = float(record["latitude"]), float(record["longitude"])
    except (KeyError, ValueError, TypeError):
        return None
    if 40.68 <= lat <= 40.89 and -74.05 <= lon <= -73.89:
        return lat, lon
    return None


def coordinate_conflicts(points, threshold=220):
    """Report a separation above threshold using a bounded local projection."""
    if len(points) < 2:
        return False
    scaled = [(round(lat * 111_200, 2), round(lon * 84_300, 2)) for lat, lon in points]
    # A small bounding box proves every separation is within the threshold.
    xs, ys = zip(*scaled)
    if math.hypot(max(xs) - min(xs), max(ys) - min(ys)) <= threshold:
        return False
    return any(
        math.hypot(x - other_x, y - other_y) > threshold
        for index, (x, y) in enumerate(scaled)
        for other_x, other_y in scaled[index + 1:]
    )
