"""독립 검증용 공용 함수 (verify_*.py 전용).

기대값은 llvm-mc 출력이나 PDF 에 적힌 값에서만 얻는다. tests/helpers.py 의 인코더는 쓰지 않는다.
"""

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import rvasm  # noqa: E402

LLVM = '/opt/homebrew/opt/llvm/bin'
LLVM_MC = os.path.join(LLVM, 'llvm-mc')
OBJCOPY = os.path.join(LLVM, 'llvm-objcopy')
OBJDUMP = os.path.join(LLVM, 'llvm-objdump')
BASE = 0x00010000
RVASM = str(ROOT / 'rvasm.py')

ABI = ['zero', 'ra', 'sp', 'gp', 'tp', 't0', 't1', 't2', 's0', 's1',
       'a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7',
       's2', 's3', 's4', 's5', 's6', 's7', 's8', 's9', 's10', 's11',
       't3', 't4', 't5', 't6']

ENC_RE = re.compile(r'encoding: \[(0x[0-9a-f]{2}),(0x[0-9a-f]{2}),(0x[0-9a-f]{2}),(0x[0-9a-f]{2})\]')


def llvm_mc(lines):
    """llvm-mc 로 여러 줄을 한 번에 인코딩. 줄 수와 encoding 수가 같아야 한다."""
    src = '\n'.join(lines) + '\n'
    p = subprocess.run([LLVM_MC, '--triple=riscv32', '-mattr=+m,+zicsr', '-show-encoding'],
                       input=src, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[:2000]
    encs = []
    for ln in p.stdout.splitlines():
        m = ENC_RE.search(ln)
        if m:
            encs.append(int.from_bytes(bytes(int(x, 16) for x in m.groups()), 'little'))
    assert len(encs) == len(lines), (len(encs), len(lines))
    return encs


def llvm_mc_rejects(line):
    p = subprocess.run([LLVM_MC, '--triple=riscv32', '-mattr=+m,+zicsr', '-show-encoding'],
                       input=line + '\n', capture_output=True, text=True)
    return p.returncode != 0


def asm_ok(src):
    r = rvasm.assemble(src, 'v.s')
    assert r.ok, r.errors
    return r


def word_at(r, addr):
    off = addr - BASE
    return int.from_bytes(r.bin[off:off + 4], 'little')


def run_cli(path):
    return subprocess.run([sys.executable, RVASM, str(path)], capture_output=True, text=True)


def parse_lst(lst):
    """.lst 를 (행 목록, 심볼 dict) 로. 행 = (addr, bytes, src). 심볼 = name -> (value, flag, glob)."""
    rows, syms = [], {}
    in_sym = False
    for ln in lst.splitlines():
        if ln.strip() == 'SYMBOLS':
            in_sym = True
            continue
        if in_sym:
            parts = ln.split()
            if len(parts) >= 3:
                syms[parts[0]] = (int(parts[1], 16), parts[2], len(parts) > 3 and parts[3] == 'G')
            continue
        m = re.match(r'^([0-9A-F]{8})  ([0-9A-F]*)\s*(.*)$', ln)
        if m:
            code = m.group(2)
            n = len(code) // 2
            b = int(code, 16).to_bytes(n, 'little') if n else b''
            rows.append((int(m.group(1), 16), b, m.group(3)))
    return rows, syms
