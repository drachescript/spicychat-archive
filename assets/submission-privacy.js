// Presentation safeguard; raw storage remediation is a separate operation.
const trusted=new Set(['character-api','typesense','typesense:latest','typesense:explore','typesense:trending','typesense:popular','typesense:top-rated']);
const definitions=new Set(['persona','personality','scenario','definition','character_definition','characterDefinition','dialogue','example_dialogue','example_dialogues','system_prompt','post_history_instructions']);
export function restrictLegacySubmission(record){
  if(!record||record.importPrivacyVersion===2||!(record.current?.['qol-bot-status-import']||record.imports?.qolBotStatus))return record;
  const current={},lastKnown={character_id:record.id};
  for(const [source,row] of Object.entries(record.current||{})){
    if(!trusted.has(source)||!row||typeof row!=='object'||(source==='character-api'?row.visibility!=='public':row.visibility!=null&&row.visibility!=='public'))continue;
    current[source]=Object.fromEntries(Object.entries(row).filter(([k])=>!definitions.has(k)||row.definition_visible===true));
    Object.assign(lastKnown,current[source]);
  }
  return {...record,current,lastKnown,fieldHistory:[],avatarArchive:{},metrics:{latest:{},history:[]},importPrivacyReview:{state:'unverified-provenance-restricted'}};
}
