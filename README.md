# A 股逐笔回测：下一时刻成交

用十笔合成成交记录演示：同一毫秒内能不能回填成交？当天买入的股票能不能在下跌时卖掉？脚本逐行处理，输出每笔模拟交易的信号时间、成交时间、价格、费用、现金及期末权益。

## 离线运行

在本目录用 Python 3.9+ 执行，仅标准库，无需密钥：

```sh
python3 backtest.py
python3 backtest.py --fee-bps 0 --slippage-bps 0
python3 -m unittest -v
```

`synthetic.csv` 是确定性合成示例，不是真实行情。默认买卖各一次，T+1 拦截两次卖出信号，期末空仓、盈亏 11.19 元。去掉费用和滑点后为 `(10.15 − 10.03) × 100 = 12` 元。

## 策略与成交假设

1. 单只普通 A 股、初始空仓、最多持有 100 股。当日当前成交价高于上一笔且空仓，发出买入信号；低于上一笔且有可卖持仓，发出卖出信号。相等时清空信号。日内首笔不产生信号。
2. 每笔先尝试执行旧信号，再根据当前价格更新信号。只有时间戳严格变大，才可按新时刻的首笔价格模拟成交；同一毫秒内仅更新信号，不抢用该毫秒的成交价。逐笔输入不预读下一行，不使用收盘价决定盘中交易；要求同时间戳按真实先后顺序排列。
3. 信号只尝试一次。成交量不足 100 股、现金不足，均放弃，不拆单。日末未执行信号过期，跨日不比价，持仓跨日保留。末笔按原价盯市，不强平，不扣未发生的卖出费。收益率为总盈亏除以初始资金，非年化。
4. **T+1**：当日买入不得当日卖出，当日下跌信号计入拦截次数。仅在输入中出现晚于买入日的交易日期后才可卖出。不校验交易日历，假设输入全为有效交易日。仅示范普通股票，不适用于可当日回转品种。
5. `--capital 10000`（元），`--fee-bps 3` 为买卖各自按成交额计的统一费率，`--slippage-bps 1` 为买入加价、卖出减价。1 基点 = 0.01%。使用 Decimal 计算，显示时才四舍五入到相应精度。参数是教学假设，不是实际费率。

成交记录不代表可获得的流动性。未模拟盘口排队、延迟、冲击、部分成交、涨跌停、停牌、最小价位、复权、佣金下限及分项税费。不处理撤单或集合竞价的特殊语义。回测不是交易建议。

## 换用真实 CSV

```sh
python3 backtest.py --csv trades.csv.gz --price-divisor 10000 --shares-per-unit 1
python3 backtest.py --csv local.csv --columns '{"date":"日期","time":"时刻","price":"成交价","volume":"成交量","symbol":"代码"}' --shares-per-unit 100
```

输入为 UTF-8（可带 BOM）逗号分隔 `.csv` 或 `.csv.gz`。先筛出单一证券的实际成交，剔除撤单等非成交记录，不自动排序、去重或推断单位。

- `date` / `自然日`：YYYYMMDD 或 YYYY-MM-DD；`time` / `时间`：HHMMSSmmm、HHMMSS 或 HH:MM:SS[.mmm]，小时首位 0 可省。时间倒序报错。
- 价格列 `price` / `成交价格`，数量列 `volume` / `成交数量`；均为本项目可识别的别名，其他表头用 `--columns` JSON 映射。`价格（元）= 原值 ÷ --price-divisor`，`成交股数 = 原值 × --shares-per-unit`，默认都为 1。万分之一元用 10000，每手 100 股用 100。价格须为正、股数为正整数。
- 可选 `wind_code`、`万得代码`、`symbol`、`ex_code`、`交易所代码` 用于检查混合证券，无证券列需自行确认。

## 可选：DataFlow SDK

从 [Python SDK](https://github.com/submato/a-share-level2-python) 取得 `dataflow_l2.py` 并放在脚本旁。免费联网试读返回成交汇总，不含逐笔记录，不可用于回测：

```python
from dataflow_l2 import Level2

print(Level2().sample(days=1))
```

有明细权限并同意可能扣费时，使用 Python 3.10+，安装 `cryptography`，在本机设置 `LEVEL2_API_KEY`，再单独运行：

```python
import csv, gzip
from dataflow_l2 import Level2

path = Level2().download("600519.SH", "2025-12-30", "2025-12-31", channel="trades")
if path is None:
    raise SystemExit("无逐笔成交")
print(path)
with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
    print(next(csv.reader(f)))
```

确认原始表头、单位和记录类型，将打印的路径传入 `--csv`，必要时映射或先筛选。`download` 返回压缩文件路径，不需要 pandas。[DataFlow Level2 API 说明](https://level2.dataflowserver.org/products/level2/api/?utm_source=github&utm_medium=repository&utm_campaign=level2_2026_q4&utm_content=a-share-tick-backtest)

代码与合成样例采用 [0BSD](LICENSE)，不授予外部行情再分发权。
