export async function prepare(id,reason="safety takedown"){
  id=id.trim().toLowerCase();
  if(!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id))throw Error("Enter a valid character UUID.");
  if(!["safety takedown","privacy request","rights request","other removal"].includes(reason))throw Error("Invalid reason category.");
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(id));
  return {digest:Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join(""),prefix:id.slice(0,2),reason};
}
export async function submit(payload,token,fetcher=fetch){
  if(!/^[0-9a-f]{64}$/.test(payload.digest)||!/^[0-9a-f]{2}$/.test(payload.prefix)||!["safety takedown","privacy request","rights request","other removal"].includes(payload.reason))throw Error("Invalid prepared request.");
  if(!token.trim())throw Error("Enter a GitHub Actions token, or use the GitHub form.");
  const res=await fetcher("https://api.github.com/repos/drachescript/spicychat-archive/actions/workflows/submit-archive-takedown.yml/dispatches",{method:"POST",headers:{"Authorization":"Bearer "+token.trim(),"Accept":"application/vnd.github+json","Content-Type":"application/json","X-GitHub-Api-Version":"2022-11-28"},body:JSON.stringify({ref:"main",inputs:{digest:payload.digest,prefix:payload.prefix,reason:payload.reason}}),cache:"no-store",credentials:"omit",redirect:"error"});
  if(!res.ok)throw Error("GitHub did not accept the request ("+res.status+"). Use the owner-only GitHub form or check permissions.");
}
if(typeof document!=="undefined"){
  const $=s=>document.getElementById(s);let prepared=null;
  $("takedown").addEventListener("submit",async e=>{
    e.preventDefault();prepared=null;$("prepared").hidden=true;$("status").textContent="";
    try{prepared=await prepare($("bot-id").value,$("reason").value);$("bot-id").value="";$("digest").value=prepared.digest;$("prefix").value=prepared.prefix;$("category").textContent="Category: "+prepared.reason;$("prepared").hidden=false;}
    catch(e){$("status").textContent=e.message;}
  });
  for(const field of ["digest","prefix"]){$("copy-"+field).addEventListener("click",async()=>{try{await navigator.clipboard.writeText($(field).value);$("status").textContent="Copied "+field+".";}catch{$(field).select();$("status").textContent="Select and copy the value manually.";}});}
  $("send").addEventListener("click",async()=>{
    if(!prepared||$("send").disabled)return;
    if(!confirm("Submit a permanent Archive removal request?"))return;
    let token=$("token").value;$("token").value="";$("send").disabled=true;
    try{await submit(prepared,token);$("status").textContent="GitHub accepted the workflow request. Cleanup is not yet verified.";}
    catch(e){$("status").textContent=e.message;}
    finally{token="";$("send").disabled=false;}
  });
}
