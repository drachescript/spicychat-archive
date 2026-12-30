import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source=readFileSync(new URL('../assets/app.js',import.meta.url),'utf8');
function section(start,end){
  const a=source.indexOf(start),b=source.indexOf(end,a);
  assert.ok(a>=0&&b>a,'rendering functions must exist');
  return source.slice(a,b);
}
const {tagSidebar,toolbar}=vm.runInNewContext(
  section('function tagSidebar(', 'function classificationMatches(')+
  section('function toolbar(', 'function tsLiteral(')+
  '\n({tagSidebar,toolbar})',
  {esc:String,archivedOnlyTagLabels:new Set()}
);
const state={q:'',creator:'',include:[],exclude:[],contentRating:'any'};
const modes=['unknown','avatar-nsfw','avatar-sfw','avatar-unknown','untagged-nsfw','tagged-sfw'];
for(const deletedOnly of [false,true]){
  test((deletedOnly?'Deleted':'Public')+' bots render the shared filters and retain selection',()=>{
    for(const mode of ['any','sfw','nsfw',...modes]){
      const s={...state,contentRating:mode};
      for(const [html,control] of [[tagSidebar(s,[]),'data-meta-filter="contentRating"'],[toolbar(s,deletedOnly),'id="safety-filter"']]){
        const select=html.slice(html.indexOf(control)).split('</select>')[0];
        for(const value of modes)assert.ok(select.includes('value="'+value+'"'));
        assert.equal((select.match(/ selected/g)||[]).length,1);
        const expected=mode==='any'&&control==='id="safety-filter"'?'all':mode;
        assert.ok(select.includes('value="'+expected+'" selected'),mode);
      }
    }
  });
}
