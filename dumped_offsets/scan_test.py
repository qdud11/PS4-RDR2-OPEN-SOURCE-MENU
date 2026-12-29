import struct
d = open('eboot.bin', 'rb').read()
h = 0x275F255ED201B937
pat = struct.pack('<Q', h)
idx = []
s = 0
while True:
    i = d.find(pat, s)
    if i < 0:
        break
    idx.append(i)
    s = i + 1
print(len(idx), [hex(x) for x in idx[:20]])
for i in idx[:5]:
    print('at', hex(i), 'vaddr', hex(i - 0x4000), d[i - 32:i + 32].hex(' '))
off = 0x21b9140 + 0x4000
print('handler@', hex(off), d[off:off + 64].hex(' '))
