"""Public counters and quote requests, kept separate from user/trading data."""
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, Response

from core.paths import persist_dir

ROOT = Path(__file__).resolve().parents[1]
PAGES = {'/'+str(f.parent.relative_to(ROOT/'public_site')).strip('.') for f in
         (ROOT/'public_site').rglob('index.html')}
OFFERS = ('Revisión', 'Comparación', 'Cubicación', 'Control de cantidades', 'Presupuesto')
EVENTS = ('view','calculate','print','review','request')


@contextmanager
def storage():
    path = Path(persist_dir(str(ROOT))) / 'public-metrics.sqlite3'
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS totals(day TEXT,page TEXT,event TEXT,n INTEGER,PRIMARY KEY(day,page,event))')
        db.execute('CREATE TABLE IF NOT EXISTS inquiries(created TEXT,email TEXT,service INTEGER)')
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        db.execute('DELETE FROM inquiries WHERE created < ?', (cutoff.isoformat(),))
        yield db


def save(page, event, email=None, service=None):
    now = datetime.now(timezone.utc)
    day = now.astimezone(ZoneInfo('America/Santiago')).date().isoformat()
    with storage() as db:
        if email:
            recent = (now-timedelta(hours=1)).isoformat()
            if db.execute('SELECT 1 FROM inquiries WHERE email=? AND service=? AND created>?',(email,service,recent)).fetchone():
                return 201
            if db.execute('SELECT COUNT(*) FROM inquiries WHERE created>?',(recent,)).fetchone()[0] >= 60:
                return 429
            db.execute('INSERT INTO inquiries VALUES(?,?,?)',(now.isoformat(),email,service))
        db.execute('INSERT INTO totals VALUES(?,?,?,1) ON CONFLICT(day,page,event) DO UPDATE SET n=n+1',
                   (day,page,event))
    return 201 if email else 204


async def receive_post(req):
    if req.headers.get('origin') != 'https://'+req.url.hostname:
        return Response(status_code=403)
    if req.headers.get('content-type','').split(';')[0] != 'application/x-www-form-urlencoded':
        return Response(status_code=415)
    raw = bytearray()
    async for part in req.stream():
        if len(raw)+len(part)>1024:
            return Response(status_code=413)
        raw.extend(part)
    params=parse_qs(raw.decode('utf8','replace'),keep_blank_values=True)
    data={k:v[0] for k,v in params.items() if len(v)==1}
    if req.url.path=='/activity':
        page=data.get('page','').rstrip('/') or '/'
        event=data.get('event')
        if set(params)!={'page','event'} or page not in PAGES or event not in EVENTS[:-1]:
            return Response(status_code=400)
        args=(page,event)
    else:
        email=data.get('email','').strip().lower()
        service=data.get('service')
        if set(params)!={'email','service','website'} or data.get('website')!='' or service not in ('0','1','2','3','4') or len(email)>160 or not re.fullmatch(r'[a-z0-9_+.%\-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+',email):
            return Response(status_code=400)
        args=('/remodeling/services','request',email,int(service))
    try:
        return Response(status_code=await run_in_threadpool(save,*args))
    except (sqlite3.Error,OSError):
        return Response(status_code=503)


def dashboard():
    tz=ZoneInfo('America/Santiago')
    today=datetime.now(tz).date()
    since=(today-timedelta(days=29)).isoformat()
    with storage() as db:
        leads=db.execute('SELECT created,email,service FROM inquiries ORDER BY created DESC').fetchall()
        results=db.execute('SELECT day,page,event,n FROM totals WHERE day>=? ORDER BY day DESC',(since,)).fetchall()
    pages,days={},{}
    for day,page,event,n in results:
        for group,key in ((pages,page),(days,day)):
            group.setdefault(key,[0]*len(EVENTS))[EVENTS.index(event)]+=n
    def table(first, group):
        rows=''.join('<tr><td>'+escape(k)+'</td>'+''.join(f'<td>{n}</td>' for n in v)+'</tr>' for k,v in group.items())
        return f'<div><table><tr><th>{first}</th><th>Vistas</th><th>Cálculos</th><th>Imprimir</th><th>Ir a servicios</th><th>Solicitudes</th></tr>{rows}</table></div>'
    entries=''.join(f'<tr><td>{datetime.fromisoformat(created).astimezone(tz):%d/%m %H:%M}</td><td>{OFFERS[service]}</td><td>{escape(email)}</td></tr>' for created,email,service in leads)
    summary={f'{since} · {today}':[sum(v[i] for v in days.values()) for i in range(len(EVENTS))]}
    return HTMLResponse(f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Nexux · Actividad privada</title><style>body{{max-width:1100px;margin:auto;padding:4%;background:#f8f7f1;color:#143f36;font:16px/1.5 system-ui}}div{{overflow:auto}}table{{width:100%;background:white;border-collapse:collapse}}th,td{{padding:12px;text-align:left;border-bottom:1px solid #ddd}}th{{background:#143f36;color:white}}h2{{margin-top:32px}}</style>
    <h1>Nexux · Actividad pública</h1>Últimos 30 días · Hora de Chile
    {table('Período',summary)}
    <p>Una vista por carga visible. Cálculo cuenta la primera edición válida, imprimir y servicios cuentan el primer clic por página. Las solicitudes se cuentan al guardarse. No son ventas ni visitantes únicos. Algunos navegadores bloquean la medición.</p>
    <h2>Solicitudes de contacto · 30 días</h2><div><table><tr><th>Ingreso</th><th>Servicio</th><th>Correo sin verificar</th></tr>{entries}</table></div>
    <p>Responde manualmente. No abras adjuntos no solicitados. Los correos no se envían a terceros desde este panel.</p>
    <h2>Por página</h2>{table('Ruta',dict(sorted(pages.items(),key=lambda p:-p[1][0])))}<h2>Por día</h2>{table('Fecha',days)}</html>""",
    headers={'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})
