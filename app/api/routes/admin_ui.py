from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["admin console"])

ADMIN_HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rivo Catalogue Engine · Image Review</title>
<style>
:root{color-scheme:dark;--bg:#0d0d0d;--panel:#171b18;--line:#2b352e;--green:#2ecc71;--lime:#a8e63a;--muted:#9aa79e;--white:#f5f8f5}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--white);font:14px/1.5 Inter,system-ui,Segoe UI,sans-serif}
header{padding:22px 28px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap}
h1{font-size:20px;margin:0}header p{color:var(--muted);margin:4px 0 0}.brand{color:var(--green);font-weight:800;letter-spacing:.12em}
main{max-width:1400px;margin:0 auto;padding:24px}.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:var(--panel);border:1px solid var(--line);padding:14px;border-radius:12px;margin-bottom:18px}
input,select,textarea,button{font:inherit;color:inherit;background:#101411;border:1px solid var(--line);border-radius:8px;padding:10px}
input,textarea{min-width:190px}button{cursor:pointer;background:#1d2820}button.primary{background:var(--green);color:#07150c;border-color:var(--green);font-weight:700}button.danger{border-color:#794444;color:#ffaaaa}
button:disabled{opacity:.5;cursor:not-allowed}.muted{color:var(--muted)}.status{margin:10px 0;color:var(--lime);min-height:22px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;min-width:0}
.preview{width:100%;height:210px;object-fit:contain;background:#fff;border-radius:8px}
.card h3{font-size:15px;margin:10px 0 4px;overflow-wrap:anywhere}.meta{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}.row>*{flex:1;min-width:0}
.matches{margin-top:10px;border-top:1px solid var(--line);padding-top:8px}.match{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 0;border-bottom:1px solid #29312b}
.match button{font-size:12px;padding:6px}.match-name{min-width:0;overflow-wrap:anywhere}.selected{color:var(--lime);font-size:12px}
.empty{padding:35px;text-align:center;border:1px dashed var(--line);border-radius:12px;color:var(--muted)}
@media(max-width:600px){main{padding:12px}header{padding:16px}.toolbar input{width:100%}}
</style>
</head>
<body>
<header><div><div class="brand">RIVO · CATALOGUE ENGINE</div><h1>Master image review</h1><p>Stage → identify → verify rights → approve for export</p></div><div class="muted">Admin workspace</div></header>
<main>
<section class="toolbar">
<input id="apiKey" type="password" autocomplete="off" placeholder="Admin API key" aria-label="Admin API key">
<button id="saveKey" class="primary">Connect</button>
<select id="statusFilter" aria-label="Candidate status"><option value="pending">Pending</option><option value="approved_for_export">Approved for export</option><option value="rejected">Rejected</option><option value="published">Published</option><option value="">All candidates</option></select>
<button id="refresh">Refresh queue</button>
<button id="exportBundle" class="primary">Download approved bundle</button>
<span class="muted" id="count"></span>
</section>
<div id="status" class="status" role="status"></div>
<section id="candidates" class="grid"><div class="empty">Connect with an Admin key to load the image review queue.</div></section>
</main>
<script>
const $=id=>document.getElementById(id);
let key=sessionStorage.getItem("rivo-admin-key")||"";
$("apiKey").value=key;
function setStatus(message){$("status").textContent=message}
async function api(path,options={}){
 const headers=new Headers(options.headers||{});headers.set("X-Rivo-Engine-Key",key);
 const response=await fetch(path,{...options,headers});
 const text=await response.text();let data={};try{data=text?JSON.parse(text):{}}catch{data={detail:text}}
 if(!response.ok)throw new Error(data.detail||("HTTP "+response.status));
 return data;
}
function node(tag,cls,text){const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el}
async function load(){
 if(!key){setStatus("Enter the Admin key.");return}
 setStatus("Loading candidates…");$("candidates").replaceChildren();
 try{
  const status=$("statusFilter").value;const q=status?"?status="+encodeURIComponent(status)+"&limit=100":"?limit=100";
  const data=await api("/api/v1/images/candidates"+q);
  $("count").textContent=data.results.length+" candidates";
  if(!data.results.length){$("candidates").append(node("div","empty","No candidates in this queue."));setStatus("Queue loaded.");return}
  for(const item of data.results)$("candidates").append(await renderCandidate(item));
  setStatus("Queue loaded.");
 }catch(e){setStatus(e.message);$("candidates").append(node("div","empty","Could not load candidates."))}
}
async function exportBundle(){
 if(!key){setStatus("Enter the Admin key.");return}
 setStatus("Preparing approved image bundle…");
 try{
  const response=await fetch("/api/v1/images/export",{headers:{"X-Rivo-Engine-Key":key}});
  if(!response.ok){let detail="Export failed (HTTP "+response.status+")";try{const body=await response.json();detail=body.detail||detail}catch{}throw new Error(detail)}
  const blob=await response.blob();const url=URL.createObjectURL(blob);const link=document.createElement("a");
  link.href=url;link.download="rivo-approved-master-images.zip";document.body.append(link);link.click();link.remove();URL.revokeObjectURL(url);
  setStatus("Approved image bundle downloaded.");
 }catch(e){setStatus(e.message)}
}
async function renderCandidate(item){
 const card=node("article","card");const image=node("img","preview");image.alt=item.original_filename;image.loading="lazy";const imageUrl="/api/v1/images/candidates/"+encodeURIComponent(item.id)+"/file";
 // Fetch with the Admin header; never put the API key in a URL or browser history.
 try{const response=await fetch(imageUrl,{headers:{"X-Rivo-Engine-Key":key}});if(response.ok){const blob=await response.blob();image.src=URL.createObjectURL(blob)}else image.alt="Image preview unavailable"}catch{image.alt="Image preview unavailable"}
 card.append(image,node("h3","",item.original_filename),node("div","meta","Status: "+item.status+" · Rights: "+item.rights_status),node("div","meta","Source: "+(item.source||item.source_url||"Not recorded")),node("div","meta","SHA-256: "+item.sha256));
 const actionRow=node("div","row");const suggest=node("button","","Suggest product matches");suggest.addEventListener("click",async()=>{suggest.disabled=true;try{const data=await api("/api/v1/images/candidates/"+encodeURIComponent(item.id)+"/suggest-match",{method:"POST"});showMatches(card,item,data.matches||[])}catch(e){setStatus(e.message)}finally{suggest.disabled=false}});actionRow.append(suggest);card.append(actionRow);
 const matches=node("div","matches");matches.dataset.matches="";card.append(matches);
 const fields=node("div","row");const productId=node("input");productId.placeholder="Master product ID";productId.setAttribute("aria-label","Master product ID");productId.value=item.suggested_product_id||"";
 const rights=node("select");rights.setAttribute("aria-label","Usage rights");const rightsPlaceholder=node("option","","Select usage rights");rightsPlaceholder.value="";rights.append(rightsPlaceholder);for(const [value,label] of [["licensed","Licensed"],["permission_granted","Permission granted"],["public_domain","Public domain"],["internal_asset","Internal asset"]]){const opt=node("option","",label);opt.value=value;rights.append(opt)}rights.value=["licensed","permission_granted","public_domain","internal_asset"].includes(item.rights_status)?item.rights_status:"";
 const note=node("input");note.placeholder="Rights evidence / source reference";note.setAttribute("aria-label","Rights evidence");note.value=item.rights_note||"";
 fields.append(productId,rights,note);card.append(fields);
 const buttons=node("div","row");const approve=node("button","primary","Approve for export");approve.disabled=item.status!=="pending";approve.addEventListener("click",()=>review(item.id,"approve_for_export",{product_id:productId.value,rights_status:rights.value,rights_note:note.value}));const reject=node("button","danger","Reject");reject.disabled=item.status!=="pending";reject.addEventListener("click",()=>review(item.id,"reject",{}));buttons.append(approve,reject);card.append(buttons);
 return card;
}
function showMatches(card,item,matches){
 const container=card.querySelector("[data-matches]");container.replaceChildren(node("div","meta",matches.length+" possible master products"));
 for(const match of matches.slice(0,6)){
  const row=node("div","match");const info=node("div","match-name",match.name+" · "+match.confidence+"% · "+match.match_type);const choose=node("button","","Use");choose.addEventListener("click",()=>{card.querySelector('input[aria-label="Master product ID"]').value=match.product_id;setStatus("Selected "+match.name)});row.append(info,choose);container.append(row)
 }
}
async function review(id,action,values){
 if(action==="approve_for_export"&&(!values.product_id||!values.rights_status||!values.rights_note.trim())){setStatus("Select a master product, an actual usage-rights status, and rights evidence first.");return}
 const form=new FormData();form.append("action",action);for(const [k,v] of Object.entries(values))form.append(k,v);
 try{await api("/api/v1/images/candidates/"+encodeURIComponent(id)+"/review",{method:"POST",body:form});setStatus(action==="reject"?"Candidate rejected.":"Candidate approved for controlled export.");await load()}catch(e){setStatus(e.message)}
}
$("saveKey").addEventListener("click",()=>{key=$("apiKey").value.trim();if(key)sessionStorage.setItem("rivo-admin-key",key);else sessionStorage.removeItem("rivo-admin-key");load()});
$("refresh").addEventListener("click",load);$("exportBundle").addEventListener("click",exportBundle);$("statusFilter").addEventListener("change",load);
if(key)load();
</script>
</body>
</html>
"""


@router.get("/admin", response_class=HTMLResponse, include_in_schema=False)
def admin_console() -> HTMLResponse:
    return HTMLResponse(ADMIN_HTML)
