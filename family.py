"""udise-archive family: the open JSON API behind https://dashboard.udiseplus.gov.in/udiseplus-archive/ (old DISE / UDISE reports).

API base https://dashboard.udiseplus.gov.in/BackEnd-master/api/report. All calls are POST with a text/plain JSON body; no login, token or captcha.
  getUserReport body "5532"                      -> the reports (86): id, report_code (R96), report_name; all have a district level
  getReportYearByMapId {"mapId": id}             -> the years of one report: yearId 13..22 = 2012-13 .. 2021-22
  getMasterData GET_STATE (year)                 -> the states of one year, with udise_state_code
  getTabularData {"mapId", "dependencyValue": '{"year":"16","state":"27","dist":"all","block":"none"}', ...}  -> every district of one state
One project `udise-archive`; one queue item = (report id, year id, state code) = one call. The setup lists reports, years and states
live (it needs the network) and seeds every combination; SEED_LIMIT=N seeds only N items (for a test).
Years 2005-06 to 2011-12 are not served (empty answers); the dashboard has them only from 2012-13.
"""
import json
import os
import time
from pathlib import Path

import requests

FAMILY = json.loads((Path(__file__).parent / "scrape.json").read_text())["family"]
API = "https://dashboard.udiseplus.gov.in/BackEnd-master/api/report"
UA = "s1d-labs scraper (https://github.com/s1d-labs)"
HEADERS = {"Content-Type": "text/plain", "User-Agent": UA}
FIRST_YEAR_ID = 13


def post(session, endpoint, body, timeout=120):
    r = session.post(f"{API}/{endpoint}", data=body if isinstance(body, str) else json.dumps(body), headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r


def tabular_body(map_id, year_id, state):
    return {"mapId": int(map_id), "dependencyValue": json.dumps({"year": str(year_id), "state": str(state), "dist": "all", "block": "none"}),
            "isDependency": "Y", "paramName": "", "paramValue": "", "schemaName": "", "reportType": "T"}


def item_key(map_id, year_id, state):
    return f"m{map_id}|y{year_id}|s{state}"


def make_item(report, year_id, state):
    return {"key": item_key(report["id"], year_id, state["code"]),
            "payload": {"map_id": report["id"], "report_code": report["report_code"], "report_name": report["report_name"].strip(),
                        "year_id": str(year_id), "year": year_label(year_id), "state": state["code"], "state_name": state["name"], "expected": 1}}


def year_label(year_id):
    y = 2000 + int(year_id) - 1       # yearId 13 = 2012-13
    return f"{y}-{str(y + 1)[2:]}"


def list_items(session=None, limit=None):
    """Every (report, year, state): [{"key", "payload"}]. Needs the network."""
    s = session or requests.Session()
    reports = post(s, "getUserReport", "5532").json()
    reports = [r for r in reports if r.get("districtreport") == "Y"]
    years_of = {}
    for r in reports:
        ys = post(s, "getReportYearByMapId", {"mapId": r["id"]}).json()
        time.sleep(0.5)
        years_of[r["id"]] = sorted({int(y["yearId"]) for y in ys if y.get("yearId") not in (None, "") and int(y["yearId"]) >= FIRST_YEAR_ID})
    states_of = {}
    for y in sorted({y for v in years_of.values() for y in v}):
        d = post(s, "getMasterData", {"extensionCall": "GET_STATE", "condition": f" where year_id='{y}' order by state_name"}).json()
        states_of[y] = [{"code": x["udise_state_code"], "name": x["state_name"]} for x in d["rowValue"]]
    items = [make_item(r, y, st) for r in reports for y in years_of[r["id"]] for st in states_of[y]]
    return items[:limit] if limit else items


LIMIT = int(os.environ["SEED_LIMIT"]) if os.environ.get("SEED_LIMIT") else None


def projects():
    """The family's projects; lists the items live (network), so only the setup calls it."""
    return [{
        "name": FAMILY, "title": "UDISE+ archive: DISE/UDISE school statistics by district, 2012-13 to 2021-22",
        "task": "crawl", "target": "dashboard.udiseplus.gov.in", "env": {"API": API}, "probe": f"{FAMILY}:api",
        "unit_label": "report-year-state call", "record_label": "report-year-state answer (all districts)",
        "items": list_items(limit=LIMIT),
    }]


PROBES = [{"name": f"{FAMILY}:api", "url": "https://dashboard.udiseplus.gov.in/udiseplus-archive/", "expect": "UDISE"}]
