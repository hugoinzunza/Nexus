'use strict';
const inquiry=document.querySelector('#inquiry');
const statusLine=inquiry.querySelector('[role=status]');
document.querySelectorAll('[data-offer]').forEach(link=>link.onclick=()=>{
  inquiry.elements.service.value=link.dataset.offer;
  statusLine.textContent='';
});
inquiry.onsubmit=async event=>{
  event.preventDefault();
  const button=inquiry.querySelector('button');
  button.disabled=true;
  statusLine.textContent='Sending…';
  try {
    const res=await fetch(inquiry.action,{method:'POST',body:new URLSearchParams(new FormData(inquiry)),credentials:'omit'});
    if(res.status!==201)throw Error();
    inquiry.elements.email.value='';
    statusLine.textContent='Request received. We’ll reply by email. No payment has been taken.';
  } catch {
    statusLine.textContent='Could not confirm your request. Check your email address and try again later.';
  } finally { button.disabled=false; }
};
