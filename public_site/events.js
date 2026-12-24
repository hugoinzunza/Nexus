(() => {
  if (navigator.globalPrivacyControl || navigator.doNotTrack === '1') return;
  const sent = new Set();
  function record(event) {
    if (sent.has(event) || document.visibilityState !== 'visible') return;
    sent.add(event);
    const body = new URLSearchParams({page:location.pathname,event});
    fetch('/activity',{method:'POST',body,credentials:'omit',referrerPolicy:'no-referrer',keepalive:true}).catch(()=>{});
  }
  record('view');
  document.addEventListener('visibilitychange',()=>record('view'));
  document.addEventListener('input',e=>{
    const form=e.target.form;
    if(!form || form.id==='inquiry') return;
    if(form.checkValidity() && !document.querySelector('#print:disabled,form button:disabled'))record('calculate');
  });
  document.addEventListener('click',e=>{
    const link=e.target.closest('a');
    if(link && link.pathname==='/remodeling/services/' && location.pathname!==link.pathname) record('review');
    if(e.target.closest('#print'))record('print');
  });
})();
