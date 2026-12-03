# Test: mmap ordinary memory, register it with CUDA before touching it (PORTABLE|DEVICEMAP),
# then check it really behaves as pinned (fast copies to the GPU).
import ctypes, mmap, time, sys
cu = ctypes.CDLL("/usr/lib/wsl/lib/libcuda.so.1")
def chk(r, w):
    if r: raise RuntimeError(f"{w}: CUDA error {r}")
chk(cu.cuInit(0), "init"); dev = ctypes.c_int(); chk(cu.cuDeviceGet(ctypes.byref(dev), 0), "dev")
ctx = ctypes.c_void_p(); chk(cu.cuCtxCreate_v2(ctypes.byref(ctx), 0, dev), "ctx")
libc = ctypes.CDLL("libc.so.6"); libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
GB = 2**30
def region(n):
    return libc.mmap(None, n, mmap.PROT_READ | mmap.PROT_WRITE, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, -1, 0)
def register(p, n, flags=3):  # 1=PORTABLE, 2=DEVICEMAP
    return cu.cuMemHostRegister_v2(ctypes.c_void_p(p), ctypes.c_size_t(n), flags)
def bw(p, n=256*2**20):
    d = ctypes.c_uint64(); chk(cu.cuMemAlloc_v2(ctypes.byref(d), ctypes.c_size_t(n)), "alloc")
    cu.cuCtxSynchronize(); t = time.time()
    for _ in range(8): chk(cu.cuMemcpyHtoD_v2(d, ctypes.c_void_p(p), ctypes.c_size_t(n)), "copy")
    cu.cuCtxSynchronize(); r = 8*n/(time.time()-t)/1e9; cu.cuMemFree_v2(d); return r
# baseline: ordinary (pageable) memory copy speed
p = region(256*2**20); ctypes.memset(p, 1, 256*2**20); print(f"pageable copy speed: {bw(p):.1f} GB/s", flush=True)
print("single registrations (untouched mmap, PORTABLE|DEVICEMAP):")
for gb in (1, 4, 8, 16):
    p = region(gb*GB); r = register(p, gb*GB)
    print(f"  {gb:>2} GB -> {'ok' if r == 0 else 'fail (err %d)' % r}", flush=True)
    if r == 0:
        ctypes.memset(p, 1, 256*2**20); print(f"        copy speed from it: {bw(p):.1f} GB/s", flush=True)
        cu.cuMemHostUnregister(ctypes.c_void_p(p))
    libc.munmap(ctypes.c_void_p(p), ctypes.c_size_t(gb*GB))
target = int(sys.argv[1]) if len(sys.argv) > 1 else 20
held = []; tot = 0
while tot < target:
    p = region(GB); r = register(p, GB)
    if r: print(f"cumulative 1 GB registrations stopped at {tot} GB (err {r})"); break
    held.append(p); tot += 1
else: print(f"cumulative: {tot} GB registered and held at once")
for p in held: cu.cuMemHostUnregister(ctypes.c_void_p(p))
