import json,sys
j=json.load(open('alloc8or_natives.json',encoding='utf-8'))
for h in sys.argv[1:]:
    for ns,items in j.items():
        for hh,v in items.items():
            if hh.lower()==h.lower():
                print(ns, v)
