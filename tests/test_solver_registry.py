from teacher.solvers import build_default_registry


def test_default_registry_covers_requested_v1_templates():
    registry = build_default_registry()
    expected = {
        "stooq_price",
        "coingecko_price",
        "taostats_subnet_info",
        "hackernews_news_summary",
        "openmeteo_current",
        "arxiv_paper_info",
        "hybrid_top_performer",
    }
    assert expected.issubset(set(registry.solvers.keys()))
    assert not any(name.startswith("weather_") for name in registry.solvers)
    assert not any(name.startswith("openlibrary_") for name in registry.solvers)
