import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor


def process_pool(workers: int, initializer=None, initargs=()) -> ProcessPoolExecutor:
    method = "fork" if hasattr(os, "fork") else "spawn"
    return ProcessPoolExecutor(
        max_workers=max(1, workers),
        mp_context=multiprocessing.get_context(method),
        initializer=initializer,
        initargs=initargs,
    )
