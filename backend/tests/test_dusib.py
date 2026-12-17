import json

import pytest

from scripts.import_dusib import normalize

HTML = """
<span>Report Last Updated on Thu, 17 Dec, 2026 at 01:15:00 pm</span>
<table><tr><td>S.No.</td><td>NS Code</td><td>Location</td><td>Capacity</td>
<td colspan="2">16/12/2026</td></tr>
<tr><td>Day</td><td>Night</td></tr>
<tr><td>1</td><td>001</td><td><a>Test site</a>
<div><table><tr><td>Confidential</td></tr></table></div></td>
<td>30</td><td>NA</td><td><span title="Reported by Confidential
On 17/12/2026 At 10:15:00 am">32</span></td></tr></table>"""


def test_import_preserves_missing_and_over_capacity_without_personal_data():
    result = normalize(HTML)
    assert "Confidential" not in json.dumps(result)
    assert result["report_updated_at"] == "2026-12-17T07:45:00+00:00"
    (row,) = result["shelters"]
    assert row["ns_code"] == "001" and row["data_source"] == "DUSIB"
    assert row["total_capacity"] == 30 and row["location"] == "Test site"
    (observation,) = row["observations"]
    assert observation["day"]["occupancy"] is None
    assert observation["night"] == {"occupancy": 32, "reported_at": "2026-12-17T04:45:00+00:00"}


@pytest.mark.parametrize("html", ["", HTML.replace("Day", "Unknown"), HTML.replace("NA", "bad")])
def test_rejects_schema_drift(html):
    with pytest.raises(ValueError):
        normalize(html)
