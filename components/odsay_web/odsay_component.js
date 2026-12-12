(function(){
"use strict";
const status=document.getElementById("status"),button=document.getElementById("run");
let args={},running=false;
function send(type,extra={}){window.parent.postMessage({isStreamlitMessage:true,type,...extra},"*");}
function setValue(value){send("streamlit:setComponentValue",{value});}
function setHeight(){send("streamlit:setFrameHeight",{height:70});}
function render(event){
 const msg=event.data||{};
 if(msg.type==="streamlit:render"){
  args=msg.args||{};
  button.textContent=args.button_label||"선택 관광지 경로 조회";
  button.disabled=running||!args.api_key||!Array.isArray(args.vertices)||args.vertices.length<2;
  status.textContent=button.disabled&&!running?"관광지 2곳 이상과 Web Key가 필요합니다.":"ODsay Web API 준비됨";
  setHeight();
 }
}
window.addEventListener("message",render);
send("streamlit:componentReady",{apiVersion:1});
setHeight();
function setStatus(text,error=false){status.textContent=text;status.className=error?"status error":"status";}
async function callRoute(a,b){
 const url=new URL("https://api.odsay.com/v1/api/searchPubTransPathT");
 const q={SX:a.longitude,SY:a.latitude,EX:b.longitude,EY:b.latitude,apiKey:args.api_key};
 Object.entries(q).forEach(([k,v])=>url.searchParams.set(k,String(v)));
 const response=await fetch(url.toString(),{method:"GET",mode:"cors"});
 if(!response.ok) throw new Error("ODsay HTTP "+response.status);
 const payload=await response.json();
 if(payload.error) throw new Error(payload.error.map(x=>x.message||x.code).join("; "));
 const paths=(payload.result&&payload.result.path)||[];
 const valid=paths.map(p=>{const i=p.info||{};return {duration_min:Number(i.totalTime),price:i.payment==null?null:Number(i.payment),walk_distance_m:i.totalWalk,transfer_count:Math.max(0,Number(i.busTransitCount||0)+Number(i.subwayTransitCount||0)-1),sub_paths:p.subPath||[],source:"ODsay",estimated:false};}).filter(x=>Number.isFinite(x.duration_min)&&x.duration_min>0);
 valid.sort((x,y)=>x.duration_min-y.duration_min);
 return valid[0]||null;
}
function walking(a,b){
 const rad=x=>x*Math.PI/180,lat1=rad(a.latitude),lat2=rad(b.latitude),dlat=lat2-lat1,dlon=rad(b.longitude-a.longitude);
 const h=Math.sin(dlat/2)**2+Math.cos(lat1)*Math.cos(lat2)*Math.sin(dlon/2)**2;
 const d=6371000*2*Math.atan2(Math.sqrt(h),Math.sqrt(1-h));
 if(d>700)return null;
 const meters=d*1.3;
 return {duration_min:Math.max(1,Math.ceil(meters/4000*60)),price:0,walk_distance_m:Math.round(meters),transfer_count:0,sub_paths:[],source:"직선거리 기반 도보 추정",estimated:true};
}
button.addEventListener("click",async()=>{
 if(running)return;
 running=true;button.disabled=true;setStatus("관광지 간 경로를 조회하고 있어요...");
 const vertices=args.vertices||[],graph={},errors=[];vertices.forEach(v=>graph[v.id]={});
 try{
  for(let i=0;i<vertices.length;i++){
   for(let j=0;j<vertices.length;j++){
    if(i===j)continue;
    const a=vertices[i],b=vertices[j];
    if(!Number.isFinite(Number(a.latitude))||!Number.isFinite(Number(a.longitude))||!Number.isFinite(Number(b.latitude))||!Number.isFinite(Number(b.longitude))){errors.push({start:a.name,end:b.name,error:"좌표 없음"});continue;}
    try{let edge=await callRoute(a,b);if(!edge)edge=walking(a,b);if(edge)graph[a.id][b.id]=edge;}
    catch(e){errors.push({start:a.name,end:b.name,error:String(e.message||e)});const w=walking(a,b);if(w)graph[a.id][b.id]=w;}
   }
  }
  setValue({ok:true,graph,errors,request_id:args.request_id});
  setStatus("조회 완료 · 간선 "+Object.values(graph).reduce((n,x)=>n+Object.keys(x).length,0)+"개");
 }catch(e){setValue({ok:false,error:String(e.message||e),request_id:args.request_id});setStatus("조회 실패: "+String(e.message||e),true);}
 finally{running=false;button.disabled=false;setHeight();}
});
})();