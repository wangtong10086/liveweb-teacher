# LiveWeb Teacher 生成停滞问题分析

## 背景

本文档记录 `liveweb-teacher` 在高并发生成教师轨迹时，出现“生成到一部分样本后长时间没有新样本返回”的问题分析。

本次问题对应的正式生成任务是：

- run 目录：`/data/liveweb_teacher_runs/teacher_dataset_formal_cachehit50_20260324_134208`
- 生成脚本：`/home/xmyf/liveweb-teacher/scripts/generate_teacher_dataset.py`
- 并发配置：
  - `workers = 50`
  - `bucket_window = 17`
  - 目标样本数：
    - `num_task1 = 2000`
    - `num_task2 = 1500`
    - `num_task3 = 500`

问题触发时的直接表象是：

- 成功样本停在 `32` 条附近
- `progress.json` 与 `teacher_sft.jsonl` 长时间不再更新
- 进程仍然存活，没有直接退出
- `btop`/`ps` 中存在大量 Playwright/Chromium 相关进程

## 现象总结

### 1. 生成任务没有退出，但长时间没有新样本

在问题出现时：

- `teacher_sft.jsonl` 行数停在 `32`
- `teacher_trajectories.jsonl` 行数停在 `32`
- `progress.json` 长时间不再增长
- 主 Python 进程仍然存活

这说明：

- 不是脚本异常退出
- 也不是显式崩溃
- 而是进入了某种“任务仍在运行，但没有新的成功样本返回”的状态

### 2. 当前不是失败堆积，而是在途任务堆积

问题发生时，`progress.json` 中的关键信息是：

- `completed_attempts = 32`
- `failures = 0`
- `inflight_by_bucket = 17 / 17 / 17`

这说明：

- 前 32 个已完成的样本全部成功
- 没有失败样本在持续累积
- 但仍有 `51` 个在途任务占着 inflight 槽位

所以这不是“失败太多导致停掉”，而是：

- **剩余任务全部在等待或执行中，但迟迟不收尾**

### 3. 前半段主要是 cache-hot，后半段主要是 network-bound

问题出现时，`progress.json` 中还有：

- `success_by_cache_mode.cache_hot = 26`
- `success_by_cache_mode.network_bound = 6`

这说明：

- 前 32 条样本中，大多数是 cache 已命中的任务
- cache-hot 的样本先快速产出
- 剩余的在途任务更可能是 cache miss 的在线任务

也就是说：

- **不是所有任务都慢**
- 而是 **cache-hot 先完成，network-bound 留下来形成长尾**

## 直接证据

### 1. `generator.log` 最后阶段几乎全是在线 miss

在问题发生前后的日志中，最后一批主要是：

- `stooq.com/q/?s=...` 的 `MISS data - fetching`
- `taostats.io/subnets/...` 的 `MISS data - fetching`
- `Taostats detail body did not become ready`

典型例子：

- `stooq.com/q/?s=jpm.us`
- `stooq.com/q/?s=nvda.us`
- `stooq.com/q/?s=xom.us`
- `taostats.io/subnets/19`
- `taostats.io/subnets/1`
- `taostats.io/subnets/63/chart`

这说明在后半段：

- 真正卡住系统的不是 cache-hit
- 而是 `stooq` / `taostats` 的在线 miss 路径

### 2. 同一冷 URL 被重复 miss

对 `generator.log` 中 `MISS data - fetching` 的 URL 进行统计后，重复最多的有：

- `stooq.com/q/?s=jpm.us`：`3` 次
- `stooq.com/q/?s=nvda.us`：`2` 次
- `stooq.com/q/?s=xom.us`：`2` 次

这说明：

- 多个 teacher task 并不是访问完全不同的页面
- 它们会同时打到相同的冷 URL
- 这为后续的文件锁争用、域名级排队提供了直接证据

### 3. 进程没有死掉，但大量浏览器相关进程处于等待状态

问题发生时：

- 主进程 `python3 scripts/generate_teacher_dataset.py` 处于 `ep_poll` 或 `futex_wait`
- 大量 Playwright `node` 进程处于 `ep_poll`
- 大量 Chromium 子进程常驻

这说明：

- 不是简单的 CPU 忙等
- 也不是进程退出
- 更像是：
  - 事件循环在等 I/O
  - 浏览器在等页面或内部事件
  - 整个系统进入了长尾等待

## 当前 cache 设计如何工作

理解这个问题，必须先理解 `liveweb-arena` 的 cache 机制。

### 1. cache mode 的基本思路

在 `Actor(use_cache=True)` 时，系统不是让浏览器自由访问互联网，而是：

1. 浏览器导航请求被 `CacheInterceptor` 拦截
2. interceptor 先让 `CacheManager` 检查本地/共享 cache
3. 若命中，就直接 `route.fulfill(...)` 把缓存的 HTML 喂给浏览器
4. 若 miss，则在 cache 层执行一次受控的“页面预取 + API 数据抓取”
5. 抓取完成后，将页面快照和 API 数据绑定到 `GTCollector`

所以这个 cache 不是普通浏览器缓存，而是：

- **页面 HTML**
- **accessibility tree**
- **API ground-truth data**

三者一起缓存的评测快照系统。

### 2. 每个 URL 会落成一个单独目录

每个 URL 映射到一个 cache 目录，目录里至少有：

- `page.json`
- `.lock`

其中：

- `page.json` 存 `html + api_data + accessibility_tree + fetched_at`
- `.lock` 用于多进程/多任务互斥更新

### 3. cache miss 不是轻量读写，而是重型浏览器抓取

对一个 miss URL，`CacheManager._ensure_single()` 的真正 fetch 会做：

1. 启动或复用 Playwright browser
2. 新建 context
3. 新建 page
4. `page.goto(url, timeout=60000, wait_until="domcontentloaded")`
5. 尝试 `networkidle`
6. 调插件 `setup_page_for_cache`
7. 做若干 scroll / wait
8. 抓 HTML 和 accessibility tree
9. 与 `plugin.fetch_api_data(url)` 并行或配合获取 API 数据
10. 最后写回 `page.json`

也就是说，cache miss 的临界路径很重，不是简单的 HTTP 请求。

## 深层原因分析

## 1. 这不是典型硬死锁

当前没有发现这些典型硬死锁信号：

- `Could not acquire lock ... within 60s`
- `TimeoutError`
- 明确的 lock acquisition fatal
- 主线程与子线程相互等待的闭环

`strace` 看到的是：

- 主线程长期在 `futex` / `epoll_wait`
- 事件线程和子进程长期在 `epoll_wait`

因此更合理的结论是：

- **不是硬死锁**
- 但存在高概率的 **应用层活锁 / 饥饿**

## 2. 当前实现把 cache miss 的长操作包进了锁和排队点

### URL 级文件锁

同一个 URL 的 cache miss，会先争 `.lock`：

- `async_file_lock_acquire(lock_path, timeout=60.0)`

关键问题不是“有锁”，而是：

- **拿到锁之后才做完整 fetch**

这意味着：

- 第一个抢到锁的任务会在锁内做完整浏览器抓取
- 后续相同 URL 的任务都要在外面等

因为 fetch 非常重，锁持有时间会很长，所以容易形成 lock convoy。

### 域名级 semaphore

`CacheManager` 还有域名级并发限制：

- 默认 domain limit：`2`
- `stooq` 特殊地默认是：`1`

这意味着：

- 所有 `stooq` miss，在同一个 `CacheManager` 实例内本质上是串行的

### 全局 prefetch interval

每个 `CacheManager` 还有：

- `_PREFETCH_INTERVAL = 1.0`

即：

- 连续 miss fetch 之间，会主动 sleep 以避免触发站点限流

这会进一步拉长 miss 路径。

## 3. `liveweb-teacher` 当前是“每个 task 自建一套 runtime”

这是这次问题最关键的一层放大器。

当前生成器不是共享一个 `Actor/CacheManager/Browser` 池，而是：

- 每个 task 在 `_solve_task()` 里新建一个 `LiveWebArenaAdapter`
- `LiveWebArenaAdapter` 在初始化时又新建一个 `Actor`
- `Actor` 再新建一个新的 `CacheManager`
- `CacheManager` 再维护自己的 browser、自己的 `_global_fetch_semaphore`、自己的 `_domain_semaphores`

后果是：

- 不是一个全局 cache fetch 子系统在服务 50 个任务
- 而是 **50 套相互独立的 cache/browser 子系统**

这会导致几个严重问题：

### a. 同域限流失去“全局协调”

每个 `CacheManager` 自己认为：

- `stooq` 只允许 1 个并发

但这是**实例内的 1 个**，不是全局 1 个。

于是系统整体上仍然可能出现：

- 多个 `CacheManager` 各自同时去打 `stooq`

### b. 同 URL 去重只发生在文件锁层，不发生在任务调度层

teacher 生成器不会在调度层做：

- “这个 URL 正在被别的任务 warm，先等一下”

而是让多个任务直接下沉到：

- `.lock`
- browser fetch

这一层才发生去重

这会让大量任务在很深的慢路径上排队，而不是在上游轻量等待。

### c. 浏览器实例数暴涨

由于每个 task 都可能拉起自己的 browser/context/page：

- Playwright `node` 和 Chromium 相关进程数可以轻易上到几百

这会引入额外成本：

- 浏览器启动/维护
- IPC
- 文件描述符
- 系统调度开销

## 4. 当前现象更像“活锁/饥饿”而不是慢任务单点

为什么说像活锁/饥饿：

- cache-hot 的 26 条先很快完成
- 后面剩余任务几乎全是 network-bound miss
- 这些 miss 任务集中在：
  - `stooq`
  - `taostats`
- 它们共同占满 inflight：
  - `17 / 17 / 17`
- 新任务无法进入
- 旧任务又因为排队和长 fetch 很久不结束

于是系统表现成：

- 有很多活动任务
- 也有很多浏览器进程
- 但长期没有新的完成样本

这正是典型的应用层饥饿/活锁特征：

- 系统不是完全停止
- 但有效产出几乎归零

## 为什么“一条轨迹不该花这么久”这个判断是对的

是对的。

当前问题并不是：

- 单条 teacher 轨迹本身逻辑复杂到要十几分钟

而是：

- **一批轨迹同时被拖进 cache miss 的慢路径**
- **它们互相争同一批 URL、同一批站点容量、同一类浏览器资源**

所以你看到的不是“单轨迹慢”，而是：

- **批量任务在底层预取层排队**

## 当前最合理的问题表述

可以把当前问题表述为：

> 在 `liveweb-teacher` 的高并发生成模式下，teacher task 不是共享一个全局 cache/browser 预热层，而是每个 task 自建 `Actor/CacheManager/Browser`。当大量任务同时命中同一批冷 URL 时，请求会在 `CacheManager` 的重型 miss 路径中竞争文件锁、域名级 semaphore、浏览器抓取资源与站点反爬窗口。由于该慢路径持锁时间长、任务层没有 URL 去重或冷 URL 订阅机制、且 inflight 槽位只有任务完成后才释放，系统最终表现为大量任务持续活跃但长时间没有新样本返回。这更接近应用层活锁/饥饿，而不是传统硬死锁。  

## 已知不是主因的项

当前没有证据表明以下是主因：

- prompt 序列化不一致
- `score == 1.0` 导出门槛过严
- 样本失败堆积
- 典型线程级死锁
- 显式 lock timeout 抛出

这些问题与本次“停在 32 条附近”的现象不匹配。

## 后续修复方向

### 方向 1：URL 级去重调度

在 teacher 生成器层做：

- 如果多个任务要访问同一个冷 URL
- 只允许一个任务真正进入 warm/fetch
- 其他任务等待结果复用

这会把等待从“深层 browser/cache miss 路径”前移到“轻量调度层”。

这是最小改动且最贴近当前根因的方案。

### 方向 2：共享 `Actor/CacheManager/Browser` 池

不要每个 task 自建一套 runtime。

而是：

- 固定少量 worker runtime
- 在 worker 内复用 `Actor`
- 复用 `CacheManager`
- 复用 browser

这样：

- 域名级限流才真正有意义
- cache miss 预热才是集中式的

### 方向 3：把 cache miss 预热从任务执行里拆出来

把在线 miss 路径改成两段：

1. 先独立预热 URL
2. 预热成功后再下发 teacher task

这样 teacher task 自己就不会长时间卡在 miss 路径里。

### 方向 4：再考虑并发和 timeout

在没有解决上面几个结构问题前：

- 简单降并发
- 简单加 timeout

只能缓解症状，不能解释或消除根因。

## 当前结论

当前问题最准确的结论是：

- **不是硬死锁**
- **很可能是高并发下 cache miss 预取层的应用层活锁/饥饿**
- 根因在于：
  - 每个 task 自建 runtime
  - 相同冷 URL 缺少调度层去重
  - miss 路径持锁和持资源时间长
  - inflight 只在任务完成后才释放

因此，若要从根上修掉这类问题，最值得优先推进的是：

1. URL 级去重调度  
2. 共享 runtime/browser/cache 池  
3. 将 miss 预热与 teacher task 执行解耦  

