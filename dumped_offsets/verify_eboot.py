import re, struct
src = open('Project-Dead-main/src/native_hashes_132.h').read()
entries = re.findall(r'\{\s*(NAT_[A-Z0-9_]+),\s*(0x[0-9A-Fa-f]+)ULL,\s*(0x[0-9A-Fa-f]+)U,\s*"([^"]+)"', src)
print('entries', len(entries))
d = open('eboot.bin', 'rb').read()
e_phoff = struct.unpack_from('<Q', d, 0x20)[0]
e_phentsize = struct.unpack_from('<H', d, 0x36)[0]
e_phnum = struct.unpack_from('<H', d, 0x38)[0]
segs = []
for i in range(e_phnum):
    p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from('<IIQQQQQQ', d, e_phoff + i * e_phentsize)
    if p_type == 1 and (p_flags & 1) and p_memsz:
        segs.append((p_offset, p_vaddr, p_filesz, p_memsz, p_flags))
print('exec segs', [(hex(a),hex(b),hex(c),hex(e),f) for a,b,c,e,f in segs])
hash_to = {int(h,16): (n, off, nm) for n,h,off,nm in entries}
# memory image map by vaddr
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
            anchor_v = vaddr + i
            target_v = anchor_v + 17 + rel
            # check in image
            inimg = any(vaddr2 <= target_v < vaddr2 + memsz2 for _, vaddr2, _, memsz2, _ in segs)
            if inimg and h not in resolved:
                resolved[h] = (hash_to[h][0], target_v, anchor_v)
        i += 1
for h,(n,off,nm) in hash_to.items():
    if h not in resolved:
        print('MISS', n, hex(h), nm, 'fallback', hex(int(hash_to[h][1],16)))
print('resolved', len(resolved), '/', len(entries))
print('GET_PLAYER_PED', [hex(v[1]) if isinstance(v[1],int) else v for k,v in resolved.items() if v[0]=='NAT_GET_PLAYER_PED'])
print('GET_FRAME_COUNT', [hex(v[1]) if isinstance(v[1],int) else v for k,v in resolved.items() if v[0]=='NAT_GET_FRAME_COUNT'])
