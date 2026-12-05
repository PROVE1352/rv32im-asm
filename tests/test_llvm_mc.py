"""llvm-mc 와 실제 명령 56개의 인코딩을 비교한다. 가상 명령은 GNU 쪽 확장이 달라서 뺀다.

llvm-mc 는 PATH 와 /opt/homebrew/opt/llvm/bin 에서 찾고, 둘 다 없을 때만 skip 한다.
llvm-mc 가 있는데 실행이 실패하거나 출력 줄 수가 안 맞으면 skip 이 아니라 실패다.
"""

import os
import re
import shutil
import subprocess

import pytest

import rvasm
from helpers import asm, BASE


def find_llvm_mc():
    p = shutil.which('llvm-mc')
    if p:
        return p
    p = '/opt/homebrew/opt/llvm/bin/llvm-mc'
    return p if os.access(p, os.X_OK) else None


LLVM_MC = find_llvm_mc()
pytestmark = pytest.mark.skipif(LLVM_MC is None, reason='llvm-mc 가 설치되어 있지 않다')


def llvm_encode(lines):
    proc = subprocess.run([LLVM_MC, '--triple=riscv32', '-mattr=+m,+zicsr', '-show-encoding'],
                          input='\n'.join(lines) + '\n', capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    encs = re.findall(r'encoding: \[([^\]]*)\]', proc.stdout)
    assert len(encs) == len(lines), proc.stdout
    out = []
    for e in encs:
        bs = bytes(int(x, 16) for x in e.split(','))
        assert len(bs) == 4, e
        out.append(int.from_bytes(bs, 'little'))
    return out


R_OPS = ['add', 'sub', 'sll', 'slt', 'sltu', 'xor', 'srl', 'sra', 'or', 'and',
         'mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu']
I_OPS = ['addi', 'slti', 'sltiu', 'xori', 'ori', 'andi']
SHIFTS = ['slli', 'srli', 'srai']
LOADS = ['lb', 'lh', 'lw', 'lbu', 'lhu']
STORES = ['sb', 'sh', 'sw']
BRANCHES = ['beq', 'bne', 'blt', 'bge', 'bltu', 'bgeu']
CSR_R = ['csrrw', 'csrrs', 'csrrc']
CSR_I = ['csrrwi', 'csrrsi', 'csrrci']
CSR_NAMES = ['mstatus', 'mie', 'mtvec', 'mscratch', 'mepc', 'mcause', 'mtval', 'mip',
             'mhartid']
REG3 = [('t0', 'a0', 'a1'), ('x31', 'x1', 'x30'), ('zero', 'sp', 's11'), ('a7', 't6', 'gp')]
IMM12 = [-2048, -2047, -1, 0, 1, 0x555, 2046, 2047]
B_OFFS = [-4096, -4094, -2048, -2, 0, 2, 8, 2048, 4092, 4094]
J_OFFS = [-1048576, -1048574, -4096, -2, 0, 2, 2048, 4096, 1048572, 1048574]


def cases():
    """(내 어셈블러 소스, llvm-mc 소스, 명령 이름) 목록."""
    c = []
    for m in R_OPS:
        for rd, rs1, rs2 in REG3:
            s = '%s %s, %s, %s' % (m, rd, rs1, rs2)
            c.append((s, s, m))
    for m in I_OPS:
        for imm in IMM12:
            s = '%s t0, a1, %d' % (m, imm)
            c.append((s, s, m))
        c.append(('%s x31, x0, 5' % m, '%s x31, x0, 5' % m, m))
    for m in SHIFTS:
        for sh in (0, 1, 15, 31):
            s = '%s s1, t2, %d' % (m, sh)
            c.append((s, s, m))
    for m in LOADS + ['jalr']:
        for imm in (-2048, -1, 0, 4, 2047):
            s = '%s ra, %d(t0)' % (m, imm)
            c.append((s, s, m))
        c.append(('%s x31, 0(x31)' % m, '%s x31, 0(x31)' % m, m))
    for m in STORES:
        for imm in (-2048, -33, -1, 0, 31, 32, 2047):
            s = '%s a5, %d(sp)' % (m, imm)
            c.append((s, s, m))
    for m in BRANCHES:
        for off in B_OFFS:
            s = '%s a0, a1, %d' % (m, off)
            c.append((s, s, m))
        c.append(('%s x31, x0, -4' % m, '%s x31, x0, -4' % m, m))
    for m in ('lui', 'auipc'):
        for imm in (0, 1, 0x800, 0x80000, 0xFF200, 0xFFFFF):
            s = '%s t3, %d' % (m, imm)
            c.append((s, s, m))
    for off in J_OFFS:
        for rd in ('ra', 'x0', 't1'):
            s = 'jal %s, %d' % (rd, off)
            c.append((s, s, 'jal'))
    for m in ('ecall', 'ebreak', 'mret', 'wfi'):
        c.append((m, m, m))
    c.append(('fence', 'fence iorw, iorw', 'fence'))
    for m in CSR_R:
        for name in CSR_NAMES:
            s = '%s t0, %s, a1' % (m, name)
            c.append((s, s, m))
        for num in (0, 0x7FF, 0x800, 0xFFF):
            s = '%s x0, %d, x31' % (m, num)
            c.append((s, s, m))
    for m in CSR_I:
        for name in CSR_NAMES:
            for u in (0, 8, 31):
                s = '%s t0, %s, %d' % (m, name, u)
                c.append((s, s, m))
    return c


CASES = cases()


def test_case_set_is_exactly_56_real_instructions():
    names = {m for _, _, m in CASES}
    assert len(names) == 56
    assert names == set(rvasm.REAL_INSTRUCTIONS)
    assert len(rvasm.REAL_INSTRUCTIONS) == 56


def test_real_instructions_match_llvm_mc():
    ref = llvm_encode([b for _, b, _ in CASES])
    r = asm('\n'.join(a for a, _, _ in CASES))
    mine = r.words(BASE, len(CASES))
    bad = ['%-28s mine=%08X llvm=%08X' % (a, x, y)
           for (a, _, _), x, y in zip(CASES, mine, ref) if x != y]
    assert bad == []


@pytest.mark.parametrize('m', BRANCHES)
@pytest.mark.parametrize('off', [-4096, -2048, -4, 4, 8, 2048, 4094])
def test_branch_label_matches_llvm_numeric(m, off):
    # llvm 쪽은 숫자 오프셋, 내 쪽은 같은 거리의 라벨
    if off > 0:
        src = '%s a0, a1, L\n.space %d\nL: nop' % (m, off - 4)
        at = BASE
    else:
        src = 'L: nop\n.space %d\n%s a0, a1, L' % (-off - 4, m)
        at = BASE - off
    r = asm(src)
    assert r.word_at(at) == llvm_encode(['%s a0, a1, %d' % (m, off)])[0]


@pytest.mark.parametrize('off', [-1048576, -4096, -4, 4, 2048, 1048572])
def test_jal_label_matches_llvm_numeric(off):
    if off > 0:
        src = 'jal ra, L\n.space %d\nL: nop' % (off - 4)
        at = BASE
    else:
        src = 'L: nop\n.space %d\njal ra, L' % (-off - 4)
        at = BASE - off
    r = asm(src)
    assert r.word_at(at) == llvm_encode(['jal ra, %d' % off])[0]
