"""Apple Health ``export.xml`` (Health app → profile → Export All Health Data).

The file can be several gigabytes, so it is streamed. Two things are read:

* ``<Record type="HKQuantityTypeIdentifierStepCount" sourceName="…" startDate="2026-01-01
  08:00:00 -0500" value="123"/>``: step counts. Kept per source in 15-minute slots, because an
  iPhone and an Apple Watch both record the same steps and adding them would double count.
* ``<Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30.5"
  durationUnit="min" totalDistance="5" totalDistanceUnit="km" totalEnergyBurned="300"
  totalEnergyBurnedUnit="kcal" startDate=… endDate=…>``. Newer exports move distance and energy
  into ``<WorkoutStatistics type=… sum=… unit=…/>`` children; both are read.

The file carries an internal DTD and no entities; it is parsed with defusedxml so that a
hostile file cannot expand entities.
"""

from __future__ import annotations

import re
from typing import IO, Optional

from defusedxml.ElementTree import iterparse

from ..model import Event
from ..timeutil import parse_timestamp

SLOT = 15 * 60

_DIST = {"km": 1.0, "m": 0.001, "mi": 1.609344, "yd": 0.0009144, "ft": 0.0003048}
_ENERGY = {"kcal": 1.0, "Cal": 1.0, "cal": 0.001, "kJ": 1 / 4.184, "J": 1 / 4184}


def workout_name(activity_type: str) -> str:
    """``HKWorkoutActivityTypeTraditionalStrengthTraining`` -> ``Traditional Strength Training``."""
    name = activity_type.replace("HKWorkoutActivityType", "")
    name = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return name.strip() or "Workout"


def _float(v: Optional[str]) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


class Counters:
    def __init__(self) -> None:
        self.step_records = 0
        self.bad = 0
        self.sources: set[str] = set()


def parse(fh: IO[bytes], source: str, steps: dict, counters: Counters) -> list[Event]:
    out: list[Event] = []
    depth = 0
    root = None
    for event, elem in iterparse(fh, events=("start", "end")):
        if event == "start":
            depth += 1
            if root is None:
                root = elem
            continue
        depth -= 1
        if depth != 1:
            continue  # only top-level children of <HealthData>; their own children stay attached
        tag = elem.tag
        if tag == "Record" and elem.get("type") == "HKQuantityTypeIdentifierStepCount":
            try:
                start = parse_timestamp(elem.get("startDate", ""))
                value = float(elem.get("value", ""))
            except ValueError:
                counters.bad += 1
            else:
                src = elem.get("sourceName") or "unknown"
                counters.sources.add(src)
                slot = int(start.timestamp()) // SLOT * SLOT
                steps[(src, slot)] = steps.get((src, slot), 0.0) + value
                counters.step_records += 1
        elif tag == "Workout":
            ev = _workout(elem, source)
            if ev is None:
                counters.bad += 1
            else:
                out.append(ev)
        if root is not None:
            root.clear()  # drop what has been read; keeps memory flat on huge exports
    return out


def _workout(elem, source: str) -> Optional[Event]:
    try:
        start = parse_timestamp(elem.get("startDate", ""))
        end = parse_timestamp(elem.get("endDate", ""))
    except ValueError:
        return None
    seconds = None
    dur = _float(elem.get("duration"))
    unit = elem.get("durationUnit", "min")
    if dur is not None:
        seconds = dur * {"min": 60, "s": 1, "sec": 1, "hr": 3600, "h": 3600}.get(unit, 60)
    if seconds is None or seconds <= 0:
        seconds = max((end - start).total_seconds(), 0)
    dist = _float(elem.get("totalDistance"))
    dist_km = dist * _DIST[elem.get("totalDistanceUnit", "km")] if dist is not None and elem.get("totalDistanceUnit", "km") in _DIST else None
    energy = _float(elem.get("totalEnergyBurned"))
    e_unit = elem.get("totalEnergyBurnedUnit", "kcal")
    kcal = energy * _ENERGY[e_unit] if energy is not None and e_unit in _ENERGY else None
    for child in elem:
        if child.tag != "WorkoutStatistics":
            continue
        typ = child.get("type", "")
        total = _float(child.get("sum"))
        if total is None:
            continue
        if typ.startswith("HKQuantityTypeIdentifierDistance") and dist_km is None:
            u = child.get("unit", "km")
            if u in _DIST:
                dist_km = total * _DIST[u]
        elif typ == "HKQuantityTypeIdentifierActiveEnergyBurned" and kcal is None:
            u = child.get("unit", "kcal")
            if u in _ENERGY:
                kcal = total * _ENERGY[u]
    if dist_km is not None and dist_km <= 0:
        dist_km = None
    if kcal is not None and kcal <= 0:
        kcal = None
    return Event("apple_health", "workout", start, seconds,
                 workout_name(elem.get("workoutActivityType", "")), elem.get("sourceName"),
                 distance_km=dist_km, energy_kcal=kcal, source_file=source)


def sniff(head: bytes) -> bool:
    return b"<HealthData" in head
