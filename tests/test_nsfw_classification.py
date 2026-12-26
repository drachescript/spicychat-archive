import unittest
from nsfw_classification import projection,capture
class ClassificationTests(unittest.TestCase):
    def test_combinations(self):
        for flag in (True,False,None):
            for tags in (["NSFW"],[],None):
                r={"lastKnown":{"is_nsfw":flag,"tags":tags,"avatar_is_nsfw":True}}
                p=projection(r)
                self.assertIs(p["isNsfw"],flag)
                self.assertIs(p["publicNsfwTag"],None if tags is None else bool(tags))
                self.assertIs(p["avatarIsNsfw"],True)
    def test_kloe_and_partial(self):
        r={};capture(r,{"is_nsfw":True,"avatar_is_nsfw":False,"tags":["Female","Wholesome"]},"character-api","2026-12-24T00:00:00Z")
        capture(r,{"is_nsfw":None},"character-api","2026-12-25T00:00:00Z")
        p=projection(r);self.assertIs(p["isNsfw"],True);self.assertIs(p["publicNsfwTag"],False);self.assertIs(p["avatarIsNsfw"],False)
        self.assertEqual(p["classificationEvidence"]["is_nsfw"]["observedAt"],"2026-12-24T00:00:00Z")
        capture(r,{"is_nsfw":False},"character-api","2026-12-26T00:00:00Z")
        self.assertIs(projection(r)["isNsfw"],False)
    def test_history_and_book(self):
        r={"fieldHistory":[{"path":"is_nsfw","to":True,"at":"2026-01-01","source":"typesense"}]}
        self.assertIs(projection(r)["isNsfw"],True)
        self.assertIs(projection({"detail":{"is_nsfw":False}})["isNsfw"],False)
    def test_persisted_partial_and_private(self):
        r={}
        capture(r,{"visibility":"public","is_nsfw":True,"tags":[]},"character-api","2026-12-24T00:00:00Z")
        r["current"]={"character-api":{"visibility":"public","is_nsfw":False}}
        r["sources"]={"character-api":{"lastSeenAt":"2026-12-25T00:00:00Z"}}
        capture(r,{"visibility":"private","is_nsfw":False},"character-api","2026-12-25T00:00:00Z")
        self.assertIs(projection(r)["isNsfw"],True)
        self.assertIs(projection(r)["publicNsfwTag"],False)
        self.assertIsNone(projection(r)["avatarIsNsfw"])
    def test_transitions(self):
        e={"at":"2026-12-25T00:00:00Z","path":"is_nsfw","from":False,"to":True}
        self.assertEqual(projection({"fieldHistory":[e,e,{"path":"is_nsfw","to":True}]})["classificationTransitions"],{"is_nsfw:toTrue":1})
    def test_invalid_values(self):
        self.assertIsNone(projection({"lastKnown":{"is_nsfw":"false"}})["isNsfw"])
