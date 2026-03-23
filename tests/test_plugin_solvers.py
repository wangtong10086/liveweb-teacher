from teacher.core.types import SolveContext, TeacherSubTaskSpec, TeacherTaskSpec
from teacher.solvers.arxiv import arxiv_list_url
from teacher.solvers.coingecko import CoinGeckoTemplateSolver
from teacher.solvers.hybrid import HybridTemplateSolver
from teacher.solvers.openmeteo import openmeteo_docs_url
from teacher.solvers.stooq import StooqTemplateSolver
from teacher.solvers.taostats import TaostatsTemplateSolver
from teacher.solvers.registry import build_default_registry


def _task() -> TeacherTaskSpec:
    return TeacherTaskSpec(
        task_id=1,
        seed=42,
        templates=[],
        subtasks=[],
        combined_intent="",
        required_domains=[],
        target_assets=[],
        num_subtasks=1,
    )


def test_registry_covers_all_supported_v1_templates():
    registry = build_default_registry()
    assert "weather_current" not in registry.solvers
    assert "openlibrary_author_stats" not in registry.solvers
    expected_plugins = {"stooq", "coingecko", "hackernews", "openmeteo", "arxiv", "taostats", "hybrid"}
    actual_plugins = {solver.plugin_name for solver in registry.solvers.values()}
    assert expected_plugins.issubset(actual_plugins)


def test_openmeteo_docs_url_contains_coords_and_hash():
    url = openmeteo_docs_url("35.68,139.65")
    assert "latitude=35.68" in url
    assert "longitude=139.65" in url
    assert "#latitude=35.68" in url


def test_arxiv_list_url_is_stable():
    assert arxiv_list_url("cs.AI") == "https://arxiv.org/list/cs.AI/new"


async def test_coingecko_comparison_solver_visits_both_coin_pages():
    solver = CoinGeckoTemplateSolver()
    subtask = TeacherSubTaskSpec(
        plugin_name="coingecko",
        template_name="coingecko_comparison",
        intent="compare",
        answer_tag="answer1",
        start_url="https://www.coingecko.com/en/coins/tether",
        validation_info={"coin1_id": "tether", "coin2_id": "ethereum"},
    )
    plan = await solver.plan(SolveContext(task_spec=_task(), subtask=subtask))
    urls = [item.action.params["url"] for item in plan.actions if item.action.action_type == "goto"]
    assert urls == [
        "https://www.coingecko.com/en/coins/tether",
        "https://www.coingecko.com/en/coins/ethereum",
    ]


async def test_hybrid_solver_derives_mixed_asset_urls():
    solver = HybridTemplateSolver()
    subtask = TeacherSubTaskSpec(
        plugin_name="hybrid",
        template_name="hybrid_top_performer",
        intent="test",
        answer_tag="answer1",
        start_url="https://www.coingecko.com/",
        validation_info={
            "assets": [
                {"asset_id": "bitcoin", "source": "coingecko", "symbol": ""},
                {"asset_id": "nvda.us", "source": "stooq", "symbol": "nvda.us"},
            ]
        },
    )
    plan = await solver.plan(SolveContext(task_spec=_task(), subtask=subtask))
    urls = [item.action.params["url"] for item in plan.actions if item.action.action_type == "goto"]
    assert urls == [
        "https://www.coingecko.com/en/coins/bitcoin",
        "https://stooq.com/q/?s=nvda.us",
    ]


async def test_openmeteo_comparison_metadata_records_required_coord_keys():
    registry = build_default_registry()
    solver = registry.get_solver(
        TeacherSubTaskSpec(
            plugin_name="openmeteo",
            template_name="openmeteo_comparison",
            intent="compare weather",
            answer_tag="answer1",
            start_url="https://open-meteo.com/en/docs",
            validation_info={
                "city1_coord_key": "35.68,139.65",
                "city2_coord_key": "40.71,-74.01",
            },
        )
    )
    plan = await solver.plan(
        SolveContext(
            task_spec=_task(),
            subtask=TeacherSubTaskSpec(
                plugin_name="openmeteo",
                template_name="openmeteo_comparison",
                intent="compare weather",
                answer_tag="answer1",
                start_url="https://open-meteo.com/en/docs",
                validation_info={
                    "city1_coord_key": "35.68,139.65",
                    "city2_coord_key": "40.71,-74.01",
                },
            ),
        )
    )
    assert plan.metadata["template_hints"]["required_coord_keys"] == ["35.68,139.65", "40.71,-74.01"]


async def test_hackernews_summary_metadata_records_story_count():
    registry = build_default_registry()
    subtask = TeacherSubTaskSpec(
        plugin_name="hackernews",
        template_name="hackernews_news_summary",
        intent="summarize",
        answer_tag="answer1",
        start_url="https://news.ycombinator.com/",
        validation_info={"story_count": 5},
    )
    plan = await registry.get_solver(subtask).plan(SolveContext(task_spec=_task(), subtask=subtask))
    assert plan.metadata["template_hints"]["required_story_count"] == 5


async def test_stooq_comparison_metadata_tracks_expected_symbols():
    solver = StooqTemplateSolver()
    subtask = TeacherSubTaskSpec(
        plugin_name="stooq",
        template_name="stooq_comparison",
        intent="compare",
        answer_tag="answer1",
        start_url="https://stooq.com/",
        validation_info={"symbols": ["aapl.us", "msft.us"]},
    )
    plan = await solver.plan(SolveContext(task_spec=_task(), subtask=subtask))
    assert plan.metadata["template_hints"]["expected_symbols"] == ["aapl.us", "msft.us"]


async def test_stooq_ranking_solver_normalizes_tuple_instruments():
    solver = StooqTemplateSolver()
    subtask = TeacherSubTaskSpec(
        plugin_name="stooq",
        template_name="stooq_ranking",
        intent="rank",
        answer_tag="answer1",
        start_url="https://stooq.com/",
        validation_info={"instruments": [("aapl.us", "Apple"), ("msft.us", "Microsoft")]},
    )
    plan = await solver.plan(SolveContext(task_spec=_task(), subtask=subtask))
    urls = [item.action.params["url"] for item in plan.actions if item.action.action_type == "goto"]
    assert urls == [
        "https://stooq.com/q/?s=aapl.us",
        "https://stooq.com/q/?s=msft.us",
    ]


async def test_taostats_comparison_metadata_tracks_required_subnets():
    solver = TaostatsTemplateSolver()
    subtask = TeacherSubTaskSpec(
        plugin_name="taostats",
        template_name="taostats_comparison",
        intent="compare",
        answer_tag="answer1",
        start_url="https://taostats.io/subnets",
        validation_info={"subnet1_id": 19, "subnet2_id": 95},
    )
    plan = await solver.plan(SolveContext(task_spec=_task(), subtask=subtask))
    assert plan.metadata["template_hints"]["required_subnet_ids"] == ["19", "95"]


async def test_hybrid_metadata_exposes_shared_asset_keys():
    solver = HybridTemplateSolver()
    subtask = TeacherSubTaskSpec(
        plugin_name="hybrid",
        template_name="hybrid_ranking",
        intent="rank",
        answer_tag="answer1",
        start_url="https://www.coingecko.com/",
        validation_info={
            "assets": [
                {"asset_id": "bitcoin", "source": "coingecko"},
                {"symbol": "nvda.us", "source": "stooq"},
            ]
        },
    )
    plan = await solver.plan(SolveContext(task_spec=_task(), subtask=subtask))
    assert plan.metadata["template_hints"]["shared_asset_keys"] == ["bitcoin", "nvda.us"]
