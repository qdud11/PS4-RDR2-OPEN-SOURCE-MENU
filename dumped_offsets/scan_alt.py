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
    if p_type == 1 and p_memsz:
        segs.append((p_offset, p_vaddr, p_filesz, p_memsz, p_flags))
# print segs
for s in segs: print('SEG', [hex(x) if isinstance(x,int) else x for x in s])

def seg_for_off(o):
    for foff,vaddr,filesz,memsz,flags in segs:
        if foff <= o < foff+filesz:
            return foff,vaddr,filesz,memsz,flags
    return None

# For every entry hash, find occurrences and classify bytes after hash (in exec segs)
for n,h,off,nm in entries:
    hv=int(h,16)
    pat=struct.pack('<Q',hv)
    occ=[]
    s=0
    while True:
        i=d.find(pat,s)
        if i<0: break
        s=i+1
        sg=seg_for_off(i)
        if not sg or not (sg[4]&1): continue
        occ.append(i)
    # classify
    info=[]
    for i in occ:
        after=d[i+8:i+20]
        # anchor usually hash starts after 48 b9, i.e. i-2
        # find lea patterns anywhere nearby
        ctx=d[i-2:i+24].hex(' ')
        info.append((i, ctx))
    if len(occ)==0:
        print('NOHASH', n, nm, hex(hv))
    else:
        # check for standard / alt anchors
        good=False
        for i in occ:
            pre=d[i-2:i]
            nxt=d[i+8:i+16]
            if pre==b'\x48\xb9' and (nxt[:3] in (b'\x48\x8d\x15', b'\x48\x8d\x35', b'\x48\x8d\x0d', b'\x48\x8d\x05', b'\x4c\x8d')):
                good=True
        if not good:
            print('ODD', n, nm, [(hex(i), c[:50]) for i,c in info[:4]])
