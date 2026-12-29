"""Bootstrap mounted alone inside the empty sandbox root. No fallback executor."""
import ctypes
import errno
import json
import os
import sys


def confine():
    # Default-deny an entire syscall ABI, including process creation, exec,
    # networking, namespace manipulation, ptrace and new kernel interfaces.
    c=ctypes.CDLL('libseccomp.so.2');p=ctypes.c_void_p;u=ctypes.c_uint32
    c.seccomp_init.argtypes=[u];c.seccomp_init.restype=p
    c.seccomp_rule_add.argtypes=[p,u,ctypes.c_int,ctypes.c_uint]
    c.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p]
    c.seccomp_load.argtypes=[p];c.seccomp_release.argtypes=[p]
    ctx=c.seccomp_init(0x50000 | errno.EPERM)
    if not ctx:raise RuntimeError('seccomp init failed')
    for name in '''read write readv writev close close_range fstat newfstatat stat lstat statx lseek pread64 getcwd chdir fchdir
open openat access faccessat faccessat2 getdents64 readlink readlinkat unlink unlinkat rename renameat renameat2
mkdir mkdirat rmdir ftruncate fchmod chmod fcntl flock dup dup2 dup3 fstatfs statfs fsync fdatasync
mmap mremap munmap mprotect madvise brk futex futex_waitv getpid gettid getuid geteuid getgid getegid
clock_gettime clock_nanosleep nanosleep gettimeofday time rt_sigaction rt_sigreturn rt_sigprocmask sigaltstack
getrandom uname sysinfo sched_getaffinity sched_yield getrusage getrlimit times exit exit_group'''.split():
        nr=c.seccomp_syscall_resolve_name(name.encode())
        if nr>=0 and c.seccomp_rule_add(ctx,0x7fff0000,nr,0):raise RuntimeError('seccomp rule failed')
    if c.seccomp_load(ctx):raise RuntimeError('seccomp load failed')
    c.seccomp_release(ctx)


def scatter_plot(figure):
    """Only identify marker geometry. No claim about the axes or population."""
    try:
        import numpy as np
        from matplotlib.collections import PathCollection
        axis,=figure.axes
        marks,=axis.collections
        if (not figure.get_visible() or not axis.get_visible() or axis.name!='rectilinear'
                or any(a.get_units() is not None for a in (axis.xaxis,axis.yaxis))
                or type(marks) is not PathCollection or not marks.get_visible()
                or marks.get_offset_transform() is not axis.transData or marks.get_clip_path() is not None
                or not marks.get_paths() or any(not len(p.vertices) for p in marks.get_paths())
                or not 2<=len(marks.get_offsets())<=65536
                or not len(marks.get_sizes()) or not np.all(marks.get_sizes()>0)
                or not len(marks.get_facecolors()) or not np.all(marks.get_facecolors()[:,3]>0)):
            return False
        points=axis.transData.transform(np.ma.filled(marks.get_offsets(),np.nan))
        x,y=points.T
        inside=np.isfinite(x)&np.isfinite(y)
        for box in (axis.bbox,figure.bbox):
            left,bottom,right,top=box.extents
            inside&=(x>=left)&(x<=right)&(y>=bottom)&(y<=top)
        return len(np.unique(points[inside].round(),axis=0))>=2
    except Exception:
        # An unsupported artist must not interrupt capture or change result data.
        return False


def main():
    confine()
    sys.path.append('/packages')
    req=json.load(sys.stdin)
    # Catch accidental dead references and unused bindings. This is execution
    # feedback, not taint tracking or a security boundary for arbitrary code.
    unread=set(req['inputs'])
    class Table(dict):
        def __init__(self,ref,values):
            super().__init__(values);self.ref=ref
        def __getitem__(self,key):
            if key=='rows':unread.discard(self.ref)
            return super().__getitem__(key)
        def get(self,key,default=None):
            return self[key] if key in self else default
    bound={ref:Table(ref,value) for ref,value in req['inputs'].items()}
    converting=False
    ns={'inputs':bound,**bound}  # t0 etc are the real tables, not preview copies
    try:
        import ast
        tree=ast.parse(req['code'],filename='<analysis>')
        if req['inputs'] and not any(isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load) and n.id in {'inputs',*req['inputs']} for n in ast.walk(tree)):
            raise ValueError('compute from the actual input tables, not transcribed previews')
        if 'matplotlib' in req['code']:
            # FontManager's warning timer is optional; sandbox threads stay denied.
            import threading
            os.environ.update(MPLBACKEND='Agg',MPLCONFIGDIR='/tmp/mpl')
            original=threading.Timer.start
            try:
                threading.Timer.start=lambda timer: None
                import matplotlib.font_manager
            finally:threading.Timer.start=original
        # A diagnostic print must not corrupt the JSON channel or disclose a
        # local intermediate. Still require a native result or a captured plot.
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):
            exec(compile(tree,'<analysis>','exec'),ns)
        if unread:
            raise ValueError('Unread inputs: '+', '.join(sorted(unread))+". Compute from each tN['rows'] rather than copying values. Remove unused inputs.")
        figure=None
        if 'matplotlib.figure' in sys.modules:
            from matplotlib.figure import Figure
            figure=next((ns[k] for k in ('figure','fig') if isinstance(ns.get(k),Figure)),None)
            if figure is None and (plt:=sys.modules.get('matplotlib.pyplot')) and plt.get_fignums():
                figure=plt.gcf()
        if 'result' not in ns and figure is None:
            raise ValueError('Missing result. End the script with result = your_dataframe_or_summary, not print().')
        converting=True
        value=ns.get('result',{'output':'figure'})
        if figure is not None:
            import base64, io
            from matplotlib.container import BarContainer
            image=io.BytesIO();figure.savefig(image,format='png',dpi=90)
            # Record the rendered artist family. This cannot attest labels,
            # values or population and grants no permission to export a plot.
            bars=any(patch.get_visible() and patch.get_alpha()!=0 and patch.get_width() and patch.get_height()
                     and patch.axes is axis and patch.get_window_extent().overlaps(axis.bbox)
                     for axis in figure.axes if axis.get_visible()
                     for marks in axis.containers if isinstance(marks,BarContainer)
                     for patch in marks.patches)
            value={'__figure_png__':base64.b64encode(image.getvalue()).decode('ascii'),'values':value,'__bars__':bars}
            if not bars and scatter_plot(figure):value['__scatter__']=True
        elif isinstance(value,dict) and '__figure_png__' in value:
            raise ValueError('Assign a Matplotlib figure for automatic capture.')
        def native(obj):
            if (pd:=sys.modules.get('pandas')) and isinstance(obj,(pd.DataFrame,pd.Series)):
                # orient=records drops a groupby index, and duplicate column
                # names silently lose measurements. Keep actual labels.
                frame=obj.to_frame(name=obj.name if obj.name is not None else 'value') if isinstance(obj,pd.Series) else obj
                index=frame.index
                if not (isinstance(index,pd.RangeIndex) and index.name is None and index.start==0 and index.step==1):
                    frame=frame.reset_index()
                fields=[str(key) for key in frame.columns]
                if len(set(fields))!=len(fields):
                    raise ValueError('Use distinct names for all result columns and index levels.')
                frame=frame.astype(object).where(frame.notna(),None)
                frame.columns=fields
                return frame.to_dict(orient='records')
            if hasattr(obj,'tolist'):return obj.tolist()
            if hasattr(obj,'isoformat'):return obj.isoformat()
            raise TypeError('Return JSON, scalars or a DataFrame, not '+type(obj).__name__)
        encoded=json.dumps({'result':value},default=native,allow_nan=False,separators=(',',':'))
        if len(encoded)>512000:encoded=json.dumps({'boundary':'python_size'})
    except Exception as exc:
        encoded=json.dumps({'boundary':'python'} if converting else {'error':type(exc).__name__+': '+str(exc)[:160]})
    sys.stdout.write(encoded)


if __name__=='__main__':main()
