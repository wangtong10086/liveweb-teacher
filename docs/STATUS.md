# `liveweb-teacher` 当前阶段进展

更新时间：`2026-03-24`

## 项目状态

`liveweb-teacher` 目前已经从“独立骨架 + generic baseline”推进到“可以为线上主插件族稳定生成一批 strict-eval `score=1.0` teacher 轨迹”的阶段。

当前默认以 `online_teacher_coverage.json` 作为导出门槛，只有通过线上回归门槛的模板会进入 `teacher_sft.jsonl` / `teacher_corrections.jsonl`。

## 已稳定通过线上 3 题回归的模板

- `coingecko_price`
- `coingecko_comparison`
- `coingecko_rank`
- `hackernews_news_summary`
- `hackernews_category_comparison`
- `hackernews_extrema_comparison`
- `taostats_subnet_info`
- `taostats_comparison`
- `taostats_ranking`
- `stooq_currency`
- `stooq_ranking`
- `hybrid_top_performer`
- `hybrid_ranking`

## 当前主要剩余缺口

- `stooq_price`
  - 已到 `2/3`，还差最后一个不稳定样本
- `stooq_comparison`
  - 尚未进入稳定 strict success
- 其余未批量回归的线上模板
  - `coingecko_top_movers / volume / supply / ath / performance`
  - `taostats_analysis / threshold / percentage / range_count / multi_condition / delta`
  - `hackernews_multi_condition_filter`
- 正式组合回归集
  - 当前 `hybrid` 单模板已稳定，但 `stable_composites` 还没有系统化落盘

## 这轮关键技术进展

- 新增线上回归集与 coverage 门槛：
  - [online_teacher_coverage.json](/home/xmyf/liveweb-teacher/docs/online_teacher_coverage.json)
- `stooq` 增加 teacher-side page fallback：
  - CSV API 触发 daily limit 或 negative cache 时，从 quote 页面补采 `close/open/high/low/volume/daily_change_pct`
- `stooq` 的 fallback 逻辑已下沉到 URL-host 级别：
  - `hybrid` 中的 Stooq 子页面也能受益
- 修复了 `stooq_ranking` 对 `(symbol, name)` tuple 直接拼 URL 的 bug

## 当前导出基线

当前默认 trainable 模板列表见：
- [online_teacher_coverage.json](/home/xmyf/liveweb-teacher/docs/online_teacher_coverage.json)

导出规则：
- `teacher_sft.jsonl`
  - 只接受 `trainable_templates`
- `teacher_corrections.jsonl`
  - 只接受有稳定 teacher 解的模板
- `teacher_trajectories.jsonl`
  - 允许保留失败轨迹，但必须保留明确的 failure taxonomy

## 建议的下一步

1. 把 `stooq_price` 从 `2/3` 推到 `3/3`
2. 攻下 `stooq_comparison`
3. 扩 `coingecko / taostats / hackernews` 的剩余线上模板
4. 建正式组合回归集并填充 `stable_composites`
