'use strict';
const form = document.querySelector('form');
const total = document.getElementById('total');
const items = document.getElementById('items');
const printButton = document.getElementById('print');
const money = new Intl.NumberFormat('en-US', { style:'currency', currency:'USD' });
const count = n => Math.ceil(Number(n.toPrecision(14)));
const cents = n => Math.round(Number((n * 100).toPrecision(14)));
const qty = n => n.toLocaleString('en-US', {maximumFractionDigits:2});
const plans = {
  solar(use,percent,yieldPerKW,watts,rate,battery,upgrades) {
    const panels=count(use*percent*10/(yieldPerKW*watts));
    const size=panels*watts/1000;
    return [[qty(panels)+' panels · '+qty(size)+' kW DC · ~'+qty(size*yieldPerKW)+' kWh/yr',panels*watts*rate],
      ['Battery',battery],['Site upgrades',upgrades]];
  },
  hvac(n,equipment,labor,feet,duct,controls,remove,test) {
    return [['Equipment · '+n,equipment*n],['Labor',labor*n],['Ductwork',feet*duct],
      ['Electrical & controls',controls],['Removal',remove*n],['Startup & testing',test]];
  },
  refacing(doors,door,fronts,front,hardware,area,veneer,hours,rate,finish) {
    return [['Doors',doors*door],['Drawer fronts',fronts*front],['Hardware',(doors+fronts)*hardware],
      ['Veneer',area*veneer],['Installation',hours*rate],['Trim & disposal',finish]];
  },
  bathroom(l,w,wall,waste,floorRate,wallRate,fixtures,hrs,rate,plumbing) {
    const extra=1+waste/100;
    return [
      ['Floor tile · '+qty(l*w*extra)+' sq ft',l*w*extra*floorRate],
      ['Wall tile · '+qty(wall*extra)+' sq ft',wall*extra*wallRate],
      ['Fixtures & fittings',fixtures],['Labor',hrs*rate],['Plumbing changes',plumbing]
    ];
  },
  kitchen(run,cabinets,sf,top,appliances,labor,utilities,finishes) {
    return [['Cabinets',run*cabinets],['Counters',sf*top],['Appliances',appliances],
      ['Installation',labor],['Utility work',utilities],['Floor & backsplash',finishes]];
  },
  roof(l,w,rise,waste,coverage,price,labor,layers,removal,repairs) {
    const area=l*w*Math.hypot(1,rise/12);
    const bundles=count(area*(1+waste/100)/coverage);
    return [['Shingles · '+qty(bundles)+' bundles',bundles*price],
      ['Labor · '+qty(area/100)+' squares',area/100*labor],
      ['Tear-off · '+qty(area)+' sq ft × '+layers,area/100*layers*removal],
      ['Deck repairs & disposal',repairs]];
  },
  window(a,priceA,installA,b,priceB,installB,trim,repair) {
    return [['Inserts · '+a,a*priceA],['Full frames · '+b,b*priceB],
      ['Installation',a*installA+b*installB],['Trim & removal',(a+b)*trim],['Repairs',repair]];
  },
  flooring(l,w,extra,waste,coverage,price,install,remove,feet,trim) {
    const net=l*w+extra;
    const boxes=count(net*(1+waste/100)/coverage);
    return [['Flooring · '+qty(boxes)+' boxes',boxes*price],['Install · '+qty(net)+' sq ft',net*install],
      ['Removal',net*remove],['Trim',feet*trim]];
  }
};
function row(label,amount){
  const line=document.createElement('div');
  const value=document.createElement('b');
  value.textContent=money.format(amount/100);
  line.append(label,value);
  items.append(line);
}
function update(){
  const values=Array.from(form.elements,el=>el.valueAsNumber);
  const project=form.dataset.project;
  items.replaceChildren();
  printButton.disabled=true;
  total.textContent='—';
  if (!form.checkValidity()) {
    items.textContent='Check the highlighted fields. Use positive measurements, whole counts and percentages from 0 to 100.';
    return;
  }
  if (project==='refacing' && !values[0] && !values[2]) {
    items.textContent='Enter at least one door or drawer front.';
    return;
  }
  if (project==='window' && !values[0] && !values[3]) {
    items.textContent='Enter at least one window in either group.';
    return;
  }
  const reserve=values.pop(), other=values.pop();
  const lines=plans[project](...values);
  lines.push(['Other costs',other]);
  const subtotal=lines.reduce((s,line)=>s+cents(line[1]),0);
  const buffer=cents(subtotal/100*reserve/100);
  if (!Number.isSafeInteger(subtotal+buffer)) {
    items.textContent='Check the dimensions and unit prices. This estimate is too large.';
    return;
  }
  lines.forEach(([label,n])=>row(label,cents(n)));
  row('Subtotal',subtotal);
  row('Contingency · '+reserve+'%',buffer);
  total.textContent=money.format((subtotal+buffer)/100);
  printButton.disabled=false;
}
form.addEventListener('input',update);
form.onsubmit=e=>e.preventDefault();
document.getElementById('reset').onclick=()=>{form.reset();update()};
printButton.onclick=()=>window.print();
update();
