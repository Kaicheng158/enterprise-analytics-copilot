// The artwork only uses local canvas pixels and constant SVG paths.
export function svg(view, parts) {
  const make = name => document.createElementNS('http://www.w3.org/2000/svg', name);
  const icon = make('svg');
  icon.setAttribute('aria-hidden','true');
  icon.setAttribute('viewBox','0 0 '+view+' '+view);
  icon.setAttribute('stroke-linecap','round');
  icon.setAttribute('stroke-linejoin','round');
  icon.setAttribute('fill','none');
  icon.setAttribute('stroke','currentColor');
  icon.setAttribute('stroke-width',view===100?'10':'1.65');
  for (const [name, values] of parts) {
    const node = make(name);
    for (const [key,v] of Object.entries(values)) node.setAttribute(key,v);
    icon.append(node);
  }
  return icon;
}

const palette = {a:'#86b8e4',b:'#718ecd',c:'#f2aa7d'};
export function echoLogo() {
  return svg(100, [
    ['path',{stroke:palette.b,d:'M47 8A42 42 0 1 0 92 54'}],
    ['path',{stroke:palette.a,d:'M47 23A27 27 0 1 0 77 56'}],
    ['path',{stroke:palette.c,d:'M47 38A12.3 12.3 0 1 0 59 59'}],
    ['circle',{stroke:'none',fill:palette.c,cx:79,cy:18,r:8}]
  ]);
}

export function animateScene(cv, header, toggle, copy) {
  const g = cv.getContext('2d');
  if (!g) { toggle.hidden=true; return ()=>{}; }
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const phrases = Array.from(header.children);
  const {sin,cos,PI,min}=Math;
  const TAU=2*PI;
  let W=0,H=0,frame=0,prev=0,time=0,active=0,lastSwitch=0;
  let playing = !reduced.matches;
  function stopGradient(q,stops){stops.forEach((c,i)=>q.addColorStop(i/(stops.length-1),c));return q}
  function gradient(x,y,u,v,...stops){return stopGradient(g.createLinearGradient(x,y,u,v),stops)}
  function glow(x,y,r,color,ratio=1){g.save();g.translate(x,y);g.scale(1,ratio);const z=g.createRadialGradient(0,0,0,0,0,r);z.addColorStop(0,color);z.addColorStop(1,color.slice(0,7)+'00');dot(0,0,r,z);g.restore()}
  function dot(x,y,r,c){g.beginPath();g.arc(x,y,r,0,TAU);g.fillStyle=c;g.fill()}
  function glass(x,y,r,c){
   glow(x+2,y+r*.95,r*1.7,c+'54',.36);
   const q=g.createRadialGradient(x-.3*r,y-.43*r,.06*r,x,y,r);
   stopGradient(q,['#ffffff',c+'c9',c,c+'ba','#fffeffde']);dot(x,y,r,q);
   g.strokeStyle='#ffffffc9';g.lineWidth=1;g.stroke();
  }
  function resize(){
   const r=cv.getBoundingClientRect(),ratio=min(2,devicePixelRatio||1);W=r.width;H=r.height;
   cv.width=Math.round(W*ratio);cv.height=Math.round(H*ratio);
   g.setTransform(ratio,0,0,ratio,0,0);draw();
  }
  function center(refw,refh,scale=1){
   const s=min(W/refw,H/refh)*scale;
   g.translate((W-refw*s)/2,(H-refh*s)/2);g.scale(s,s)
  }
  function orbit(t,p){
   center(670,360,1.01);const x=334,y=183;
   glow(x-15,y,235,p.a+'4b',.68);
   const objects=[];
   for(let i=0;i<4;i++){
    const a=[238,212,148,95][i],b=[78,110,103,68][i],tilt=[-.34,.46,-.76,.22][i]+.045*sin(.42*t+i);
    const xx=x+11*sin(i),yy=y-6*cos(i);
    g.save();g.translate(xx,yy);g.rotate(tilt);
    g.beginPath();g.ellipse(0,0,a,b,0,0,TAU);
    g.strokeStyle=gradient(-a,-b,a,b,p.b+'75',p.a+'6e',p.c+'c0');g.lineWidth=i===2?1.4:1;
    if(i===1||i===3)g.setLineDash([2,5]);
    g.stroke();g.restore();
    for(let j=0;j<3;j++){
     const theta=t*(.115+.035*i)*(i%2===0?1:-1)+j*2.16+[.2,.95,1.75,2.4][i];
     const u=cos(theta)*a,v=sin(theta)*b,px=xx+u*cos(tilt)-v*sin(tilt),py=yy+u*sin(tilt)+v*cos(tilt);
     const r=[13,4.5,6,9,16,4,5,11,4,3,6,4][i*3+j];
     objects.push([px,py,r,[p.b,p.c,p.a][(j+i)%3]]);
    }
   }
   for(const o of objects)glass(...o);
   const s=1+.045*sin(t);glow(x,y,96,p.c+'54');
   glass(x,y,39*s,p.a);glass(x+27,y+13,15*s,p.c);
  }
  function draw() {
    if (!W || !H) return;
    g.clearRect(0,0,W,H);
    g.save();
    orbit(time,palette);
    g.restore();
  }
  function animate(now) {
    if (!playing || document.hidden || !cv.isConnected) return;
    if (now-prev>=33) {
      time+=min(.064,(now-prev)/1000);
      prev=now;
      draw();
      if (time-lastSwitch>=5.4) {
        lastSwitch=time;
        const leaving=active;
        active=(active+1)%phrases.length;
        for (const [i,line] of phrases.entries()) {
          line.className=i===leaving?'phrase leave':i===active?'phrase current arrive':'phrase';
          line.setAttribute('aria-hidden',String(i!==active));
        }
      }
    }
    frame=requestAnimationFrame(animate);
  }
  function schedule() {
    cancelAnimationFrame(frame);
    if (playing && !document.hidden) frame=requestAnimationFrame(animate);
  }
  function control(on) {
    playing=on;
    header.classList.toggle('cycling',on);
    if (!on) {
      phrases.forEach(line=>line.classList.remove('arrive','leave'));
      lastSwitch=time;
    }
    toggle.title=on?copy('Pause animation','暂停动画'):copy('Play animation','播放动画');
    toggle.setAttribute('aria-label',toggle.title);
    toggle.replaceChildren(svg(24,[['path',{d:on?'M9 5v14M15 5v14':'M7 4v16l12-8z'}]]));
    schedule();
  }
  const observer=new ResizeObserver(resize);
  const preference=()=>control(!reduced.matches);
  toggle.onclick=()=>control(!playing);
  reduced.addEventListener('change',preference);
  document.addEventListener('visibilitychange',schedule);
  observer.observe(cv);
  control(playing);
  return ()=>{
    playing=false;
    cancelAnimationFrame(frame);
    observer.disconnect();
    reduced.removeEventListener('change',preference);
    document.removeEventListener('visibilitychange',schedule);
    toggle.onclick=null;
  };
}
