"""Offline synthetic probes; never infer SpicyChat's tokenizer from a count match."""
import argparse
import json
from pathlib import Path
from character_optimization_research import qol_estimate

PROBES = {
    "plain": "A quiet traveler arrives at a stone gate.",
    "spacing": "A quiet traveler  arrives.\n\nA stone gate opens.  ",
    "placeholders": "{{char}} greets {{user}}. {{user}} replies.",
    "plist": "[Character: Name(Ari); Traits(calm, curious)]",
    "json": '{"name":"Ari","traits":["calm","curious"]}',
    "unicode": "Bonjour, 世界. مرحبا. Café.",
    "emoji": "A lantern 🏮 and a star ⭐.",
}

def report(tokenizers):
    return {"schemaVersion":1,"nativeStatus":"unconfirmed",
            "scope":"standalone literal text, no wrappers or substitution",
            "probes":[{"id":k,"text":v,"qolEstimate":qol_estimate(v),
                       "referenceTokens":{name:len(tok.encode_ordinary(v)) for name,tok in tokenizers.items()}}
                      for k,v in PROBES.items()],
            "limitations":["Reference encoding counts do not establish native tokenizer identity.",
                           "Compare only controlled native measurements with explicit field, model, and counting scope.",
                           "Support reports creator counting before placeholder replacement and chat counting after replacement; these standalone probes do not reproduce runtime context."]}

def main():
    import tiktoken
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    result=report({k:tiktoken.get_encoding(k) for k in ("cl100k_base","o200k_base")})
    result["tokenizerLibraryVersion"]=tiktoken.__version__
    raw=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
    if args.output:args.output.write_text(raw,encoding="utf-8")
    else:print(raw,end="")

if __name__=="__main__":main()
