export async function prepare(id,reason="safety takedown"){
  id=id.trim().toLowerCase();
  if(!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id))throw Error("Enter a valid character UUID.");
  if(!["safety takedown","privacy request","rights request","other removal"].includes(reason))throw Error("Invalid reason category.");
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(id));
  return {digest:Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join(""),prefix:id.slice(0,2),reason};
}
if(typeof document!=="undefined"){
  const $=s=>document.getElementById(s);let prepared=null;
  $("takedown").addEventListener("submit",async e=>{
    e.preventDefault();prepared=null;$("prepared").hidden=true;$("status").textContent="";
    try{prepared=await prepare($("bot-id").value,$("reason").value);$("bot-id").value="";$("digest").value=prepared.digest;$("prefix").value=prepared.prefix;$("category").textContent="Category: "+prepared.reason;$("prepared").hidden=false;}
    catch(e){$("status").textContent=e.message;}
  });
  for(const field of ["digest","prefix"]){$("copy-"+field).addEventListener("click",async()=>{try{await navigator.clipboard.writeText($(field).value);$("status").textContent="Copied "+field+".";}catch{$(field).select();$("status").textContent="Select and copy the value manually.";}});}

}
