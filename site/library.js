/* library.txt:  #emoji name  = بخش ;  کشو|زیرکشو|متن|زیرکشو|متن */
function parseLibrary(t){
  const out=[];
  for(const raw of t.split('\n')){
    const l=raw.trim(); if(!l)continue;
    if(l[0]==='+'){const [d,n,...r]=l.slice(1).split('|'),sec=out[out.length-1],sub=sec&&sec.drawers.find(x=>x.name===d)?.subs.find(x=>x[0]===n);
      if(sub)for(let i=0;i+1<r.length;i+=2)(sub[2]=sub[2]||[]).push([r[i],r[i+1]]);continue}
    if(l[0]==='#')out.push({name:l.slice(1).trim(),drawers:[]});
    else if(out.length){const [name,...r]=l.split('|'),subs=[];for(let i=0;i+1<r.length;i+=2)subs.push([r[i],r[i+1]]);out[out.length-1].drawers.push({name,subs})}
  }
  return out;
}
(()=>{
  const $=id=>document.getElementById(id);
  const el=(tag,props={},...kids)=>{const e=Object.assign(document.createElement(tag),props);e.append(...kids);return e};
  let lib=[],apps=[],k=0;
  const paint=e=>{e.style.setProperty('--h',Math.round(k*137.508)%360);e.style.setProperty('--s',[72,58,84][k%3]+'%');k++;return e};
  /* an app shows in a section when its name has one of these words */
  const RELATED={'ازدواج و همسرداری':['استخاره','ازدواج'],'اخلاق و معنویت':['مداح','مفاتیح','داوود','داود'],'درس و یادگیری':['انگلیسی','درس']};
  const related=s=>{
    const title=s.name.slice(s.name.indexOf(' ')+1),words=RELATED[title]||[];
    const found=apps.filter(a=>a.section?a.section===title:words.some(w=>a.name.includes(w)));
    if(!found.length)return[];
    return[el('div',{className:'chips related'},...found.map(a=>el('a',{href:'index.html#'+a.id},
      el('img',{src:`apps/${a.id}/_icon.png?v=${a.version}`,alt:''}),el('span',{textContent:a.name}))))];
  };
  const drawer=(d,open,title)=>paint(el('details',{className:'drawer',open},el('summary',{textContent:title||d.name}),
    el('div',{className:'inside'},...d.subs.map(([n,x,more])=>paint(el('details',{className:'sub',open},el('summary',{textContent:n}),el('p',{textContent:x}),
      ...(more||[]).map(([t,y])=>paint(el('details',{className:'leaf'},el('summary',{textContent:t}),el('p',{textContent:y}))))))))));
  /* sections are coloured by their own order, so neighbours differ clearly */
  const tint=(e,i)=>{e.style.setProperty('--h',Math.round(i*137.508+150)%360);e.style.setProperty('--s',[72,56,84][i%3]+'%');return e};
  /* drawer in drawer: section > 7 drawers > sub-drawers > text, all in place */
  const section=(s,open,i)=>tint(el('details',{className:'drawer section',open},el('summary',{textContent:s.name}),
    el('div',{className:'inside'},...related(s),...s.drawers.map(d=>drawer(d,false)))),i);
  function render(){
    k=0;
    const home=$('lib-home');
    if(home){home.replaceChildren(...lib.map((s,i)=>section(s,false,i)));return}
    const q=$('search').value.trim(), n=+location.hash.slice(1);
    if(q){
      const hit=[];
      for(const sec of lib)for(const d of sec.drawers)if((sec.name+' '+d.name+' '+d.subs.flat(3).join(' ')).includes(q))hit.push(drawer(d,true,sec.name+' ← '+d.name));
      $('out').replaceChildren(...(hit.length?hit.slice(0,60):[el('p',{className:'empty',textContent:'چیزی پیدا نشد.'})]));
    }else{
      $('out').replaceChildren(el('div',{className:'head'},el('h2',{textContent:'بخش‌ها'})),...lib.map((s,i)=>section(s,i===n-1,i)));
      if(lib[n-1])$('out').children[n].scrollIntoView();
    }
  }
  fetch('apps.json',{cache:'no-store'}).then(r=>r.json()).then(d=>{apps=d;if(lib.length)render()}).catch(()=>{});
  fetch('library.txt',{cache:'no-store'}).then(r=>{if(!r.ok)throw 0;return r.text()}).then(t=>{
    lib=parseLibrary(t);
    if(!$('lib-home')){$('search').oninput=render; onhashchange=()=>{$('search').value='';render()}}
    render();
  }).catch(()=>{($('lib-home')||$('out')).textContent='مطالب بارگذاری نشد؛ صفحه را دوباره باز کنید.'});
})();

/* mouse: a drawer opens when the pointer rests on it and its neighbours close. Touch screens keep tap. */
(()=>{
  if(!matchMedia('(hover: hover) and (pointer: fine)').matches)return;
  let timer,x=-1,y=-1;
  const summary=t=>t.closest&&t.closest('details>summary');
  document.addEventListener('mouseover',e=>{
    const s=summary(e.target); if(!s)return;
    /* content that moves under a still pointer must not open anything */
    if(e.clientX===x&&e.clientY===y)return;
    x=e.clientX;y=e.clientY;
    clearTimeout(timer);
    timer=setTimeout(()=>{
      const d=s.parentElement,top=s.getBoundingClientRect().top;
      if(d.open)return;
      for(const o of d.parentElement.children)if(o!==d&&o.tagName==='DETAILS')o.open=false;
      d.open=true;d.hovered=Date.now();
      scrollBy({top:s.getBoundingClientRect().top-top,behavior:'instant'}); /* keep the title under the pointer */
    },220);
  });
  document.addEventListener('mouseout',e=>{if(summary(e.target)&&!summary(e.target).contains(e.relatedTarget))clearTimeout(timer)});
  /* a click right after hover-opening must not close it again */
  document.addEventListener('click',e=>{const s=summary(e.target);if(s&&Date.now()-s.parentElement.hovered<700)e.preventDefault()});
})();
