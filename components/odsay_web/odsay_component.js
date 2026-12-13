(function(){
"use strict";
const status=document.getElementById("status");
const button=document.getElementById("run");
let args={},running=false,renderReceived=false;
function send(type,extra={}) {
  window.parent.postMessage({isStreamlitMessage:true,type,...extra},"*");
}
function setValue(value){send("streamlit:setComponentValue",{value});}
function setHeight(){send("streamlit:setFrameHeight",{height:104});}
function setStatus(message,error=false){
  status.textContent=message;
  status.className=error?"status error":"status";
}
button.disabled=true;
setStatus("Streamlit 연결을 기다리는 중...");
function render(event){
  const msg=event.data||{};
  if(msg.type!=="streamlit:render") return;
  renderReceived=true;
  args=msg.args||{};
  const apiKey=typeof args.api_key==="string"?args.api_key.trim():"";
  args.api_key=apiKey;
  const hasKey=apiKey.length>0;
  const vertexCount=Array.isArray(args.vertices)?args.vertices.length:0;
  const ready=hasKey && vertexCount>=2;
  button.textContent=args.button_label||"선택 관광지 경로 조회";
  button.disabled=running||!ready;
  setStatus(
    ready
      ? "연결 완료 · 관광지 "+vertexCount+"곳 · Web Key 전달 확인 · 버튼을 눌러 경로 조회"
      : "설정 확인 필요 · Web Key "+(hasKey?"전달됨":"없음")+" · 관광지 "+vertexCount+"곳"
  );
  setHeight();
}
window.addEventListener("message",render);
send("streamlit:componentReady",{apiVersion:1});
setHeight();
setTimeout(()=>{
  if(!renderReceived) setStatus("Streamlit 렌더링 메시지를 받지 못했습니다. 페이지를 새로고침해 주세요.",true);
},5000);

function walking(a,b){
  const rad=x=>x*Math.PI/180;
  const lat1=rad(Number(a.latitude)),lat2=rad(Number(b.latitude));
  const dlat=lat2-lat1,dlon=rad(Number(b.longitude)-Number(a.longitude));
  const h=Math.sin(dlat/2)**2+Math.cos(lat1)*Math.cos(lat2)*Math.sin(dlon/2)**2;
  const distance=6371000*2*Math.atan2(Math.sqrt(h),Math.sqrt(1-h));
  if(distance>700)return null;
  const meters=distance*1.3;
  return {duration_min:Math.max(1,Math.ceil(meters/4000*60)),price:0,
    walk_distance_m:Math.round(meters),transfer_count:0,sub_paths:[],
    source:"직선거리 기반 도보 추정",estimated:true};
}
async function callRoute(a,b){
  const url=new URL("https://api.odsay.com/v1/api/searchPubTransPathT");
  const params={SX:a.longitude,SY:a.latitude,EX:b.longitude,EY:b.latitude,apiKey:String(args.api_key||"").trim()};
  Object.entries(params).forEach(([key,value])=>url.searchParams.set(key,String(value)));
  let response;
  try {
    response=await fetch(url.toString(),{method:"GET",mode:"cors"});
  } catch(error) {
    throw new Error("브라우저에서 ODsay Web API에 연결하지 못했습니다. Web Key의 허용 도메인과 CORS 설정을 확인해 주세요. ("+String(error.message||error)+")");
  }
  let payload;
  try {
    payload=await response.json();
  } catch(error) {
    throw new Error("ODsay 응답을 JSON으로 읽지 못했습니다. HTTP "+response.status);
  }
  if(!response.ok) throw new Error("ODsay HTTP "+response.status);
  if(payload.error) {
    const apiError=payload.error;
    const message=Array.isArray(apiError)
      ? apiError.map(x=>x.message||x.code||JSON.stringify(x)).join("; ")
      : (apiError.message||apiError.code||JSON.stringify(apiError));
    throw new Error("ODsay API 오류: "+message);
  }
  const paths=(payload.result&&payload.result.path)||[];
  const valid=paths.map(path=>{
    const info=path.info||{};
    return {duration_min:Number(info.totalTime),
      price:info.payment==null?null:Number(info.payment),
      walk_distance_m:info.totalWalk,
      transfer_count:Math.max(0,Number(info.busTransitCount||0)+Number(info.subwayTransitCount||0)-1),
      sub_paths:path.subPath||[],source:"ODsay",estimated:false};
  }).filter(edge=>Number.isFinite(edge.duration_min)&&edge.duration_min>0);
  valid.sort((x,y)=>x.duration_min-y.duration_min);
  return valid[0]||null;
}
button.addEventListener("click",async()=>{
  if(running||button.disabled)return;
  running=true;button.disabled=true;
  const vertices=Array.isArray(args.vertices)?args.vertices:[];
  const graph={},errors=[];
  vertices.forEach(vertex=>graph[String(vertex.id)]={});
  const total=Math.max(0,vertices.length*(vertices.length-1));
  let done=0;
  setStatus("경로 요청 시작 · "+total+"개 방향 구간");
  try{
    for(let i=0;i<vertices.length;i++){
      for(let j=0;j<vertices.length;j++){
        if(i===j)continue;
        const start=vertices[i],end=vertices[j];
        try{
          let edge=await callRoute(start,end);
          if(!edge)edge=walking(start,end);
          if(edge)graph[String(start.id)][String(end.id)]=edge;
        }catch(error){
          errors.push({start:start.name,end:end.name,error:String(error.message||error)});
          const fallback=walking(start,end);
          if(fallback)graph[String(start.id)][String(end.id)]=fallback;
        }
        done++;
        setStatus("경로 조회 중 · "+done+"/"+total+"개 구간");
      }
    }
    const result={ok:true,graph,errors,request_id:args.request_id,
      attempted_routes:total,connected_edges:Object.values(graph).reduce((n,edges)=>n+Object.keys(edges).length,0)};
    setValue(result);
    setStatus("조회 종료 · 요청 "+total+"개 · 연결 "+result.connected_edges+"개 · 오류 "+errors.length+"개");
  }catch(error){
    const message=String(error.message||error);
    setValue({ok:false,error:message,request_id:args.request_id});
    setStatus("실패 · "+message,true);
  }finally{
    running=false;
    button.disabled=!(args.api_key&&vertices.length>=2);
    setHeight();
  }
});
})();