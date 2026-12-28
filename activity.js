export default function(component) {
 const {parentElement:root,setTriggerValue}=component;
 const $=q=>root.querySelector(q);
 if ($('#lab').dataset.ready) return;
 $('#lab').dataset.ready='yes';
 const clock=()=>performance.now();
 let last=clock(),start=last,active=0,keyAt=null,prev=null,postAt=null,promptAt=null,
 scrollPairs=0,likes=0,comments=0,dist=0,moving=0,scrollAt=null,pos=0,emojis=0,actions=0,posts=0,done=false;
 const typing=[],posting=[],replies=[];
 const mean=a=>a.length?a.reduce((a,b)=>a+b,0)/a.length:null;
 function account(){
   let now=clock();
   if(!document.hidden) active+=Math.max(0,Math.min(now,last+60000)-start);
   start=now;
 }
 function touch(){account();last=clock()}
 function visibility(){if(!document.hidden){start=last=clock()}else{keyAt=null;scrollAt=null}}
 document.addEventListener('visibilitychange',visibility);
 const feed=$('#feed');
 function card(name,text,own=false){
   const el=document.createElement('article');
   const tag=document.createElement('b'),body=document.createElement('p');
   tag.textContent=name;body.textContent=text;el.append(tag,body);
   const like=document.createElement('button');like.textContent='♡ Like';
   like.onclick=()=>{touch();actions++;likes++;like.textContent='♥ Liked';like.disabled=true;draw()};
   const comment=document.createElement('button');comment.textContent='Comment';
   comment.onclick=()=>{touch();$('#target').textContent='Comment on '+name;target=el;$('#compose').focus()};
   el.append(like,comment);
   if(own) feed.prepend(el);else feed.append(el);
 }
 let target=null;
 [['Mira · Campus','If you had an hour between lectures, where would you spend it?'],
 ['Ravi · Photography','I caught the first light over the lake this morning. What would you photograph here?'],
 ['Asha · Books','Our library has a new quiet reading room. What book should we read first?'],
 ['Nila · Music','Instrumental music or silence when studying?'],
 ['Dev · Outdoors','Planning a weekend walk. Which route would you take?'],
 ['Tara · Food','What is your favourite quick lunch between classes?']].forEach(x=>card(...x));
 feed.onscroll=()=>{touch();let now=clock(),dt=now-scrollAt;
 if(scrollAt!==null&&dt>0&&dt<250){scrollPairs++;dist+=Math.abs(feed.scrollTop-pos);moving+=dt}
 pos=feed.scrollTop;scrollAt=now;draw()};
 const compose=$('#compose'),reply=$('#reply');
 let current=compose;
 for(const el of [compose,reply]){
   el.onfocus=()=>{current=el;keyAt=null};
   el.oninput=e=>{touch();let now=clock();
    if(e.inputType==='insertText'&&!e.isComposing){
      if(keyAt!==null&&now-keyAt<2000)typing.push(now-keyAt);keyAt=now
    }else keyAt=null;
    if((e.inputType||'').startsWith('insert')) emojis+=(e.data||'').match(/\p{Extended_Pictographic}/gu)?.length||0;
    draw()
   }
 }
 for(const symbol of ['😊','👍','💙','🎉']){
   const b=document.createElement('button');b.textContent=symbol;
   b.onclick=()=>{touch();current.value+=symbol;emojis++;current.focus();draw()};
   $('#emoji').appendChild(b)
 }
 function reset(){target=null;$('#target').textContent='New post';compose.value='';keyAt=null}
 $('#new').onclick=reset;
 $('#publish').onclick=()=>{touch();let txt=compose.value.trim();if(!txt)return;
 if(target){let c=document.createElement('p');c.textContent='You · '+txt;target.append(c);comments++;actions++}
 else {let now=clock();if(postAt!==null)posting.push((now-postAt)/60000);postAt=now;posts++;card('You',txt,true)}
 reset();draw()};
 let i=0;
 $('#prompt').onclick=()=>{touch();$('#question').textContent=['What made you smile today?','What helps you focus?','What would you like to learn next?'][i++%3];promptAt=clock();$('#prompt').disabled=true;reply.disabled=false;reply.focus()};
 $('#respond').onclick=()=>{if(promptAt===null||!reply.value.trim())return;
 touch();replies.push((clock()-promptAt)/1000);actions++;promptAt=null;reply.value='';reply.disabled=true;
 $('#question').textContent='Reply recorded locally. Request another prompt anytime.';$('#prompt').disabled=false;current=compose;draw()};
 function draw(){
 account();
 $('#status').textContent=Math.floor(active/1000)+' active seconds · '+posts+' posts · '+actions+' interactions · '+emojis+' emojis';
 const values=[mean(typing),moving?1000*dist/moving:null,mean(posting),mean(replies),active>=300000?emojis*3600000/active:null,active/60000,active>=300000?actions*3600000/active:null];
 const count=values.filter(v=>v!==null).length;
 $('#progress').value=Math.min(active/1000,300);
 $('#coverage').textContent=count+'/7 available · '+(active<300000?Math.ceil((300000-active)/1000)+' active seconds until hourly rates are available':'Five-minute target reached');
 $('#stats').replaceChildren();
 ['Key gap · ms','Scroll · px/s','Post gap · min','Reply · sec','Emoji / h','Active · min','Actions / h'].forEach((label,i)=>{
  let cell=document.createElement('div');cell.textContent=(values[i]===null?"○ ":"✓ ")+label;let n=document.createElement('strong');n.textContent=values[i]===null?'—':values[i].toFixed(2);cell.append(n);$('#stats').append(cell)
 });
 return values
 }
 let timer=setInterval(draw,1000);draw();
 function stop(save){
 if(done)return;let values=draw();done=true;clearInterval(timer);document.removeEventListener('visibilitychange',visibility);
 $('#lab').textContent=save?'Opening self-rating…':'Discarding…';
 setTriggerValue('finished',{save,values:save?values:[],counts:[typing.length,scrollPairs,posts,replies.length,emojis,likes,comments]})
 }
 $('#finish').onclick=()=>{
 draw();
 if(active<300000 && !window.confirm('Finish early? This short session will be flagged and hourly rates left blank.'))return;
 stop(true)
 };
 $('#cancel').onclick=()=>{if(window.confirm('Discard all activity from this session?'))stop(false)};
 return ()=>{clearInterval(timer);document.removeEventListener('visibilitychange',visibility)};
}

