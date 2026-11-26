import struct, pathlib, zstandard
dctx = zstandard.ZstdDecompressor()
for path in sorted(pathlib.Path('kaggle/out/data').glob('*.binpack')):
    f = open(path,'rb'); total = 0; chunks = 0
    while True:
        h = f.read(8)
        if len(h) < 8: break
        size = struct.unpack('<I', h[4:])[0]
        comp = f.read(size)
        raw = dctx.stream_reader(__import__('io').BytesIO(comp)).read()
        total += len(raw); chunks += 1
    print(path.name, 'chunks', chunks, 'raw', total, 'entries', total/32.0)