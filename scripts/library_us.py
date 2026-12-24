"""Build the reading library and the self-service inquiry page."""
from pathlib import Path
from html import escape as esc
import json

ROOT = '/remodeling/'
GUIDES = ROOT+'guides/'
SERVICES = ROOT+'services/'
articles = [line.split('|') for line in Path('scripts/guides.psv').read_text().splitlines()]
offers = [
 ('Estimate review',19,'One estimate, up to two pages. Get a marked list of missing items, unclear charges and questions for your contractor.'),
 ('Compare two bids',29,'Two bids for the same room, up to four pages total. Get a side-by-side scope and allowance comparison.'),
 ('PDF quantity takeoff',39,'One trade on a simple scaled sheet. Receive an itemized quantity table with units and a marked plan.'),
 ('Detailed quantity check',59,'One trade on up to two scaled sheets. Receive a variance table comparing billed and measured quantities.'),
 ('Preliminary project budget',99,'One room and up to three drawings. Get a spreadsheet separating quantities, local rates you provide and open allowances.')]
nav=f'<nav class="nxbar"><a href="{ROOT}">Calculators</a><a href="{GUIDES}">Project guides</a><a href="{SERVICES}">Review my estimate ↗</a></nav>'
meter='<script defer src="/events.js"></script>'
notice='<p class="nxnotice">We count page views and tool actions without analytics cookies. Calculator inputs stay on your device.</p>'
def url(a):
    return GUIDES+a[1]+'/'
def related(key,skip=None):
    pages=[a for a in articles if a[0]==key and a[1]!=skip]
    return '<nav class="nxmore"><b>Further reading</b>'+''.join(f'<a href="{url(a)}">{esc(a[2])} →</a>' for a in pages)+f'<a href="{SERVICES}">Request a document review →</a></nav>'
def build(site,base,head,projects,slugs,icon):
    tools={p[0]:(p[1],s,icon(p[-1])) for p,s in zip(projects,slugs)}
    def page(path,title,desc,body,article=False):
        folder=site/path.strip('/')
        folder.mkdir(exist_ok=True,parents=True)
        steps=[('Nexux','/'),('Remodeling',ROOT)]+([('Guides',GUIDES)] if article else [])+[(title,path)]
        data=[{'@type':'BreadcrumbList','itemListElement':[{'@type':'ListItem','position':n,'name':t,'item':base+s} for n,(t,s) in enumerate(steps,1)]}]
        if article:
            data.append({'@type':'Article','headline':title,'description':desc,'mainEntityOfPage':base+path,'author':{'@type':'Organization','name':'Nexux','url':base+ROOT}})
        metadata=head(path,title+' | Nexux',desc)
        if article: metadata=metadata.replace('content="website"','content="article"')
        (folder/'index.html').write_text(f'''<!doctype html>
<html lang="en-US"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{metadata}<link rel="stylesheet" href="/remodeling/planner.css">{meter}
<script type="application/ld+json">{json.dumps({'@context':'https://schema.org','@graph':data})}</script></head>
<body><header><a href="/remodeling/" class="brand"><img src="/icon.svg" alt="">NEXUX</a>{nav}</header>
<main><div class="eyeline">U.S. REMODELING / {'FIELD NOTES' if article else 'PLANNING'}</div>
<h1>{esc(title)}</h1><p class="lead">{esc(desc)}</p>{body}</main>
<footer>Independent estimating resources · <a href="/">Español</a>{notice}</footer></body></html>''')
    cards=''
    for i,a in enumerate(articles,1):
        key,slug,title,desc,h,p,h2,p2,q=a
        name,tool,svg=tools[key]
        cards+=f'<a href="{url(a)}">{svg}<small>{i:02} / {name}</small><b>{esc(title)}</b></a>'
        body=f'''<div class="layout"><article class="reading"><h2>{esc(h)}</h2><p>{esc(p)}</p>
<h2>{esc(h2)}</h2><p>{esc(p2)}</p>
<small>Dollar figures are worked examples. Use local quotes for your project.</small>
<blockquote><div class="eyeline">ASK YOUR CONTRACTOR</div>{esc(q)}</blockquote></article>
<aside>{svg}<h2>Run your numbers</h2><p>Enter your own dimensions and prices in the {name.lower()} calculator.</p>
<a class="nxgo" href="{tool}">Open calculator →</a><p><a href="{SERVICES}">Get an estimate reviewed</a></p></aside></div>{related(key,slug)}'''
        page(url(a),title,desc,body,True)
    page(GUIDES,'Remodeling field guides','Work through 20 practical examples before comparing bids. Each guide includes a question to ask your contractor and a calculator to try.',f'<nav class="nxgrid">{cards}</nav>')
    packages=''.join(f'<a href="#request" data-offer="{i}"><small>From US${price}</small><b>{label}</b><span>{text}</span><u>Ask about this service ↘</u></a>' for i,(label,price,text) in enumerate(offers))
    options=''.join(f'<option value="{i}">{name} · from US${price}</option>' for i,(name,price,_) in enumerate(offers))
    page(SERVICES,'Get a second look at your estimate','An independent construction professional in Chile with 23 years of experience reviews residential estimates and PDF plans in English or Spanish.',
        f'''<div class="nxgrid">{packages}</div>
<div class="layout"><section id="request"><h2>Request a quote</h2><p>Choose a service and leave a reply address. We’ll confirm scope, price and timing by email before any work begins. No payment or files required here.</p>
<form id="inquiry" method="post" action="/request-review">
<label>Service<select name="service">{options}</select></label>
<label>Reply email<input name="email" type="email" autocomplete="email" maxlength="160" required placeholder="you@example.com"></label>
<label hidden style="display:none">Leave blank<input name="website" tabindex="-1" autocomplete="off"></label>
<small>Your email and selection go to Nexux in Chile only to answer this request. Requests are kept for up to 30 days. Please leave personal documents out of your first message.</small>
<button>Request a quote →</button><strong role="status" aria-live="polite"></strong></form></section>
<aside><h2>What to expect</h2><p>Remote document review only. We can check measurements and reconcile prices against the materials you supply.</p><p>Local site inspections, engineering, permits, professional certification and contractor referrals are outside this service.</p></aside></div>
<script defer src="/remodeling/request.js"></script>''')
    return [GUIDES,SERVICES]+[url(a) for a in articles]
