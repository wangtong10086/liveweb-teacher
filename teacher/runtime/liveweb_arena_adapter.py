"""Arena-specific runtime adapter.

This is the only layer allowed to depend on `liveweb-arena` runtime internals.
"""

from __future__ import annotations

import logging
import os
import re
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen
from typing import Any, Optional

from teacher.bridge._imports import ensure_arena_on_path
from teacher.core.config import TeacherConfig
from teacher.core.exceptions import RuntimeAdapterError
from teacher.core.types import BrowserAction, CompositePlan, Observation, SolveResult, TeacherTaskSpec, TrajectoryEvent
from teacher.runtime.environment import summarize_observation

logger = logging.getLogger(__name__)


class LiveWebArenaAdapter:
    """Execute canonical plans against the liveweb-arena OpenEnv runtime."""

    def __init__(self, config: Optional[TeacherConfig] = None):
        self.config = config or TeacherConfig()
        if self.config.stooq_browser_direct:
            os.environ.setdefault("LIVEWEB_BROWSER_STOOQ_DIRECT", "1")
        ensure_arena_on_path(self.config)

        from env import Actor, _find_plugin_for_url  # type: ignore
        from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
        from liveweb_arena.plugins.base import SubTask
        from liveweb_arena.core.validators.base import get_template

        self._Actor = Actor
        self._find_plugin_for_url = _find_plugin_for_url
        self._ArenaBrowserAction = ArenaBrowserAction
        self._ensure_subtask_template_property(SubTask, get_template)
        self.actor = self._Actor(use_cache=self.config.use_cache_mode, runtime_profile="strict_eval")
        self.episode_id: Optional[str] = None
        self._task_spec: Optional[TeacherTaskSpec] = None
        self._runtime_stats: dict[str, object] = {}
        self._strict_cache_only: bool = False
        self._strict_cache_manager: Any = None

    def _arena_protocol_step_prompt(self, episode, arena_trajectory: list) -> str:
        return episode.policy.build_step_prompt(
            episode.last_observation,
            arena_trajectory,
            episode.current_step + 1,
            episode.max_steps,
        )

    @staticmethod
    def _ensure_subtask_template_property(subtask_cls: type, get_template) -> None:
        if hasattr(subtask_cls, "template"):
            return

        def _template(self):
            question = getattr(self, "question", None)
            template_name = getattr(question, "template_name", None)
            if not template_name:
                return None
            template_cls = get_template(template_name)
            return None if template_cls is None else template_cls()

        setattr(subtask_cls, "template", property(_template))

    async def reset(self, task_spec: TeacherTaskSpec) -> Observation:
        response = await self.actor.reset(task_id=task_spec.task_id, seed=task_spec.seed)
        self.episode_id = response.episode_id
        self._task_spec = task_spec
        self._runtime_stats = {
            "stooq_prefetch_timeout": False,
            "stooq_retry_count": 0,
            "stooq_retry_succeeded": False,
            "stooq_collected_symbols": [],
            "stooq_page_fallback_attempted": 0,
            "stooq_page_fallback_used": 0,
            "stooq_page_fallback_failed": 0,
            "stooq_last_failure_type": None,
            "openmeteo_collected_keys": [],
            "arxiv_collected_categories": [],
            "hackernews_collected_categories": [],
            "runtime_failure_taxonomy": [],
        }
        episode = self.actor._episodes[self.episode_id]  # noqa: SLF001
        return summarize_observation(episode.last_observation)

    async def step(self, action: str) -> Observation:
        if self.episode_id is None:
            raise RuntimeAdapterError("No active episode. Call reset() first.")
        response = await self.actor.step(action=action, episode_id=self.episode_id)
        episode = self.actor._episodes[self.episode_id]  # noqa: SLF001
        return summarize_observation(episode.last_observation)

    async def close(self) -> None:
        await self.reset_episode_only()
        await self.actor.shutdown()

    async def reset_episode_only(self) -> None:
        if self.episode_id is not None:
            await self.actor.stop(self.episode_id)
            self.episode_id = None
        self._task_spec = None
        self._strict_cache_only = False
        self._strict_cache_manager = None

    @staticmethod
    def _cached_page_complete(cache_manager, url: str) -> bool:
        if cache_manager is None:
            return False
        cached = cache_manager.get_cached(url)
        return bool(cached is not None and cached.is_complete())

    def prepare_task(
        self,
        task_spec: TeacherTaskSpec,
        composite_plan: CompositePlan,
        *,
        strict_cache_only: bool = False,
        cache_manager: Any = None,
    ) -> dict[str, Any]:
        self._task_spec = task_spec
        self._strict_cache_only = strict_cache_only
        self._strict_cache_manager = cache_manager
        return {
            "task_id": task_spec.task_id,
            "planned_urls": [
                str(action.action.params.get("url", "")).strip()
                for action in composite_plan.actions
                if action.action.action_type == "goto" and str(action.action.params.get("url", "")).strip()
            ],
            "strict_cache_only": strict_cache_only,
        }

    async def execute_browser_action(self, browser_action: BrowserAction, *, prompt: str | None = None) -> TrajectoryEvent:
        if self.episode_id is None:
            raise RuntimeAdapterError("No active episode")
        episode = self.actor._episodes[self.episode_id]  # noqa: SLF001
        old_obs = episode.last_observation
        arena_action = self._ArenaBrowserAction(browser_action.action_type, dict(browser_action.params))

        try:
            new_obs = await episode.session.execute_action(arena_action)
            action_result = "Success"
        except Exception as exc:  # pragma: no cover - runtime dependent
            action_result = f"Failed: {exc}"
            new_obs = await episode.session.get_observation()

        old_url = getattr(old_obs, "url", None)
        if getattr(new_obs, "url", None) != old_url and getattr(new_obs, "url", None) != "about:blank":
            await self.actor._on_episode_navigation(episode, new_obs.url)  # noqa: SLF001
        await self.actor._on_episode_observation(episode, new_obs)  # noqa: SLF001
        await self._supplement_gt_for_observation(episode, new_obs)
        step_num = episode.current_step
        episode.current_step += 1
        episode.last_observation = new_obs
        return TrajectoryEvent(
            step_num=step_num,
            action=browser_action,
            observation=summarize_observation(new_obs),
            action_result=action_result,
            prompt=prompt,
            raw_response=None,
        )

    @staticmethod
    def _is_stooq_prefetch_timeout(obs) -> bool:
        title = (getattr(obs, "title", "") or "").lower()
        tree = (getattr(obs, "accessibility_tree", "") or "").lower()
        return "pre-fetch timeout" in title or "pre-fetch timeout" in tree

    @staticmethod
    def _is_stooq_api_failure_observation(obs) -> bool:
        tree = (getattr(obs, "accessibility_tree", "") or "").lower()
        return "api data fetch failed" in tree and "stooq api" in tree

    @staticmethod
    def _extract_arxiv_category(url: str) -> str:
        parsed = urlparse(url)
        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(parts) >= 3 and parts[0] == "list" and parts[2] in {"new", "recent"}:
            return parts[1]
        return ""

    def _record_runtime_failure(self, failure: str) -> None:
        failures = self._runtime_stats.setdefault("runtime_failure_taxonomy", [])
        if isinstance(failures, list):
            failures.append(failure)

    @staticmethod
    def _is_stooq_url(url: str | None) -> bool:
        return "stooq.com" in (url or "").lower()

    @staticmethod
    def _extract_stooq_symbol(url: str) -> str:
        parsed = urlparse(url)
        query = parsed.query or ""
        match = re.search(r"(?:^|&)s=([^&]+)", query, re.IGNORECASE)
        if match:
            return unquote(match.group(1)).lower()
        match = re.search(r"(?:^|&)e=([^&]+)", query, re.IGNORECASE)
        if match:
            return unquote(match.group(1)).lower()
        return ""

    @staticmethod
    def _parse_number(text: str | None) -> float | None:
        if text is None:
            return None
        cleaned = text.strip().replace(",", "").replace(" ", "")
        if not cleaned:
            return None
        cleaned = cleaned.replace("%", "").replace("(", "").replace(")", "")
        try:
            return float(cleaned)
        except ValueError:
            return None

    @classmethod
    def _parse_volume(cls, text: str | None) -> float | None:
        if text is None:
            return None
        cleaned = text.strip().replace(",", "").replace(" ", "").lower()
        if not cleaned:
            return None
        multiplier = 1.0
        if cleaned.endswith("k"):
            multiplier = 1_000.0
            cleaned = cleaned[:-1]
        elif cleaned.endswith("m"):
            multiplier = 1_000_000.0
            cleaned = cleaned[:-1]
        elif cleaned.endswith("b"):
            multiplier = 1_000_000_000.0
            cleaned = cleaned[:-1]
        value = cls._parse_number(cleaned)
        return None if value is None else value * multiplier

    @staticmethod
    def _extract_html_id_value(page_html: str, element_id: str) -> str | None:
        pattern = rf'id={re.escape(element_id)}[^>]*>(.*?)<'
        match = re.search(pattern, page_html, re.IGNORECASE | re.DOTALL)
        if not match:
            return None
        return unescape(match.group(1).strip())

    @classmethod
    def _extract_first_html_id_value(cls, page_html: str, element_ids: list[str]) -> str | None:
        for element_id in element_ids:
            value = cls._extract_html_id_value(page_html, element_id)
            if value is not None:
                return value
        return None

    @classmethod
    def _parse_stooq_quote_html(cls, url: str, page_html: str) -> dict[str, object] | None:
        symbol = cls._extract_stooq_symbol(url)
        if not symbol:
            return None
        close_raw = cls._extract_first_html_id_value(page_html, [f"aq_{symbol}_c5", f"aq_{symbol}_c4", f"aq_{symbol}_c2"])
        open_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_o")
        high_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_h")
        low_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_l")
        previous_close_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_p")
        change_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_m2")
        change_pct_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_m3")
        volume_raw = cls._extract_html_id_value(page_html, f"aq_{symbol}_v2")

        close = cls._parse_number(close_raw)
        if close is None:
            return None

        result: dict[str, object] = {
            "symbol": symbol,
            "close": close,
        }
        open_value = cls._parse_number(open_raw)
        high_value = cls._parse_number(high_raw)
        low_value = cls._parse_number(low_raw)
        previous_close = cls._parse_number(previous_close_raw)
        change_value = cls._parse_number(change_raw)
        change_pct_value = cls._parse_number(change_pct_raw)
        volume_value = cls._parse_volume(volume_raw)

        if open_value is not None:
            result["open"] = open_value
        if high_value is not None:
            result["high"] = high_value
        if low_value is not None:
            result["low"] = low_value
        if previous_close is not None:
            result["previous_close"] = previous_close
        if change_value is not None:
            result["daily_change"] = change_value
        if change_pct_value is not None:
            result["daily_change_pct"] = change_pct_value
        if volume_value is not None:
            result["volume"] = volume_value
        return result

    @classmethod
    async def _fetch_stooq_page_api_data(cls, url: str) -> dict[str, object] | None:
        try:
            try:
                import requests

                response = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
                response.raise_for_status()
                page_html = response.text
            except Exception:
                req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(req, timeout=20) as response:
                    page_html = response.read().decode("utf-8", errors="replace")
        except Exception:
            return None
        return cls._parse_stooq_quote_html(url, page_html)

    async def _try_stooq_page_fallback(self, episode, obs) -> bool:
        if not self.config.stooq_page_fallback:
            return False
        self._runtime_stats["stooq_page_fallback_attempted"] = int(
            self._runtime_stats.get("stooq_page_fallback_attempted", 0) or 0
        ) + 1
        fallback_data = await self._fetch_stooq_page_api_data(obs.url)
        if not fallback_data:
            self._runtime_stats["stooq_page_fallback_failed"] = int(
                self._runtime_stats.get("stooq_page_fallback_failed", 0) or 0
            ) + 1
            return False
        await episode.gt_collector.on_page_visit(
            obs.url,
            getattr(obs, "accessibility_tree", "") or "",
            api_data=fallback_data,
        )
        symbol = str(fallback_data.get("symbol", "")).strip().lower()
        if symbol:
            keys = self._runtime_stats.setdefault("stooq_collected_symbols", [])
            if isinstance(keys, list) and symbol not in keys:
                keys.append(symbol)
        self._runtime_stats["stooq_page_fallback_used"] = int(
            self._runtime_stats.get("stooq_page_fallback_used", 0) or 0
        ) + 1
        return True

    async def _supplement_gt_for_observation(self, episode, obs) -> None:
        if not obs or not getattr(obs, "url", None) or obs.url == "about:blank":
            return
        try:
            plugin = self._find_plugin_for_url(episode.plugins_used, obs.url)
            if plugin is None or not getattr(plugin, "needs_api_data", None):
                return
            if not plugin.needs_api_data(obs.url):
                return
            if self._strict_cache_only:
                normalized = None
                try:
                    ensure_arena_on_path(self.config)
                    from liveweb_arena.core.cache import normalize_url

                    normalized = normalize_url(obs.url)
                except Exception:
                    normalized = obs.url
                cached_page = episode.cached_pages.get(normalized) if normalized is not None else None
                cached_api_data = None if cached_page is None else getattr(cached_page, "api_data", None)
                if cached_api_data:
                    await episode.gt_collector.on_page_visit(
                        obs.url,
                        getattr(obs, "accessibility_tree", "") or "",
                        api_data=cached_api_data,
                    )
                    collected = getattr(episode.gt_collector, "_collected_api_data", None)
                    if isinstance(collected, dict):
                        plugin_name = getattr(plugin, "name", "")
                        if plugin_name == "openmeteo":
                            coord_key = str(cached_api_data.get("_location_key", "")).strip()
                            if coord_key:
                                collected[f"openmeteo:{coord_key}"] = dict(cached_api_data)
                                keys = self._runtime_stats.setdefault("openmeteo_collected_keys", [])
                                if isinstance(keys, list) and coord_key not in keys:
                                    keys.append(coord_key)
                        elif plugin_name == "arxiv":
                            category = str(cached_api_data.get("category") or self._extract_arxiv_category(obs.url)).strip()
                            if category:
                                collected[f"arxiv:{category}"] = dict(cached_api_data)
                                keys = self._runtime_stats.setdefault("arxiv_collected_categories", [])
                                if isinstance(keys, list) and category not in keys:
                                    keys.append(category)
                        elif plugin_name == "hackernews":
                            category = cached_api_data.get("category")
                            if category:
                                keys = self._runtime_stats.setdefault("hackernews_collected_categories", [])
                                if isinstance(keys, list) and category not in keys:
                                    keys.append(category)
                        elif plugin_name == "stooq" or self._is_stooq_url(obs.url):
                            symbol = str(cached_api_data.get("symbol", "")).strip().lower()
                            if symbol:
                                keys = self._runtime_stats.setdefault("stooq_collected_symbols", [])
                                if isinstance(keys, list) and symbol not in keys:
                                    keys.append(symbol)
                    return
            if self._is_stooq_url(obs.url) and self._is_stooq_api_failure_observation(obs):
                if await self._try_stooq_page_fallback(episode, obs):
                    return
            api_data = await plugin.fetch_api_data(obs.url)
            if not api_data:
                return
            await episode.gt_collector.on_page_visit(
                obs.url,
                getattr(obs, "accessibility_tree", "") or "",
                api_data=api_data,
            )
            collected = getattr(episode.gt_collector, "_collected_api_data", None)
            if isinstance(collected, dict):
                plugin_name = getattr(plugin, "name", "")
                if plugin_name == "openmeteo":
                    coord_key = str(api_data.get("_location_key", "")).strip()
                    if coord_key:
                        collected[f"openmeteo:{coord_key}"] = dict(api_data)
                        keys = self._runtime_stats.setdefault("openmeteo_collected_keys", [])
                        if isinstance(keys, list) and coord_key not in keys:
                            keys.append(coord_key)
                elif plugin_name == "arxiv":
                    category = str(api_data.get("category") or self._extract_arxiv_category(obs.url)).strip()
                    if category:
                        collected[f"arxiv:{category}"] = dict(api_data)
                        keys = self._runtime_stats.setdefault("arxiv_collected_categories", [])
                        if isinstance(keys, list) and category not in keys:
                            keys.append(category)
                elif plugin_name == "hackernews":
                    category = api_data.get("category")
                    if category:
                        keys = self._runtime_stats.setdefault("hackernews_collected_categories", [])
                        if isinstance(keys, list) and category not in keys:
                            keys.append(category)
                elif plugin_name == "stooq" or self._is_stooq_url(obs.url):
                    symbol = str(api_data.get("symbol", "")).strip().lower()
                    if symbol:
                        keys = self._runtime_stats.setdefault("stooq_collected_symbols", [])
                        if isinstance(keys, list) and symbol not in keys:
                            keys.append(symbol)
        except Exception as exc:  # pragma: no cover - runtime dependent
            plugin_name = getattr(plugin, "name", "")
            if plugin_name == "stooq" or self._is_stooq_url(getattr(obs, "url", None)):
                metadata = getattr(exc, "metadata", {}) or {}
                failure_type = str(metadata.get("failure_type", "")).strip()
                if failure_type:
                    self._runtime_stats["stooq_last_failure_type"] = failure_type
                if await self._try_stooq_page_fallback(episode, obs):
                    return
            logger.warning("Best-effort GT supplementation failed for %s: %s", getattr(obs, "url", None), exc)

    async def _execute_with_guards(self, planned, *, prompt: str | None = None) -> TrajectoryEvent:
        event = await self.execute_browser_action(planned.action, prompt=prompt)
        if (
            planned.action.action_type == "goto"
            and "stooq" in ((event.observation.url or planned.action.params.get("url", "")).lower())
            and self._is_stooq_prefetch_timeout(event.observation)
        ):
            self._runtime_stats["stooq_prefetch_timeout"] = True
            self._record_runtime_failure("stooq_prefetch_timeout")
            self._runtime_stats["stooq_retry_count"] = int(self._runtime_stats.get("stooq_retry_count", 0)) + 1
            retry_action = BrowserAction("goto", {"url": planned.action.params.get("url", "")})
            retry_event = await self.execute_browser_action(retry_action, prompt=prompt)
            if not self._is_stooq_prefetch_timeout(retry_event.observation):
                self._runtime_stats["stooq_retry_succeeded"] = True
                return retry_event
            event = retry_event
        return event

    def _collect_expected_metadata(self, composite_plan: CompositePlan) -> dict[str, object]:
        openmeteo_required: list[str] = []
        arxiv_required: list[str] = []
        hn_required_story_count = 0
        stooq_expected_symbols: list[str] = []
        for subplan in composite_plan.subplans:
            hints = (subplan.metadata or {}).get("template_hints") or {}
            if subplan.plugin_name == "openmeteo":
                openmeteo_required.extend(hints.get("required_coord_keys") or [])
            elif subplan.plugin_name == "arxiv":
                arxiv_required.extend(hints.get("comparison_categories") or [])
                if "category_code" in hints:
                    arxiv_required.append(str(hints["category_code"]))
            elif subplan.plugin_name == "hackernews":
                hn_required_story_count = max(hn_required_story_count, int(hints.get("required_story_count", 0) or 0))
            elif subplan.plugin_name == "stooq":
                stooq_expected_symbols.extend(hints.get("expected_symbols") or [])
        return {
            "openmeteo_required_coord_keys": sorted({key for key in openmeteo_required if key}),
            "arxiv_required_categories": sorted({key for key in arxiv_required if key}),
            "hackernews_required_story_count": hn_required_story_count,
            "stooq_expected_symbols": sorted({key for key in stooq_expected_symbols if key}),
        }

    @staticmethod
    def _collected_story_count(gt_collector) -> int:
        collected = getattr(gt_collector, "get_collected_api_data", lambda: {})()
        if not isinstance(collected, dict):
            return 0
        count = 0
        for key, data in collected.items():
            if key.startswith(("user:", "hn_category:", "external:", "hn_external:")):
                continue
            if isinstance(data, dict) and data.get("title") and data.get("rank") is not None:
                count += 1
        return count

    def _classify_failure(self, result: SolveResult, expected: dict[str, object]) -> str | None:
        details = []
        if result.validation_summary is not None:
            details = result.validation_summary.answer_details
        joined = " ".join(str(item.get("details", "")) for item in details).lower()
        if self._runtime_stats.get("stooq_prefetch_timeout"):
            return "stooq_prefetch_timeout"
        expected_symbols = set(expected.get("stooq_expected_symbols", []) or [])
        collected_symbols = {str(symbol).lower() for symbol in (self._runtime_stats.get("stooq_collected_symbols", []) or [])}
        if expected_symbols and not expected_symbols.issubset(collected_symbols):
            return "stooq_api_data_missing"
        required_openmeteo = set(expected.get("openmeteo_required_coord_keys", []) or [])
        collected_openmeteo = set(self._runtime_stats.get("openmeteo_collected_keys", []) or [])
        if required_openmeteo and not required_openmeteo.issubset(collected_openmeteo):
            return "openmeteo_missing_location_data"
        required_arxiv = set(expected.get("arxiv_required_categories", []) or [])
        collected_arxiv = set(self._runtime_stats.get("arxiv_collected_categories", []) or [])
        if required_arxiv and not required_arxiv.issubset(collected_arxiv):
            return "arxiv_missing_listing_data"
        required_hn_count = int(expected.get("hackernews_required_story_count", 0) or 0)
        collected_hn_count = int(self._runtime_stats.get("hackernews_collected_story_count", 0) or 0)
        if required_hn_count and collected_hn_count < required_hn_count:
            return "hackernews_incomplete_story_coverage"
        if "agent did not visit arxiv listing" in joined:
            return "arxiv_missing_listing_data"
        if "agent did not visit open meteo page" in joined or "weather data for" in joined:
            return "openmeteo_missing_location_data"
        if "only " in joined and "stories collected" in joined:
            return "hackernews_incomplete_story_coverage"
        return result.failure_reason

    async def build_oracle_answers(self) -> dict[str, str]:
        if self.episode_id is None or self._task_spec is None:
            raise RuntimeAdapterError("No active episode")
        from teacher.bridge.validators import ArenaValidatorBridge

        episode = self.actor._episodes[self.episode_id]  # noqa: SLF001
        bridge = ArenaValidatorBridge(self.config)
        return await bridge.build_oracle_answers(self._task_spec, gt_collector=episode.gt_collector)

    async def validate_result(self, solve_result: SolveResult):
        if self.episode_id is None or self._task_spec is None:
            raise RuntimeAdapterError("No active episode")
        from teacher.bridge.validators import ArenaValidatorBridge

        episode = self.actor._episodes[self.episode_id]  # noqa: SLF001
        bridge = ArenaValidatorBridge(self.config)
        return await bridge.validate(self._task_spec, solve_result, gt_collector=episode.gt_collector)

    async def execute_plan(self, task_spec: TeacherTaskSpec, composite_plan: CompositePlan) -> SolveResult:
        return await self.execute_prepared_task(task_spec, composite_plan)

    async def execute_prepared_task(
        self,
        task_spec: TeacherTaskSpec,
        composite_plan: CompositePlan,
        *,
        strict_cache_only: bool = False,
        cache_manager: Any = None,
    ) -> SolveResult:
        await self.reset_episode_only()
        self.prepare_task(
            task_spec,
            composite_plan,
            strict_cache_only=strict_cache_only,
            cache_manager=cache_manager,
        )
        await self.reset(task_spec)
        trajectory: list[TrajectoryEvent] = []
        evidence_urls: list[str] = []
        try:
            expected = self._collect_expected_metadata(composite_plan)
            episode = self.actor._episodes[self.episode_id]  # noqa: SLF001
            arena_trajectory: list = []
            for planned in composite_plan.actions:
                if (
                    self._strict_cache_only
                    and planned.action.action_type == "goto"
                    and not self._cached_page_complete(self._strict_cache_manager, str(planned.action.params.get("url", "")))
                ):
                    return SolveResult(
                        success=False,
                        final_answer={},
                        trajectory=trajectory,
                        evidence_urls=sorted(set(evidence_urls)),
                        stats={
                            "trajectory_steps": len(trajectory),
                            "cache_miss_reclassified": True,
                            "arena_system_prompt": episode.system_prompt,
                            "prompt_serialization_mode": "arena_protocol",
                            **expected,
                            **self._runtime_stats,
                        },
                        failure_reason="cache_miss_reclassified",
                        validation_summary=None,
                        plan=composite_plan,
                    )
                prompt = self._arena_protocol_step_prompt(episode, arena_trajectory)
                event = await self._execute_with_guards(planned, prompt=prompt)
                trajectory.append(event)
                if event.observation.url and event.observation.url != "about:blank":
                    evidence_urls.append(event.observation.url)
                arena_trajectory.append(
                    self._trajectory_event_to_arena_step(
                        event,
                        prompt=prompt,
                    )
                )
            final_answer = await self.build_oracle_answers()
            self._runtime_stats["hackernews_collected_story_count"] = self._collected_story_count(episode.gt_collector)
            gt_collected_api_keys = sorted(getattr(episode.gt_collector, "get_collected_api_data", lambda: {})().keys())
            result = SolveResult(
                success=False,
                final_answer=final_answer,
                trajectory=trajectory,
                evidence_urls=sorted(set(evidence_urls)),
                stats={
                    "trajectory_steps": len(trajectory),
                    "arena_system_prompt": episode.system_prompt,
                    "prompt_serialization_mode": "arena_protocol",
                    "gt_collected_api_keys": gt_collected_api_keys,
                    **expected,
                    **self._runtime_stats,
                },
                failure_reason=None,
                plan=composite_plan,
            )
            result.validation_summary = await self.validate_result(result)
            result.success = bool(result.validation_summary.success)
            if not result.success:
                result.failure_reason = self._classify_failure(result, expected)
            return result
        finally:
            await self.reset_episode_only()

    def _trajectory_event_to_arena_step(self, event: TrajectoryEvent, *, prompt: str | None = None):
        from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
        from liveweb_arena.core.models import BrowserObservation as ArenaBrowserObservation
        from liveweb_arena.core.models import TrajectoryStep as ArenaTrajectoryStep

        observation = ArenaBrowserObservation(
            url=event.observation.url,
            title=event.observation.title,
            accessibility_tree=event.observation.accessibility_tree,
        )
        action = None
        if event.action is not None:
            action = ArenaBrowserAction(
                action_type=event.action.action_type,
                params=dict(event.action.params),
            )
        return ArenaTrajectoryStep(
            step_num=event.step_num,
            observation=observation,
            action=action,
            action_result=event.action_result,
            prompt=prompt,
            raw_response=event.raw_response,
        )
