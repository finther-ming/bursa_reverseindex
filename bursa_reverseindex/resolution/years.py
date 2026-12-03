from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from statistics import median

BUCKET_SIZE = 1000


def calibrate(samples: Iterable[tuple[int, int]]) -> dict[int, int]:
    per_bucket = defaultdict(list)
    for ann_id, year in samples:
        per_bucket[ann_id // BUCKET_SIZE].append(year)
    blocks: list[tuple[float, int, list[int]]] = []
    for bucket in sorted(per_bucket):
        blocks.append((float(median(per_bucket[bucket])), len(per_bucket[bucket]), [bucket]))
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            later_value, later_weight, later_buckets = blocks.pop()
            value, weight, buckets = blocks.pop()
            merged_weight = weight + later_weight
            merged_value = (value * weight + later_value * later_weight) / merged_weight
            blocks.append((merged_value, merged_weight, buckets + later_buckets))
    return {bucket: round(value) for value, _, buckets in blocks for bucket in buckets}


class YearLookup:
    def __init__(self, calibration: dict[int, int]):
        self.buckets = sorted(calibration)
        self.years = [calibration[bucket] for bucket in self.buckets]

    def year(self, ann_id: int | None) -> int | None:
        if ann_id is None or not self.buckets:
            return None
        position = bisect_right(self.buckets, ann_id // BUCKET_SIZE) - 1
        return self.years[max(position, 0)]
