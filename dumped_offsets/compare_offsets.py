import re, struct
src = open('Project-Dead-main/src/native_hashes_132.h').read()
entries = re.findall(r'\{\s*(NAT_[A-Z0-9_]+),\s*(0x[0-9A-Fa-f]+)ULL,\s*(0x[0-9A-Fa-f]+)U,\s*"([^"]+)"', src)
d = open('eboot.bin', 'rb').read()
e_phoff = struct.unpack_from('<Q', d, 0x20)[0]
e_phentsize = struct.unpack_from('<H', d, 0x36)[0]
e_phnum = struct.unpack_from('<H', d, 0x38)[0]
segs = []
for i in range(e_phnum):
    p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from('<IIQQQQQQ', d, e_phoff + i * e_phentsize)
    if p_type == 1 and (p_flags & 1) and p_memsz:
        segs.append((p_offset, p_vaddr, p_filesz, p_memsz, p_flags))
hash_to = {int(h,16): (n, int(off,16), nm) for n,h,off,nm in entries}
resolved = {}
for foff, vaddr, filesz, memsz, flags in segs:
    data = d[foff:foff+filesz]
    i = 0
    while True:
        i = data.find(b'\x48\xb9', i)
        if i < 0 or i + 17 > len(data): break
        h = struct.unpack_from('<Q', data, i+2)[0]
        if h in hash_to and data[i+10:i+13] == b'\x48\x8d\x15':
            rel = struct.unpack_from('<i', data, i+13)[0]
            target_v = vaddr + i + 17 + rel
            if any(v <= target_v < v+m for _,v,_,m,_ in segs) and h not in resolved:
                resolved[h] = target_v
        i += 1
diffs=[]
for h,(n,off,nm) in hash_to.items():
    if h in resolved and off:
        diffs.append(resolved[h]-off)
print('resolved with fallback count', len(diffs))
from collections import Counter
print(Counter(diffs).most_common(10))
for h,(n,off,nm) in hash_to.items():
    if n in ('NAT_GET_FRAME_COUNT','NAT_GET_PLAYER_PED','NAT_PLAYER_ID','NAT_PLAYER_PED_ID','NAT_DOES_ENTITY_EXIST','NAT_DRAW_RECT','NAT_VAR_STRING'):
        print(n, 'scan', hex(resolved.get(h,0)), 'fallback', hex(off), 'diff', hex(resolved.get(h,0)-off))
