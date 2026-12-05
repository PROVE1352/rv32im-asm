"""검증 1: 포맷별 무작위 대조 (rvasm vs llvm-mc). seed 고정.

포맷마다 1000개 이상. 경계값은 따로 넣는다.
B/J 는 llvm-mc 에 숫자 오프셋을 주고, rvasm 에는 그 거리에 라벨을 둔다(PDF 문법이 라벨이라서).
"""

import random

import pytest

from verify_common import ABI, BASE, llvm_mc, llvm_mc_rejects, rvasm, word_at, asm_ok

SEED = 20261119
N = 1000

R_OPS = ['add', 'sub', 'sll', 'slt', 'sltu', 'xor', 'srl', 'sra', 'or', 'and',
         'mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu']
I_ARITH = ['addi', 'slti', 'sltiu', 'xori', 'ori', 'andi']
SHIFTS = ['slli', 'srli', 'srai']
LOADS = ['lb', 'lh', 'lw', 'lbu', 'lhu']
STORES = ['sb', 'sh', 'sw']
BRANCH = ['beq', 'bne', 'blt', 'bge', 'bltu', 'bgeu']
CSR_R = ['csrrw', 'csrrs', 'csrrc']
CSR_I = ['csrrwi', 'csrrsi', 'csrrci']
CSR_NAMES = {'mstatus': 0x300, 'mie': 0x304, 'mtvec': 0x305, 'mscratch': 0x340, 'mepc': 0x341,
             'mcause': 0x342, 'mtval': 0x343, 'mip': 0x344, 'mhartid': 0xF14}
FIXED = ['ecall', 'ebreak', 'fence', 'mret', 'wfi']

COUNTS = {}


def rng():
    return random.Random(SEED)


def reg(rnd, n=None):
    n = rnd.randrange(32) if n is None else n
    c = rnd.randrange(3)
    if c == 0:
        return 'x%d' % n
    if n == 8 and c == 2:
        return 'fp'
    return ABI[n]


def spell(rnd, v):
    """rvasm 쪽 숫자 표기를 섞는다 (10진, 16진, 음수 16진, 2진)."""
    c = rnd.randrange(4)
    if c == 0 or v == 0:
        return str(v)
    if c == 1:
        return ('-0x%x' % -v) if v < 0 else ('0x%X' % v)
    if c == 2 and v >= 0:
        return '0b' + bin(v)[2:]
    return str(v)


def compare(pairs, tag):
    """pairs = [(rvasm 소스 한 줄, llvm-mc 소스 한 줄)]. 한 줄씩 어셈블해 비교."""
    exp = llvm_mc([b for _, b in pairs])
    bad = []
    for (a, b), e in zip(pairs, exp):
        r = rvasm.assemble(a + '\n', 'v.s')
        if not r.ok:
            bad.append((a, '%08X' % e, 'ERROR ' + '; '.join(r.errors)))
            continue
        got = word_at(r, BASE)
        if got != e or len(r.bin) != 4:
            bad.append((a, '%08X' % e, '%08X (len %d)' % (got, len(r.bin))))
    COUNTS[tag] = len(pairs)
    assert not bad, bad[:20]


def gen_R(rnd):
    out = []
    for op in R_OPS:                        # 모든 명령 x 모든 레지스터 번호 한 번씩
        for n in range(32):
            rd, rs1, rs2 = n, (n * 7 + 3) % 32, (n * 13 + 5) % 32
            out.append((rd, rs1, rs2, op))
    while len(out) < N + 600:
        out.append((rnd.randrange(32), rnd.randrange(32), rnd.randrange(32), rnd.choice(R_OPS)))
    pairs = []
    for rd, rs1, rs2, op in out:
        a = '%s %s, %s, %s' % (op, reg(rnd, rd), reg(rnd, rs1), reg(rnd, rs2))
        b = '%s x%d, x%d, x%d' % (op, rd, rs1, rs2)
        pairs.append((a, b))
    return pairs


def test_R_random():
    compare(gen_R(rng()), 'R')


def gen_I(rnd):
    pairs = []
    edges = [-2048, -2047, -1, 0, 1, 2046, 2047]
    for op in I_ARITH:
        for v in edges:
            pairs.append(('%s t0, a1, %s' % (op, spell(rnd, v)), '%s x5, x11, %d' % (op, v)))
    for op in SHIFTS:
        for v in (0, 1, 15, 30, 31):
            pairs.append(('%s s1, t6, %s' % (op, spell(rnd, v)), '%s x9, x31, %d' % (op, v)))
    for op in LOADS:
        for v in edges:
            pairs.append(('%s a0, %s(sp)' % (op, spell(rnd, v)), '%s x10, %d(x2)' % (op, v)))
    for v in edges:
        pairs.append(('jalr ra, %s(t1)' % spell(rnd, v), 'jalr x1, %d(x6)' % v))
    while len(pairs) < N + 400:
        rd, rs1 = rnd.randrange(32), rnd.randrange(32)
        k = rnd.randrange(4)
        if k == 0:
            op, v = rnd.choice(I_ARITH), rnd.randint(-2048, 2047)
            pairs.append(('%s %s, %s, %s' % (op, reg(rnd, rd), reg(rnd, rs1), spell(rnd, v)),
                          '%s x%d, x%d, %d' % (op, rd, rs1, v)))
        elif k == 1:
            op, v = rnd.choice(SHIFTS), rnd.randint(0, 31)
            pairs.append(('%s %s, %s, %s' % (op, reg(rnd, rd), reg(rnd, rs1), spell(rnd, v)),
                          '%s x%d, x%d, %d' % (op, rd, rs1, v)))
        elif k == 2:
            op, v = rnd.choice(LOADS), rnd.randint(-2048, 2047)
            pairs.append(('%s %s, %s(%s)' % (op, reg(rnd, rd), spell(rnd, v), reg(rnd, rs1)),
                          '%s x%d, %d(x%d)' % (op, rd, v, rs1)))
        else:
            v = rnd.randint(-2048, 2047)
            pairs.append(('jalr %s, %s(%s)' % (reg(rnd, rd), spell(rnd, v), reg(rnd, rs1)),
                          'jalr x%d, %d(x%d)' % (rd, v, rs1)))
    return pairs


def test_I_random():
    compare(gen_I(rng()), 'I')


def gen_S(rnd):
    pairs = []
    for op in STORES:
        for v in (-2048, -2047, -1, 0, 1, 31, 32, 2047):
            pairs.append(('%s t0, %s(sp)' % (op, spell(rnd, v)), '%s x5, %d(x2)' % (op, v)))
    while len(pairs) < N + 100:
        op, rs2, rs1, v = rnd.choice(STORES), rnd.randrange(32), rnd.randrange(32), rnd.randint(-2048, 2047)
        pairs.append(('%s %s, %s(%s)' % (op, reg(rnd, rs2), spell(rnd, v), reg(rnd, rs1)),
                      '%s x%d, %d(x%d)' % (op, rs2, v, rs1)))
    return pairs


def test_S_random():
    compare(gen_S(rng()), 'S')


def gen_U(rnd):
    pairs = []
    for op in ('lui', 'auipc'):
        for v in (0, 1, 0x7FFFF, 0x80000, 0xFFFFE, 0xFFFFF):
            pairs.append(('%s a5, %s' % (op, spell(rnd, v)), '%s x15, %d' % (op, v)))
    while len(pairs) < N + 50:
        op, rd, v = rnd.choice(('lui', 'auipc')), rnd.randrange(32), rnd.randint(0, 0xFFFFF)
        pairs.append(('%s %s, %s' % (op, reg(rnd, rd), spell(rnd, v)), '%s x%d, %d' % (op, rd, v)))
    return pairs


def test_U_random():
    compare(gen_U(rng()), 'U')


def gen_CSR(rnd):
    pairs = []
    for op in CSR_R + CSR_I:
        for name, num in CSR_NAMES.items():
            src = 'a3' if op in CSR_R else '17'
            exp = 'x13' if op in CSR_R else '17'
            pairs.append(('%s t2, %s, %s' % (op, name, src), '%s x7, %d, %s' % (op, num, exp)))
        for num in (0, 0x7FF, 0x800, 0xFFF):
            src = 'a3' if op in CSR_R else '31'
            exp = 'x13' if op in CSR_R else '31'
            pairs.append(('%s t2, 0x%X, %s' % (op, num, src), '%s x7, %d, %s' % (op, num, exp)))
        if op in CSR_I:
            pairs.append(('%s t2, mie, 0' % op, '%s x7, 772, 0' % op))
    while len(pairs) < N + 100:
        op, rd = rnd.choice(CSR_R + CSR_I), rnd.randrange(32)
        if rnd.random() < 0.3:
            name = rnd.choice(list(CSR_NAMES))
            csr_a, csr_b = name, str(CSR_NAMES[name])
        else:
            num = rnd.randint(0, 0xFFF)
            csr_a, csr_b = spell(rnd, num), str(num)
        if op in CSR_R:
            s = rnd.randrange(32)
            a3, b3 = reg(rnd, s), 'x%d' % s
        else:
            u = rnd.randint(0, 31)
            a3, b3 = spell(rnd, u), str(u)
        pairs.append(('%s %s, %s, %s' % (op, reg(rnd, rd), csr_a, a3), '%s x%d, %s, %s' % (op, rd, csr_b, b3)))
    return pairs


def test_CSR_random():
    compare(gen_CSR(rng()), 'CSR')


def test_fixed_system():
    compare([(m, m) for m in FIXED], 'SYS')


# ---------------------------------------------------------------- B / J

def branch_src(op, rs1, rs2, off):
    """op rs1, rs2, L 에서 L 이 off 만큼 떨어지게 만든 소스와 분기 명령 주소. rs2='' 이면 jal rd, L."""
    regs = rs1 if not rs2 else '%s, %s' % (rs1, rs2)
    if 0 < off < 4:                          # 라벨로는 못 만드는 거리: 숫자 오프셋(rvasm 도 오프셋으로 받음)
        return '%s %s, %d\n' % (op, regs, off), BASE
    if off > 0:
        return '%s %s, L\n .space %d\nL:\n nop\n' % (op, regs, off - 4), BASE
    if off == 0:
        return 'L: %s %s, L\n' % (op, regs), BASE
    return 'L:\n .space %d\n %s %s, L\n' % (-off, op, regs), BASE - off


def test_B_random():
    rnd = rng()
    cases = []
    for op in BRANCH:
        for off in (-4096, -4094, -2048, -4, -2, 0, 2, 4, 8, 2046, 2048, 4092, 4094):
            cases.append((op, 10, 11, off))
    while len(cases) < N + 100:
        cases.append((rnd.choice(BRANCH), rnd.randrange(32), rnd.randrange(32),
                      2 * rnd.randint(-2048, 2047)))
    exp = llvm_mc(['%s x%d, x%d, %d' % (op, a, b, off) for op, a, b, off in cases])
    bad = []
    for (op, a, b, off), e in zip(cases, exp):
        src, pc = branch_src(op, reg(rnd, a), reg(rnd, b), off)
        r = rvasm.assemble(src, 'v.s')
        got = word_at(r, pc) if r.ok else None
        if got != e:
            bad.append(('%s x%d,x%d,%+d' % (op, a, b, off), '%08X' % e, r.errors or '%08X' % got))
    COUNTS['B'] = len(cases)
    assert not bad, bad[:20]


def jal_batch(offsets, regs, forward):
    """jal 여러 개를 한 소스에 넣고 라벨을 원하는 거리에 둔다."""
    n = len(offsets)
    lines = []
    if forward:
        block = BASE
        targets = [(block + 4 * i + d, i) for i, d in enumerate(offsets)]
        lines += ['jal %s, L%d' % (regs[i], i) for i in range(n)]
        pc = block + 4 * n
    else:
        span = 1048576 + 8
        block = BASE + span
        targets = [(block + 4 * i + d, i) for i, d in enumerate(offsets)]
        pc = BASE
    tl = []
    for t, i in sorted(targets):
        assert t >= pc
        if t > pc:
            tl.append(' .space %d' % (t - pc))
            pc = t
        tl.append('L%d:' % i)
    if forward:
        lines += tl + [' nop']
    else:
        tl.append(' .space %d' % (block - pc))
        lines = tl + ['jal %s, L%d' % (regs[i], i) for i in range(n)]
    return '\n'.join(lines) + '\n', block


def test_J_random():
    rnd = rng()
    total = 0
    bad = []
    for forward in (True, False):
        n = 600
        if forward:
            offs = [2 * rnd.randint(2 * (n - i), 524287) for i in range(n)]
            offs[-1], offs[-2], offs[-3] = 1048574, 1048572, 12
        else:
            offs = [2 * rnd.randint(-524288, -2 * i) for i in range(n)]
            offs[0], offs[1], offs[2] = 0, -1048576, -1048574
            offs[3] = -1048576 + 0
        rds = [rnd.randrange(32) for _ in range(n)]
        src, block = jal_batch(offs, [reg(rnd, x) for x in rds], forward)
        r = asm_ok(src)
        exp = llvm_mc(['jal x%d, %d' % (rd, d) for rd, d in zip(rds, offs)])
        for i, e in enumerate(exp):
            got = word_at(r, block + 4 * i)
            if got != e:
                bad.append(('jal x%d, %+d' % (rds[i], offs[i]), '%08X' % e, '%08X' % got))
        total += n
    # 작은 거리(같은 블록 안)와 경계는 한 개씩
    for d in (-8, -4, -2, 2, 4, 8, 2048, 4096):
        src, pc = branch_src('jal', 'ra', '', d)
        r = asm_ok(src)
        e = llvm_mc(['jal x1, %d' % d])[0]
        if word_at(r, pc) != e:
            bad.append(('jal ra, %+d' % d, '%08X' % e, '%08X' % word_at(r, pc)))
        total += 1
    COUNTS['J'] = total
    assert not bad, bad[:20]


# ---------------------------------------------------------------- 범위 밖 (오류가 나야 함)

OUT_OF_RANGE = [
    'addi t0, t0, 2048', 'addi t0, t0, -2049', 'andi t0, t0, 0xFFF', 'ori t0, t0, 4095',
    'xori a0, a0, 0x800', 'sltiu a0, a0, 2048', 'slti a0, a0, -2049',
    'slli t0, t0, 32', 'srli t0, t0, 32', 'srai t0, t0, 32', 'slli t0, t0, -1',
    'lw t0, 4096(sp)', 'lw t0, 2048(sp)', 'lb t0, -2049(sp)', 'sw t0, 2048(sp)', 'sb t0, -2049(sp)',
    'jalr ra, 2048(t0)',
    'lui t0, 0x100000', 'lui t0, -1', 'auipc t0, 0x100000', 'auipc t0, -1',
    'csrrw t0, 0x1000, t1', 'csrrs t0, -1, t1', 'csrrwi t0, mstatus, 32', 'csrrsi t0, mstatus, -1',
]


@pytest.mark.parametrize('line', OUT_OF_RANGE)
def test_out_of_range_rejected(line):
    r = rvasm.assemble(line + '\n', 'v.s')
    assert not r.ok and r.bin is None, (line, '%08X' % word_at(r, BASE) if r.bin else None)


@pytest.mark.parametrize('op,off', [('beq', 4096), ('beq', -4098), ('bne', 3), ('blt', -3), ('bge', 4095),
                                    ('jal', 1048576), ('jal', -1048578), ('jal', 1), ('jal', -1)])
def test_branch_jump_out_of_range_rejected(op, off):
    if op == 'jal':
        src, _ = branch_src('jal', 'ra', '', off)
    else:
        src, _ = branch_src(op, 'a0', 'a1', off)
    ins = ('%s a0, a1, L' % op) if op != 'jal' else 'jal ra, L'
    if off % 2 and off > 0:                  # 홀수 거리: 라벨을 홀수 주소에 둔다
        if off >= 5:
            src = '%s\n .space %d\nL: nop\n' % (ins, off - 4)
        else:                                # 앞으로 1, 3 은 라벨로 못 만든다 -> 숫자 오프셋
            src = ins.replace('L', str(off)) + '\n'
    elif off % 2:
        k = -off
        src = ' .space %d\nL:\n .space %d\n%s\n' % (8 - k, k, ins)
    r = rvasm.assemble(src, 'v.s')
    assert not r.ok and r.bin is None, (op, off, src[:80])
    assert llvm_mc_rejects('%s %s, %d' % (op, 'a0, a1' if op != 'jal' else 'ra', off))


def test_report_counts(capsys):
    # 앞 테스트가 같은 프로세스에서 돌았을 때 개수를 찍는다
    with capsys.disabled():
        print('\n[verify_random_llvm] counts:', COUNTS, 'total', sum(COUNTS.values()))
