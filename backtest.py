"""Streaming single-symbol momentum example, using only previously observed signals."""
import argparse
import csv
import gzip
import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

SAMPLE = Path(__file__).resolve().with_name("synthetic.csv")
ALIASES = {
    "date": ("date", "自然日"),
    "time": ("time", "时间"),
    "price": ("price", "成交价格"),
    "volume": ("volume", "成交数量"),
    "symbol": ("wind_code", "万得代码", "symbol", "ex_code", "交易所代码"),
}
LOT = 100


@dataclass(frozen=True)
class Tick:
    stamp: datetime
    price: Decimal
    volume: int


def stamp(day, clock):
    if not (re.fullmatch(r"\d{8}|\d{4}-\d\d-\d\d", day)
            and re.fullmatch(r"\d{5,6}|\d{8,9}|\d{1,2}:\d\d:\d\d(?:\.\d{3})?", clock)):
        raise ValueError("日期或时间格式无效")
    day = day.replace("-", "")
    clock = clock.replace(":", "").replace(".", "")
    clock = clock.zfill(6).ljust(9, "0") if len(clock) <= 6 else clock.zfill(9)
    return datetime(int(day[:4]), int(day[4:6]), int(day[6:]), int(clock[:2]),
                    int(clock[2:4]), int(clock[4:6]), int(clock[6:]) * 1000)


def positive(value):
    n = Decimal(value)
    if not n.is_finite() or n <= 0:
        raise ValueError("价格、股数、单位和初始资金须为有限正数")
    return n


def resolve(headers, mapping):
    if not headers or len(headers) != len(set(headers)):
        raise ValueError("表头缺失或重复")
    if not isinstance(mapping, dict) or set(mapping) - ALIASES.keys():
        raise ValueError("未知映射键，请参考 README")
    cols = {}
    for key, names in ALIASES.items():
        name = mapping.get(key, next((n for n in names if n in headers), None))
        if key == "symbol" and name is None:
            continue
        if name not in headers:
            raise ValueError(f"缺少 {key}，请检查 --columns")
        if name in cols.values():
            raise ValueError("列映射重复")
        cols[key] = name
    return cols


def read_ticks(path, mapping, divisor="1", shares="1"):
    divisor, shares = positive(divisor), positive(shares)
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    symbol = None
    with opener(path, "rt", encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f, strict=True)
        cols = resolve(rows.fieldnames, mapping)
        for row in rows:
            try:
                if None in row or None in row.values():
                    raise ValueError("列数不匹配")
                item = {k: row[v].strip() for k, v in cols.items()}
                if "symbol" in item:
                    if not item["symbol"] or symbol not in (None, item["symbol"]):
                        raise ValueError("请提供单只证券的数据")
                    symbol = item["symbol"]
                qty = positive(item["volume"]) * shares
                if qty != int(qty):
                    raise ValueError("换算后股数不是整数")
                yield Tick(stamp(item["date"], item["time"]), positive(item["price"]) / divisor, int(qty))
            except (ValueError, ArithmeticError) as exc:
                raise ValueError(f"CSV 第 {rows.line_num} 行：{exc}") from exc


def simulate(ticks, capital="10000", fee_bps="3", slippage_bps="1"):
    initial = cash = positive(capital)
    fee, slip = Decimal(fee_bps) / 10000, Decimal(slippage_bps) / 10000
    if any(not x.is_finite() or not 0 <= x < 1 for x in (fee, slip)):
        raise ValueError("费率和滑点须在 [0, 10000) 基点内")
    previous = bought = pending = None
    fills = []
    blocked = {"t1": 0, "volume": 0, "cash": 0, "expired": 0}
    count = 0
    for count, tick in enumerate(ticks, 1):
        t = tick.stamp
        if previous and t < previous.stamp:
            raise ValueError(f"第 {count} 笔时间倒序")
        if previous and t.date() != previous.stamp.date():
            blocked["expired"] += int(pending is not None)
            previous = pending = None

        # Only a prior timestamp can trigger a fill, once, at the new group's first tick.
        if pending and t > previous.stamp:
            buying = pending == "BUY"
            price = tick.price * (1 + slip if buying else 1 - slip)
            value = price * LOT
            cost = value * fee
            if tick.volume < LOT:
                blocked["volume"] += 1
            elif buying and cash < value + cost:
                blocked["cash"] += 1
            else:
                cash += (-value if buying else value) - cost
                bought = t.date() if buying else None
                fills.append({"side": pending, "signal": previous.stamp, "fill": t,
                              "price": price, "shares": LOT, "fee": cost, "cash": cash})

        # Each new observation replaces the signal, including within a millisecond.
        pending = None
        if previous:
            if tick.price > previous.price and bought is None:
                pending = "BUY"
            elif tick.price < previous.price and bought is not None:
                if t.date() > bought:
                    pending = "SELL"
                else:
                    blocked["t1"] += 1
        previous = tick

    if not previous:
        raise ValueError("无逐笔成交")
    blocked["expired"] += int(pending is not None)
    position = LOT if bought else 0
    equity = cash + position * previous.price
    return {"ticks": count, "fills": fills, "blocked": blocked, "cash": cash,
            "position": position, "last": previous.price, "equity": equity,
            "pnl": equity - initial, "return_pct": (equity - initial) / initial * 100}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=SAMPLE)
    parser.add_argument("--columns", type=json.loads, default={})
    parser.add_argument("--price-divisor", default="1")
    parser.add_argument("--shares-per-unit", default="1")
    parser.add_argument("--capital", default="10000")
    parser.add_argument("--fee-bps", default="3")
    parser.add_argument("--slippage-bps", default="1")
    args = parser.parse_args()
    try:
        ticks = read_ticks(args.csv, args.columns, args.price_divisor, args.shares_per_unit)
        result = simulate(ticks, args.capital, args.fee_bps, args.slippage_bps)
    except (OSError, ValueError, ArithmeticError, csv.Error) as exc:
        parser.error(str(exc))
    print("确定性合成示例 · 非真实行情" if args.csv.resolve() == SAMPLE else "本地 CSV · 未验证来源")
    print(f"逐笔 {result['ticks']} 笔 | 成交 {len(result['fills'])} 次 | 每次 {LOT} 股")
    for fill in result["fills"]:
        print("{side} 信号 {signal} → 成交 {fill} 价格 {price:f} 费用 {fee:.4f} 现金 {cash:.2f}".format(**fill))
    print("T+1 拦截 {t1} | 量不足 {volume} | 资金不足 {cash} | 收盘/末尾过期 {expired}".format(**result["blocked"]))
    print("持仓 {position} 股 | 末价 {last:f} | 权益 {equity:.2f} 元 | 盈亏 {pnl:.2f} 元 | 收益率 {return_pct:.4f}%".format(**result))


if __name__ == "__main__":
    main()
