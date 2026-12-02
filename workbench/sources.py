"""NYC Open Data columns, date filters, and record links."""

import re
from dataclasses import dataclass
from urllib.parse import urlencode

BASE = "https://data.cityofnewyork.us"
COMPLAINT_FIELDS = (
    "unique_key", "created_date", "complaint_type", "descriptor", "borough", "location_type",
    "incident_address", "street_name", "cross_street_1", "cross_street_2",
    "intersection_street_1", "intersection_street_2", "status", "resolution_description",
    "resolution_action_updated_date", "closed_date", "latitude", "longitude",
)
PERSON_TOTALS = ("number_of_persons_injured", "number_of_persons_killed")
SEVERITY_FIELDS = (
    *PERSON_TOTALS, "number_of_pedestrians_injured", "number_of_pedestrians_killed",
    "number_of_cyclist_injured", "number_of_cyclist_killed", "number_of_motorist_injured",
    "number_of_motorist_killed",
)
COLLISION_FIELDS = (
    "collision_id", "crash_date", "crash_time", "borough", "on_street_name", "cross_street_name",
    "off_street_name", *SEVERITY_FIELDS, "latitude", "longitude",
)


@dataclass(frozen=True)
class Source:
    dataset: str
    title: str
    kind: str
    fields: tuple
    id_column: str
    date_column: str

    @property
    def portal(self):
        return f"{BASE}/d/{self.dataset}"

    @property
    def resource(self):
        return f"{BASE}/resource/{self.dataset}.json"


SOURCES = (
    Source("76ig-c548", "NYC 311 Service Requests, 2010–2019", "complaint",
           COMPLAINT_FIELDS, "unique_key", "created_date"),
    Source("erm2-nwe9", "NYC 311 Service Requests, 2020–present", "complaint",
           COMPLAINT_FIELDS, "unique_key", "created_date"),
    Source("h9gi-nx95", "NYPD Motor Vehicle Collisions — Crashes", "collision",
           COLLISION_FIELDS, "collision_id", "crash_date"),
)
BY_DATASET = {source.dataset: source for source in SOURCES}
SAFE_ID = re.compile(r"[a-zA-Z0-9_-]{1,100}")


def source_link(dataset, identifier):
    source = BY_DATASET[dataset]
    if not SAFE_ID.fullmatch(identifier):
        raise ValueError("Invalid source ID")
    query = urlencode({"$where": f"{source.id_column}='{identifier}'", "$limit": 1})
    return f"{source.resource}?{query}"


def where_clause(source, start, end):
    scope = "borough='MANHATTAN'"
    if source.kind == "complaint":
        scope += " AND complaint_type='Traffic Signal Condition'"
    return (f"{scope} AND {source.date_column}>='{start}T00:00:00'"
            f" AND {source.date_column}<'{end}T00:00:00'")
