// 템플릿을 보여 주는 영상과 그림. node mk.mjs all|id,id [내보낼 폴더]  → <폴더>/<id>.mp4(480p, 소리 있음), <id>.webp(그림), t-<id>.mp4(소개 화면용 6초)
import { open } from "./lab.mjs"; import fs from "fs"; import { execFileSync as run } from "child_process";
const ids=process.argv[2]||"all",dir=process.argv[3]||"out/ready",sets=JSON.parse(fs.readFileSync("tplsets.json")),INTRO=["taste","sea","pet","birthday","cafe"],AT={drop:2.3,rank:2.6,wedding:3,sky:3.4,memory:3,site:3,news:2.6,launch:3,grow:5,newyear:3.4,winter:3.4,change:2.6}; fs.mkdirSync(dir,{recursive:true});
const b=await open({wait:240000,viewport:{width:1100,height:760},dpr:1}),p=b.page; p.on("pageerror",e=>console.log("PAGE ERROR",e.message)); p.setDefaultTimeout(400000);
await p.goto("http://127.0.0.1:8931/studio.html"); await p.waitForFunction(()=>window.ready); await p.click(".new-b"); await p.waitForSelector(".shop");
const list=await p.evaluate(async()=>(await import("@cut/ready")).TEMPLATES.map(t=>t.id));
for(const id of ids==="all"?list:ids.split(",")){ const s=sets[id]; if(!s){console.log(id,"사진 목록이 없다");continue} const t0=Date.now();
 const r=await p.evaluate(async([id,s,at])=>{ const {make,TEMPLATES,songFor}=await import("@cut/ready"),{measure,loadFonts}=await import("@cut/letters"),{makeFilm}=await import("@cut/export"),T=TEMPLATES.find(t=>t.id===id); window.cache=window.cache||new Map(); const ms=[]; for(const n of s.p){let m=cache.get(n);if(!m){m=await cut.lib.add(new File([await (await fetch("stock/"+n+".jpg")).blob()],n.replace("/","-")+".jpg",{type:"image/jpeg"}));cache.set(n,m)}ms.push(JSON.parse(JSON.stringify(m)))}
  if(songFor(T).id!==T.song)return {no:T.song}; const o={shape:T.shape,box:measure}; let q=make(T,ms,s.w,o); await loadFonts(q); await document.fonts.ready; q=make(T,ms,s.w,o);
  const f=await makeFilm(q,cut.lib,{short:480,fps:30,much:2.2}),pic=await makeFilm(q,cut.lib,{short:720,fps:30,much:4,from:Math.max(0,at-0.5),to:at+0.2}); for(const [n,x] of [["r.mp4",f],["p.mp4",pic]])await fetch("/out/"+n,{method:"POST",body:x.blob||x}); return {S:M.filmSeconds(q),song:q.media.at(-1).path} },[id,s,AT[id]||2.4]);
 if(r.no){console.log(id,"곡이 없다",r.no);continue} const ff=(...a)=>run("nice",["ffmpeg","-v","error","-y",...a]);
 ff("-i","out/r.mp4","-c:v","libx264","-preset","slow","-crf","26","-maxrate","1300k","-bufsize","2600k","-pix_fmt","yuv420p","-c:a","aac","-b:a","112k","-movflags","+faststart",`${dir}/${id}.mp4`);
 ff("-ss","0.45","-i","out/p.mp4","-frames:v","1","out/p.png"); run("cwebp",["-quiet","-q","80","-resize",r.S&&"0","0","out/p.png","-o",`${dir}/${id}.webp`].filter((x,i,a)=>!(a[i]==="-resize"||a[i-1]==="-resize"||a[i-2]==="-resize")));
 if(INTRO.includes(id))ff("-i","out/r.mp4","-t","9","-an","-vf","scale=360:-2","-c:v","libx264","-preset","slow","-crf","28","-pix_fmt","yuv420p","-movflags","+faststart",`${dir}/t-${id}.mp4`);
 console.log(id.padEnd(9),r.S.toFixed(1)+"초",(fs.statSync(`${dir}/${id}.mp4`).size/1e6).toFixed(2)+"MB","그림",(fs.statSync(`${dir}/${id}.webp`).size/1e3).toFixed(0)+"KB",INTRO.includes(id)?"소개 "+(fs.statSync(`${dir}/t-${id}.mp4`).size/1e3).toFixed(0)+"KB":"",r.song,((Date.now()-t0)/1000).toFixed(0)+"s"); }
await b.close();
