from teacher.core.online_eval_sets import (
    ONLINE_COMPOSITE_TASK_IDS,
    ONLINE_TEMPLATE_TASK_IDS,
    is_online_trainable_composite,
    is_online_trainable_template,
)


def test_online_template_sets_use_three_task_ids():
    assert ONLINE_TEMPLATE_TASK_IDS["coingecko_price"] == [170001, 170005, 170009]
    assert len(ONLINE_TEMPLATE_TASK_IDS["stooq_price"]) == 3


def test_online_composite_sets_cover_online_shapes():
    labels = {item["label"] for item in ONLINE_COMPOSITE_TASK_IDS}
    assert {"cg_tao_pair", "cg_tao_hn_triplet", "cg_hn_hybrid_triplet"}.issubset(labels)


def test_online_trainable_thresholds_are_strict():
    assert is_online_trainable_template({"strict_success_rate": 0.9, "average_score": 0.95}) is True
    assert is_online_trainable_template({"strict_success_rate": 0.89, "average_score": 1.0}) is False
    assert is_online_trainable_composite({"strict_success_rate": 0.9, "average_score": 0.9}) is True
    assert is_online_trainable_composite({"strict_success_rate": 1.0, "average_score": 0.89}) is False
