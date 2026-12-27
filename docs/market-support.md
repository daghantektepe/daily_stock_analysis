# 市场支持与边界

## 日本/韩国个股 suffix-only MVP（Issue #1718，Refs #1718）

当前阶段支持手动输入日本、韩国股票的 Yahoo Finance 后缀代码，进入既有个股分析、历史保存和基础报告展示链路。Web 自动补全内置一批常用日股/韩股种子索引，支持按 suffix 代码、中英文名称或常用别名搜索。

支持格式：

- 日本：`7203.T`、`6758.T`
- 韩国 KOSPI：`005930.KS`
- 韩国 KOSDAQ：`035720.KQ`

约束与边界：

- 手动输入裸代码时会先检索本地/远程股票池；若 `005930`、`000660` 等裸码命中 `005930.KS`、`000660.KS` 等日韩条目，则按命中的市场提交分析；若股票池未命中，仍按既有 6 位数字代码规则默认落到 A 股语义，并保留为可追踪的跨市场歧义边界。
- 日股/韩股 suffix 识别已集中到共享市场代码工具，数据源路由、Prompt 市场识别、交易日历和股票索引裸码解析复用同一组规则，减少后续市场扩展时的规则漂移。
- 日股/韩股日线和基础实时/近实时行情只走 `YfinanceFetcher`，不尝试 AkShare、Tushare、Efinance、Pytdx、Baostock 等 A 股专属数据源；yfinance 报价会尽量带上 `market`、`currency`、`data_quality`、`missing_fields` 等质量元数据。
- 基本面复用既有 offshore yfinance 轻量路径；A 股专属资金流、龙虎榜、板块等能力按 `not_supported` 降级，offshore 基本面上下文也会标记 provider、as_of、data_quality 和缺失块。
- 报告 Prompt 已增加日股/韩股市场语义，避免套用 A 股涨跌停、北向资金、龙虎榜、融资融券等概念。
- 交易日历注册 `jp: XTKS / Asia/Tokyo` 与 `kr: XKRX / Asia/Seoul`。日股常规阶段可识别盘前、盘中、午休、15:25-15:30 收盘集合竞价、盘后与非交易日；韩股常规阶段可识别盘前、盘中、15:20-15:30 收盘集合竞价、盘后与非交易日。若本地 `exchange-calendars` 版本缺少对应日历，既有 fail-open/fail-closed 语义保持不变。

兼容性与回退说明（针对结构化检测命中项）：

- `#1815` 本次仅新增 `yfinance` 报价/基本面上下文中的可选字段元数据（如 `market`、`currency`、`data_quality`、`missing_fields`、`provider`），未改动 LLM provider/model/base URL、配置 Schema、运行时环境变量、数据库字段、存量缓存序列化或消息协议版本。
- 与本条 PR 相关的配置语义上，未新增或替换 provider、model、base URL，未新增配置清理/迁移分支；已保存配置仍保持原样，回退方式为回退该提交。
- 外部 API 边界仍仅限既有 `yfinance` fetch 路径（含 `Ticker`/`history`/`fast_info`）与既有兜底逻辑；没有新增或迁移 API 网关/host，`YFINANCE_PRIORITY` 是唯一受影响的可见参数。JP/KR 主指数与 Yahoo symbol 对应如下（可核验）：
  - 日经225：`^N225`（<https://finance.yahoo.com/quote/%5EN225/>）
  - 东证指数：`^TOPX`（<https://finance.yahoo.com/quote/%5ETOPX/>）
  - KOSPI：`^KS11`（<https://finance.yahoo.com/quote/%5EKS11/>）
  - KOSDAQ：`^KQ11`（<https://finance.yahoo.com/quote/%5EKQ11/>）
  - 依赖版本：`requirements.txt` 中 `yfinance>=0.2.0`，回归覆盖路径见 `tests/test_yfinance_jp_kr_indices.py` 与 `tests/test_yfinance_hk_indices.py`。
- 兼容性与回退：`MARKET_REVIEW_REGION` 会保留合法逗号子集（如 `cn,us`）并保持 `both` 全量行为，非法值或空值回退到 `cn`，不会清空或迁移已保存配置。
- 运行时边界：JP/KR 指数按 market_review 的 fail-open 约定逐项抓取；单项失败不会阻断其余指数与其他市场；当两个市场均无可用主指数行情时返回本地可见 `None/空`，主流程继续可按其余市场输出或直接降级。
- 兼容性验证依据：行情/基本面上下文在 `data_provider/base.py` 与 `realtime_types.py` 中按现有 `getattr`/可选字段约定向下游透传，不强制读写新增字段；无配置迁移脚本，未观察到 provider/model/base URL fallback 路径变更。
- 回退方式：若新增元数据字段在某端产生兼容问题，可先忽略这些字段并按既有市场判定+行情展示链路运行；必要时回滚本次提交或通过移除 `jp/kr` `MarketSymbol` 及路由扩展恢复旧行为。

不承诺项：

- 不承诺实时行情；Yahoo Finance 数据可能延迟或字段缺失。
- 不承诺完整基本面、行业/板块、市场宽度或涨跌家数。JP/KR 大盘复盘 v1 仅提供主要指数、新闻线索与模板/LLM 复盘，不提供日韩市场宽度或板块排行。
- 不承诺完整日韩全市场股票列表；Web 自动补全当前仅覆盖仓内种子索引中的常用标的（已扩充至各 30 只左右的头部标的），未命中时仍可手动输入 suffix 代码。
- 不补齐 Portfolio 的 JPY/KRW 汇率、成本、市值完整口径；相关字段仅放开市场类型以避免前后端校验拒绝。

回滚方式：移除 `jp/kr` 市场识别、交易日历注册、YFinance 路由扩展、Web/API 类型放行、`scripts/stock_index_seeds/` 日韩种子索引，并删除本文档中的能力声明。

## 日本/韩国大盘复盘 v1（Issue #1815 Phase 2）

大盘复盘 `MARKET_REVIEW_REGION` 新增 `jp` 与 `kr`，并纳入 `both` 的多市场顺序：`cn,hk,us,jp,kr`。

支持范围：

- `jp`：通过 Yahoo Finance 获取日经225 `^N225` 与东证指数 `^TOPX`，输出日股大盘复盘。可复核页面：
  - `^N225`：<https://finance.yahoo.com/quote/%5EN225/>
  - `^TOPX`：<https://finance.yahoo.com/quote/%5ETOPX/>
- `kr`：通过 Yahoo Finance 获取 KOSPI `^KS11` 与 KOSDAQ `^KQ11`，输出韩股大盘复盘。可复核页面：
  - `^KS11`：<https://finance.yahoo.com/quote/%5EKS11/>
  - `^KQ11`：<https://finance.yahoo.com/quote/%5EKQ11/>
- Web 设置页通过 `MARKET_REVIEW_REGION` 文本框输入逗号分隔子集（如 `cn,jp`、`cn,us,jp,kr`）；交易日检查会按 `XTKS / Asia/Tokyo` 与 `XKRX / Asia/Seoul` 过滤 `both` 中当日开市市场。
- 复盘策略、新闻搜索词、Prompt 市场语义和中英文通知标题均按 JP/KR 独立 profile 处理。

说明（兼容性与验收口径）：

- 线上数据可用性来自 Yahoo Finance 指数页面与接口契约，当前实现仅覆盖 `data_provider/yfinance_fetcher.py` 的指数路由与降级行为；不对实时行情连通性作稳定性承诺。
- 与该条目标相关的本地自动化验证默认使用离线回归：`tests/test_yfinance_jp_kr_indices.py`、`tests/test_yfinance_hk_indices.py`（共性映射/回退）与 `tests/test_trading_calendar.py`（交易日过滤）。如果要补充实时可用性复核，可在联网环境直接访问上述 Yahoo Finance 页面进行一次性抽检。

- 外部兼容性边界（当前实现默认假设）：
  - 数据源：`yfinance`（版本下限 `requirements.txt` 中的 `yfinance>=0.2.0`）
  - 长期约束：`^N225`、`^TOPX`、`^KS11`、`^KQ11` 必须在 Yahoo Finance 端有可检索 quote 页面；无法检索视为索引级不可用，由 `market_review` fail-open 机制退化到已有市场输出，不中断主流程。
- 兼容验证（可复核）：
  - <https://finance.yahoo.com/quote/%5EN225/>
  - <https://finance.yahoo.com/quote/%5ETOPX/>
  - <https://finance.yahoo.com/quote/%5EKS11/>
  - <https://finance.yahoo.com/quote/%5EKQ11/>
  - 可复现联机复核命令（选做）：
```bash
python - <<'PY'
from yfinance import Ticker
for symbol in ("^N225", "^TOPX", "^KS11", "^KQ11"):
    data = Ticker(symbol).history(period="5d")
    print(symbol, "rows", len(data))
PY
```

边界：

- JP/KR 大盘复盘 v1 不提供涨跌家数、涨跌停、行业/板块排行或资金流统计；结构化 payload 中 `breadth` 仍只在有市场宽度数据时出现。
- 单一 JP/KR 指数拉取失败按既有 yfinance fail-open 逻辑跳过，不拖垮其它指数或其它市场。
- 如果 `exchange-calendars` 缺少对应交易所日历，继续沿用既有交易日 fail-open/fail-closed 语义。

回滚方式：从 `MARKET_REVIEW_REGION` 合法值、Web 设置枚举、MarketProfile/MarketStrategy、`_MARKET_REVIEW_MARKETS` 和本文档中移除 `jp` / `kr`。

## 台湾个股支持（suffix-only，Issue #1772 / #1777）

当前阶段支持手动输入台湾股票的 Yahoo Finance 后缀代码，进入既有个股分析、历史保存、报告渲染、DecisionSignal、Portfolio 和 Intelligence 链路。TWSE 上市股票使用 `.TW` 后缀，TPEx 上柜（柜买）股票使用 `.TWO` 后缀，二者折叠为同一 `tw` 市场标签。

近期台股链路已从早期 MVP 收敛为一等个股分析市场：市场识别、数据路由、交易日历/市场阶段、YFinance 日线与基础行情、主要指数、服务层/API/Web 市场枚举、TWD 币种标注、三大法人报告区块与 LLM prompt 消费均已接入。仍需保留的边界是：台股股票池种子/自动补全、大盘复盘 `MARKET_REVIEW_REGION=tw`、Market Light 大盘红绿灯告警和完整台股市场宽度/板块排行尚未纳入。

支持格式：

- 上市（TWSE）：`2330.TW`、`0050.TW`
- 上柜（TPEx / 柜买）：`6488.TWO`、`5483.TWO`
- 代码 base 为 4-6 位数字（普通股 4 位，ETF/其他至 6 位，如 `00878.TW`、`006208.TW`），较日股 `.T` 的 4-5 位更宽。

约束与边界：

- **严格 suffix-only**：裸 `2330`、`00878` 等不带后缀的代码不会进入台股语义（`detect_market` / `get_market_for_stock` 仅在显式 `.TW`/`.TWO` 后缀时返回 `tw`）。当前未内置台股股票索引/种子解析，Web 自动补全不承诺完整台股股票池；未命中时请手动输入完整 suffix 代码。
- 台股日线和基础实时/近实时行情只走 `YfinanceFetcher`，不尝试 AkShare、Tushare、Efinance、Pytdx、Baostock 等 A 股专属数据源。
- 基本面复用既有 offshore yfinance 轻量路径；`institution` 区块额外消费台股三大法人资料并渲染到报告，A 股专属资金流、龙虎榜、板块等能力按 `not_supported` 降级。
- 报告 Prompt 已增加台股市场语义（新台币、三大法人、TWSE/TPEx ±10% 涨跌停），并将三大法人净买卖超注入 LLM 分析上下文，避免套用 A 股北向资金、龙虎榜等概念。
- 交易日历注册 `tw: XTAI / Asia/Taipei`。TWSE 为 09:00–13:30 连续交易、无午休；收盘集合竞价 13:25–13:30 已按 5 分钟启发式窗口建模（`_CLOSING_AUCTION_WINDOW_MINUTES["tw"]=5`，`market_phase` 可返回 `closing_auction`）。JP/KR 也已按常规交易时段补齐收盘集合竞价窗口（JP 15:25-15:30、KR 15:20-15:30）。若本地 `exchange-calendars` 版本缺少对应日历，既有 fail-open/fail-closed 语义保持不变。
- 主要指数提供加权指数 `^TWII` 与柜买指数 `^TWOII`。
- 三大法人买卖超（institutional flows）资料层：`TwInstitutionalFetcher`（`data_provider/tw_institutional_fetcher.py`）提供上市（TWSE T86，legacy `rwd` 端点）/ 上柜（TPEx OpenAPI）每日外资·投信·自营商·三大法人买卖超（单位：**股数**；按日期+市场做单日全市场缓存再过滤个股，TPEx 民国年转西元有单测覆盖）。接口失败/限流/空响应/字段缺失一律 **fail-open** 返回无数据，不中断分析；仅对 `.TW`/`.TWO` 生效，不改动现有市场流程。资料来源为政府开放资料，采「政府资料开放授权条款第 1 版」(OGDL v1，允许商用与再散布，需标示来源)。
- 三大法人 fetcher 已具备并发缓存防击穿和按 TWSE/TPEx 分流的熔断保护；TPEx OpenAPI 仅服务最新交易日，传入与服务日期不符的明确日期会 fail-open 返回无数据，避免错日资料静默进入报告。
- 台股财务金额会使用 TWD -> 「新台币」标注，避免落入 A 股语境下的默认「元」。

不承诺项：

- 不承诺实时行情；Yahoo Finance 数据可能延迟或字段缺失。
- 不承诺完整基本面、行业/板块、市场宽度、涨跌家数或台股大盘复盘；`MARKET_REVIEW_REGION` 仍只接受 `cn/hk/us/jp/kr/both` 或这些市场的逗号子集。
- 台股股票索引/种子和 Web 自动补全仍未完整接入；告警 MarketRegion 与后端 Market Light 告警仍为 `cn/hk/us`，未含 `tw`。
- 不补齐 Portfolio 的 TWD 汇率、成本、市值完整口径；台股 Portfolio 当前属于 partial valuation 市场。

回滚方式：移除 `tw` 市场识别、交易日历注册、YFinance 路由扩展、三大法人资料层/报告消费、TWD 标注、服务层/API 市场枚举及前端市场类型放行，并删除本文档中的能力声明。

## 土耳其（Borsa Istanbul）个股支持（suffix-only）

当前阶段支持手动输入伊斯坦布尔证券交易所（Borsa Istanbul，BIST）股票的 Yahoo Finance `.IS` 后缀代码，进入既有个股分析、历史保存、报告渲染、DecisionSignal、Portfolio 和 Intelligence 链路，市场标签为 `tr`。

支持格式：

- 个股：`THYAO.IS`、`ASELS.IS`、`GARAN.IS`、`A1CAP.IS`
- 指数：`XU100.IS`（BIST 100）、`XU030.IS`（BIST 30）可作为普通 suffix 代码进入个股分析链路
- 代码 base 必须以字母开头，为 3-6 位字母数字（BIST 代码以字母为主，少数含数字，如 `A1CAP`）；`1234.IS`、`AB.IS` 等不合法 base 会被拒绝。

约束与边界：

- **严格 suffix-only**：裸 `THYAO` 等不带 `.IS` 后缀的代码仍按美股 ticker 语义处理（字母代码与美股命名空间冲突），`suffix_base_lookup_allowed` 对 `tr` 返回 False。
- 后缀规则集中在 `src/services/market_symbol_utils.py` 的 `SuffixMarketSpec("tr", ("IS",), (), base_pattern)`；`SuffixMarketSpec` 新增可选 `base_pattern`，仅对字母数字 base 的市场生效，JP/KR/TW 的数字长度规则保持不变。
- 日线和基础实时/近实时行情只走 `YfinanceFetcher`，不尝试 A 股专属数据源；基本面复用 offshore yfinance 轻量路径，`institution`、`capital_flow`、`dragon_tiger`、`boards` 按 `not_supported` 降级。
- 报告 Prompt 增加土耳其市场语义：高通胀下名义涨幅与实际回报的区分、土耳其里拉（TRY）汇率、土耳其央行（TCMB）利率决议、外资持股与资金流、KAP（公开披露平台）公告、BIST ±10% 日内价格限制与 T+2 结算，并明确不要套用北向资金、龙虎榜、融资融券等 A 股概念。
- 交易日历注册 `tr: XIST / Europe/Istanbul`。连续交易 10:00–18:00；BIST 收盘集合竞价在日历收盘（18:00）之后进行，因此 `_CLOSING_AUCTION_WINDOW_MINUTES["tr"]=0`，18:00 后直接进入 `postmarket`。土耳其法定节假日（如 10 月 29 日共和国日）由 `exchange-calendars` 识别为非交易日。
- 报告中的财务金额以 TRY 计价时标注为「土耳其里拉」，避免落入 A 股默认「元」。
- Portfolio 新建 `tr` 账户时默认币种为 `TRY`；`tr` 属于 partial valuation 市场（实时报价 best-effort、汇率与成本口径部分支持）。
- 股票索引与 Web 自动补全：`scripts/fetch_kap_stock_list.py` 从 KAP 上市公司列表生成 `scripts/stock_index_seeds/stock_list_tr.csv`（约 800 个 BIST 代码，土耳其语大小写规范化名称、代码 / 简称 / 无土耳其字符 ASCII 别名），`python scripts/generate_index_from_csv.py --merge-markets TR` 仅重建 TR 条目并合并进 `stocks.index.json`，无需 A/港/美 CSV。自动补全按 `.IS` 代码、裸代码别名（如 `THYAO`）、土耳其语名称或 ASCII 名称（如 `turk hava yollari`）搜索，选中后始终提交 `.IS` 代码；后端股票名称优先使用 KAP 官方公司名称。裸代码仍不会被自动改写为 `.IS`。
- KAP 公司公告：`KapDisclosureFetcher`（`data_provider/kap_fetcher.py`）读取 KAP（Kamuyu Aydınlatma Platformu）网站使用的公开 JSON 端点（`/tr/api/company/items/IGS/A` 公司列表、`/tr/api/disclosure/members/byCriteria` 公告查询），无需 key。仅保留公司自身发布的「Özel Durum Açıklaması」(ODA) 与「Finansal Rapor」(FR)，跳过 MKK/Takasbank 等结算类 `DKB` 通知；默认回看 14 天、最多 8 条，按发布时间倒序，并附 `https://www.kap.org.tr/tr/Bildirim/<index>` 原文链接。公告作为不可信背景证据追加到传统分析与 Agent 分析的 `news_context`，同时以 `dimension=announcements`、`provider=KAP` 写入新闻情报表，供报告页资讯区展示。
- KAP 公告正文与事件标签：对最近 3 条公司「Özel Durum Açıklaması」读取公告页面（`/tr/Bildirim/<index>`），从表单字段（如合同金额、交易对手、对公司经营的影响）或「Ek Açıklamalar」自由文本中提取土耳其语要点（含金额 / 比例的字段优先，去除标记字段、「Hayır」答复与套话，长说明保留开头及含金额 / 结果的句子，约 800 字以内），以 `Details:` 行附在公告下方；页面按公告编号缓存（公告发布后不变）。每条公告按主题 / 标题 / 正文打事件标签（earnings、dividend、buyback、ownership、contract、regulatory、circuit_breaker 等，与多源新闻共用规则；财报类 `FR` 固定为 earnings）。
- 其他机构发布的 `DKB` 通知只保留两类且最多 3 条：Borsa Istanbul 的个股熔断（Pay Bazında Devre Kesici）/ VBTS 等交易措施，以及 MKK「转为可在交易所交易类型」的股份转换通知（大股东出售前常见步骤）；Takasbank 违约处理、通用 SPK 交易禁令名单等结算类通知继续跳过。
- KAP 公告监控：`scripts/kap_watch.py`（`KAP_WATCH_INTERVAL_SECONDS` / `KAP_WATCH_HOURS`）在伊斯坦布尔时间活跃时段轮询 `.IS` 股票，新出现的重要公告（按事件标签判定）附正文要点推送到已配置通知渠道；首次轮询只记录已有公告，状态存于 `data/kap_watch_state.json`。
- 模拟交易基准：`.IS` 模拟交易按相同日期与金额复制到 BIST 100 计算超额收益，并按当日 USD/TRY 计算美元口径收益（`benchmarks` 字段 / `scripts/paper_trading_report.py`），行情取自 Yahoo Finance，缺失时对应指标为空。
- KAP 链路 **fail-open**：网络错误、限流、返回结构变化或未知代码一律返回空结果，不中断主分析；公司列表缓存 24 小时、公告缓存 15 分钟，连续 3 次失败后熔断约 5 分钟。KAP 官方 API（MKK）需要 key 与 IP 白名单，本实现使用的是网站端点，结构可能无预告变化。当前不新增开关，回滚方式为 revert 对应代码。
- 新闻检索：`.IS` 代码在 `SearchService` 中按 foreign 股票处理，使用英文检索维度，不再套用中文 A 股检索词。Intelligence 内置 `tr` 市场 RSS 模板：Anadolu Ajansı Ekonomi、Dünya Gazetesi、Bloomberg HT。
- 土耳其多源新闻交叉验证：`TrNewsHub`（`data_provider/tr_news_hub.py`）无需 key，按代码 / 公司名查询 Google News Türkiye 搜索 RSS（聚合数十家土耳其媒体并标注发布方），并读取 15 个公开经济频道 RSS（Bloomberg HT、AA、Dünya、Ekonomim、Paratic、BorsaGündem、Ekonomist、Investing.com Türkiye、Habertürk、Sözcü、Cumhuriyet、Yeni Şafak、Haber Global、CNN Türk、TRT Haber）。处理步骤：
  - 相关性：仅保留标题中出现代码（大写）或公司 / 品牌名的条目（约 50 家大型股有人工品牌别名，如 THY、Garanti BBVA、Erdemir；其余从 KAP 公司名推导），丢弃体育 / 赞助噪音（以公司命名的球队）与 KAP 镜像标题（KAP 由 `KapDisclosureFetcher` 直接读取，避免重复计数）。
  - 聚类：同一事件的不同媒体标题合并为一个 story（标题词干 / 数字重合；业绩、分红、配股、回购、股权变动、监管、评级、目标价、经纪商资金流等一次性事件在 36 小时内按事件类型合并；合同类不按事件合并）。同一媒体的不同名称（如 `Paratic` / `Paratic Haber`）只计一次。
  - 来源分级：官方机构 > 一线财经媒体 > 主流媒体 > 小型网站 / 博客；验证等级 `OFFICIAL`（官方来源或主流媒体引用 KAP 披露）/ `CONFIRMED`（含一线财经媒体的 2+ 家，或 3+ 家主流以上媒体）/ `REPORTED`（单家一线或主流媒体，或 3+ 家小站）/ `WEAK`（仅小站）/ `RUMOR`（半数以上标题含 iddia、kulis、duyum 等传闻措辞且无官方来源）。
  - 输出：按等级、媒体数、时间排序的前 12 个 story（含事件标签、媒体列表、时间跨度与多条代表标题，便于模型发现媒体分歧），外加按「土耳其政策 / 汇率 / 通胀 > BIST > 海外」排序的 36 小时宏观标题；作为不可信背景证据追加到传统分析与 Agent 分析的 `news_context`，并以 `dimension=latest_news`、`provider=TrNewsHub` 写入新闻情报表。`MARKET_REVIEW_REGION=tr` 的大盘复盘把前 4 条宏观 story 放在搜索新闻之前（无搜索服务时也可用）。
  - **fail-open**：每个来源独立超时（10 秒）、2 MB 上限与熔断（连续 3 次失败约 5 分钟）；成功结果缓存 10 分钟、失败缓存 1 分钟，并发分析共享同一次下载。只保存标题、短摘要与链接，不抓取正文；Midas 等应用页面不抓取（其文章经 Google News 进入）。当前不新增开关，回滚方式为 revert 对应代码。

不承诺项：

- 不承诺实时行情；Yahoo Finance 的 BIST 数据可能延迟或字段缺失。
- BIST 大盘复盘 v1：`MARKET_REVIEW_REGION=tr`（或与其他市场组合，如 `us,tr`）通过 Yahoo Finance 获取 BIST 100 `XU100.IS`、BIST 30 `XU030.IS`、银行指数 `XBANK.IS` 与美元/里拉 `TRY=X`，使用土耳其市场 profile / 策略蓝图（指数同向、银行股确认、里拉与 TCMB 利率路径、名义涨幅与里拉贬值区分）；交易日按 `XIST` 过滤。`both` 保持原有五市场含义（cn,hk,us,jp,kr），**不包含 `tr`**，需显式填写，避免既有用户被静默增加复盘与推送。
- 不提供 BIST Market Light 告警、市场宽度、涨跌家数或板块排行。
- KAP 正文只解析最近 3 条公司公告的页面文字，不解析附件（如财报 PDF、投资者演示）；页面模板变化时该条公告仅保留标题。
- 多源新闻只基于标题做规则化聚类与分级，不判断新闻真伪或利好利空；部分站点改版后 RSS 地址可能失效（该来源自动降级为空）。验证等级衡量的是「多少可信媒体报道了同一说法」，转载同一通讯社稿件不代表独立核实。

回滚方式：移除 `market_symbol_utils` 中的 `tr` 规则与 `base_pattern` 扩展、`XIST` 交易日历注册、YFinance/DataFetcherManager 路由扩展、`market_context` 土耳其语义、TRY 币种标注、服务层/API 市场枚举及前端市场类型放行，并删除本文档中的能力声明。

## 日本/韩国 Portfolio 与 Market Light 边界（Issue #1815 Phase 3）

Portfolio 允许 JP/KR 账户、交易和持仓快照进入现有链路，但会将账户/持仓快照标记为 `data_quality=partial`，并通过 `limitations` 明确 `realtime_quote_best_effort`、`fx_and_cost_basis_partial`、`sector_and_risk_metrics_limited`；不承诺 JPY/KRW 汇率、成本、市值、行业集中度或组合风险指标完整口径。

- JP/KR 账户、交易、现金流水和公司行动 API 保持可创建/查询；当前不新增 JPY/KRW 汇率源、税费模型、交易单位/最小变动价位校验或行业映射。
- Market Light 快照和 Market Light 告警仍只支持 `cn` / `hk` / `us`。
- Web 告警市场下拉不展示 `jp` / `kr`；后端 `normalize_market_region()` 对 `jp` / `kr` 返回显式 unsupported 错误。
- Web 设置页中 `MARKET_REVIEW_REGION` 从固定枚举下拉收敛为自由文本输入，用于保存 `cn,us,jp`、`cn,hk,us` 等逗号分隔子集；该 UI 变化只影响大盘复盘配置，不影响 Market Light 告警市场枚举。
- `MARKET_REVIEW_REGION` 既有 `cn`、`hk`、`us` 可原样保留；若用户希望维持 JP/KR 扩展前 `both` 对应的三市场复盘边界，应改为 `cn,hk,us`；只有希望纳入五市场复盘时才继续使用 `both` 或显式配置 `cn,hk,us,jp,kr`。
- 该轮边界收敛不改动 LLM Provider / Model / Base URL 的持久化语义，也不执行默认模型、运行时配置清理或回写；配置更新仍是**原子 upsert**（`ConfigManager.apply_updates`），保存/导入只写入提交的键，未提交的 `LITELLM_MODEL`、`LITELLM_FALLBACK_MODELS`、`AGENT_LITELLM_MODEL`、`VISION_MODEL`、`OPENAI_BASE_URL` 等旧值保留不清空。
- 可直接核验的配置兼容证据：本轮未新增或替换外部 provider/model/Base URL，仍沿用 LiteLLM OpenAI-compatible 路由（<https://docs.litellm.ai/docs/providers/openai_compatible>）、OpenAI Chat Completions 请求形状（<https://platform.openai.com/docs/api-reference/chat/create>），以及 [LLM 服务商配置指南](llm-providers.md#官方来源与兼容性) 中集中维护的各 provider 官方来源链接。当前运行时依赖窗口以 `requirements.txt` 的 `litellm>=1.80.10,!=1.82.7,!=1.82.8,<2.0.0` 为准；旧配置没有迁移脚本或清理分支，保存/导入仍只通过 `ConfigManager.apply_updates` 写入本次提交键。回退路径是恢复变更前 `.env`/配置备份中的 `MARKET_REVIEW_REGION`，或直接 revert 本 PR；未提交的 `LITELLM_CONFIG`、`LLM_CHANNELS`、`LLM_OPENAI_*`、`LITELLM_MODEL`、`AGENT_LITELLM_MODEL`、`LITELLM_FALLBACK_MODELS`、`VISION_MODEL`、`OPENAI_*` 等既有运行时配置不需要迁移。回归证据为 `tests/test_system_config_service.py::SystemConfigServiceTestCase::test_update_market_review_region_does_not_trigger_runtime_model_cleanup` 与 `tests/test_config_env_compat.py::test_market_review_region_updates_do_not_change_llm_provider_model_contract`。
- Web UI 可视证据口径：Market Light 告警目标范围切到“大盘市场”时，市场区域下拉只显示 A 股、港股、美股，不显示日股/韩股；设置页 `MARKET_REVIEW_REGION` 渲染为可输入逗号分隔值的文本框。当前仓库不保存一次性截图证据，可替代证据为 `apps/dsa-web/src/components/alerts/__tests__/AlertRuleForm.test.tsx`、`apps/dsa-web/src/components/settings/__tests__/SettingsField.test.tsx` 和 `apps/dsa-web/tests/system_config_i18n.test.ts` 的断言。

回滚方式：移除 Portfolio snapshot 的 `data_quality` / `limitations` 扩展，恢复告警前端/后端对市场枚举的旧边界说明；如需整体回滚，移除 `jp/kr` 市场识别、交易日历注册、YFinance 路由扩展、Web/API 类型放行、`scripts/stock_index_seeds/` 日韩种子索引，并删除本文档中的能力声明。

## 欧洲（European Exchanges / UCITS）个股与 ETF 支持（suffix-only）

当前阶段支持手动输入欧洲主要证券交易所的 Yahoo Finance 后缀代码，进入既有个股/UCITS ETF 分析、历史保存、报告渲染、DecisionSignal、Portfolio 和 Intelligence 链路，市场标签为 `eu`。

支持格式：

- 德国 Xetra：`.DE`（如 `SAP.DE`、`SIE.DE`、`EXSA.DE`、`VWCE.DE`、`XEON.DE`）
- 荷兰阿姆斯特丹：`.AS`（如 `ASML.AS`、`UNA.AS`）
- 法国巴黎：`.PA`（如 `MC.PA`、`OR.PA`、`CSH2.PA`）
- 英国伦敦：`.L`（如 `AZN.L`、`SHEL.L`、`BP.L`、`CSPX.L`；美股单字母股类正则排除 `.L`，`BRK.A` / `BRK.B` 仍保持美股语义）
- 瑞士 SIX：`.SW`（如 `NESN.SW`、`NOVN.SW`）
- 意大利米兰：`.MI`（如 `ENEL.MI`、`RACE.MI`）
- 西班牙马德里：`.MC`（如 `ITX.MC`、`IBE.MC`）
- 丹麦哥本哈根：`.CO`（如 `NOVO-B.CO`、`ORSTED.CO`）
- 芬兰赫尔辛基：`.HE`（如 `NOKIA.HE`）
- 瑞典斯德哥尔摩：`.ST`（如 `VOLV-B.ST`）
- 挪威奥斯陆：`.OL`（如 `EQNR.OL`）
- 比利时布鲁塞尔：`.BR`（如 `ABI.BR`）
- 奥地利维也纳：`.VI`、葡萄牙里斯本：`.LS`、爱尔兰都柏林：`.IR`
- 代码 base 必须以字母开头，为 2–8 位字母数字或连字符（`[A-Z][A-Z0-9-]{1,7}`）。

约束与边界：

- **严格 suffix-only**：裸 `SAP`、`ASML`、`AZN` 等不带后缀的代码仍按美股 ADR/ticker 语义处理。
- 日线、实时/近实时行情与轻量基本面仅走 `YfinanceFetcher`，跳过 A 股专属数据源及筹码分布（`get_chip_distribution`）。
- 交易日历默认注册 `eu: XETR / Europe/Berlin`（09:00–17:30 CET/CEST 连续交易基准）。
- 报告 Prompt 增加欧洲市场语义（ECB / BoE / SNB 货币政策、EUR/GBP/CHF 汇率、STOXX Europe 600 / DAX / FTSE 周期、UCITS 分红/累积基金结构及伦敦 `.L` 英便士 `GBp/GBX` 报价提示）。
- Portfolio 新建 `eu` 账户默认币种为 `EUR`，属于 `partial` 估值市场。

回滚方式：移除 `market_symbol_utils` 中的 `eu` 规则、`us_index_mapping` 中的 `.L` 排除、`XETR` 交易日历注册、YFinance/DataFetcherManager 路由、`market_context` 欧洲语义、服务层/API/前端 `eu` 枚举及本文档声明。
