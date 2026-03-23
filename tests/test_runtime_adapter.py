from teacher.runtime import LiveWebArenaAdapter


def test_runtime_adapter_supplement_method_exists():
    assert hasattr(LiveWebArenaAdapter, "_supplement_gt_for_observation")


def test_runtime_adapter_detects_stooq_prefetch_timeout():
    class Obs:
        title = "Pre-fetch timeout"
        accessibility_tree = "The page could not be prefetched within 45s."

    assert LiveWebArenaAdapter._is_stooq_prefetch_timeout(Obs()) is True


def test_runtime_adapter_detects_stooq_api_failure_observation():
    class Obs:
        accessibility_tree = (
            "Page unavailable\n\nAPI data fetch failed (GT will be invalid): "
            "Stooq API returned no data for symbol=jpm.us"
        )

    assert LiveWebArenaAdapter._is_stooq_api_failure_observation(Obs()) is True


def test_runtime_adapter_parses_stooq_quote_html():
    html = """
    <html>
      <head><title>EURUSD (+0.18%) - Euro / U.S. Dollar - Stooq</title></head>
      <body>
        <span id=aq_eurusd_o>1.15583</span>
        <span id=aq_eurusd_h>1.16397</span>
        <span id=aq_eurusd_l>1.14846</span>
        <span id=aq_eurusd_c5>1.15934</span>
        <span id=aq_eurusd_p>1.15716</span>
        <span id=aq_eurusd_m2>+0.00204</span>
        <span id=aq_eurusd_m3>(+0.18%)</span>
        <span id=aq_eurusd_v2></span>
      </body>
    </html>
    """
    data = LiveWebArenaAdapter._parse_stooq_quote_html("https://stooq.com/q/?s=eurusd", html)
    assert data == {
        "symbol": "eurusd",
        "close": 1.15934,
        "open": 1.15583,
        "high": 1.16397,
        "low": 1.14846,
        "previous_close": 1.15716,
        "daily_change": 0.00204,
        "daily_change_pct": 0.18,
    }


def test_runtime_adapter_parses_stooq_volume_suffixes():
    assert LiveWebArenaAdapter._parse_volume("1.91m") == 1_910_000.0
    assert LiveWebArenaAdapter._parse_volume("176m") == 176_000_000.0


def test_runtime_adapter_decodes_percent_encoded_stooq_symbol():
    assert LiveWebArenaAdapter._extract_stooq_symbol("https://stooq.com/q/?s=%5Ecac") == "^cac"
