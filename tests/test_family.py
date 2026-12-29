import gzip
import json
from pathlib import Path

import crawl
import family

PAGES = Path(__file__).parent / "pages"


def load(name):
    return gzip.open(PAGES / f"{name}.json.gz").read()


def item(code="R96", year="16", state="27"):
    return {"key": family.item_key(96, year, state),
            "payload": {"map_id": 96, "report_code": code, "report_name": "x", "year_id": year, "year": family.year_label(year), "state": state, "state_name": "MAHARASHTRA"}}


def test_enrolment_answer_keeps_all_districts_and_raw():
    key, d, files = crawl.result(item(), load("s96_16_27_all"))
    assert key == "m96|y16|s27"
    assert d["n_rows"] == 181 and "location_name" in d["columns"] and len(d["columns"]) == 59
    assert d["year"] == "2015-16" and d["raw_path"] == "raw/R96/2015-16/27.json.gz"
    assert json.loads(gzip.decompress(files[0][1])) == json.loads(load("s96_16_27_all"))


def test_ptr_answer_has_36_districts():
    _, d, _ = crawl.result(item("R114"), load("s114"))
    assert d["n_rows"] == 36 and d["columns"][-1] == "location_name"
    assert {r["location_name"] for r in d["rows"]} >= {"AHMADNAGAR", "AKOLA"}


def test_no_data_answer_is_usable_with_zero_rows():
    res = crawl.result(item(year="9"), load("n_all"))
    assert res and res[1]["n_rows"] == 0


def test_non_json_or_wrong_shape_is_not_usable():
    assert crawl.result(item(), b"<html>Request Rejected</html>") is None
    assert crawl.result(item(), b'{"rowValue": 1}') is None


def test_year_labels():
    assert family.year_label(13) == "2012-13" and family.year_label("22") == "2021-22" and family.year_label(16) == "2015-16"


def test_tabular_body_matches_the_dashboard_call():
    b = family.tabular_body(96, 16, "27")
    assert b["mapId"] == 96 and json.loads(b["dependencyValue"]) == {"year": "16", "state": "27", "dist": "all", "block": "none"}
    assert b["reportType"] == "T" and b["isDependency"] == "Y"


def test_make_item_key_and_payload():
    it = family.make_item({"id": 114, "report_code": "R114", "report_name": "Pupil-teacher ratio "}, 13, {"code": "09", "name": "Uttar Pradesh"})
    assert it["key"] == "m114|y13|s09" and it["payload"]["report_name"] == "Pupil-teacher ratio" and it["payload"]["year"] == "2012-13"


class FakeResp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    """Answers the four listing calls without the network."""
    def post(self, url, data=None, headers=None, timeout=None):
        ep = url.rsplit("/", 1)[1]
        if ep == "getUserReport":
            return FakeResp([{"id": 1, "report_code": "R1", "report_name": "A ", "districtreport": "Y"},
                             {"id": 2, "report_code": "R2", "report_name": "B", "districtreport": "N"}])
        if ep == "getReportYearByMapId":
            return FakeResp([{"yearId": "12"}, {"yearId": "13"}, {"yearId": None}, {"yearId": "14"}])
        if ep == "getMasterData":
            return FakeResp({"rowValue": [{"state_name": "Goa", "udise_state_code": "30"}, {"state_name": "Bihar", "udise_state_code": "10"}]})
        raise AssertionError(ep)


def test_list_items_skips_old_years_null_years_and_reports_without_district_level(monkeypatch):
    monkeypatch.setattr(family.time, "sleep", lambda s: None)
    items = family.list_items(FakeSession())
    assert [i["key"] for i in items] == ["m1|y13|s30", "m1|y13|s10", "m1|y14|s30", "m1|y14|s10"]
    assert family.list_items(FakeSession(), limit=1)[0]["key"] == "m1|y13|s30"


def test_all_null_answer_is_no_data_not_a_failure():
    res = crawl.result(item(year="17", state="12"), load("empty_null"))
    assert res and res[1]["n_rows"] == 0 and res[1]["columns"] == []
    assert crawl.result(item(), b'{"rowValue": null, "columnName": null, "errorMessage": "boom"}') is None
