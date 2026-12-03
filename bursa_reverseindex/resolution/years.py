from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable
from statistics import median

BUCKET_SIZE = 1000


def calibrate(samples: Iterable[tuple[int, int]]) -> dict[int, int]:
    per_bucket = defaultdict(list)
    for ann_id, year in samples:
        per_bucket[ann_id // BUCKET_SIZE].append(year)
    return {bucket: round(median(years)) for bucket, years in per_bucket.items()}


class YearLookup:
    def __init__(self, calibration: dict[int, int]):
        self.buckets = sorted(calibration)
        self.by_bucket = dict(calibration)

    def year(self, ann_id: int | None) -> int | None:
        if ann_id is None or not self.buckets:
            return None
        bucket = ann_id // BUCKET_SIZE
        if bucket in self.by_bucket:
            return self.by_bucket[bucket]
        position = bisect_left(self.buckets, bucket)
        nearby = self.buckets[max(position - 1, 0) : position + 1]
        return self.by_bucket[min(nearby, key=lambda candidate: abs(candidate - bucket))]
