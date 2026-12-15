import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import collection_recommendations as c
import publish_name_trends as names
import publish_tag_stats as tags

class Tests(unittest.TestCase):
    def test_tokens(self):
        self.assertIn("dragon rider",c.terms("Dragon-rider"))
        self.assertNotIn("dragon rider",c.terms("dragon / rider"))
        self.assertNotIn("dragon",c.terms("Not a dragon"))
        self.assertNotIn("luna",c.terms("Luna"))
        self.assertNotIn("secret",c.terms("https://secret.example"))
        self.assertIn("дракон",c.terms("Дракон"))
        self.assertFalse(c.terms("龍騎士"))
    def fixture(self):
        rows={}
        for i in range(100):
            dragon=i<30
            rows[str(i)]={"status":"public","name":"Dragon" if dragon else "Luna",
                "title":"Dragon rider" if dragon else "Quiet night",
                "tags":["Fantasy","Adventure"] if dragon else ["Drama"],
                "language":"de" if i<10 else "en"}
        rows["private"]={"status":"unverified-import","name":"Dragon","title":"Dragon rider","tags":["Fantasy"]}
        return [{"a":{"bots":rows},"b":{"bots":{"0":rows["0"]}}}]
    def test_two_existing_passes(self):
        source=self.fixture(); discovery=c.Discovery(divisor=1,min_title=1)
        names.aggregate([],source,"now",discovery=discovery)
        candidates=discovery.result("now")
        self.assertEqual(candidates["sampledBots"],100)
        v=c.Verification(candidates,min_support=10,min_creators=1)
        overview,_=tags.aggregate(source,"2026-12-14T00:00:00Z",recommendations=v)
        r=v.result("now")
        self.assertEqual(r["coverage"]["indexedBots"],100)
        self.assertEqual(r["coverage"]["taggedTextBots"],100)
        native={x["label"]:x["globalCount"] for x in r["officialTags"]}
        self.assertEqual(native["Fantasy"],30)
        self.assertEqual(native["Step-Family"],0)
        phrase=next(x for x in r["recommendations"] if x["term"]=="dragon rider")
        self.assertEqual(phrase["globalCount"],30)
        self.assertEqual(phrase["titleCount"],30)
        self.assertEqual(phrase["relatedTags"][0]["jointCount"],30)
        self.assertAlmostEqual(phrase["relatedTags"][0]["lift"],3.333,3)
        self.assertEqual(phrase["languageEvidence"]["de"],10)
        self.assertNotIn("dragon",[x["term"] for x in r["recommendations"]])
        self.assertEqual(r["tagPairs"][0]["globalCount"],30)
        self.assertLess(len(json.dumps(r).encode()),c.MAX_BYTES)
        self.assertNotIn("private",str(r))
        self.assertEqual(overview["coverage"]["indexedBots"],101)
    def test_suppressed_and_unknown(self):
        v=c.Verification({"schemaVersion":1,"terms":["dragon"]},min_support=1,min_creators=1)
        row={"status":"public","name":"Dragon","title":"Dragon","language":"de","tags":["English"]}
        with patch.object(c,"suppressed",return_value=True):
            v.add("id","creator",row,{"english"})
        self.assertEqual(v.indexed,0)
        v.add("id","creator",row,{"english"})
        self.assertEqual(v.lang_coverage["unknown"],1)
        with self.assertRaises(ValueError):c.Verification({"schemaVersion":1,"terms":["dragon","dragon"]})
    def test_observed_aliases_and_name_noise(self):
        v=c.Verification({"schemaVersion":1,"terms":["café","cafe","ariana"]},min_support=5,min_creators=1)
        for i in range(60):
            term="café" if i<20 else "cafe" if i<30 else "quiet"
            v.add(str(i),"creator",{"status":"public","name":"ariana","title":term},{"fantasy"} if i<30 else {"drama"})
        rows=v.result("now")["recommendations"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["globalCount"],20)
        self.assertEqual(rows[0]["aliases"][0]["globalCount"],10)

    def test_name_discovery_and_measured_related_keywords(self):
        discovery=c.Discovery(divisor=1,min_title=1)
        rows=[]
        for i in range(100):
            name="Dragon knight" if i<30 else "Luna"
            title="Vampire" if i<20 or 30<=i<35 else "Quiet night"
            row={"status":"public","name":name,"title":title}
            rows.append((str(i),row,{"fantasy"} if i<35 else {"drama"}))
            discovery.add(str(i),row)
        candidates=discovery.result("now")
        self.assertIn("dragon knight",candidates["terms"])
        v=c.Verification(candidates,min_support=10,min_creators=1)
        for id,row,tags in rows:
            v.add(id,"creator",row,tags)
        result={x["term"]:x for x in v.result("now")["recommendations"]}
        self.assertEqual(result["dragon knight"]["globalCount"],30)
        self.assertEqual(result["dragon knight"]["titleCount"],0)
        self.assertEqual(result["dragon knight"]["nameCount"],30)
        related=next(x for x in result["dragon knight"]["relatedKeywords"] if x["term"]=="vampire")
        self.assertEqual(related["jointCount"],20)
        self.assertAlmostEqual(related["jaccard"],20/35,4)
        self.assertEqual(result["dragon knight"]["aliases"],[])
