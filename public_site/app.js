const $=s=>document.querySelector(s)
const paths={search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',save:'M5 21V5q0-2 2-2h10q2 0 2 2v16l-7-5z',menu:'M3 6h18M3 12h18M3 18h18',close:'M5 5l14 14M5 19L19 5',arrow:'M3 12h17m-7-7 7 7-7 7',calc:'M7 2h10q3 0 3 3v14q0 3-3 3H7q-3 0-3-3V5q0-3 3-3M8 6h8M8 11h.1M12 11h.1M16 11h.1M8 15h.1M12 15h.1M16 15v3M8 18h.1M12 18h.1',list:'M9 4H5v18h14V4h-4M9 2h6v4H9zM9 11h6M9 15h6'}
const icon=k=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[k]+'"/></svg>'
document.querySelectorAll('[data-i]').forEach(x=>x.outerHTML=icon(x.dataset.i))
const calcs=[
 ['Hormigón','m³','Calcula una losa rectangular. Usa el espesor indicado en tu proyecto. No incluye vigas ni fundaciones.',[['Largo (m)',5],['Ancho (m)',4],['Espesor (cm)',10]],5],
 ['Pintura','envase','Mide una pared o suma el largo de muros de igual altura. Descuenta puertas y ventanas. Comprueba el rendimiento por mano.',[['Largo total (m)',14],['Alto (m)',2.4],['Vanos (m²)',2],['Manos',2],['Rinde (m²/L)',10],['Litros por envase',3.6]],5],
 ['Piso flotante','caja','Usa los m² por caja de la etiqueta y ajusta la merma según cortes y orientación.',[['Largo (m)',4],['Ancho (m)',3],['m² por caja',2.4]],10],
 ['Cerámicas','caja','Calcula un paño rectangular. Revisa la cobertura y el despiece antes de comprar.',[['Largo (m)',3],['Ancho (m)',2],['m² por caja',1.44]],10],
 ['Ladrillos','ladrillo','Para un muro de una hoja. Usa las medidas de la cara visible del ladrillo. El cálculo incluye las juntas, sin mortero adicional.',[['Largo muro (m)',5],['Alto muro (m)',2],['Vanos (m²)',0],['Largo pieza (cm)',29],['Alto pieza (cm)',14],['Junta (cm)',1]],5],
 ['Techumbre','plancha','Calcula un faldón rectangular. Mide sobre la pendiente, incluyendo aleros. Usa dimensiones útiles después de traslapos. Redondea filas y columnas por separado.',[['Frente (m)',6],['Largo inclinado (m)',4],['Ancho útil (m)',0.85],['Largo útil (m)',2]],0]
]
const texts=[
 ['Cómo calcular las cajas de piso flotante',2,'Mide el recinto','Divide una planta irregular en rectángulos sin superposición. Para un estar de 4 × 3 m tienes 12 m². Suma las superficies antes de redondear si usarás el mismo piso.','Considera los cortes','Para este ejemplo usamos 10% de merma. Son 13,2 m². Si cada caja cubre 2,4 m², el resultado es 5,5 cajas. Compra 6 cajas completas.','Antes de elegir','Una huincha sirve para tramos cortos. Un distanciómetro como el Bosch GLM 25-23 permite medir varios recintos. Para elegir, revisa alcance, precisión declarada y referencia de medición.'],
 ['Cómo estimar la pintura de una habitación',1,'Calcula la superficie neta','Un cuarto de 4 × 3 m tiene 14 m de perímetro. Con 2,4 m de altura y 2 m² de vanos quedan 31,6 m² de muros. El cielo se mide aparte.','Revisa el envase','Para dos manos a 10 m² por litro, calcula 31,6 × 2 ÷ 10 = 6,32 litros. Con un 5% adicional necesitas 6,636 litros. Dos envases de 3,6 litros alcanzan en este ejemplo.','Elige el rodillo','Compara el largo de pelo con la textura del muro y la recomendación del fabricante de la pintura. Una superficie porosa puede consumir más.'],
 ['Del plano a la obra en tres pasos',0,'Identifica la versión','Revisa fecha, revisión y unidades. Distingue ejes, caras terminadas y medidas exteriores. Para una losa busca también el corte con el espesor especificado.','Comprueba la escala','Calibra con una cota conocida y comprueba otra perpendicular. Si no cuadran, evita medir sobre la imagen hasta conseguir el plano correcto.','Anota las diferencias','Contrasta con la obra antes de comprar. Marca las áreas medidas, deja registro de exclusiones y guarda por separado la cantidad neta y la merma.'],
 ['Huincha o medidor láser',2,'Una habitación amoblada','Para muchos recintos, un láser permite medir entre paredes sin extender una cinta. Como referencias de catálogo, el Bosch GLM 25-23 indica 25 m de alcance y el GLM 40, 40 m. Para una pieza de 4 m, el alcance por sí solo no justifica pagar más.','Piezas, zócalos y cortes','Una huincha permite marcar directamente sobre la pieza y sirve para comprobar la distancia de referencia del láser.','Decisión de compra','Si solo vas a instalar piso en una pieza y ya tienes huincha, empieza con ella. Si mides a diario, compara la tolerancia, la visibilidad y el costo por uso.'],
 ['Nivel de burbuja o nivel láser',3,'Comprobaciones locales','Un nivel de burbuja permite comprobar una pieza a corta distancia. Es portátil y no necesita batería.','Referencias continuas','Para alinear revestimientos en varios muros, un láser de líneas proyecta una referencia común. Una proyección de 360° puede reducir los cambios de posición.','Qué comparar','Revisa tolerancia a la distancia de trabajo, soporte incluido y visibilidad con la luz del recinto. Un nivel alinea. Para medir largos necesitas una huincha o distanciómetro.'],
 ['Medidor de humedad con o sin puntas',2,'Con puntas','Mide en puntos concretos y puede dejar marcas. En madera, verifica que el equipo admita la especie y el espesor de la pieza.','Sin puntas','Permite recorrer una superficie sin perforarla. El sustrato y la profundidad de lectura afectan el resultado.','Antes de comprar','Un detector para madera no necesariamente sirve para evaluar un radier. Comprueba el método exigido por el fabricante del piso antes de interpretar una lectura.'],
 ['01 · Escalas y unidades',0,'De centímetros a metros','Expresa todas las dimensiones en la misma unidad. A escala 1:50, un centímetro en un plano correctamente impreso representa 50 centímetros reales.','Ejercicio','En un plano 1:50 sin reescalar, ¿cuánto mide un lado de 8 cm?','Solución','8 × 50 = 400 cm, es decir, 4 metros. En un archivo digital, comprueba siempre la escala con una cota conocida.'],
 ['02 · Superficies y vanos',1,'Del área bruta al área neta','Multiplica el largo del muro por su altura. Para calcular solo la cara pintada, resta la superficie de puertas y ventanas sin contar dos veces ningún vano.','Ejercicio','Un muro mide 5 × 2,4 m y tiene una ventana de 1,5 × 1,2 m. ¿Cuántos metros cuadrados se pintan?','Solución','12 − 1,8 = 10,2 m² por mano. Los retornos de la ventana se miden aparte.'],
 ['03 · Merma y presupuesto',2,'Del cálculo a la compra','La merma se aplica antes de redondear a unidades de venta. Aplica el precio a las cajas completas.','Ejercicio','Necesitas cubrir 20 m², estimas 8% de merma y cada caja de 2 m² cuesta $18.000. ¿Cuánto debes presupuestar?','Solución','20 × 1,08 = 21,6 m². Redondea 10,8 a 11 cajas. Presupuesta $198.000 para ese material, sin flete ni instalación.']
]
let saved=[],budget=[]
try{saved=JSON.parse(localStorage.getItem('nx.guia')||'[]');budget=JSON.parse(localStorage.getItem('nx.obra')||'[]')}catch{}
function sync(){
 $('#count').textContent=saved.length||''
 try{localStorage.setItem('nx.guia',JSON.stringify(saved));localStorage.setItem('nx.obra',JSON.stringify(budget));return true}catch{return false}
}
sync()
const row=(id,name)=>'<button class="item" data-go="'+id+'">'+name+icon('arrow')+'</button>'
const photo=i=>'<span class="photo" style="--x:'+i*50+'%"></span>'
$('#cards').innerHTML=calcs.map(([name],i)=>'<button class="card" data-go="c'+i+'"><span class="mat" style="--x:'+i%3*50+'%;--y:'+(i>2?100:0)+'%"></span><strong>'+name+icon('arrow')+'</strong></button>').join('')
$('#guides').innerHTML=texts.slice(0,3).map(([title],i)=>'<button class="story" data-go="t'+i+'">'+photo(i)+'<div><small>'+['Pisos','Pintura','Planos'][i]+' · 2 min</small><h3>'+title+'</h3></div></button>').join('')
texts.forEach(([title],i)=>{if(i>=3)$(i<6?'#compare':'#lessons').innerHTML+=row('t'+i,title)})
const panel=$('#panel'),content=$('#content')
function modal(tag,title,body){
 $('#tag').textContent=tag
 content.innerHTML='<h2 id="heading">'+title+'</h2>'+body
 if(!panel.open)panel.showModal()
 panel.scrollTop=0
 $('#close').focus({preventScroll:true})
}
const fmt=x=>x.toLocaleString('es-CL',{maximumFractionDigits:4}), money=x=>'$'+Math.round(x).toLocaleString('es-CL')
const up=n=>Math.ceil(+n.toPrecision(13))
function compute(i,vals){
 const [a,b,c,d,e,f]=vals,area=a*b,net=area-([1,4].includes(i)?c:0),factor=1+vals.at(-2)/100
 if(net<=0)return null
 let raw=net,detail=fmt(net)+' m² netos'
 if(i===0){raw=net*c/100;detail+=' × '+fmt(c)+' cm de espesor'}
 if(i===1){raw=net*d/e/f;detail+=' · '+fmt(raw*f*factor)+' L con merma'}
 if(i===2||i===3){raw=net/c;detail+=' · '+fmt(net*factor)+' m² con merma'}
 if(i===4)raw=net*10000/((d+f)*(e+f))
 if(i===5){raw=up(a/c)*up(b/d);detail+=' · '+up(a/c)+' columnas × '+up(b/d)+' filas'}
 const units=i===0?up(raw*factor*1000)/1000:up(raw*factor)
 const cost=units*vals.at(-1)
 if(!Number.isSafeInteger(Math.round(cost))||units>1e10)return null
 return {i,units,cost,vals,detail}
}
function total(x){
 let u=calcs[x.i][1]
 return fmt(x.units)+' '+u+(x.units===1||x.i===0?'':'s')
}
function calculator(i,edit=-1){
 let [name,unit,hint,fields,waste]=calcs[i]
 const all=[...fields,['Merma (%)',waste],['Precio por '+unit+' (CLP)',0]]
 const vals=edit<0?all.map(x=>x[1]):budget[edit].vals
 modal('Calculadora',name,'<p>'+hint+'</p><form><div class="fields">'+all.map(([label],j)=>'<label>'+label+'<input type="text" inputmode="decimal" maxlength="12" value="'+vals[j]+'"></label>').join('')+'</div><div id="result" aria-live="polite"></div><small>Valores de ejemplo editables. Precio opcional en pesos sin separador de miles. Solo materiales.</small><button class="btn primary" type="submit">'+(edit<0?'Agregar al presupuesto':'Guardar cambios')+'</button></form>')
 const form=$('form')
 function update(){
 let v=[...form.querySelectorAll('input')].map((el,j)=>{
 let t=el.value.trim().replace(',','.'),n=Number(t),label=all[j][0]
 let ok=/^\d+(\.\d+)?$/.test(t)&&n>=(/Vanos|Merma|Precio|Junta/.test(label)?0:0.0001)&&n<=(label.includes('Merma')?100:1e9)&&(!/Manos|Precio/.test(label)||Number.isInteger(n))
 el.setAttribute('aria-invalid',String(!ok))
 return ok?n:NaN})
 let x=v.every(Number.isFinite)&&compute(i,v)
 $('#result').classList.toggle('error',!x)
 $('#result').innerHTML=x?'<strong>'+total(x)+'</strong>'+x.detail+(x.cost?'<br>Subtotal estimado · '+money(x.cost):''):'Revisa las medidas y los vanos. Merma de 0 a 100%. Usa enteros para manos y precios.'
 $('form button').disabled=!x
 return x
 }
 form.oninput=update;update()
 form.onsubmit=e=>{e.preventDefault();let x=update();if(!x)return;budget[edit<0?budget.length:edit]=x;sync();showBudget()}
}
function showBudget(){
 let n=budget.reduce((a,x)=>a+x.cost,0)
 modal('Materiales','Mi presupuesto',(!sync()?'<p>Datos disponibles solo en esta sesión.</p>':'')+(budget.length?budget.map((x,j)=>'<div class="row line"><button data-edit="'+j+'">'+calcs[x.i][0]+' · '+total(x)+'<small>Editar medidas</small></button><b>'+(x.cost?money(x.cost):'Sin precio')+'</b><button aria-label="Quitar '+calcs[x.i][0]+'" data-del="'+j+'">'+icon('close')+'</button></div>').join('')+'<div class="box"><h3>'+money(n)+' CLP</h3>'+(budget.some(x=>!x.cost)?'Subtotal parcial. Faltan precios.':'Total de materiales estimado.')+'</div><button class="btn secondary" data-go="download">Descargar presupuesto CSV</button>':'<p>Calcula un material y agrégalo aquí para sumar el costo de tu obra.</p>')+'<a class="btn primary" href="#calculadoras">Elegir material</a>')
}
function download(){
 const lines=[['Material','Cantidad','Unidad','Precio CLP','Subtotal CLP','Medidas']]
 budget.forEach(x=>lines.push([calcs[x.i][0],String(x.units).replace('.',','),calcs[x.i][1],x.vals.at(-1)||'',x.cost?Math.round(x.cost):'',x.detail]))
 lines.push(['Total con precios ingresados','','','',Math.round(budget.reduce((a,x)=>a+x.cost,0))])
 let a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+lines.map(r=>r.join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'}));a.download='Nexux-presupuesto.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
function article(i){
 let [title,id,a,b,c,d,e,f]=texts[i]
 modal(i<3?'Guía práctica':i<6?'Comparativa':'Academia',title,(i<3?photo(i):'')+'<h3>'+a+'</h3><p>'+b+'</p><h3>'+c+'</h3><p>'+d+'</p>'+(i>=6?'<details><summary>Ver solución</summary><p>'+f+'</p></details>':'<h3>'+e+'</h3><p>'+f+'</p>')+row('c'+id,'Calcular · '+calcs[id][0])+'<button class="btn secondary" data-go="s'+i+'">'+icon('save')+(saved.includes(i)?'Quitar de guardados':'Guardar lectura')+'</button>')
}
const clean=s=>s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'')
function search(){
 modal('Nexux','Buscar','<input id="query" type="search" aria-label="Buscar contenido" placeholder="Prueba con piso, pintura o láser"><div id="hits"></div>')
 const find=$('#query')
 find.oninput=()=>{let q=clean(find.value.trim());$('#hits').innerHTML=[...calcs,...texts].map((v,i)=>clean(v.join(' ')).includes(q)?row(i<6?'c'+i:'t'+(i-6),v[0]):'').join('')||'<p>Sin resultados. Prueba con otro material.</p>'}
 find.oninput();find.focus()
}
function go(k){
 if(k==='budget')return showBudget()
 if(k==='download')return download()
 if(k==='search')return search()
 if(k==='about')return modal('Nexux','Acerca de Nexux','<p>Herramientas gratuitas para planificar obras y remodelaciones en Chile. Verifica las medidas en terreno y el rendimiento de cada producto. Estas estimaciones no sustituyen el proyecto técnico.</p><p>Los presupuestos y lecturas se guardan en este navegador. Las imágenes son ilustraciones generadas con IA. No hay enlaces comerciales activos ni productos probados por Nexux.</p>')
 if(k==='saved')return modal('Biblioteca','Guardados',saved.map(i=>row('t'+i,texts[i][0])).join('')||'<p>Guarda tus guías, comparativas y lecciones favoritas desde cada lectura.</p><a class="btn primary" href="#guias">Explorar guías</a>')
 let i=+k.slice(1)
 if(k[0]==='c')return calculator(i)
 if(k[0]==='s'){saved=saved.includes(i)?saved.filter(x=>x!==i):[...saved,i];sync()}
 article(i)
}
document.addEventListener('click',e=>{
 let t=e.target.closest('button,a')
 if(t?.id==='menu'){$('#menu').setAttribute('aria-expanded',$('#nav').classList.toggle('open'));return}
 $('#nav').classList.remove('open');$('#menu').setAttribute('aria-expanded','false')
 if(e.target===panel||t?.id==='close'||t?.matches('a[href^="#"]'))panel.close()
 if(!t)return
 if(t.dataset.go)go(t.dataset.go)
 if(t.hasAttribute('data-del')){budget.splice(+t.dataset.del,1);sync();showBudget()}
 if(t.hasAttribute('data-edit'))calculator(budget[t.dataset.edit].i,+t.dataset.edit)
})
function active(){
 let links=[...document.querySelectorAll('nav a')]
 let current=links.filter(a=>$(a.hash).getBoundingClientRect().top<=130).pop()||links[0]
 if(innerHeight+scrollY>=document.body.scrollHeight-2)current=links.at(-1)
 links.forEach(a=>a.classList.toggle('active',a===current))
}
addEventListener('scroll',active,{passive:true});active()
