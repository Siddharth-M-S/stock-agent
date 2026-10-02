import os, requests
import yfinance as yf
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from datetime import datetime, timedelta

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# ---------- YOUR HOLDINGS -----------
# "short" = 1 month swing trade (strict stop loss, will SELL on -8%)
# "long"  = 2+ year investment (HOLD through normal drops, only sell on real bad news)
HOLDINGS = {
    "FN":    {"buy_price": 415.39, "horizon": "short"},
    "GOOGL": {"buy_price": 339.18, "horizon": "long"},
    "GRAB":  {"buy_price": 3.46,   "horizon": "short"},
}

WATCHLIST = [
    "GOOGL", "FN", "NVDA", "AAPL", "TSLA",
    "AMD", "PLTR", "SOFI", "MARA", "RIOT",
    "MSFT", "AMZN", "META", "COIN", "SHOP",
]

BUDGET_INR = 850
USD_INR = 83.5
BUDGET_USD = BUDGET_INR / USD_INR

MIN_BUY_SCORE = 55
MIN_SENTIMENT = 0.15
MIN_VOL_RATIO = 1.2
ADD_MORE_SCORE = 70

# Short-term rules
STOP_LOSS_PCT = -8
TARGET_PCT = 18
SHORT_NEG_NEWS = -0.15

# Long-term rules (much more tolerant)
LONG_STOP_LOSS_PCT = -25
LONG_NEG_NEWS = -0.35

analyzer = SentimentIntensityAnalyzer()
now_ist = datetime.utcnow() + timedelta(hours=5, minutes=30)

def analyze(ticker):
    s = yf.Ticker(ticker)
    info = s.info
    hist = s.history(period="250d")
    price = info.get("currentPrice") or info.get("regularMarketPrice", 0)
    prev = info.get("previousClose", price)
    chg = ((price - prev) / prev * 100) if prev else 0
    vol = hist["Volume"].iloc[-1] if len(hist) else 0
    avg_vol = hist["Volume"].mean() if len(hist) else 1
    vol_ratio = vol / avg_vol if avg_vol else 1
    ma20 = hist["Close"].rolling(20).mean().iloc[-1] if len(hist) >= 20 else price
    ma50 = hist["Close"].rolling(50).mean().iloc[-1] if len(hist) >= 50 else price
    ma200 = hist["Close"].rolling(200).mean().iloc[-1] if len(hist) >= 200 else price
    above_ma20 = price > ma20
    above_ma200 = price > ma200
    uptrend = ma20 > ma50
    news = s.news or []
    scores = [analyzer.polarity_scores(a.get("title",""))["compound"] for a in news[:8] if a.get("title")]
    sent = sum(scores)/len(scores) if scores else 0
    score = (max(0, min(40, (sent+1)*20))
             + (max(0, min(30, (vol_ratio-1)*15)) if vol_ratio > 1 else 0)
             + max(0, min(20, (chg+5)*2))
             + min(10, len(news)*1.5))
    headline = news[0].get("title","")[:70] if news else "No news"
    return {"ticker": ticker, "price": round(price,2), "chg": round(chg,1),
            "sent": round(sent,2), "vol": round(vol_ratio,2),
            "above_ma20": above_ma20, "above_ma200": above_ma200, "uptrend": uptrend,
            "score": round(score,1), "headline": headline,
            "fraction": round(BUDGET_USD/price,4) if price>0 else 0}

lines = [f"US STOCK SIGNALS - {now_ist.strftime('%d %b %Y %I:%M %p IST')}", ""]

# BUY SIGNALS
buy_new, buy_more = [], []
for t in WATCHLIST:
    try:
        r = analyze(t)
        ok = (r["score"] >= MIN_BUY_SCORE and r["sent"] >= MIN_SENTIMENT
              and r["vol"] >= MIN_VOL_RATIO and r["above_ma20"] and r["uptrend"])
        if t in HOLDINGS:
            if ok and r["score"] >= ADD_MORE_SCORE:
                buy_more.append(r)
        else:
            if ok:
                buy_new.append(r)
    except Exception:
        pass

lines.append("BUY (new):")
if buy_new:
    for r in sorted(buy_new, key=lambda x: -x["score"])[:5]:
        tgt = round(r["price"]*1.18, 2)
        stop = round(r["price"]*0.92, 2)
        lines.append(f"  {r['ticker']} @ ${r['price']} | target ${tgt} | stop ${stop}")
        lines.append(f"     score {r['score']} | sent {r['sent']} | {r['fraction']} sh for Rs.{BUDGET_INR}")
else:
    lines.append("  none")

lines.append("")
lines.append("BUY MORE (you own it):")
if buy_more:
    for r in buy_more:
        lines.append(f"  {r['ticker']} score {r['score']} - add if you like")
else:
    lines.append("  none")

# HOLDINGS with HORIZON-aware rules
lines.append("")
lines.append("YOUR HOLDINGS:")
if not HOLDINGS:
    lines.append("  (none added)")
else:
    for t, data in HOLDINGS.items():
        try:
            bp = data["buy_price"]
            horizon = data.get("horizon", "short")
            r = analyze(t)
            pnl = ((r["price"]-bp)/bp*100) if bp>0 else 0
            sig, why = "HOLD", "trend intact"

            if horizon == "long":
                # Long-term: tolerant. Only sell on major red flags.
                if pnl <= LONG_STOP_LOSS_PCT:
                    sig, why = "SELL", f"crashed {pnl:.1f}% - rethink thesis"
                elif not r["above_ma200"] and r["sent"] < 0:
                    sig, why = "SELL", "broke 200-day MA with bad news"
                elif r["sent"] <= LONG_NEG_NEWS:
                    sig, why = "SELL", f"news strongly negative ({r['sent']})"
                else:
                    sig, why = "HOLD", f"long-term hold ({horizon}), ignore noise"
            else:
                # Short-term: strict rules.
                if pnl <= STOP_LOSS_PCT:
                    sig, why = "SELL", f"stop hit {pnl:.1f}%"
                elif pnl >= TARGET_PCT:
                    sig, why = "SELL", f"target hit {pnl:.1f}%"
                elif not r["above_ma20"]:
                    sig, why = "SELL", "broke 20-day MA"
                elif r["sent"] <= SHORT_NEG_NEWS:
                    sig, why = "SELL", "bad news"

            tag = "[LONG]" if horizon == "long" else "[SHORT]"
            lines.append(f"  {tag} {t}: {sig} | ${r['price']} | P/L {pnl:+.1f}% | {why}")
        except Exception as e:
            lines.append(f"  {t}: error {e}")

lines.append("")
lines.append("Research only. Not financial advice.")
msg = "\n".join(lines)

url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": msg})
print(msg)