"""Windows CurrentUser DPAPI credential, separate from profile JSON."""
import ctypes, os
from ctypes import wintypes
from pathlib import Path

class BLOB(ctypes.Structure):
    _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]

def _crypt(data,protect):
    if os.name!='nt': raise ValueError('Persistent key storage requires Windows DPAPI.')
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.LocalFree.argtypes=[ctypes.c_void_p]; kernel.LocalFree.restype=ctypes.c_void_p
    a=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    inp=BLOB(len(data),a); out=BLOB()
    fn=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    fn.argtypes=[ctypes.POINTER(BLOB),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(BLOB)]
    fn.restype=wintypes.BOOL
    if not fn(ctypes.byref(inp),None,None,None,None,1,ctypes.byref(out)):
        raise ValueError('Windows key encryption failed.')
    try: return ctypes.string_at(out.pbData,out.cbData)
    finally: kernel.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))

def load_key(path):
    if os.name!='nt' or not path.exists(): return ''
    return _crypt(path.read_bytes(),False).decode('utf8')

def remember_key(path,key):
    encrypted=_crypt(key.encode('utf8'),True)
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(encrypted); os.replace(tmp,path)

def forget_key(path):
    path.unlink(missing_ok=True)
