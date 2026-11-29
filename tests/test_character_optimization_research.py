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
