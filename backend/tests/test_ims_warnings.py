"""IMS warnings: JSON API parsing (structure as served by ims.gov.il/en/warnings on 30/11/2026) and RSS fallback."""
from datetime import datetime

from lambdas.get_ims_warnings import main as w

TZ = w.ISRAEL_TZ

META = {
    "ims_warning_type": {
        "3": {"name": "High Sea Swimming Danger"}, "5": {"name": "Flash Floods"},
        "13": {"name": "Turbulence"}, "11": {"name": "Thunderstorms"},
    },
    "regions": {"r-54": {"name": "Sea (North)"}, "r-55": {"name": "Sea (Center)"},
                "r-137": {"name": "Northern Arava"}, "r-134": {"name": "Southern Negev"},
                "r-103": {"name": "Gush Dan"}},
    "parent_regions": {"r-3": {"child_reglist": {"1": 103}}, "r-4": {"child_reglist": {"1": 134, "2": 137}}},
}


def _item(wid, type_id, sev, groups, regions, frm, to, en="", he=""):
    return {"wid": wid, "alert_id": "1" + wid, "severity_id": sev, "warning_type_id": type_id,
            "sent": "2026-11-30 09:34:00", "valid_from": frm, "valid_to": to,
            "full_en": en, "full_he": he, "groups": groups, "regions": regions}


def _payload():
    turb = _item("146111", "13", "3", ["17"], ["54", "55"], "2026-11-30 10:00:00", "2026-11-30 14:00:00",
                 " update: Yellow Warning of TURBULENCE in Sea - North and in Sea - Center on 30/11 from 10 until 14 LT. ",
                 " עדכון: אזהרה צהובה על חיתחות ")
    flood = _item("2", "5", "4", ["18"], ["134", "137"], "2026-11-30 12:00:00", "2026-11-30 20:00:00", "Orange Warning of flash floods")
    swim = _item("3", "3", "3", ["18", "36"], ["54"], "2026-12-01 06:00:00", "2026-12-01 18:00:00", "High sea")
    old = _item("4", "11", "3", ["18"], ["103"], "2026-11-30 00:00:00", "2026-11-30 06:00:00", "expired")
    return {"data": {"full_warnings_data": {
        "2026-11-30": {"r-54": {"146111": turb}, "r-55": {"146111": turb},
                       "r-134": {"2": flood}, "r-137": {"2": flood}, "r-103": {"4": old}},
        "2026-12-01": {"r-54": {"3": swim}},
    }}}


def test_api_parse_dedupes_filters_and_categorises():
    now = datetime(2026, 11, 30, 11, 0, tzinfo=TZ)
    out = w.parse_api_warnings(_payload(), META, now)
    ids = [x["id"] for x in out]
    assert ids == ["3", "2", "146111"]  # sea first, then general, aviation last; expired one dropped

    swim, flood, turb = out
    assert swim["category"] == "sea" and swim["upcoming"] and swim["zones"] == ["sea_north"]
    assert flood["severity"] == "orange" and flood["zones"] == ["south"] and flood["type"] == "Flash Floods"
    assert flood["region_names"] == ["Southern Negev", "Northern Arava"]
    assert turb["category"] == "aviation" and turb["severity"] == "yellow"
    assert turb["zones"] == ["sea_north", "sea_center"]
    assert turb["text_en"].startswith("Yellow Warning of TURBULENCE")  # 'update:' stripped
    assert turb["text_he"].startswith("אזהרה צהובה")
    assert turb["valid_until"] == "2026-11-30T14:00:00+02:00"
    assert turb["description"] == turb["text_en"] and turb["title_clean"] == "Turbulence"


def test_collect_falls_back_to_rss_when_api_fails(monkeypatch):
    rss = b"""<rss><channel><item><title>Orange Warning - High Sea Swimming Danger Updated on:29/11 09:41</title>
      <description>Orange warning: high sea on 30/11 from 10 until 22 LT</description>
      <pubDate>Sun, 30 Nov 2026 07:41:00 GMT</pubDate></item></channel></rss>"""

    class Resp:
        def __init__(self, content):
            self.content = content

    def fake_get(url, **kw):
        if url == w.WARNINGS_URL:
            raise ConnectionError("down")
        return Resp(rss if url == w.FEEDS["sea"] else b"<rss><channel/></rss>")

    monkeypatch.setattr(w, "_get", fake_get)
    w._last_good.clear()
    out = w.collect_warnings(datetime(2026, 11, 30, 12, 0, tzinfo=TZ))
    assert out["source"] == "IMS RSS Feed"
    assert out["feed_status"]["ims_api"].startswith("error")
    assert len(out["warnings"]) == 1
    assert out["warnings"][0]["valid_until"] == "2026-11-30T22:00:00+02:00"  # 'on DD/MM from HH until HH'

    # after 22:00 the same item is expired
    out = w.collect_warnings(datetime(2026, 11, 30, 23, 0, tzinfo=TZ))
    assert out["warnings"] == []


def test_validity_formats():
    pub = datetime(2026, 1, 1, tzinfo=TZ)
    s, e = w._parse_validity("from 01/01 20 until 02/01 00 LT", pub)
    assert (s.hour, e.day, e.hour) == (20, 2, 0)
    s, e = w._parse_validity("Yellow ... on 29/11 from 10 until 22 LT.", pub)
    assert (s.day, s.hour, e.hour) == (29, 10, 22)
