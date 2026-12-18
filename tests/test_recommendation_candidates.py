from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from recommendation_candidates import candidate_public,CandidateCatalog,bucket,POOL_LIMIT

AT='2026-12-18T00:00:00Z'
ID='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
def record(doc,status='public',source='typesense'):
    return {'id':ID,'status':{'current':status},'availabilityHistory':[{'status':'public','source':source,'from':AT}],
            'current':{source:doc},'sources':{source:{'lastSeenAt':AT}},'lastKnown':{'title':'SECRET vampire'}}

class PublicCandidateTests(unittest.TestCase):
    def test_uses_trusted_dated_fields_only(self):
        doc={'name':'Dragon rider','title':'Fantasy adventure','creator_username':'Creator','tags':['Fantasy'],
             'description':'The vampire arrives','greeting':'Hello fairy','personality':'Secret werewolf',
             'scenario':'Secret demon','definition_visible':False,'num_messages':0,'createdAt':AT}
        p=candidate_public(record(doc))
        self.assertEqual(p['source'],'typesense')
        self.assertEqual(p['messages'],0)
        self.assertEqual(p['createdAt'],AT)
        self.assertEqual(p['tags'],['fantasy'])
        self.assertTrue({'dragon','fantasy','vampire','fairy'}<=set(p['themes']))
        self.assertFalse({'werewolf','demon'}&set(p['themes']))
        self.assertNotIn('description',p)
        self.assertNotIn('vampire',p['keywords'])
        self.assertIn('werewolf',candidate_public(record(doc|{'definition_visible':True}))['themes'])
        self.assertIsNone(candidate_public(record(doc,status='deleted')))
        self.assertIsNone(candidate_public(record(doc,source='qol-bot-status-import')))
        self.assertIsNone(candidate_public(record(doc,source='character-api')))
        self.assertIsNotNone(candidate_public(record(doc|{'visibility':'public'},source='character-api')))
    def test_bounded_distinct_pools(self):
        catalog=CandidateCatalog(['dragon'])
        for n in range(200):
            id=f'{n:08x}-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
            p={'schemaVersion':1,'observedAt':AT,'tags':['fantasy'],'themes':['dragon'],'keywords':['dragon'],'messages':n}
            if n%2:p['publishedAt']=AT
            catalog.add(id,{'status':'public','recommendationPublic':p})
        catalog.add(ID,{'status':'deleted','recommendationPublic':p})
        catalog.add(ID,{'status':'public','lastKnown':{'title':'Dragon'}})
        m,s=catalog.build(AT)
        self.assertEqual(m['coverage']['eligiblePublicRows'],200)
        self.assertEqual(m['coverage']['indexedRows'],202)
        row=s[bucket('theme:dragon')]['facets']['theme:dragon']
        self.assertEqual(row['matchedIndexed'],200)
        self.assertEqual(len(row['pools']['relevant']),POOL_LIMIT)
        self.assertEqual(len(row['pools']['recent']),100)
        self.assertEqual(row['pools']['lesser-known'][0],'00000000-aaaa-4aaa-8aaa-aaaaaaaaaaaa')
        self.assertEqual(len(s),64)
