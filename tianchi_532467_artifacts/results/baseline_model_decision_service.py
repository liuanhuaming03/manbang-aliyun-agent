"""Rule-based first baseline for the truck-driver decision task.

The baseline deliberately avoids direct reads of server/data. It only uses the
SimulationApiPort methods exposed by the evaluation loop.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timedelta
from typing import Any

from simkit.ports import SimulationApiPort


_EPOCH = datetime(2026, 3, 1, 0, 0, 0)
_HORIZON_MINUTES = 30 * 24 * 60
_SPEED_KM_PER_HOUR = 60.0


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_km = 6371.0
    p1 = math.radians(lat1)
    l1 = math.radians(lng1)
    p2 = math.radians(lat2)
    l2 = math.radians(lng2)
    h = (
        math.sin((p2 - p1) * 0.5) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) * 0.5) ** 2
    )
    return 2.0 * radius_km * math.asin(math.sqrt(min(1.0, max(0.0, h))))


def _drive_minutes(distance_km: float) -> int:
    if distance_km <= 1e-6:
        return 0
    return max(1, math.ceil(distance_km / _SPEED_KM_PER_HOUR * 60.0))


def _parse_wall_minutes(text: str | None) -> int | None:
    if not text:
        return None
    try:
        return int((datetime.strptime(text, "%Y-%m-%d %H:%M:%S") - _EPOCH).total_seconds() // 60)
    except ValueError:
        return None


def _minute_of_day(sim_min: int) -> int:
    return int(sim_min) % 1440


def _wait_until_minute_of_day(now_min: int, target_mod: int) -> int:
    mod = _minute_of_day(now_min)
    delta = (target_mod - mod) % 1440
    return delta if delta > 0 else 1440


def _pref_texts(status: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for pref in status.get("preferences") or []:
        if isinstance(pref, dict):
            text = str(pref.get("content") or "").strip()
        else:
            text = str(pref or "").strip()
        if text:
            out.append(text)
    return out


def _quoted_categories(texts: list[str]) -> set[str]:
    banned: set[str] = set()
    for text in texts:
        if "不接货源品类" in text:
            banned.update(x.strip() for x in re.findall(r"「([^」]+)」", text) if x.strip())
    return banned


def _extract_first_number(text: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    return float(match.group(1)) if match else None


def _is_shenzhen_only(texts: list[str]) -> bool:
    return any("深圳" in text and "始终在深圳市范围内" in text for text in texts)


def _inside_shenzhen(lat: float, lng: float) -> bool:
    return 22.42 <= lat <= 22.89 and 113.74 <= lng <= 114.66


class ModelDecisionService:
    """Fast heuristic baseline: filter unsafe orders, then maximize net/hour."""

    def __init__(self, api: SimulationApiPort) -> None:
        self._api = api
        self._logger = logging.getLogger("agent.decision_service")

    def decide(self, driver_id: str) -> dict[str, Any]:
        status = self._api.get_driver_status(driver_id)
        texts = _pref_texts(status)

        early_wait = self._pre_query_wait(driver_id, status, texts)
        if early_wait is not None:
            return early_wait

        lat = float(status["current_lat"])
        lng = float(status["current_lng"])
        cargo_resp = self._api.query_cargo(driver_id=driver_id, latitude=lat, longitude=lng)
        current = self._api.get_driver_status(driver_id)
        now_min = int(current["simulation_progress_minutes"])

        timed_wait = self._time_window_wait(now_min, texts)
        if timed_wait is not None:
            return timed_wait

        items = cargo_resp.get("items", [])
        best = self._choose_order(
            driver_id=driver_id,
            status=current,
            items=items if isinstance(items, list) else [],
            texts=texts,
        )
        if best is not None:
            self._logger.info("baseline choose driver=%s cargo_id=%s score=%.3f", driver_id, best[0], best[1])
            return {"action": "take_order", "params": {"cargo_id": best[0]}}

        return {"action": "wait", "params": {"duration_minutes": self._idle_wait_minutes(now_min, texts)}}

    def _pre_query_wait(self, driver_id: str, status: dict[str, Any], texts: list[str]) -> dict[str, Any] | None:
        now_min = int(status["simulation_progress_minutes"])
        day_idx = now_min // 1440
        if "自然月内至少要有4个整天不接单" in " ".join(texts) and day_idx < 4:
            return {"action": "wait", "params": {"duration_minutes": min(1440 - _minute_of_day(now_min), 720)}}
        if "自然月内至少要有2个整天既不接单也不空车" in " ".join(texts) and day_idx < 2:
            return {"action": "wait", "params": {"duration_minutes": min(1440 - _minute_of_day(now_min), 720)}}
        return self._time_window_wait(now_min, texts)

    def _time_window_wait(self, now_min: int, texts: list[str]) -> dict[str, Any] | None:
        mod = _minute_of_day(now_min)
        joined = " ".join(texts)
        if "中午12点至下午1点" in joined and 12 * 60 <= mod < 13 * 60:
            return {"action": "wait", "params": {"duration_minutes": 13 * 60 - mod}}
        if ("凌晨2点至5点" in joined or "凌晨2点至5点不接单" in joined) and 2 * 60 <= mod < 5 * 60:
            return {"action": "wait", "params": {"duration_minutes": 5 * 60 - mod}}
        if "23点至次日4点" in joined and (mod >= 23 * 60 or mod < 4 * 60):
            return {"action": "wait", "params": {"duration_minutes": _wait_until_minute_of_day(now_min, 4 * 60)}}
        if "23点至次日早6点" in joined and (mod >= 23 * 60 or mod < 6 * 60):
            return {"action": "wait", "params": {"duration_minutes": _wait_until_minute_of_day(now_min, 6 * 60)}}
        if "每天至少连续停车熄火休息满8小时" in joined and mod >= 22 * 60:
            return {"action": "wait", "params": {"duration_minutes": _wait_until_minute_of_day(now_min, 6 * 60)}}
        if "停车休息满5小时" in joined and mod >= 23 * 60:
            return {"action": "wait", "params": {"duration_minutes": _wait_until_minute_of_day(now_min, 5 * 60)}}
        if "停车歇满4小时" in joined and mod >= 23 * 60:
            return {"action": "wait", "params": {"duration_minutes": _wait_until_minute_of_day(now_min, 4 * 60)}}
        return None

    def _choose_order(
        self,
        *,
        driver_id: str,
        status: dict[str, Any],
        items: list[dict[str, Any]],
        texts: list[str],
    ) -> tuple[str, float] | None:
        now_min = int(status["simulation_progress_minutes"])
        cur_lat = float(status["current_lat"])
        cur_lng = float(status["current_lng"])
        banned_categories = _quoted_categories(texts)
        max_haul = self._max_distance_limit(texts, "装货点至卸货点")
        max_pickup = self._max_distance_limit(texts, "赴装货点")
        shenzhen_only = _is_shenzhen_only(texts)
        best: tuple[str, float] | None = None

        for item in items:
            cargo = item.get("cargo") or {}
            cargo_id = str(cargo.get("cargo_id") or "").strip()
            if not cargo_id:
                continue
            name = str(cargo.get("cargo_name") or "")
            if name in banned_categories:
                continue
            start = cargo.get("start") or {}
            end = cargo.get("end") or {}
            try:
                s_lat, s_lng = float(start["lat"]), float(start["lng"])
                e_lat, e_lng = float(end["lat"]), float(end["lng"])
                pickup_km = float(item.get("distance_km"))
                haul_km = _haversine_km(s_lat, s_lng, e_lat, e_lng)
                price = float(cargo.get("price") or 0.0)
                linehaul_minutes = int(cargo.get("cost_time_minutes") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            if shenzhen_only and not (_inside_shenzhen(s_lat, s_lng) and _inside_shenzhen(e_lat, e_lng)):
                continue
            if max_haul is not None and haul_km > max_haul:
                continue
            if max_pickup is not None and pickup_km > max_pickup:
                continue
            if self._hits_forbidden_zone(driver_id, s_lat, s_lng, e_lat, e_lng, texts):
                continue

            pickup_minutes = _drive_minutes(pickup_km)
            arrival_min = now_min + pickup_minutes
            load_start, load_end = self._load_window_minutes(cargo)
            if load_end is not None and arrival_min > load_end:
                continue
            wait_minutes = max(0, (load_start or arrival_min) - arrival_min)
            finish_min = arrival_min + wait_minutes + linehaul_minutes
            if finish_min > _HORIZON_MINUTES:
                continue
            if self._trip_starts_in_forbidden_window(now_min, texts):
                continue
            cost_per_km = float(status.get("cost_per_km") or 1.5)
            net = price - cost_per_km * (pickup_km + haul_km)
            elapsed_hours = max(0.25, (finish_min - now_min) / 60.0)
            score = net / elapsed_hours + 0.12 * net - 0.04 * pickup_km
            if net <= 0:
                continue
            if best is None or score > best[1]:
                best = (cargo_id, score)
        return best

    def _load_window_minutes(self, cargo: dict[str, Any]) -> tuple[int | None, int | None]:
        raw = cargo.get("load_time")
        if not isinstance(raw, list) or len(raw) != 2:
            return None, None
        return _parse_wall_minutes(str(raw[0])), _parse_wall_minutes(str(raw[1]))

    def _max_distance_limit(self, texts: list[str], marker: str) -> float | None:
        limits: list[float] = []
        for text in texts:
            if marker in text and "不得超过" in text and "公里" in text:
                value = _extract_first_number(text)
                if value is not None:
                    limits.append(value)
        return min(limits) if limits else None

    def _hits_forbidden_zone(
        self,
        driver_id: str,
        s_lat: float,
        s_lng: float,
        e_lat: float,
        e_lng: float,
        texts: list[str],
    ) -> bool:
        joined = " ".join(texts)
        if "23.30" not in joined or "113.52" not in joined or "半径20公里" not in joined:
            return False
        return (
            _haversine_km(s_lat, s_lng, 23.30, 113.52) <= 20.0
            or _haversine_km(e_lat, e_lng, 23.30, 113.52) <= 20.0
        )

    def _trip_starts_in_forbidden_window(self, now_min: int, texts: list[str]) -> bool:
        return self._time_window_wait(now_min, texts) is not None

    def _idle_wait_minutes(self, now_min: int, texts: list[str]) -> int:
        timed_wait = self._time_window_wait(now_min, texts)
        if timed_wait is not None:
            return int(timed_wait["params"]["duration_minutes"])
        mod = _minute_of_day(now_min)
        if mod >= 23 * 60:
            return _wait_until_minute_of_day(now_min, 7 * 60)
        return 60
