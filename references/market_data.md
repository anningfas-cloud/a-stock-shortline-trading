# Q2.2 行情接入

Q2.2-research 把行情采集和快照适配并入原 Skill。Q2.1 的信号、仓位和退出规则未变。评分器接受 Q2.0 和 Q2.1 的历史 JSON；旧版本输出保留原版本号。

## Windows / Antigravity

整个 Skill 根目录放在 Antigravity 可发现的位置，请勿只复制 SKILL.md。需 Python 3.12，不需要 pip 依赖或券商授权。启动器用可用的用户级 Python 3.12 或 py -3.12；也可把本机解释器绝对路径单独放在根目录 .local-python 的第一行（不提交 Git）。

从 Skill 根目录运行：

    .\scripts\run-market.cmd --market sh600519 sz000001
    .\scripts\run-market.cmd --date 2026-12-18 sh600519
    .\scripts\run-market.cmd --live --market sh600519

不传 --live 为收盘复盘，按已取得的宽基报价确定最新交易日。复盘不会回填过去盘中的报价或榜单。--live 仅在交易时段产出价格证据；完整市场广度有单独开关，返回抓取时段而不是逐个标的的交易所时间。不要把榜单广度用作精确同步评分输入。

查看入口打印的 report.json。每次输出在用户本地数据目录 AStock-Q22/output 下，并保留规范化行情归档 raw.json.gz、送评分器的 snapshot-*.json。行情输出、交易记录、凭据和个人配置不属于发布内容。

## 数据护栏

- 同花顺公开行情站获取不复权日线和 5 分钟 OHLCV/成交额，腾讯取报价及可选市场广度。字段、市场、单位、时间轴和历史样本不吻合时，明确报错或输出等待数据；不凑数据。公共入口无延迟保证。
- VWAP 从本源已收完的 bar 成交额和成交股数计算；最近 20 个交易日同一时段缺有效量样本，不借其他时段补齐。遇复权问题尤其不能把原始昨低当作盘中可比支撑。
- 默认仅给价格证据。真实评分仍需经审计的题材成员、特征、同步广度、权限和风险输入。--audited 只用于同日盘中单股，需提供原评分器 §7 字段以及 symbol 和作为信号截止时间的 asof；不自动证明来源。不能拿周末下载的行情或当前题材成分冒充过去盘中可知信息。
- 测试：python -X utf8 -B -m unittest discover -s scripts -p "test*.py"。缺少支持证据返回等待数据不是连接故障。

## 参考与授权

公开行情参数、市场快照分页和异常校验思路参考 simonlin1212/a-stock-data (Apache-2.0)：
https://github.com/simonlin1212/a-stock-data/blob/main/docs/source-integration-v3.11.0.md

行情数据的权利不随代码许可证转让。适配器只读取行情，不交易、不绕开权限、不自动付费。接口不可用时报告缺失，不改用未经授权的接口。
