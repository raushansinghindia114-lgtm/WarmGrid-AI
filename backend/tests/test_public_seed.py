import pytest

from backend.app.seed import EPOCH
from scripts.seed_public import populate


def test_import_only_missing_and_never_replace(store):
    table = store.table
    populate(table, EPOCH)
    original = table.scan()["Items"]
    assert len(original) == 105
    populate(table, EPOCH)
    assert table.scan()["Items"] == original
    changed = {**original[0], "payload": "different"}
    table.put_item(Item=changed)
    with pytest.raises(ValueError, match="differs"):
        populate(table, EPOCH)
    assert changed in table.scan()["Items"]
