"""The family's `crawl` task: one queue item = one (report, year, state) call of the UDISE+ archive dashboard API, all districts of the state.

Per item: POST getTabularData, keep the answer raw (gzip) in the family's bucket through the hub, and store one record with the rows.
An answer with no data (one row of only nulls, or an empty list) is a result too: the record says n_rows 0 and the item is done.
Try one call without the hub:
    python crawl.py --local 96 16 27          (report id, year id, state code)
The pool worker sets SCRAPE_POOL_PROJECT, SCRAPE_JOB_INDEX / SCRAPE_TOTAL_JOBS, SCRAPE_MAX_HOURS and API.
"""
import datetime
import gzip
import hashlib
import json
import os
import sys
import time

import requests
from scrape_hub_client import HubClient, LocalHub, stop_flag, timed_post

from family import HEADERS, API as DEFAULT_API, tabular_body

PROJECT = os.environ.get("SCRAPE_POOL_PROJECT", "")
API = os.environ.get("API", DEFAULT_API)
DEADLINE = time.time() + float(os.environ.get("SCRAPE_MAX_HOURS", "1")) * 3600 - 120


def fetch(hub, session, payload):
    r = timed_post(hub, session, f"{API}/getTabularData", data=json.dumps(tabular_body(payload["map_id"], payload["year_id"], payload["state"])),
                   timeout=180, headers=HEADERS)
    if r is None or r.status_code != 200:
        return None
    return r.content


def real_rows(answer):
    """Rows that carry a value: the dashboard answers 'no data' with one row of only nulls."""
    rows = answer.get("rowValue") or []
    return [r for r in rows if any(v is not None for v in r.values())]


def result(item, body):
    """(record_id, data, upload files), or None when the answer is not usable."""
    try:
        answer = json.loads(body)
    except ValueError:
        return None
    if not isinstance(answer, dict):
        return None
    if answer.get("rowValue") is None and answer.get("columnName") is None and not answer.get("errorMessage"):
        # the other "no data" answer (about 210 bytes, every field null): the report has nothing for this year and state
        answer = {"rowValue": [], "columnName": []}
    if not isinstance(answer.get("rowValue"), list) or not isinstance(answer.get("columnName"), list):
        return None
    pl = item["payload"]
    rows = real_rows(answer)
    path = f"raw/{pl['report_code']}/{pl['year']}/{pl['state']}.json.gz"
    data = {"map_id": pl["map_id"], "report_code": pl["report_code"], "report_name": pl["report_name"], "year_id": pl["year_id"],
            "year": pl["year"], "state": pl["state"], "state_name": pl["state_name"],
            "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "columns": answer["columnName"], "n_rows": len(rows), "rows": rows,
            "raw_sha256": hashlib.sha256(body).hexdigest(), "raw_path": path}
    return item["key"], data, [(path, gzip.compress(body), "application/gzip")]


def local(argv):
    hub = LocalHub()
    pl = {"map_id": int(argv[0]), "report_code": f"R{argv[0]}", "report_name": "local", "year_id": argv[1], "year": argv[1],
          "state": argv[2], "state_name": argv[2]}
    body = fetch(hub, requests.Session(), pl)
    res = result({"key": "local", "payload": pl}, body) if body else None
    if res:
        d = res[1]
        print(json.dumps({k: d[k] for k in ("report_code", "year", "state", "n_rows")}), "columns", len(d["columns"]))
        print(json.dumps(d["rows"][:2], ensure_ascii=False)[:600])
    print("counters", hub.counts, "ok" if res else "NOT USABLE", file=sys.stderr)


def main():
    hub = HubClient(PROJECT, job_index=int(os.environ.get("SCRAPE_JOB_INDEX", "0")), total_jobs=int(os.environ.get("SCRAPE_TOTAL_JOBS", "1")))
    stop = stop_flag()
    session = requests.Session()
    try:
        while time.time() < DEADLINE and not stop.is_set():
            if hub.settings.get("paused"):
                time.sleep(30)
                continue
            items = hub.claim(1, steal=True, retry_failed=True)
            if not items:
                break
            item = items[0]
            body = fetch(hub, session, item["payload"])
            res = result(item, body) if body else None
            if res is None:
                hub.failure("answer", item["key"], "no usable answer", what=item["payload"]["report_code"])
                hub.complete([item["key"]], "failed", error="no usable answer")
                continue
            rid, data, files = res
            try:
                hub.upload_many(files)
            except RuntimeError as e:      # bucket throttling (HTTP 503): fail this item only, the hub retries it
                hub.failure("upload", item["key"], str(e)[:150])
                hub.complete([item["key"]], "failed", error="upload failed")
                time.sleep(5)
                continue
            hub.record(rid, data)
            hub.complete([item["key"]], "done", fetched=1)
            time.sleep(max(2.0, hub.settings.get("delay_ms", 0) / 1000))
        hub.close("failed", "stopped by signal") if stop.is_set() else hub.close()
    except BaseException as e:
        hub.close("failed", f"{type(e).__name__}: {e}"[:200])
        raise


if __name__ == "__main__":
    if sys.argv[1:2] == ["--local"]:
        local(sys.argv[2:])
    else:
        main()
