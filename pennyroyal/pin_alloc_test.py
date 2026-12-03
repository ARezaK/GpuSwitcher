# How much host RAM can CUDA pin (cuMemHostAlloc)? Single allocations, then a running total in 256 MB pieces.
# Run in WSL, then compare with native Windows. WSL2 measured ~0.5-0.75 GB total; Windows ~16 GB single.
import ctypes, sys
cu = ctypes.CDLL("/usr/lib/wsl/lib/libcuda.so.1")
def chk(r, what):
    if r: raise RuntimeError(f"{what} -> CUDA error {r}")
chk(cu.cuInit(0), "cuInit")
dev = ctypes.c_int(); chk(cu.cuDeviceGet(ctypes.byref(dev), 0), "cuDeviceGet")
ctx = ctypes.c_void_p(); chk(cu.cuCtxCreate_v2(ctypes.byref(ctx), 0, dev), "cuCtxCreate")
def alloc(nbytes, flags=0):
    p = ctypes.c_void_p(); r = cu.cuMemHostAlloc(ctypes.byref(p), ctypes.c_size_t(nbytes), flags); return r, p
GB = 2**30
print("single allocations:")
for gb in (0.5, 1, 2, 4, 8, 16):
    r, p = alloc(int(gb*GB)); print(f"  {gb:>4} GB -> {'ok' if r == 0 else 'fail (err %d)' % r}", flush=True)
    if r == 0: cu.cuMemFreeHost(p)
keep = []
while True:
    r, p = alloc(256*2**20)
    if r: break
    keep.append(p)
    if len(keep) >= 160: break   # stop at 40 GB
print(f"total in 256 MB chunks: {len(keep)*0.25:.2f} GB (stopped with err {r})")
for p in keep: cu.cuMemFreeHost(p)
