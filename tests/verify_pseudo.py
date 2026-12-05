"""검증 4: 가상 명령. 기대값 = PDF 11쪽 오른쪽 열(치환)과 12쪽 규칙을 llvm-mc 로 인코딩한 값."""

import random

import pytest

from verify_common import BASE, asm_ok, llvm_mc, rvasm, word_at

COUNTS = {}


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def li_expected(rd, v):
    """PDF 12쪽 + 결정: 부호 있는 32비트로 바꾼 뒤 12비트면 addi 1개, 아니면 항상 lui+addi."""
    sv = s32(v)
    if -2048 <= sv <= 2047:
        return ['addi %s, x0, %d' % (rd, sv)]
    hi = (sv + 0x800) >> 12
    lo = sv - (hi << 12)
    assert -2048 <= lo <= 2047
    return ['lui %s, %d' % (rd, hi & 0xFFFFF), 'addi %s, %s, %d' % (rd, rd, lo)]


def semantic(words):
    """lui/addi 를 직접 실행해 레지스터 값을 구한다."""
    val = 0
    for w in words:
        op = w & 0x7F
        if op == 0x37:
            val = w & 0xFFFFF000
        elif op == 0x13:
            imm = s32(w) >> 20
            src = 0 if ((w >> 15) & 31) == 0 else val
            val = (src + imm) & 0xFFFFFFFF
    return val


LI_VALUES = ['0x7FF', '0x800', '0xFFF', '0x7FFFF800', '0xFFFFF800', '0xFFFFFFFF', '-1', '-2048', '-2049',
             '-0x800', '-0x801', '0x12345000', '0xFF200000', '0x1000', '0x80000000', '-2147483648',
             '0x7FFFFFFF', '0x12345FFF', '0', '2047', '-4096', '0xFFFFF000', '0x00040000', "'A'"]


def test_li_table():
    n = 0
    for vs in LI_VALUES:
        v = 65 if vs == "'A'" else int(vs, 0)
        exp_lines = li_expected('t0', v)
        exp = llvm_mc(exp_lines)
        r = asm_ok('li t0, %s\n' % vs)
        got = r.words()
        assert got == exp, (vs, ['%08X' % x for x in got], ['%08X' % x for x in exp])
        assert semantic(got) == v & 0xFFFFFFFF
        n += 1
    COUNTS['li_table'] = n


def test_li_random():
    rnd = random.Random(7)
    vals = [rnd.randint(-2**31, 2**32 - 1) for _ in range(800)] + \
           [rnd.randint(-3000, 3000) for _ in range(200)] + [rnd.randrange(1, 2**20) << 12 for _ in range(100)]
    lines, idx = [], []
    for v in vals:
        e = li_expected('a1', v)
        idx.append((len(lines), len(e)))
        lines += e
    exp = llvm_mc(lines)
    bad = []
    for v, (i, k) in zip(vals, idx):
        r = asm_ok('li a1, %d\n' % v)
        got = r.words()
        if got != exp[i:i + k] or semantic(got) != v & 0xFFFFFFFF:
            bad.append((v, ['%08X' % x for x in got], ['%08X' % x for x in exp[i:i + k]]))
    COUNTS['li_random'] = len(vals)
    assert not bad, bad[:10]


@pytest.mark.parametrize('v', ['0x100000000', '-2147483649', '0x1FFFFFFFF'])
def test_li_out_of_32bit(v):
    r = rvasm.assemble('li t0, %s\n' % v, 'v.s')
    assert not r.ok and r.bin is None


def test_li_label_is_8_bytes():
    # 라벨(뒤에 정의) / 라벨(앞에 정의) / 뒤에 정의된 .equ 작은 값
    r = asm_ok('_start: li a0, later\n li a1, _start\n li a2, K\nlater: nop\n .equ K, 5\n')
    assert r.symbols['later'].value == BASE + 24
    w = r.words()
    assert semantic(w[0:2]) == BASE + 24
    assert semantic(w[2:4]) == BASE
    assert w[4:6] == llvm_mc(['lui a2, 0', 'addi a2, a2, 5'])
    # 미리 정의 심볼
    r = asm_ok('li sp, _stack_top\n')
    assert r.words() == llvm_mc(['lui sp, 0x40', 'addi sp, sp, 0'])
    COUNTS['li_label'] = 4


def la_expected(rd, pc, target):
    delta = s32(target - pc)
    hi = (delta + 0x800) >> 12
    lo = delta - (hi << 12)
    return ['auipc %s, %d' % (rd, hi & 0xFFFFF), 'addi %s, %s, %d' % (rd, rd, lo)]


@pytest.mark.parametrize('gap_before,gap_after', [(0, 0), (0, 0x3F0), (0, 0x7F8), (0, 0x800), (0, 0x12345),
                                                  (0x10, 0), (0x7FC, 0), (0x800, 0), (0x801 * 2, 0), (0x23456, 0)])
def test_la_pc_relative(gap_before, gap_after):
    # 뒤 라벨(fwd) 와 앞 라벨(back) 둘 다
    src = 'back: nop\n .space %d\nhere: la t1, fwd\n la t2, back\n .space %d\nfwd: nop\n' % (gap_before, gap_after)
    r = asm_ok(src)
    pc = r.symbols['here'].value
    fwd, back = r.symbols['fwd'].value, r.symbols['back'].value
    assert back == BASE and pc == BASE + 4 + gap_before and fwd == pc + 16 + gap_after
    exp = llvm_mc(la_expected('t1', pc, fwd) + la_expected('t2', pc + 8, back))
    got = [word_at(r, pc + 4 * i) for i in range(4)]
    assert got == exp, (['%08X' % x for x in got], ['%08X' % x for x in exp])
    # 의미: auipc 의 PC + (hi<<12) + lo == 라벨 주소
    for k, (p, t) in enumerate([(pc, fwd), (pc + 8, back)]):
        au, ad = got[2 * k], got[2 * k + 1]
        assert (p + (au & 0xFFFFF000) + (s32(ad) >> 20)) & 0xFFFFFFFF == t
    COUNTS['la'] = COUNTS.get('la', 0) + 2


def test_la_absolute_equ():
    # la 에 .equ 상수(장치 주소): delta 를 mod 2^32 로 계산하면 auipc 기준으로 맞아야 한다
    r = asm_ok(' .equ LEDR, 0xFF200000\n_start: la t0, LEDR\n')
    w = r.words()
    assert (BASE + (w[0] & 0xFFFFF000) + (s32(w[1]) >> 20)) & 0xFFFFFFFF == 0xFF200000
    assert w == llvm_mc(la_expected('t0', BASE, 0xFF200000))


# (가상 명령 소스, PDF 11쪽 치환 – llvm-mc 입력). 라벨 L 은 이 명령 주소 + 16 (offset 16)
PSEUDO = [
    ('mv a0, a1', 'addi a0, a1, 0'),
    ('nop', 'addi x0, x0, 0'),
    ('not t0, t1', 'xori t0, t1, -1'),
    ('neg t0, t1', 'sub t0, x0, t1'),
    ('j L', 'jal x0, 16'),
    ('jr t2', 'jalr x0, 0(t2)'),
    ('jal L', 'jal ra, 16'),                 # 결정: jal label = jal ra
    ('call L', 'jal ra, 16'),
    ('ret', 'jalr x0, 0(ra)'),
    ('beqz a0, L', 'beq a0, x0, 16'),
    ('bnez a0, L', 'bne a0, x0, 16'),
    ('bgt a0, a1, L', 'blt a1, a0, 16'),
    ('ble a0, a1, L', 'bge a1, a0, 16'),
    ('bgtu a0, a1, L', 'bltu a1, a0, 16'),
    ('bleu a0, a1, L', 'bgeu a1, a0, 16'),
    ('csrr t0, mstatus', 'csrrs t0, mstatus, x0'),
    ('csrr t0, 0x7C0', 'csrrs t0, 0x7C0, x0'),
    ('csrw mtvec, t0', 'csrrw x0, mtvec, t0'),
    ('csrw mepc, a0', 'csrrw x0, mepc, a0'),
    ('csrsi mstatus, 8', 'csrrsi x0, mstatus, 8'),
    ('csrci mstatus, 8', 'csrrci x0, mstatus, 8'),
    ('csrsi mie, 31', 'csrrsi x0, mie, 31'),
    ('csrci 0x344, 0', 'csrrci x0, 0x344, 0'),
]


def test_pseudo_table():
    exp = llvm_mc([b for _, b in PSEUDO])
    bad = []
    for (a, b), e in zip(PSEUDO, exp):
        r = asm_ok('%s\n nop\n nop\n nop\nL: nop\n' % a)
        if r.symbols['L'].value != BASE + 16 or word_at(r, BASE) != e:
            bad.append((a, b, '%08X' % e, '%08X' % word_at(r, BASE), hex(r.symbols['L'].value)))
    COUNTS['pseudo'] = len(PSEUDO)
    assert not bad, bad


def test_pseudo_backward_and_swap():
    # 뒤로 가는 라벨에서도 피연산자 교환이 맞는지
    pairs = [('bgt t3, t4, L', 'blt t4, t3, -8'), ('ble t3, t4, L', 'bge t4, t3, -8'),
             ('bgtu t3, t4, L', 'bltu t4, t3, -8'), ('bleu t3, t4, L', 'bgeu t4, t3, -8'),
             ('call L', 'jal ra, -8'), ('j L', 'jal x0, -8'), ('beqz s0, L', 'beq s0, x0, -8')]
    exp = llvm_mc([b for _, b in pairs])
    for (a, b), e in zip(pairs, exp):
        r = asm_ok('L: nop\n nop\n %s\n' % a)
        assert word_at(r, BASE + 8) == e, (a, '%08X' % word_at(r, BASE + 8), '%08X' % e)
    COUNTS['pseudo_back'] = len(pairs)


def test_report_counts(capsys):
    with capsys.disabled():
        print('\n[verify_pseudo] counts:', COUNTS)
