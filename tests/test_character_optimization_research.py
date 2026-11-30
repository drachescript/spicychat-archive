import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from character_optimization_research import Stats, formats, qol_estimate, publishable_counts
from publish_character_optimization import quota_budget, analyze_shard, compact
class Tokenizer:
    def encode_ordinary(self,text):return text.split()
class ResearchTests(unittest.TestCase):
    def test_visibility_and_aggregate_only(self):
        r={"status":{"current":"public"},"current":{"character-api":{"name":"Example secret identifier","definition_visible":False,"persona":"do not analyze private content"},"typesense":{"persona":"old retained body","definition_visible":True}}}
        s=Stats();s.bot(r)
        self.assertNotIn("chatbot/active/personality/characters/count",s.c)
        out=json.dumps(publishable_counts(s.c))
        self.assertNotIn("secret identifier",out)
        self.assertNotIn("retained body",out)
    def test_private_rulebook_excluded(self):
        s=Stats();s.rulebook({"status":{"current":"public"},"publicDefinition":{"visibility":"private","meters":[{"raises":["private rule"]}]}})
        self.assertNotIn("rulebook/active/recordsWithSharedDefinition",s.c)
    def test_lorebook_keywords(self):
        s=Stats();s.lorebook({"status":{"current":"public"},"detail":{"entries":[{"name":"History","content":"A synthetic history.","keywords":["gate","Gate"]},{"name":"Location","content":"A synthetic history.","keywords":["gate"]}]}})
        self.assertEqual(s.c["lorebook/active/exactDuplicateEntries"],1)
        self.assertEqual(s.c["lorebook/active/repeatedKeywordsWithinEntry"],1)
        self.assertEqual(s.c["lorebook/active/overlappingKeywordsAcrossEntries"],1)
    def test_format_estimate_and_benchmark(self):
        self.assertIn("plist-candidate",formats("[Character: Name(Ari); Traits(calm)]"))
        self.assertIn("json",formats('{"name":"Ari"}'))
        self.assertEqual(qol_estimate(""),0)
        s=Stats(tokenizers={"cl100k_base":Tokenizer()});s.field("chatbot/active/personality","Ari is calm.  ")
        self.assertEqual(s.c["chatbot/active/personality/benchmark/cl100k_base/qol/all/n"],1)
        self.assertEqual(s.c["chatbot/active/personality/savings/cl100k_base/trailingWhitespaceSamples"],1)
    def test_quota_fail_closed(self):
        self.assertEqual(quota_budget({}, {},20000),0)
        self.assertEqual(quota_budget({"selectedMode":"r2","r2ReadAllowed":True,"usage":{"classA":100,"classB":100,"storageBytes":100}}, {},20000),20000)
    def test_baseline_guide_contract(self):
        g=json.loads((ROOT/"data/character-optimization-guide.json").read_text())
        self.assertEqual(g["schemaVersion"],1)
        self.assertTrue(all(r["applyMode"]=="review-only" and r["example"]["synthetic"] for r in g["recommendations"]))
    def test_unchanged_shard_no_reads(self):
        from publish_character_optimization import digest
        rows=[("bots/00/example.json","etag")]
        old={"fingerprint":digest(rows),"records":1}
        self.assertEqual(analyze_shard(None,"chatbot","00",rows,old,{},0,0),(old,0,False))

    def test_lorebook_activation_sample_is_aggregate_and_bounded(self):
        from character_optimization_research import lorebook_activation_sample
        r={"status":{"current":"public"},"detail":{"entries":[
            {"content":"one two","keywords":["Gate","gate"]},
            {"content":"three four five","keywords":["gate"]},
            {"visibility":"private","content":"hidden","keywords":["gate"]}]}}
        c=lorebook_activation_sample(r,{"cl100k_base":Tokenizer()})
        p="activationSample/activeLorebook/"
        self.assertEqual(c[p+"entriesPerExactKeyword/count"],1)
        self.assertEqual(c[p+"entriesPerExactKeyword/sum"],2)
        self.assertEqual(c[p+"entryTokenSum/cl100k_base/sum"],5)
        self.assertNotIn("gate",json.dumps(publishable_counts(c)))
        r["status"]["current"]="deleted"
        self.assertFalse(lorebook_activation_sample(r))

    def test_direct_lorebook_sample_is_bounded_and_stable(self):
        from publish_character_optimization import select_public_lorebook_sample, public_lorebook_activation
        ids=["11111111-1111-4111-8111-%012d"%i for i in range(4)]
        rows=[{"id":x,"status":"public","numEntries":2} for x in ids]
        rows += [{"id":ids[0],"status":"public","numEntries":2},
                 {"id":"22222222-2222-4222-8222-222222222222","status":"not-public","numEntries":1}]
        n, selected=select_public_lorebook_sample(rows,2)
        self.assertEqual(n,4)
        self.assertEqual(len(selected),2)
        self.assertEqual((n,selected),select_public_lorebook_sample(list(reversed(rows)),2))
        class Store:
            def key(self,*p):return "/".join(p)
            def get_json(self,key,default):
                if key=="indexes/lorebooks.json":return {"lorebooks":rows}
                lid=key.rsplit("/",1)[-1][:-5]
                return {"id":lid,"status":{"current":"public"},"detail":{"entries":[{"content":"one two","keywords":["gate"]}]}}
        c=public_lorebook_activation(Store(),{"cl100k_base":Tokenizer()})
        p="activationSample/activeLorebook/"
        self.assertEqual(c[p+"selectedBooks"],4)
        self.assertEqual(c[p+"entriesPerExactKeyword/count"],4)
        self.assertNotIn("gate",json.dumps(publishable_counts(c)))
    def test_expanded_research_budget_preserves_quota_reserve(self):
        status={"selectedMode":"r2","r2ReadAllowed":True,"usage":{"classA":100,"classB":100,"storageBytes":100}}
        self.assertEqual(quota_budget(status,{},50000),30000)
        status["usage"]["classB"]=5500000
        self.assertEqual(quota_budget(status,{},30000),0)

    def test_context_evidence_is_not_runtime_measurement(self):
        from publish_character_optimization import context_evidence, apply_context_evidence
        e=context_evidence()
        self.assertEqual(e["confirmedBehavior"]["creatorPlaceholders"],"counted before substitution")
        self.assertIsNone(e["measurements"]["activeRulebookTokens"])
        self.assertIsNone(e["measurements"]["availableConversationContext"])
        g={"researchFindings":[],"limitations":["Native tokenizer, field scope and substitution behavior are not confirmed."],"recommendations":[{"id":"budget"},{"id":"rulebook"}]}
        apply_context_evidence(g)
        apply_context_evidence(g)
        self.assertEqual(len(g["researchFindings"]),1)
        self.assertEqual(len(g["limitations"]),1)
        self.assertIn("potential",g["recommendations"][0]["description"])
