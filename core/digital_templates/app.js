"use strict";
const MAX_ROWS=200, MAX_TEXT=200, STATUS=["대기","보완","검토완료"];
function parseNumber(value,max){
  if(value===null||value===undefined||String(value).trim()==="") return null;
  const text=String(value).trim();
  if(!/^(?:\d+(?:\.\d{0,6})?|\.\d{1,6})$/.test(text)) return null;
  const n=Number(text);return Number.isFinite(n)&&n>=0&&n<=max?n:null;
}
function summarize(mode,rows){
  const output=[], totals={count:rows.length,complete:0,missing:0,budget:0,comparison:0,delta:0,met:0,waiting:0,fix:0,reviewed:0,negative:0};
  for(const r of rows){
    const validItem=typeof r.item==="string"&&r.item.trim()!=="";
    if(mode==="budget"||mode==="ledger"){
      const qty=mode==="ledger"?1:parseNumber(r.qty,1e6),plan=parseNumber(r.plan,1e7),actual=parseNumber(r.actual,1e7);
      if(!validItem||(mode==="budget"&&!String(r.unit||"").trim())||qty===null||plan===null||actual===null){output.push(null);totals.missing++;continue;}
      const a=Math.round(qty*plan),b=Math.round(qty*actual),d=b-a;
      output.push([a,b,d]);totals.complete++;totals.budget+=a;totals.comparison+=b;totals.delta+=d;
    }else if(mode==="progress"){
      const a=parseNumber(r.plan,1e6),b=parseNumber(r.actual,1e6);
      if(!validItem||!String(r.unit||"").trim()||a===null||a===0||b===null){output.push(null);totals.missing++;continue;}
      const percent=b/a*100;output.push([percent]);totals.complete++;if(b>=a)totals.met++;
    }else if(mode==="inventory"){
      const opening=parseNumber(r.opening,1e6),incoming=parseNumber(r.incoming,1e6),outgoing=parseNumber(r.outgoing,1e6);
      if(!validItem||!String(r.unit||"").trim()||[opening,incoming,outgoing].includes(null)){output.push(null);totals.missing++;continue;}
      const remaining=Math.round((opening+incoming-outgoing)*1e6)/1e6;
      output.push([remaining]);totals.complete++;if(remaining<0)totals.negative++;
    }else if(mode==="inspection"){
      if(!validItem||!STATUS.includes(r.status)){output.push(null);totals.missing++;continue;}
      output.push([]);totals.complete++;if(r.status==="대기")totals.waiting++;else if(r.status==="보완")totals.fix++;else totals.reviewed++;
    }else throw Error("Invalid tool");
  }return {output,totals};
}
function normalizeRecord(config,input){
  if(!input||typeof input!=="object"||Array.isArray(input))throw Error("잘못된 행");
  const row={};
  for(const [key,label,type] of config.fields){
    const value=input[key]??"";
    if(typeof value!=="string"&&typeof value!=="number")throw Error(label+" 입력 형식 오류");
    const s=String(value);if(s.length>MAX_TEXT)throw Error(label+" 길이 초과");
    if(type==="status"&&s!==""&&!STATUS.includes(s))throw Error("상태 값 오류");
    if(type==="quantity"&&s!==""&&parseNumber(s,1e6)===null)throw Error(label+" 숫자 범위 오류");
    if(type==="rate"&&s!==""&&parseNumber(s,1e7)===null)throw Error(label+" 숫자 범위 오류");
    row[key]=s;
  }return row;
}
function normalizeImport(config,input){
  if(!input||typeof input!=="object"||input.product!==config.key||input.version!==config.version||!Array.isArray(input.rows)||input.rows.length>MAX_ROWS)throw Error("동일 상품·버전의 JSON 파일만 지원합니다.");
  const project=input.project??"",period=input.period??"";
  if(typeof project!=="string"||project.length>120||typeof period!=="string"||period.length>80)throw Error("기록명 또는 기간 형식 오류");
  return {project,period,rows:input.rows.map(r=>normalizeRecord(config,r))};
}
if(typeof module!=="undefined"&&module.exports)module.exports={parseNumber,summarize,normalizeImport,normalizeRecord};
if(typeof document!=="undefined"){
  const c=window.ABC_CONFIG, by=id=>document.getElementById(id), body=by("rows"), head=by("head"), msg=by("message");
  const numbers=new Intl.NumberFormat("ko-KR",{maximumFractionDigits:6});
  let rows=[];
  const text=(tag,value,cls)=>{const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e;};
  const metric=(label,value)=>{const e=document.createElement("div");e.className="metric";e.append(text("span",label),text("strong",value));return e;};
  const results=c.mode==="budget"?["계획 금액(원)","비교 금액(원)","차액(원)"]:c.mode==="ledger"?["예산(원)","지출(원)","차액(원)"]:c.mode==="progress"?["실적률"]:c.mode==="inventory"?["잔여 재고"]:["기록"];
  if(c.mode==="ledger"||c.mode==="inventory"||c.key==="study-tracker"){
    by("project-label").textContent="기록명";by("project").placeholder="예: 12월 기록";
  }
  document.title="ABCHICKEND · "+c.title;by("title").textContent=c.title;by("note").textContent=c.note;
  for(const [,label] of c.fields)head.append(text("th",label));for(const label of results)head.append(text("th",label));head.append(text("th","관리","remove"));
  const empty=()=>Object.fromEntries(c.fields.map(([k,l,t])=>[k,t==="status"?"대기":""]));
  function recalc(){
    const r=summarize(c.mode,rows),t=r.totals;
    let cards;
    if(c.mode==="budget")cards=[["계획 금액 (완료 행)",t.complete?numbers.format(t.budget)+"원":"미확인"],["비교 금액 (완료 행)",t.complete?numbers.format(t.comparison)+"원":"미확인"],["차액 (비교 − 계획)",t.complete?numbers.format(t.delta)+"원":"미확인"],["미입력 행",t.missing+"건"]];
    else if(c.mode==="ledger")cards=[["예산 (완료 행)",t.complete?numbers.format(t.budget)+"원":"미확인"],["지출 (완료 행)",t.complete?numbers.format(t.comparison)+"원":"미확인"],["차액 (지출 − 예산)",t.complete?numbers.format(t.delta)+"원":"미확인"],["미입력 행",t.missing+"건"]];
    else if(c.mode==="inventory")cards=[["유효 행",t.complete+"건"],["음수 재고 확인",t.negative+"건"],["미확인",t.missing+"건"]];
    else if(c.mode==="progress")cards=[["유효 행",t.complete+"건"],["계획 도달",t.met+"건"],["미확인",t.missing+"건"]];
    else cards=[["대기",t.waiting+"건"],["보완",t.fix+"건"],["검토완료",t.reviewed+"건"],["미입력",t.missing+"건"]];
    by("summary").replaceChildren(...cards.map(([k,v])=>metric(k,v)));
    Array.from(body.children).forEach((tr,i)=>{
      const cells=tr.querySelectorAll(".result"), out=r.output[i];
      cells.forEach((cell,j)=>cell.textContent=out===null?"미확인":c.mode==="inspection"?"입력 기록":numbers.format(out[j])+(c.mode==="progress"?"%":""));
    });
  }
  function render(){
    body.replaceChildren();
    rows.forEach((r,i)=>{
      const tr=document.createElement("tr");
      for(const [key,label,type] of c.fields){
        const td=document.createElement("td"), f=type==="status"?document.createElement("select"):document.createElement("input");
        f.setAttribute("aria-label",String(i+1)+"행 "+label);
        if(type==="status"){for(const label of STATUS){const option=text("option",label);option.value=label;f.append(option);}}
        else {f.type="text";f.maxLength=MAX_TEXT;if(type==="rate"||type==="quantity")f.inputMode="decimal";}
        f.value=r[key]||"";const pr=text("span",f.value,"print-only");
        f.addEventListener("input",()=>{r[key]=f.value;pr.textContent=f.value;
          const invalid=(type==="rate"||type==="quantity")&&f.value!==""&&parseNumber(f.value,type==="rate"?1e7:1e6)===null;
          f.classList.toggle("invalid",invalid);f.setAttribute("aria-invalid",String(invalid));recalc();});
        td.append(f,pr);tr.append(td);
      }
      for(const _ of results)tr.append(text("td","","result"));
      const remove=text("button","삭제");remove.className="remove";remove.addEventListener("click",()=>{rows.splice(i,1);render();});
      const td=document.createElement("td");td.className="remove";td.append(remove);tr.append(td);body.append(tr);
    });recalc();
  }
  for(const id of ["project","period"]){const f=by(id),pr=text("span","","print-only");f.after(pr);f.addEventListener("input",()=>pr.textContent=f.value);}
  by("add").addEventListener("click",()=>{if(rows.length>=MAX_ROWS){msg.textContent="최대 200행을 지원합니다.";return;}rows.push(empty());render();msg.textContent="";});
  by("save").addEventListener("click",()=>{try{const normalized=normalizeImport(c,{product:c.key,version:c.version,project:by("project").value,period:by("period").value,rows});
    const blob=new Blob([JSON.stringify({product:c.key,version:c.version,...normalized},null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=c.key+".json";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);msg.textContent="JSON 저장을 요청했습니다.";
  }catch(e){msg.textContent=e.message;}});
  by("load").addEventListener("click",()=>by("file").click());
  by("file").addEventListener("change",async()=>{try{const file=by("file").files[0];if(!file)return;if(file.size>512000)throw Error("파일이 너무 큽니다.");
    const v=normalizeImport(c,JSON.parse(await file.text()));if(rows.some(r=>Object.values(r).some(x=>x&&x!=="대기"))&&!confirm("기존 입력을 바꾸시겠습니까?"))return;
    rows=v.rows;for(const id of ["project","period"]){by(id).value=v[id];by(id).dispatchEvent(new Event("input"));}render();msg.textContent="JSON을 불러왔습니다.";
  }catch(e){msg.textContent=e.message;}finally{by("file").value="";}});
  by("print").addEventListener("click",()=>window.print());
  rows=[empty()];render();
}
