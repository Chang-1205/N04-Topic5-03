"""Kiem chung DAU VAO va TINH TAY cac chi so cua Quant Engine.

    python tests/verify_inputs.py MSFT

Lam 4 viec:
 1. Lay du lieu Yahoo MOI (khong dung cache) va in ra tung dau vao cung thoi diem lay.
 2. Do do "tuoi" cua gia: ngay phien cuoi cung co so voi hom nay, gia nhanh co khop gia dong cua khong.
 3. Kiem tra cheo cac dau vao co mau thuan nhau khong (EPS x P/E = gia, von hoa / gia = so co phieu...).
 4. Tinh tay tung diem thanh phan tu cong thuc + nguong, doi chieu voi ket qua cua chuong trinh.
Luu anh chup dau vao ra file JSON de dung lam bang chung.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.integration import quant_engine as qe  # noqa: E402
from src.integration.quant_engine import THRESHOLDS as T, scale  # noqa: E402

OK, WARN = "OK  ", "CHECK"


def _num(x):
    return qe._number(x)


def _fmt(x, pct=False):
    if x is None:
        return "N/A"
    return f"{x * 100:.2f}%" if pct else f"{x:,.4f}".rstrip("0").rstrip(".")


def section(title: str) -> None:
    print("\n" + "=" * 78 + f"\n{title}\n" + "=" * 78)


def check(label: str, ok: bool | None, detail: str) -> None:
    mark = "n/a " if ok is None else (OK if ok else WARN)
    print(f"  [{mark}] {label}: {detail}")


def main(ticker: str) -> int:
    ticker = ticker.strip().upper()
    fetched_at = datetime.now(timezone.utc)
    raw, history = qe.fetch_market_data(ticker)  # luon lay moi, KHONG qua cache
    if not raw and not history:
        print("Khong lay duoc du lieu Yahoo (mat mang hoac sai ma).")
        return 1
    q = qe.calculate_metrics(raw, history)
    m = q.metrics

    # ---------------------------------------------------------------- 1. dau vao
    section(f"1. DAU VAO THO TU YAHOO - {ticker} - lay luc {fetched_at:%Y-%m-%d %H:%M:%S} UTC")
    for key in sorted(raw):
        print(f"  {key:<18} {raw[key]}")
    print(f"  {'history points':<18} {len(history)}")

    # ---------------------------------------------------------------- 2. do tuoi
    section("2. DO TUOI CUA DU LIEU (co phai 'thoi gian thuc' khong?)")
    if history:
        last_day = date.fromisoformat(history[-1][0])
        age = (fetched_at.date() - last_day).days
        print(f"  Phien cuoi trong lich su gia: {last_day} ({last_day:%A}), cach hom nay {age} ngay, "
              f"dong cua = {history[-1][1]:.2f}")
        print("  -> Gia trong bao cao la GIA DONG CUA phien gan nhat, KHONG phai gia tung giay.")
    fast = _num(raw.get("last_price"))
    if fast is None:
        check("Bao gia nhanh (fast_info)", False, "khong co - chuong trinh dung gia dong cua lam gia hien tai")
    elif history:
        diff = abs(fast / history[-1][1] - 1)
        check("Bao gia nhanh so voi dong cua", diff < 0.03, f"{fast:.2f} vs {history[-1][1]:.2f} (lech {diff:.2%})")
    print("  P/E, EPS, bien loi nhuan, ROE, D/E, FCF: lay tu bao cao tai chinh gan nhat (cap nhat theo QUY),")
    print("  nen khong doi theo ngay. Muon biet ky nao, doi chieu voi bao cao 10-Q moi nhat tren sec.gov.")

    # ---------------------------------------------------------------- 3. kiem tra cheo
    section("3. KIEM TRA CHEO CAC DAU VAO")
    price, pe, eps = m["current_price"], m["trailing_pe"], m["trailing_eps"]
    if None not in (price, pe, eps) and eps:
        implied = pe * eps
        check("P/E x EPS ~ gia", abs(implied / price - 1) < 0.05,
              f"{pe:.2f} x {eps:.2f} = {implied:.2f} vs gia {price:.2f}")
    else:
        check("P/E x EPS ~ gia", None, "thieu P/E hoac EPS")
    if m["market_cap"] and price:
        print(f"  [info ] Von hoa / gia = {m['market_cap'] / price / 1e9:.3f} ty co phieu "
              "(doi chieu voi so co phieu luu hanh trong 10-Q)")
    hi, lo = _num(raw.get("year_high")), _num(raw.get("year_low"))
    if None not in (hi, lo, price):
        check("Gia nam trong khoang 52 tuan", lo <= price <= hi, f"{lo:.2f} <= {price:.2f} <= {hi:.2f}")
    if None not in (m["free_cash_flow"], raw.get("totalRevenue")):
        ratio = m["free_cash_flow"] / float(raw["totalRevenue"])
        check("FCF / doanh thu hop ly (1%-60%)", 0.01 <= ratio <= 0.60,
              f"FCF {m['free_cash_flow']:,.0f} / doanh thu {float(raw['totalRevenue']):,.0f} = {ratio:.1%}")
    for key in ("gross_margin", "operating_margin", "profit_margin", "return_on_equity"):
        v = m[key]
        if v is not None:
            check(f"{key} la ty le (-1..3)", -1 <= v <= 3, _fmt(v, pct=True))
    de_raw = _num(raw.get("debtToEquity"))
    if de_raw is not None:
        print(f"  [info ] debtToEquity Yahoo = {de_raw} (theo %) -> chuong trinh doi thanh {m['debt_to_equity']}x")
    if m["sma200"] and price:
        print(f"  [info ] SMA200 = {m['sma200']:.2f}; gia so SMA200 = {price / m['sma200'] - 1:+.2%}")

    # ---------------------------------------------------------------- 4. tinh tay
    section("4. TINH TAY TUNG DIEM (cong thuc: 100 x (gia tri - xau) / (tot - xau), kep 0..100)")
    def line(name, hand, prog, note):
        if hand is None and prog is None:
            diff = "-"
        elif hand is None or prog is None:
            diff = "KHAC"
        else:
            diff = "khop" if abs(hand - prog) < 0.15 else f"LECH {hand - prog:+.1f}"
        print(f"  {name:<16} tay={'n/a' if hand is None else f'{hand:6.1f}'}  "
              f"chuong trinh={'n/a' if prog is None else f'{prog:6.1f}'}  [{diff}]  {note}")

    def avg(vals):
        v = [x for x in vals if x is not None]
        return round(sum(v) / len(v), 1) if v else None

    pe_used = m["trailing_pe"] if m["trailing_pe"] is not None else m["forward_pe"]
    val = scale(pe_used, *T["pe"]) if pe_used and pe_used > 0 else (5.0 if pe_used is not None else None)
    line("Valuation", val, q.scorecard["valuation"], f"P/E {pe_used} voi nguong xau={T['pe'][0]}, tot={T['pe'][1]}")
    line("Profitability",
         avg([scale(m["gross_margin"], *T["gross_margin"]), scale(m["operating_margin"], *T["operating_margin"]),
              scale(m["return_on_equity"], *T["roe"])]), q.scorecard["profitability"],
         "trung binh bien gop, bien hoat dong, ROE")
    line("Growth", scale(m["revenue_growth"], *T["revenue_growth"]), q.scorecard["growth"],
         f"tang truong doanh thu {_fmt(m['revenue_growth'], True)}")
    fcf = m["free_cash_flow"]
    line("Financial health", avg([scale(m["debt_to_equity"], *T["debt_to_equity"]),
                                  None if fcf is None else (100.0 if fcf > 0 else 20.0)]),
         q.scorecard["health"], "trung binh D/E va FCF duong(100)/am(20)")
    sma = None if m["price_vs_sma200"] is None else (100.0 if m["price_vs_sma200"] > 0 else 30.0)
    line("Momentum", avg([scale(m["return_1y"], *T["return_1y"]), sma]), q.scorecard["momentum"],
         f"return 1Y {_fmt(m['return_1y'], True)}; tren SMA200 = 100, duoi = 30")
    line("Price stability", avg([scale(m["volatility"], *T["volatility"]),
                                 scale(m["max_drawdown"], *T["max_drawdown"])]),
         q.scorecard["stability"], f"bien dong {_fmt(m['volatility'], True)}, sut giam toi da {_fmt(m['max_drawdown'], True)}")
    scored = [v for v in q.scorecard.values() if v is not None]
    overall = round(sum(scored) / len(scored), 1) if len(scored) >= 3 else None
    line("OVERALL", overall, q.overall_score, f"trung binh {len(scored)} nhom co diem (can >= 3)")

    print("\n  Tu tinh 3 chi so gia bang Excel tu lich su gia Yahoo (Historical Data, Adj Close):")
    print("   - Return 1Y   = Close cuoi / Close cach ~365 ngay - 1")
    print("   - Volatility  = STDEV.P(loi suat ngay) x sqrt(252)")
    print("   - Max drawdown= max( (dinh luy ke - gia) / dinh luy ke )")

    # ---------------------------------------------------------------- anh chup bang chung
    snap = {"ticker": ticker, "fetched_at_utc": fetched_at.isoformat(), "raw": raw, "metrics": m,
            "scorecard": q.scorecard, "overall": q.overall_score,
            "history_first": history[:1], "history_last": history[-5:], "history_points": len(history)}
    path = os.path.join(ROOT, f"verify_{ticker}_{fetched_at:%Y%m%d_%H%M%S}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2, default=str)
    print(f"\nDa luu anh chup dau vao lam bang chung: {path}")
    print("\nDoi chieu thu cong voi nguon doc lap (cung ngay):")
    print(f"  https://finance.yahoo.com/quote/{ticker}            gia, von hoa, bien do 52 tuan")
    print(f"  https://finance.yahoo.com/quote/{ticker}/key-statistics   P/E, bien loi nhuan, ROE, D/E")
    print(f"  https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={ticker}&type=10-Q   so goc")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "MSFT"))