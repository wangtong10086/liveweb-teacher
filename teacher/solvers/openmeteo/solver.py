"""Programmatic Open-Meteo solver."""

from __future__ import annotations

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan


def openmeteo_docs_url(coord_key: str) -> str:
    lat_str, lon_str = [part.strip() for part in coord_key.split(",", 1)]
    lat = float(lat_str)
    lon = float(lon_str)
    return (
        f"https://open-meteo.com/en/docs"
        f"?latitude={lat}&longitude={lon}"
        f"#latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,wind_speed_10m,relative_humidity_2m"
        f"&hourly=temperature_2m,precipitation_probability,wind_speed_10m"
        f"&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
    )


class OpenMeteoTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("openmeteo", "openmeteo", wait_ms=0)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        asset_keys: list[str] = []
        required_coord_keys: list[str] = []
        wait_ms = self.wait_ms

        if template in {"openmeteo_current", "openmeteo_hourly_extrema", "openmeteo_forecast_trend"}:
            coord_key = str(info.get("coord_key", ""))
            if coord_key:
                urls.append(openmeteo_docs_url(coord_key))
                asset_keys.append(coord_key)
                required_coord_keys.append(coord_key)
            if template in {"openmeteo_hourly_extrema", "openmeteo_forecast_trend"}:
                wait_ms = 750
        elif template == "openmeteo_comparison":
            key1 = str(info.get("city1_coord_key", ""))
            key2 = str(info.get("city2_coord_key", ""))
            url2 = str(info.get("city2_url", ""))
            if key1:
                urls.append(openmeteo_docs_url(key1))
                asset_keys.append(key1)
                required_coord_keys.append(key1)
            if url2:
                urls.append(url2)
            elif key2:
                urls.append(openmeteo_docs_url(key2))
            if key2:
                asset_keys.append(key2)
                required_coord_keys.append(key2)
            wait_ms = 500

        if not urls:
            urls = [ctx.subtask.start_url]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="openmeteo",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after visiting the docs URLs whose coordinates map to the required weather data.",
            wait_ms=wait_ms,
            page_kind="api_docs",
            asset_keys=asset_keys,
            fallback_urls=[ctx.subtask.start_url],
            template_hints={
                "plugin": "openmeteo",
                "required_coord_keys": required_coord_keys,
                "evidence_completion": "All required Open-Meteo coord keys must appear in collected API data.",
            },
        )
