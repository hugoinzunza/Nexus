import json, datetime, collections, math, random, hashlib
tr=json.load(open("data/bot_trades.json"))
p=json.load(open("config/bot_econ_cohort_001.frozen.json"))
ini=p["activation"]["start_at_ms"]
def ms(x):
    x=float(x or 0); return int(x*1000 if x<1e12 else x)
el=[t for t in tr if t.get("economic_cohort_id")=="ECON-COHORT-001" and t.get("mode")=="dry" and ms(t.get("opened_at"))>=ini]
ce=sorted((t for t in el if t.get("status")=="cerrada"), key=lambda r:(int(r.get("closed_at") or 0), str(r.get("setup_id") or "")))

def wilson(k,n,z=1.959964):
    ph=k/n; d=1+z*z/n; c=(ph+z*z/(2*n))/d; h=z*math.sqrt(ph*(1-ph)/n+z*z/(4*n*n))/d
    return c-h, c+h
def bloques_ci(R, dias, B=20000, seed=20260815):
    rng=random.Random(seed)
    grupos=collections.OrderedDict()
    for r,d in zip(R,dias): grupos.setdefault(d,[]).append(r)
    bl=list(grupos.values()); n=len(R); est=[]
    for _ in range(B):
        m=[]
        while len(m)<n: m.extend(rng.choice(bl))
        m=m[:n]; est.append(sum(m)/len(m))
    est.sort(); return est[int(0.025*B)], est[int(0.975*B)-1], len(bl)
def mbb_ci(R, L, B=20000, seed=20260815):
    rng=random.Random(seed+L); n=len(R); est=[]
    for _ in range(B):
        m=[]
        while len(m)<n:
            i=rng.randrange(0,n-L+1); m.extend(R[i:i+L])
        m=m[:n]; est.append(sum(m)/n)
    est.sort(); return est[int(0.025*B)], est[int(0.975*B)-1]
def informe(nombre, T, completo=True):
    R=[t["pnl_usd"]/t["risk_usd_est"] for t in T]
    n=len(R); g=[r for r in R if r>0]; pe=[r for r in R if r<0]
    avg=sum(R)/n
    gan=sum(t["pnl_usd"] for t in T if t["pnl_usd"]>0); per=abs(sum(t["pnl_usd"] for t in T if t["pnl_usd"]<0))
    pf=gan/per if per else float("inf")
    wl,wu=wilson(len(g),n)
    acc=0; pico=0; dd=0
    for r in R:
        acc+=r; pico=max(pico,acc); dd=min(dd,acc-pico)
    dias=[datetime.datetime.fromtimestamp(ms(t["closed_at"])/1000,datetime.timezone.utc).strftime("%Y-%m-%d") for t in T]
    pnl=sum(t["pnl_usd"] for t in T); fees=sum((t.get("fees_usd") or 0) for t in T)
    print("\n=== %s: n=%d" % (nombre, n))
    print("avgR neto = %+.3f | suma R = %+.2f | mediana = %+.3f" % (avg, sum(R), sorted(R)[n//2]))
    print("PF neto = %.2f | win rate = %d/%d = %.1f%%  Wilson95 [%.1f%%, %.1f%%]" % (pf, len(g), n, 100*len(g)/n, 100*wl, 100*wu))
    print("max drawdown = %.2f R | PnL neto = %+.2f USD | comisiones estimadas = %.2f USD" % (dd, pnl, fees))
    lo,hi,nb=bloques_ci(R,dias)
    print("IC95 avgR, bloques por dia de cierre (%d bloques): [%+.3f, %+.3f]" % (nb, lo, hi))
    if completo:
        for L in (1,3,5,10):
            a,b=mbb_ci(R,L); print("   sensibilidad, bloques moviles L=%d: [%+.3f, %+.3f]" % (L,a,b))
    return R, avg, pf, len(g), wl
c50=ce[:50]
h=hashlib.sha256(json.dumps([t["setup_id"] for t in c50],sort_keys=True).encode()).hexdigest()
print("huella de las 50 (setup_ids):", h[:16])
R,avg,pf,k,wl=informe("ECON-COHORT-001 - evaluacion unica (primeros 50 cierres elegibles)", c50)
n=len(R)
crit=sum(1 for t in c50 if t.get("critical_execution_error"))
print("incidentes de ejecucion:", sum(1 for t in c50 if t.get("execution_incident")), "| criticos:", crit, "| sin stop nativo:", sum(1 for t in c50 if t.get("sin_stop_nativo")))
print("riesgo estimado: objetivo 9 USD | en 9.0:", sum(1 for t in c50 if abs(t["risk_usd_est"]-9)<0.01), "| por debajo:", sum(1 for t in c50 if t["risk_usd_est"]<8.99), "| min", min(t["risk_usd_est"] for t in c50))
print("costos confirmados:", sum(1 for t in c50 if t.get("pnl_confirmed")), "de 50")
print("salidas:", dict(collections.Counter(t.get("exit_reason") for t in c50)))
print("direcciones:", dict(collections.Counter(t.get("dir") for t in c50)), "| TF:", dict(collections.Counter(t.get("poi_tf") for t in c50)))
print("\n--- gate pre-registrado ---")
print("n exacto = 50:", n==50)
print("avgR puntual > +0.20: %s (%+.3f)" % (avg>0.2, avg))
print("win rate puntual >= 55%%: %s (%.1f%%)" % (100*k/n>=55, 100*k/n))
print("Wilson inferior >= 55%%: %s (%.1f%%)" % (100*wl>=55, 100*wl))
print("PF neto > 1.0: %s (%.2f)" % (pf>1.0, pf))
print("incidentes criticos = 0:", crit==0)
informe("FUERA DE COHORTE (descriptivo, no pre-registrado): cierres 51 en adelante, misma politica", ce[50:], completo=False)
