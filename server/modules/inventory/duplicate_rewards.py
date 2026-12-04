"""Depot Convert (duplicate appearance -> shards) — facade over modules.catalog."""

from __future__ import annotations

from modules import catalog


def convert_entry(pid, owned_count):
    return catalog.convert_entry(pid, owned_count)


def build_classified_convert_catalog(counts, classify=None):
    if classify is None:
        classify = catalog.CONVERT_APPEARANCE_CLASSIFY
    return catalog.build_classified_convert_catalog(counts, classify)


def plan_item_convert(convert_id, times, counts, used_times):
    return catalog.plan_item_convert(convert_id, times, counts, used_times)
