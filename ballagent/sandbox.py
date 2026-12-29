"""Linux scientific Python runner: empty mount namespace + seccomp + rlimits.
Only JSON crosses the boundary. No host cwd, proc, home, credentials or sockets.
"""
from functools import lru_cache
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig
import tempfile

from .sql_tools import ResultBoundary, ToolError

PACKAGES=('numpy','numpy.libs','pandas','pytz','dateutil','six.py','scipy','scipy.libs','matplotlib','cycler','kiwisolver','contourpy','fontTools','PIL','pillow.libs','packaging','pyparsing')
LIBS='libc.so.6 libm.so.6 libz.so.1 libexpat.so.1 libffi.so.8 libseccomp.so.2 libgcc_s.so.1 libstdc++.so.6 libquadmath.so.0 libbz2.so.1.0 liblzma.so.5 libcrypto.so.3 libssl.so.3 libuuid.so.1 libpthread.so.0 libdl.so.2 librt.so.1 libutil.so.1 libatomic.so.1'.split()


def command():
    # Deliberately support a reviewed system-Python layout; never mount the venv or /usr wholesale.
    if platform.machine()!='x86_64' or sys.base_prefix!='/usr' or not Path('/usr/bin/bwrap').is_file() or not Path('/usr/bin/prlimit').is_file():
        raise ToolError('Python isolation requires x86_64 Linux, /usr system Python, bubblewrap and prlimit')
    if os.getenv('BASEBALL_PRODUCT_PYTHON','1')=='0':raise ToolError('Python execution disabled by operator')
    exe=Path(sys.executable).resolve();stdlib=Path(sysconfig.get_path('stdlib'));libs=Path('/usr/lib/x86_64-linux-gnu')
    if not (libs/'libseccomp.so.2').exists():raise ToolError('Python isolation requires libseccomp.so.2')
    args=['/usr/bin/prlimit','--cpu=8:8','--as=1073741824:1073741824','--fsize=600000:600000','--nofile=96:96','--core=0:0','--','/usr/bin/bwrap','--die-with-parent','--new-session','--unshare-all','--unshare-user','--disable-userns','--cap-drop','ALL','--clearenv','--setenv','HOME','/tmp','--setenv','OPENBLAS_NUM_THREADS','1','--setenv','OMP_NUM_THREADS','1','--size','16777216','--tmpfs','/tmp','--chdir','/tmp']
    def mount(path,dest):args.extend(['--ro-bind',str(path),str(dest)])
    mount('/dev/null','/dev/null');mount(exe,exe);mount(stdlib,stdlib);mount('/lib64/ld-linux-x86-64.so.2','/lib64/ld-linux-x86-64.so.2')
    for lib in LIBS:
        if (libs/lib).is_file():mount(libs/lib,Path('/lib/x86_64-linux-gnu')/lib)
    for name in PACKAGES:
        path=Path(sysconfig.get_path('platlib'))/name
        if path.exists():mount(path,Path('/packages')/name)
    mount(Path(__file__).with_name('sandbox_worker.py'),'/worker.py')
    return args+['--remount-ro','/','--',str(exe),'-ISB','/worker.py']


def raster(encoded):
    """Accept a bounded non-interlaced RGB(A) PNG, strip ancillary chunks.
    Never expose SVG, HTML, arbitrary file paths or an unbounded decompression."""
    import base64, struct, zlib
    try:
        raw=base64.b64decode(encoded,validate=True);sig=b'\x89PNG\r\n\x1a\n';assertion=ToolError('invalid or oversized PNG')
        if len(raw)>320000 or not raw.startswith(sig):raise assertion
        off=8;keep=bytearray(sig);pixels=bytearray();expected=0
        while off<len(raw):
            size,kind=struct.unpack('>I4s',raw[off:off+8]);chunk=raw[off+8:off+8+size];end=off+12+size
            if end>len(raw) or zlib.crc32(kind+chunk)!=int.from_bytes(raw[end-4:end],'big'):raise assertion
            if off==8 and kind!=b'IHDR':raise assertion
            if kind==b'IHDR':
                w,h,depth,color,c,f,i=struct.unpack('>IIBBBBB',chunk)
                if off!=8 or not (0<w<=2048 and 0<h<=2048 and w*h<=2_000_000 and depth==8 and color in (2,6) and c==f==i==0):raise assertion
                expected=h*(1+w*(3 if color==2 else 4))
            elif kind==b'IDAT':pixels.extend(chunk)
            elif kind==b'IEND':
                if size or end!=len(raw):raise assertion
                inflater=zlib.decompressobj()
                if len(inflater.decompress(bytes(pixels),expected+1))!=expected or not inflater.eof or inflater.unused_data:raise assertion
                return base64.b64encode(keep+raw[off:end]).decode('ascii')
            elif not kind[0]&32:raise assertion
            if kind in (b'IHDR',b'IDAT'):keep.extend(raw[off:end])
            off=end
        raise assertion
    except (TypeError,ValueError,struct.error,zlib.error):raise ToolError('invalid generated figure') from None


@lru_cache(maxsize=1)
def health():
    try:return {'state':'verified isolated interpreter','python':execute('import sys; result=sys.version.split()[0]',{},5)}
    except ToolError as exc:return {'state':str(exc)}


def execute(code,inputs,timeout):
    req=json.dumps({'code':code,'inputs':inputs},allow_nan=False).encode()
    if len(req)>2_500_000:raise ToolError('Python input limit')
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
        try:
            proc=subprocess.run(command(),input=req,stdout=out,stderr=err,env={},close_fds=True,cwd='/',timeout=min(12,timeout))
        except subprocess.TimeoutExpired:raise ToolError('Python execution timed out') from None
        except OSError:raise ToolError('Python sandbox launcher unavailable') from None
        if proc.returncode:
            err.seek(0);msg=err.read(300).decode(errors='replace')
            raise ToolError(('sandbox setup failed: '+msg.splitlines()[0][:130]) if msg.startswith('bwrap:') else f'isolated Python exited {proc.returncode}; no result')
        out.seek(0)
        try:response=json.loads(out.read(512100))
        except (ValueError,RecursionError):raise ToolError('Python returned invalid or oversized JSON; assign result, do not print') from None
        if response=={'boundary':'python_size'}:raise ResultBoundary('python_size')
        if response=={'boundary':'python'}:raise ResultBoundary('python')
        if not isinstance(response,dict) or 'result' not in response:raise ToolError(str(response.get('error','missing result'))[:180] if isinstance(response,dict) else 'missing result')
        return response['result']
