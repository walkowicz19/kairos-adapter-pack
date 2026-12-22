"""Host resource inventory, without downloading models or installing software."""
import os
import platform
import shutil
import subprocess

def doctor():
    ram=None
    try:ram=os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGE_SIZE")
    except (ValueError,AttributeError,OSError):
        if platform.system()=="Windows":
            try:
                import ctypes
                class Status(ctypes.Structure):
                    _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong)]+[(k,ctypes.c_ulonglong) for k in ("total","available","page_total","page_available","virtual_total","virtual_available","extended")]
                state=Status();state.length=ctypes.sizeof(state)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):ram=state.total
            except (AttributeError,OSError):pass
    gpus=[]
    smi=shutil.which("nvidia-smi")
    if smi:
        try:
            r=subprocess.run([smi,"--query-gpu=name,memory.total,memory.free","--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=5,check=True)
            for line in r.stdout.splitlines():
                n,total,free=[x.strip() for x in line.rsplit(",",2)]
                gpus.append({"name":n,"total_mib":int(total),"free_mib":int(free)})
        except (OSError,ValueError,subprocess.SubprocessError):pass
    return {"os":platform.system(),"machine":platform.machine(),"cpu_logical":os.cpu_count(),"ram_bytes":ram,"nvidia_gpus":gpus,"executables":{n:bool(shutil.which(n)) for n in ["llama-server","ollama","pi","docker","opencode","codex","claude","aider"]},"note":"Discovery only. No inference or compatibility certification."}
