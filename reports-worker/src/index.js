// Private report queue. No Archive bucket, native API or GitHub write binding.
const ORIGIN="https://spicychatarchive.drache.uk";
const ID=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const HASH=/^[a-f0-9]{64}$/;
const CATEGORIES=new Set(["suspected-csam","nonconsensual-imagery","privacy","copyright","other-safety"]);
const STATES=new Set(["pending","investigating","rejected","approved-awaiting-takedown"]);
const TRANSITIONS={investigate:"investigating",reject:"rejected",approve:"approved-awaiting-takedown",reopen:"pending"};
function reply(data,status=200){return new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json","Cache-Control":"no-store","X-Robots-Tag":"noindex, nofollow","X-Content-Type-Options":"nosniff","Access-Control-Allow-Origin":ORIGIN,"Access-Control-Allow-Methods":"GET, POST, OPTIONS","Access-Control-Allow-Headers":"Authorization, Content-Type","Vary":"Origin"}});}
async function hash(s){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))),x=>x.toString(16).padStart(2,"0")).join("");}
async function authorized(req,env){const v=req.headers.get("Authorization")||"";if(!v.startsWith("Bearer ")||v.length>1024)return false;const a=await hash(v.slice(7)),b=await hash(env.REPORT_ADMIN_TOKEN);let n=0;for(let i=0;i<a.length;i++)n|=a.charCodeAt(i)^b.charCodeAt(i);return n===0;}
function ready(e){return !!(e.REPORTS&&e.REPORT_LIMITER&&e.TURNSTILE_SITE_KEY&&e.TURNSTILE_SECRET&&typeof e.REPORT_ADMIN_TOKEN==="string"&&e.REPORT_ADMIN_TOKEN.length>=32);}
function exact(o,keys){return o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));}
async function input(req){if(!/^application\/json(?:;|$)/i.test(req.headers.get("Content-Type")||"")||Number(req.headers.get("Content-Length")||0)>4096||!req.body)throw Error("invalid");const reader=req.body.getReader();let size=0;const chunks=[];try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>4096){await reader.cancel();throw Error("invalid");}chunks.push(value);}const bytes=new Uint8Array(size);let at=0;for(const c of chunks){bytes.set(c,at);at+=c.length;}return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));}catch{throw Error("invalid");}}
async function readRow(object,digest,category){if(object.size>4096)throw Error("stored");const r=await object.json();if(r.schemaVersion!==1||r.digest!==digest||!ID.test(r.botId)||await hash(r.botId)!==digest||r.category!==category||!CATEGORIES.has(category)||!STATES.has(r.status))throw Error("stored");return {schemaVersion:1,digest,botId:r.botId,category,status:r.status,submittedAt:r.submittedAt,reviewedAt:r.reviewedAt||null};}
export function handler(fetcher=fetch){return {async fetch(req,env){const u=new URL(req.url);if(req.headers.get("Origin")!==ORIGIN)return reply({error:"origin_not_allowed"},403);if(req.method==="OPTIONS")return reply({});if(u.pathname==="/api/report/config"&&req.method==="GET"&&!u.search)return ready(env)?reply({enabled:true,siteKey:env.TURNSTILE_SITE_KEY}):reply({enabled:false},503);if(!ready(env))return reply({error:"not_configured"},503);
try{
 const ip=req.headers.get("CF-Connecting-IP");if(!ip)return reply({error:"rate_limit_unavailable"},503);
 const admin=u.pathname.startsWith("/api/admin/");
 if(!(await env.REPORT_LIMITER.limit({key:(admin?"admin:":"visitor:")+ip})).success)return reply({error:"try_later"},429);
 if(admin&&!await authorized(req,env))return reply({error:"unauthorized"},401);
 if(u.pathname==="/api/report"&&req.method==="POST"&&!u.search){
   if(!(await env.REPORT_LIMITER.limit({key:"shared-ingress"})).success)return reply({error:"try_later"},429);
   const d=await input(req);if(!exact(d,["botId","category","challenge"])||typeof d.botId!=="string"||!ID.test(d.botId)||!CATEGORIES.has(d.category)||typeof d.challenge!=="string"||!d.challenge||d.challenge.length>2048)return reply({error:"invalid_report"},400);
   const check=await fetcher("https://challenges.cloudflare.com/turnstile/v0/siteverify",{method:"POST",body:new URLSearchParams({secret:env.TURNSTILE_SECRET,response:d.challenge}),redirect:"error"});
   if(!check.ok)return reply({error:"verification_unavailable"},503);
   const v=await check.json();if(v.success!==true||v.hostname!=="spicychatarchive.drache.uk"||v.action!=="archive_report")return reply({error:"verification_failed"},400);
   const digest=await hash(d.botId),row={schemaVersion:1,digest,botId:d.botId,category:d.category,status:"pending",submittedAt:new Date().toISOString(),reviewedAt:null};
   await env.REPORTS.put("reports/"+digest+"/"+d.category+".json",JSON.stringify(row),{onlyIf:new Headers({"If-None-Match":"*"}),httpMetadata:{contentType:"application/json",cacheControl:"no-store"}});
   return reply({accepted:true},202);
 }
 if(u.pathname==="/api/admin/reports"&&req.method==="GET"){
   if([...u.searchParams.keys()].some(k=>k!=="cursor")||u.searchParams.getAll("cursor").length>1)return reply({error:"invalid_query"},400);
   const cursor=u.searchParams.get("cursor");if(cursor&&cursor.length>4096)return reply({error:"invalid_query"},400);
   const page=await env.REPORTS.list({prefix:"reports/",limit:25,...(cursor?{cursor}:{})}),reports=[];
   for(const o of page.objects){const m=o.key.match(/^reports\/([a-f0-9]{64})\/([a-z-]+)\.json$/);if(!m||!CATEGORIES.has(m[2]))continue;const row=await env.REPORTS.get(o.key);if(row)reports.push({...await readRow(row,m[1],m[2]),revision:row.etag});}
   return reply({reports,cursor:page.truncated?page.cursor:null});
 }
 if(u.pathname==="/api/admin/reports/review"&&req.method==="POST"&&!u.search){
   const d=await input(req);if(!exact(d,["digest","category","revision","action"])||typeof d.digest!=="string"||!HASH.test(d.digest)||!CATEGORIES.has(d.category)||typeof d.revision!=="string"||!d.revision||d.revision.length>128||!Object.hasOwn(TRANSITIONS,d.action))return reply({error:"invalid_review"},400);
   const key="reports/"+d.digest+"/"+d.category+".json",stored=await env.REPORTS.get(key);if(!stored)return reply({error:"not_found"},404);if(stored.etag!==d.revision)return reply({error:"refresh_required"},409);
   const row=await readRow(stored,d.digest,d.category);
   if(row.status==="approved-awaiting-takedown"||(row.status==="rejected"&&d.action!=="reopen")||(row.status!=="rejected"&&d.action==="reopen"))return reply({error:"invalid_transition"},409);
   row.status=TRANSITIONS[d.action];row.reviewedAt=new Date().toISOString();
   const updated=await env.REPORTS.put(key,JSON.stringify(row),{onlyIf:{etagMatches:stored.etag},httpMetadata:{contentType:"application/json",cacheControl:"no-store"}});
   return updated?reply({report:{...row,revision:updated.etag}}):reply({error:"refresh_required"},409);
 }
 return reply({error:"not_found"},404);
}catch(e){return reply({error:e?.message==="invalid"?"invalid_body":"temporarily_unavailable"},e?.message==="invalid"?400:503);}
}};}
export default handler();
