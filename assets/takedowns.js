// Generated from the permanent hash-only takedown registry at deployment.
const TAKEDOWN_HASHES = new Set(["271b8e25de1622ce9b9efd2e14f71a5d7bb4b23e83446deea5005e4983ea0999"]);
async function isTakenDown(id){
  if(typeof id!=="string")return false;
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(id.trim().toLowerCase()));
  return TAKEDOWN_HASHES.has(Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join(""));
}
export {isTakenDown};
