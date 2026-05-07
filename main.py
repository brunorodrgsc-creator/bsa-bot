#!/usr/bin/env python3
import time, math, urllib.request, urllib.parse, json, datetime, sys

FINNHUB_KEY    = "d7ud859r01qnv95n65jgd7ud859r01qnv95n65k0"
TELEGRAM_TOKEN = "8422733091:AAFnnI96lfV9-ejDi8axC0azQCnNb4GqQT8"
TELEGRAM_CHAT  = "1341822003"
CHECK_INTERVAL = 60
MIN_SCORE      = 65
COOLDOWN_MIN   = 5

PAIRS = {
    "EUR/USD":"OANDA:EUR_USD","GBP/USD":"OANDA:GBP_USD",
    "USD/JPY":"OANDA:USD_JPY","AUD/USD":"OANDA:AUD_USD",
    "USD/CAD":"OANDA:USD_CAD","EUR/GBP":"OANDA:EUR_GBP",
    "NZD/USD":"OANDA:NZD_USD","USD/CHF":"OANDA:USD_CHF",
    "EUR/JPY":"OANDA:EUR_JPY","GBP/JPY":"OANDA:GBP_JPY",
}
last_signal = {}

def send_telegram(msg):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage?chat_id={TELEGRAM_CHAT}&text={urllib.parse.quote(msg)}&parse_mode=Markdown"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return json.loads(r.read()).get("ok", False)
    except: return False

def get_candles(symbol):
    now = int(time.time()); ago = now - 80*90
    url = f"https://finnhub.io/api/v1/forex/candle?symbol={symbol}&resolution=1&from={ago}&to={now}&token={FINNHUB_KEY}"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            d = json.loads(r.read())
        if d.get("s") != "ok" or not d.get("c"): return None
        return [{"o":d["o"][i],"h":d["h"][i],"l":d["l"][i],"c":d["c"][i]} for i in range(len(d["c"]))][-80:]
    except: return None

def ema(p, data):
    if len(data)<p: return None
    k=2/(p+1); v=sum(data[:p])/p
    for x in data[p:]: v=x*k+v*(1-k)
    return v

def calc_rsi(c, p=14):
    if len(c)<p+1: return None
    g=l=0
    for i in range(1,p+1):
        d=c[-p-1+i]-c[-p-1+i-1]
        if d>0: g+=d
        else: l+=abs(d)
    if l==0: return 100
    return round(100-100/(1+(g/p)/(l/p)))

def calc_bb(c, p=20):
    if len(c)<p: return None
    w=c[-p:]; avg=sum(w)/p; std=math.sqrt(sum((x-avg)**2 for x in w)/p)
    return {"upper":avg+2*std,"lower":avg-2*std,"mid":avg}

def detect_market(c):
    if len(c)<30: return "INDEFINIDO"
    ma5=ema(5,c); ma20=ema(20,c); bb=calc_bb(c)
    if not ma5 or not ma20 or not bb: return "INDEFINIDO"
    bbw=(bb["upper"]-bb["lower"])/bb["mid"]*100
    mas=abs(ma5-ma20)/ma20*100
    if mas>0.15 and bbw>0.3: return "TENDÊNCIA"
    if bbw<0.15: return "RANGE"
    return "NEUTRO"

def analyze(candles):
    if not candles or len(candles)<25: return None
    c=[x["c"] for x in candles]
    col=["G" if x["c"]>=x["o"] else "R" for x in candles]
    market=detect_market(c); sigs=[]; r=calc_rsi(c)
    if r is not None:
        if r<=25:   sigs.append({"n":"RSI","d":"CALL","p":min(90,60+(25-r)*2),"w":4})
        elif r>=75: sigs.append({"n":"RSI","d":"PUT","p":min(90,60+(r-75)*2),"w":4})
        elif r<40:  sigs.append({"n":"RSI","d":"CALL","p":55,"w":2})
        elif r>60:  sigs.append({"n":"RSI","d":"PUT","p":55,"w":2})
    ma9=ema(9,c); ma21=ema(21,c); ma9p=ema(9,c[:-1]); ma21p=ema(21,c[:-1])
    if ma9 and ma21 and ma9p and ma21p:
        if ma9p<=ma21p and ma9>ma21:   sigs.append({"n":"MA Cross","d":"CALL","p":82,"w":4})
        elif ma9p>=ma21p and ma9<ma21: sigs.append({"n":"MA Cross","d":"PUT","p":82,"w":4})
        elif ma9>ma21:                 sigs.append({"n":"MA Trend","d":"CALL","p":62,"w":2})
        else:                          sigs.append({"n":"MA Trend","d":"PUT","p":62,"w":2})
    bb=calc_bb(c)
    if bb:
        if c[-1]<=bb["lower"] and (not r or r<45): sigs.append({"n":"BB Inf","d":"CALL","p":78,"w":3})
        elif c[-1]>=bb["upper"] and (not r or r>55): sigs.append({"n":"BB Sup","d":"PUT","p":78,"w":3})
    n=1
    for i in range(len(col)-2,-1,-1):
        if col[i]==col[-1]: n+=1
        else: break
    if n>=4: sigs.append({"n":f"AntiSeq{n}","d":"PUT" if col[-1]=="G" else "CALL","p":min(93,78+(n-4)*5),"w":3})
    h60=col[-60:]; g60=h60.count("G"); t60=len(h60)
    if t60>=15 and g60!=t60-g60:
        p60=round(max(g60,t60-g60)/t60*100)
        if p60>=62: sigs.append({"n":"MHI","d":"CALL" if g60>t60-g60 else "PUT","p":p60,"w":2})
    g5=col[-5:].count("G")
    if g5!=2:
        d5="CALL" if g5>2 else "PUT"; td="CALL" if ma9 and ma21 and ma9>ma21 else "PUT"
        if d5==td: sigs.append({"n":"5V+T","d":d5,"p":75 if round(max(g5,5-g5)/5*100)>=80 else 65,"w":3})
    if not sigs: return None
    tw=sum(s["w"] for s in sigs)
    cw=sum(s["w"] for s in sigs if s["d"]=="CALL"); pw=tw-cw
    cn=sum(1 for s in sigs if s["d"]=="CALL"); pn=len(sigs)-cn
    dom="CALL" if cw>pw else "PUT" if pw>cw else None
    if not dom: return None
    dw=cw if dom=="CALL" else pw; dn=cn if dom=="CALL" else pn
    score=round(dw/tw*100)
    if market=="TENDÊNCIA": score=min(100,score+5)
    elif market=="RANGE": score=max(0,score-5)
    return {"direction":dom,"score":score,"confirmations":dn,"market":market,
            "signals":[s for s in sigs if s["d"]==dom],"rsi":r,"price":c[-1]}

def format_msg(pair, res):
    t=datetime.datetime.now().strftime("%H:%M")
    e="🟢 ▲" if res["direction"]=="CALL" else "🔴 ▼"
    me={"TENDÊNCIA":"📈","RANGE":"↔️","NEUTRO":"⚖️","INDEFINIDO":"❓"}.get(res["market"],"❓")
    sn=" · ".join(s["n"] for s in res["signals"][:3])
    return (f"📊 *BSA PRO — SINAL*\n━━━━━━━━━━━━━━━\n"
            f"🕐 {t}  {me} {res['market']}\n\n"
            f"💱 *Par:* `{pair}`\n💰 *Preço:* `{res['price']:.5f}`\n\n"
            f"{e} *ENTRAR {res['direction']}*\n"
            f"📊 Força: *{res['score']}%*\n✅ Confirmações: *{res['confirmations']}*\n\n"
            f"🔍 _{sn}_\nRSI: `{res['rsi'] if res['rsi'] else '—'}`\n"
            f"━━━━━━━━━━━━━━━\n⚠️ _Máx 3% por trade._")

def good_hour():
    now=datetime.datetime.utcnow(); off=1 if 3<=now.month<=10 else 0
    h=(now.hour+off)%24; return (8<=h<12)or(14<=h<18), h

def main():
    print("BSA PRO BOT iniciado!")
    send_telegram("🤖 *BSA Pro Bot iniciado!*\nA monitorizar 10 pares. Sinais chegam aqui! 📊")
    cycle=0
    while True:
        cycle+=1
        print(f"\nCiclo #{cycle} — {datetime.datetime.now().strftime('%H:%M:%S')}")
        ok,h=good_hour()
        results=[]
        for pair,sym in PAIRS.items():
            print(f"  {pair}...", end=" ", flush=True)
            candles=get_candles(sym)
            if not candles: print("sem dados"); continue
            res=analyze(candles)
            if res: print(f"{res['direction']} {res['score']}%"); results.append((pair,res))
            else: print("sem sinal")
            time.sleep(0.5)
        if results:
            results.sort(key=lambda x:x[1]["score"],reverse=True)
            bp,br=results[0]
            key=f"{bp}_{br['direction']}"
            last=last_signal.get(key)
            cd=last and (datetime.datetime.now()-last).total_seconds()/60<COOLDOWN_MIN
            if br["score"]>=MIN_SCORE and not cd:
                msg=format_msg(bp,br)
                if not ok: msg+=f"\n\n⚠️ _Fora do horário ideal ({h}h Lisboa)_"
                if send_telegram(msg):
                    last_signal[key]=datetime.datetime.now()
                    print(f"  ✅ Sinal enviado: {bp} {br['direction']} {br['score']}%")
            elif cd: print(f"  ⏳ Cooldown ativo")
            else: print(f"  Score {br['score']}% abaixo do mínimo")
        else: print("  Sem sinais.")
        time.sleep(CHECK_INTERVAL)

if __name__=="__main__":
    try: main()
    except KeyboardInterrupt: print("\nBot parado."); sys.exit(0)
