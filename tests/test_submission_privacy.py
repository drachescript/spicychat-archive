import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from submission_privacy import scrub_imported_record
class PrivacyTests(unittest.TestCase):
    def test_mixed_record(self):
        r={"id":"abc","current":{"qol-bot-status-import":{"persona":"private"},"character-api":{"visibility":"public","name":"Public","greeting":"Public greeting","persona":"unverified"}},"lastKnown":{"persona":"private","name":"Public"},"fieldHistory":[{"source":"character-api","path":"name","from":"private","to":"Public","at":"t"}]}
        clean,changed=scrub_imported_record(r)
        self.assertTrue(changed)
        self.assertNotIn("private",str(clean))
        self.assertNotIn("persona",clean["lastKnown"])
        self.assertEqual(clean["lastKnown"]["greeting"],"Public greeting")
        self.assertFalse(scrub_imported_record(clean)[1])
    def test_explicit_public_definition(self):
        r={"id":"abc","imports":{"qolBotStatus":{"snapshots":[{"at":"t","sha256":"old"}]}},"current":{"character-api":{"visibility":"public","definition_visible":True,"persona":"public"}}}
        clean,_=scrub_imported_record(r)
        self.assertEqual(clean["lastKnown"]["persona"],"public")
        self.assertNotIn("sha256",str(clean))

    def test_mismatched_public_source_identity_is_not_proof(self):
        r={"id":"abc","current":{"qol-bot-status-import":{"name":"unverified"},"character-api":{"character_id":"other","visibility":"public","greeting":"wrong record"}}}
        clean,_=scrub_imported_record(r)
        self.assertNotIn("greeting",clean["lastKnown"])
        self.assertNotIn("wrong record",str(clean))
