"""Blind the repeat-zero synthetic resource conversations for independent review."""
from scripts.resources_eval import archive,ROOT,check,hashes,read
from scripts.targets_review import render,save_packet


def review():
    batch = archive()
    check(read(ROOT/"results-seal.json")==hashes([ROOT/"predictions.json",ROOT/"results.json"]))
    packet,key = render(batch)
    check(len(key)==84 and not any(m in packet for m in ("baseline","candidate","mapping")))
    return packet,key


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    save_packet(packet,key)
