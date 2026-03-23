# liveweb-teacher 真实 smoke 结果

以下结果均通过 `liveweb-teacher -> liveweb-arena runtime -> liveweb-arena validator/teacher bridge` 的真实链路得到。

当前这一轮已经把代表模板 smoke 集固定下来，并产出了新的 coverage 汇总：

- 汇总文件：[plugin_coverage_partial_v2.json](/home/xmyf/liveweb-teacher/docs/plugin_coverage_partial_v2.json)
- 线上导出门槛文件：[online_teacher_coverage.json](/home/xmyf/liveweb-teacher/docs/online_teacher_coverage.json)

## 已通过 strict success 的代表模板

### 1. `coingecko_price`
- task_id: `170001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`2`
- 结论：`coingecko` 的单币种详情页路径已经稳定可用。

### 2. `taostats_subnet_info`
- task_id: `70001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`3`
- 结论：`taostats` 的 list/detail 组合路径已经可用。

### 3. `hackernews_news_summary`
- task_id: `54910001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`2`
- 结论：`hackernews` 的 news summary 已经可以稳定产出 teacher 轨迹。

### 4. `openmeteo_current`
- task_id: `107000001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`1`
- 结论：`openmeteo` 的单城市 docs URL + GT 补采集链路已打通。

### 5. `openmeteo_comparison`
- task_id: `107010001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`3`
- 结论：双城市对比也已打通，说明 `required_coord_keys` 和 oracle 校验链路可用。

### 6. `arxiv_paper_info`
- task_id: `142340001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`2`
- 结论：`arxiv` 的 listing data 收集已经可触发模板级答案生成。

### 7. `arxiv_category_comparison`
- task_id: `142360001`
- 结果：`success=true`
- strict-eval score: `1.0`
- 轨迹长度：`3`
- 结论：修正 `cat1_code/cat2_code` 后，双分类比较也已经通过 strict success。

## 当前新增通过的线上模板

### 8. `stooq_currency`
- task_ids: `40001`, `40005`, `40009`
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 平均轨迹长度：`2`
- 结论：teacher-side 的 `stooq` page fallback 已经把 currency 模板从 API rate-limit 的 0 分状态拉回到稳定 strict success。

### 9. `stooq_ranking`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 平均轨迹长度：`6`
- 结论：修复 tuple-symbol URL bug 后，`stooq_ranking` 已进入稳定 strict success。

### 10. `coingecko_comparison`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：CoinGecko 的双币种对比已进入稳定 strict success。

### 11. `coingecko_rank`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：CoinGecko 排名类模板已进入稳定 strict success。

### 12. `taostats_comparison`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：Taostats 的双 subnet 对比已稳定。

### 13. `taostats_ranking`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：Taostats 排名类模板已稳定。

### 14. `hackernews_category_comparison`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：Hacker News 分类比较已稳定。

### 15. `hackernews_extrema_comparison`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：Hacker News extrema 类模板已稳定。

### 16. `hybrid_top_performer`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：把 `stooq` fallback 下沉到 URL-host 级别后，`hybrid_top_performer` 已打通。

### 17. `hybrid_ranking`
- task_ids: 线上代表 3 题
- 结果：`3/3 success`
- strict-eval score: `1.0`
- 结论：`hybrid` 的第二个线上模板也已进入稳定 strict success。

## 当前仍未完全通过的模板

### 1. `stooq_price`
- task_ids: `1`, `5`, `9`
- 结果：`2/3 success`
- strict-eval average score: `0.6667`
- failure taxonomy: `stooq_api_data_missing`
- 平均轨迹长度：`2`
- 结论：`stooq_price` 已从完全不可用推进到大部分样本可用，剩余问题集中在个别 symbol 的 API/页面采集不稳定。

### 2. `stooq_comparison`
- task_ids: 线上代表 3 题
- 结果：仍未稳定
- 结论：多资产 Stooq 任务仍是当前 `stooq` 族的主要剩余缺口。

## 当前插件覆盖快照

基于 [online_teacher_coverage.json](/home/xmyf/liveweb-teacher/docs/online_teacher_coverage.json)：

- `coingecko`
  - `strict_success_rate = 1.0`
  - `average_score = 1.0`
- `taostats`
  - `strict_success_rate = 1.0`
  - `average_score = 1.0`
- `hackernews`
  - `strict_success_rate = 1.0`
  - `average_score = 1.0`
- `hybrid`
  - `strict_success_rate = 1.0`
  - `average_score = 1.0`
- `stooq`
  - 当前 trainable 模板子集 `strict_success_rate = 1.0`
  - 但 `stooq_price / stooq_comparison` 仍未完全收尾

## 当前可导出的 trainable templates

当前 coverage 已经把满足线上 strict-success 门槛的模板筛出来了：

- `coingecko_comparison`
- `coingecko_price`
- `coingecko_rank`
- `hackernews_category_comparison`
- `hackernews_extrema_comparison`
- `hackernews_news_summary`
- `hybrid_ranking`
- `hybrid_top_performer`
- `stooq_currency`
- `stooq_ranking`
- `taostats_comparison`
- `taostats_ranking`
- `taostats_subnet_info`

这些模板可以安全进入 teacher SFT 导出；未通过门槛的模板只应保留在 trajectory 调试或 correction 数据中。

## 当前判断

这一轮收尾的核心结论是：

- `coingecko / taostats / hackernews / hybrid` 当前都已经至少有 2 个以上线上模板达到 **3/3 strict success**。
- `stooq_currency` 与 `stooq_ranking` 已稳定通过，`stooq_price` 已提升到 `2/3`。
- `validator bridge` 现在已经支持：
  - 有 validator LLM 配置时走 arena 的 LLM 评判链
  - 无 validator LLM 配置时回退到 oracle exact-match，适合程序化 teacher 冷启动场景
- 目前线上主模板族已经形成一批可安全导出的 teacher 模板，默认导出门槛可直接使用 `online_teacher_coverage.json`。

## 下一步优先级

1. 继续收敛 `stooq`
   - 优先把 `stooq_price` 从 `2/3` 提升到 `3/3`
   - 然后推进 `stooq_comparison`
2. 扩展已通过插件的模板覆盖
   - `coingecko_top_movers / volume / supply`
   - `taostats_analysis / threshold / percentage`
   - `hackernews_multi_condition_filter`
3. 基于当前 `trainable_templates` 开始批量导出第一批 teacher SFT 数据
4. 在现有单模板稳定基础上，开始补正式的组合回归集和 `stable_composites`
