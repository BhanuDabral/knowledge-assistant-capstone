"""The golden set is infrastructure: shape and coverage are pinned."""
from src.eval.golden import bucket_of


def test_twenty_entries_with_stable_unique_ids(golden):
    ids = [e.id for e in golden]
    assert ids == [f"g{i:03d}" for i in range(1, 21)]


def test_coverage_happy_harder_edge(golden):
    buckets = [bucket_of(e.notes) for e in golden]
    assert {b: buckets.count(b) for b in set(buckets)} == {"happy": 14, "harder": 4, "edge": 2}
    assert [e.id for e in golden if bucket_of(e.notes) == "edge"] == ["g019", "g020"]
