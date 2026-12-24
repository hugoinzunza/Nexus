"""Generate the static US project pages and the public sitemap. Run from repo root."""
from pathlib import Path
from html import escape
import json
from projects_us import extra_projects
import library_us as library

site = Path('public_site')
base = 'https://nexux.cl'
root = '/remodeling/'
# key, title, description, fields (label, example, minimum, step), method, advice, line drawing
projects = [
('bathroom','Bathroom Remodel',
 'Estimate a bathroom remodel with separate costs for floor tile, shower walls, fixtures, labor and plumbing changes.',
 [('Floor length (ft)',8,.01),('Floor width (ft)',5,.01),('Wall tile area (sq ft)',80),('Extra tile (%)',10),('Floor tile ($/sq ft)',5),('Wall tile ($/sq ft)',6),('Vanity, fixtures & fittings ($)',1500),('Labor hours',60),('Labor ($/hour)',75),('Plumbing changes ($)',0)],
 'Multiply floor length by width. Add the wall tile cost separately and apply the extra tile percentage to both material costs. Labor is hours times the hourly rate.',
 'Does the quote move the plumbing?', 'A shower conversion can change the drain location. Check whether the plumber is already in your labor figure. Add waterproofing, demolition and disposal under other costs if they are separate. For a tile-only order, use the <a href="/remodeling/#estimate">bathroom floor calculator</a>.',
 'M5 23h38l-3 8q-1 4-6 4H14q-5 0-6-4z M10 23V11a5 5 0 0 1 10 0v2M16 13h8M13 35l-2 4m24-4 2 4'),
('kitchen','Kitchen Remodel',
 'Plan a kitchen renovation by cabinet length, countertop area, appliance budget and labor. Compare a simple refresh with moving utilities.',
 [('Cabinet run (linear ft)',18,.01),('Cabinets ($/linear ft)',250),('Countertops (sq ft)',40),('Counters ($/sq ft)',65),('Appliances ($)',2500),('Installation labor ($)',3200),('Plumbing & electrical changes ($)',0),('Flooring & backsplash ($)',900)],
 'Multiply the cabinet run by the quoted price per linear foot and the counter area by its unit price. Add appliances, installation, utility work and finishes.',
 'What does a linear foot include?', 'Use the same cabinet definition as the supplier. If their rate covers both upper and lower cabinets, count that run once. Measure an island separately. If the countertop price includes installation, exclude that work from labor.',
 'M5 6h38v12H5zM24 6v12M4 26h40M6 26v15h36V26M18 26v15M30 26v15M18 33h12M20 13v2M28 13v2'),
('roof','Roof Replacement',
 'Calculate sloped roof area, shingle bundles, tear-off and installation costs from a roof footprint and pitch.',
 [('Plan length incl. overhangs (ft)',40,.01),('Plan width incl. overhangs (ft)',30,.01),('Rise per 12 in of run',6),('Shingle waste (%)',10),('Coverage (sq ft/bundle)',33.33,.01),('Price per bundle ($)',40),('Install labor ($/roofing square)',180),('Layers to remove',1,0,1),('Removal ($/square/layer)',45),('Deck repairs & disposal ($)',500)],
 'For one uniform pitch, multiply horizontal plan area by √(1 + (rise ÷ 12)²). One roofing square covers 100 sq ft. Waste applies to shingles only. Round up to whole bundles using the labeled coverage. Labor and tear-off use the actual sloped area.',
 'Does the bid include tear-off?', 'Check the number of existing layers and whether hauling is included. Price flashing, underlayment and permits separately if needed. For mixed slopes, calculate each section separately. Use plan dimensions or a contractor’s measurements. <a href="https://www.iko.com/na/blog/how-many-shingles-in-a-bundle/">IKO explains bundle coverage</a>.',
 'M3 24 24 6l21 18M8 21v19h32V21M19 40V27h10v13M33 13V8h6v11'),
('window','Window Replacement',
 'Estimate replacement window costs by opening. Compare insert and full-frame units, installation, trim and disposal in one budget.',
 [('Insert windows',6,0,1),('Insert unit ($)',400),('Install per insert ($)',160),('Full-frame windows',2,0,1),('Full-frame unit ($)',600),('Install per full frame ($)',300),('Trim & removal per opening ($)',65),('Frame repairs ($)',0)],
 'Multiply the count in each group by its unit and installation costs. Apply trim and removal to every opening, then add the repair allowance once.',
 'What is included per opening?', 'Enter zero for a group you do not need. Compare bids for the same frame material, glass and installation method. If a unit price already includes labor, set the matching installation rate to zero. This budget does not determine ordering dimensions.',
 'M7 4h34v36H7zM12 9h24v26H12zM24 9v26M12 22h24M4 41h40'),
('flooring','Flooring Installation',
 'Estimate flooring boxes, installation, old floor removal and trim. Adjust waste and box coverage for tile, laminate or vinyl.',
 [('Room length (ft)',16,.01),('Room width (ft)',12,.01),('Extra area (sq ft)',0),('Waste (%)',10),('Coverage (sq ft/box)',20,.01),('Price per box ($)',64),('Installation ($/sq ft)',3),('Removal ($/sq ft)',1),('Trim (linear ft)',50),('Trim ($/linear ft)',3)],
 'Add any extra area to the rectangular room. Multiply by the waste allowance, divide by box coverage and round up once. Installation and removal are charged on net area. Trim is measured in linear feet.',
 'How many boxes should I buy?', 'For an L-shaped room, divide the floor into two rectangles. Enter the second area as extra square feet. Combine rooms only when they use the same product. Confirm the layout allowance and include leveling or underlayment if needed.',
 'M5 7h38v34H5zM5 18h38M5 30h38M18 7v11M32 18v12M14 30v11M36 30v11')]
projects.extend(extra_projects)
common = [('Other costs incl. permits & tax ($)',0),('Contingency (%)',10)]
slugs = [root+x[1].lower().replace(' ','-')+'-cost-calculator/' for x in projects]

def head(path,title,desc,lang='en-US'):
    url=base+path
    return f"""<title>{escape(title)}</title>
<meta name="description" content="{escape(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website"><meta property="og:url" content="{url}">
<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(desc)}">
<meta property="og:image" content="{base}/img/casa.webp"><meta property="og:locale" content="{lang.replace('-','_')}">
<link rel="icon" href="/icon.svg">"""

def icon(d):
    return f'<svg viewBox="0 0 48 48" stroke="currentColor" stroke-width="2" stroke-linejoin="round" fill="none" aria-hidden="true"><path d="{d}"/></svg>'

def links(exclude=None):
    return '<nav class="tools" aria-label="Project calculators">'+''.join(
        f'<a href="{url}">{icon(item[-1])}<span>{item[1]}</span><b aria-hidden="true">↗</b></a>'
        for item,url in zip(projects,slugs) if url!=exclude)+'</nav>'

extra_urls = library.build(site,base,head,projects,slugs,icon)
for i, (item,url) in enumerate(zip(projects,slugs),1):
    key,name,desc,fields,method,question,advice,d=item
    title=name+' Cost Calculator'
    crumbs={'@context':'https://schema.org','@type':'BreadcrumbList','itemListElement':[
        {'@type':'ListItem','position':j,'name':label,'item':base+link}
        for j,(label,link) in enumerate([('Nexux','/'),('Remodeling',root),(title,url)],1)]}
    inputs=''
    for f in fields+common:
        label,value,*rest=f
        low,step=(rest+[0, 'any'])[:2] if len(rest)!=1 else (rest[0],'any')
        high=100 if '(%)' in label else 10000000
        inputs+=f'<label>{escape(label)}<input type="number" value="{value}" min="{low}" max="{high}" step="{step}" required></label>\n'
    folder=site/url.strip('/')
    folder.mkdir(exist_ok=True)
    (folder/'index.html').write_text(f"""<!doctype html>
<html lang="en-US"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{head(url,title+' (USD) | Nexux',desc)}
<link rel="stylesheet" href="../planner.css">{library.meter}<script src="../planner.js" defer></script>
<script type="application/ld+json">{json.dumps(crumbs)}</script></head>
<body><header><a href="/" class="brand"><img src="/icon.svg" alt="">NEXUX</a>{library.nav}</header>
<main><div class="eyeline">U.S. REMODELING &nbsp; / &nbsp; 0{i}</div>
<h1>{title}</h1><p class="lead">{desc}</p>
<div class="layout"><section><h2>Project details</h2>
<p>Example values in U.S. dollars. Replace them with local quotes. Enter zero for items already included.</p>
<form data-project="{key}">{inputs}</form>
<button id="reset">Reset example</button></section>
<aside aria-live="polite"><div class="eyeline">ESTIMATED BUDGET</div><output id="total"></output><div id="items"></div>
<noscript>Turn on JavaScript to calculate this estimate.</noscript>
<button id="print">Print or save PDF</button></aside></div>
<section class="guide"><h2>How the estimate works</h2><p>{method} Other costs are added before contingency. The reserve is a percentage of the subtotal.</p>
<h2>{question}</h2><p>{advice}</p></section>{library.related(key)}<h2>Plan another project</h2>{links(url)}</main>
<footer>Independent planning tool · Example costs are illustrative. Only the items you enter are included. Your inputs stay in this browser.{library.notice}</footer></body></html>""")
(site/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+''.join(f'  <url><loc>{base}{url}</loc></url>\n' for url in ['/',root]+slugs+extra_urls)+'</urlset>\n')
(site/'robots.txt').write_text('User-agent: *\nAllow: /\nDisallow: /auth/\nDisallow: /api/\nDisallow: /m/\nDisallow: /admin\nDisallow: /login\nSitemap: https://nexux.cl/sitemap.xml\n')
hub=site/'remodeling/index.html'
s=hub.read_text()
s=s[:s.index('<title>')]+head(root,'Home Remodeling Cost Calculators for U.S. Projects | Nexux','Explore eight US remodeling calculators, practical cost guides and independent estimate reviews. Compare local quotes and print a project budget.')+s[s.index('<link rel="stylesheet"'):]
s=s.replace('<html lang="en">','<html lang="en-US">').replace('Plan your floor before you buy tile.','What will your remodel cost?').replace('Measure your bathroom, allow for cuts and work out how many full boxes to order. Bring the numbers to your installer for a clearer quote.','Start with a project, enter local prices and print an itemized budget to compare contractor quotes.').replace('href="#estimate">Estimate my materials','href="#projects">Choose a calculator')
start='<!-- project list -->'
if start in s:s=s.split(start)[0]+s.split('<!-- end list -->')[1]
s=s.replace('<section id="estimate">',start+library.nav+library.meter+library.notice+'<div id="projects"><h2>Project cost calculators</h2>'+links()+'</div><!-- end list --><section id="estimate">')
if 'tools.css' not in s:s=s.replace('<style>','<link rel="stylesheet" href="tools.css"><style>')
s=s.replace('This site does not offer contractor referrals or collect quote requests.', 'We offer optional document reviews. Only the service request form asks for an email address.').replace('About this project ↘','Services ↗').replace('href="#about">Services','href="/remodeling/services/">Services')
hub.write_text(s)
home=site/'index.html'
s=home.read_text()
s=s[:s.index('<title>')]+head('/','Calculadoras de materiales para construcción y remodelación | Nexux','Calcula materiales y arma tu presupuesto en pesos chilenos. Explora guías de obra y ocho calculadoras en inglés para remodelar en Estados Unidos.','es-CL')+'\n<meta name="google-site-verification" content="8KNiOcDQXtDjtYOmtE9Y9FxRPvezKMYF_O9DPGLDvRw">\n'+s[s.index('<link rel="stylesheet"'):]
if library.meter not in s:
    s=s.replace('</body>',library.meter+'</body>').replace('</footer>','<p class="wrap">Contamos visitas y uso de calculadoras sin cookies de analítica ni datos de tus cálculos.</p></footer>')
home.write_text(s.replace('US remodeling guide</a>','US remodeling calculators</a>'))
