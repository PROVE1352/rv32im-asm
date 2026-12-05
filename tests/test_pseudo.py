"""가상 명령. li/la 는 PDF 12쪽 규칙으로, 나머지는 치환 결과가 실제 명령과 같은지로 본다."""

import pytest

from helpers import asm, word, words, errors, sym, I, U

LUI, ADDI_OP, AUIPC = 0b0110111, 0b0010011, 0b0010111


def addi(rd, rs1, imm):
    return I(imm, rs1, 0, rd, ADDI_OP)


def lui(rd, imm20):
    return U(imm20, rd, LUI)


# ---- li -------------------------------------------------------------------

@pytest.mark.parametrize('val,expect', [
    ('0', [addi(5, 0, 0)]),
    ('0x7FF', [addi(5, 0, 0x7FF)]),                        # 12비트 최대: 1개
    ('-2048', [addi(5, 0, -2048)]),
    ('-1', [addi(5, 0, -1)]),
    ('0x800', [lui(5, 1), addi(5, 5, -2048)]),             # hi=1, lo=-2048
    ('0xFFF', [lui(5, 1), addi(5, 5, -1)]),                # hi=1, lo=-1
    ('0x1000', [lui(5, 1), addi(5, 5, 0)]),                # lo == 0 이어도 addi 생략 안 함
    ('0x7FFFF800', [lui(5, 0x80000), addi(5, 5, -2048)]),  # hi=0x80000
    ('0x12345FFF', [lui(5, 0x12346), addi(5, 5, -1)]),
    ('0xFFFFF800', [addi(5, 0, -2048)]),                   # 부호 있는 32비트로 -2048
    ('0xFFFFFFFF', [addi(5, 0, -1)]),                      # 부호 있는 32비트로 -1
    ('-2049', [lui(5, 0xFFFFF), addi(5, 5, 0x7FF)]),       # 음수 li 2개
    ('-0x12345678', [lui(5, 0xEDCBB), addi(5, 5, -0x678)]),
    ('0x80000000', [lui(5, 0x80000), addi(5, 5, 0)]),
    ('-2147483648', [lui(5, 0x80000), addi(5, 5, 0)]),
    ('0xFF200000', [lui(5, 0xFF200), addi(5, 5, 0)]),
])
def test_li(val, expect):
    assert words('li t0, %s' % val) == expect


def test_li_results_are_correct_values():
    # 확장 결과를 다시 계산해서 원래 값이 나오는지 (lui 값 + 부호 확장 lo)
    for v in [0x800, 0xFFF, 0x7FFFF800, 0x12345FFF, 0xDEADBEEF, 0x80000800, 0xFFFFF7FF]:
        w = words('li a0, %d' % v)
        assert len(w) == 2
        hi = w[0] & 0xFFFFF000
        lo = (w[1] >> 20)
        lo = lo - 0x1000 if lo & 0x800 else lo
        assert (hi + lo) & 0xFFFFFFFF == v


@pytest.mark.parametrize('val', ['0x100000000', '-2147483649', '1 << 40'])
def test_li_out_of_32bit(val):
    assert '32비트' in errors('li t0, %s' % val)[0]


def test_li_or_expression_from_example():
    # 예제 1: li t1, 0x80000000 | IRQ_TIMER (계산 -> 32비트 검사 -> 부호 있는 값 -> 판단)
    w = words('.equ IRQ_TIMER, 16\nli t1, 0x80000000 | IRQ_TIMER')
    assert w == [lui(6, 0x80000), addi(6, 6, 16)]


def test_li_paren_expression_is_not_memory_operand():
    # 예제 1: 괄호로 시작하지만 메모리 피연산자가 아니다
    w = words('.equ A, 16\n.equ B, 18\nli t0, (1 << A) | (1 << B)')
    assert w == [lui(5, 0x50), addi(5, 5, 0)]


def test_li_label_is_8_bytes():
    r = asm('li t0, here\nhere: nop')
    assert sym(r, 'here') == 0x10008
    assert r.words(0x10000, 2) == [lui(5, 0x10), addi(5, 5, 8)]


def test_li_backward_label_is_also_8_bytes():
    r = asm('here: nop\nli t0, here\nnop')
    assert r.text_size == 16


def test_li_predefined_symbol_is_8_bytes():
    # PDF 19쪽 .lst: li sp, _stack_top = 00040137 00010113
    assert words('li sp, _stack_top') == [0x00040137, 0x00010113]


def test_li_forward_small_equ_forced_two_words():
    # 뒤에서 정의된 작은 .equ: Pass 1 에서 8바이트로 잡았으니 hi=0 이어도 lui+addi
    r = asm('li t0, SMALL\nafter: nop\n.equ SMALL, 5')
    assert r.words(0x10000, 2) == [lui(5, 0), addi(5, 5, 5)]
    assert sym(r, 'after') == 0x10008


def test_li_backward_small_equ_one_word():
    r = asm('.equ SMALL, 5\nli t0, SMALL\nafter: nop')
    assert r.words(0x10000, 1) == [addi(5, 0, 5)]
    assert sym(r, 'after') == 0x10004


def test_li_backward_equ_chain():
    # 앞에서 정의된 .equ 끼리의 수식도 Pass 1 에서 계산된다
    r = asm('.equ A, 3\n.equ B, A * 4\nli t0, B + 1')
    assert r.text_size == 4
    assert r.words(0x10000, 1) == [addi(5, 0, 13)]


def test_li_char_constant():
    assert word("li a0, 'A'") == addi(10, 0, 65)


# ---- la -------------------------------------------------------------------

def auipc(rd, imm20):
    return U(imm20, rd, AUIPC)


def test_la_forward():
    r = asm('la a0, msg\nnop\nmsg: nop')
    assert r.words(0x10000, 2) == [auipc(10, 0), addi(10, 10, 12)]


def test_la_forward_lo_negative():
    # delta = 0x800 -> hi=1, lo=-2048
    r = asm('la a0, L\n.space 0x800 - 8\nL: nop')
    assert sym(r, 'L') == 0x10800
    assert r.words(0x10000, 2) == [auipc(10, 1), addi(10, 10, -2048)]


def test_la_backward_small():
    r = asm('back: nop\nnop\nla t0, back')
    assert r.words(0x10008, 2) == [auipc(5, 0), addi(5, 5, -8)]


def test_la_backward_large():
    # PC=0x12000, 라벨 0x10000 : delta = -0x2000 -> hi=0xFFFFE, lo=0
    r = asm('back: nop\n.space 0x1FFC\nla t0, back')
    assert r.words(0x12000, 2) == [auipc(5, 0xFFFFE), 0x00028293]


def test_la_is_always_8_bytes_and_data_label():
    r = asm('la t0, v\nnop\n.data\nv: .word 7')
    assert sym(r, 'v') == 0x10010
    assert r.words(0x10000, 2) == [auipc(5, 0), addi(5, 5, 0x10)]


# ---- 나머지 가상 명령: 치환 결과 = 실제 명령 -------------------------------

@pytest.mark.parametrize('pseudo,real', [
    ('mv a0, s1', 'addi a0, s1, 0'),
    ('nop', 'addi x0, x0, 0'),
    ('not t0, t1', 'xori t0, t1, -1'),
    ('neg t0, t1', 'sub t0, x0, t1'),
    ('jr t0', 'jalr x0, 0(t0)'),
    ('ret', 'jalr x0, 0(ra)'),
    ('csrr t0, mcause', 'csrrs t0, mcause, x0'),
    ('csrw mtvec, t0', 'csrrw x0, mtvec, t0'),
    ('csrsi mstatus, 8', 'csrrsi x0, mstatus, 8'),
    ('csrci mstatus, 8', 'csrrci x0, mstatus, 8'),
    ('csrs mie, t0', 'csrrs x0, mie, t0'),
    ('csrc mie, t0', 'csrrc x0, mie, t0'),
])
def test_simple_pseudo(pseudo, real):
    assert word(pseudo) == word(real)


@pytest.mark.parametrize('pseudo,real', [
    ('j L', 'jal x0, L'),
    ('jal L', 'jal ra, L'),          # PDF 표의 jal a0 는 오타로 보고 ra
    ('call L', 'jal ra, L'),         # call 은 jal ra 1개
    ('beqz a0, L', 'beq a0, x0, L'),
    ('bnez a0, L', 'bne a0, x0, L'),
    ('bgt a0, a1, L', 'blt a1, a0, L'),
    ('ble a0, a1, L', 'bge a1, a0, L'),
    ('bgtu a0, a1, L', 'bltu a1, a0, L'),
    ('bleu a0, a1, L', 'bgeu a1, a0, L'),
    ('bgtz a0, L', 'blt x0, a0, L'),
    ('blez a0, L', 'bge x0, a0, L'),
    ('bltz a0, L', 'blt a0, x0, L'),
    ('bgez a0, L', 'bge a0, x0, L'),
])
def test_branch_pseudo(pseudo, real):
    # 앞쪽 라벨과 뒤쪽 라벨 둘 다
    tmpl_f = 'nop\n%s\nnop\nL: nop'
    tmpl_b = 'L: nop\nnop\n%s\nnop'
    for t in (tmpl_f, tmpl_b):
        assert words(t % pseudo) == words(t % real)
        assert len(words(t % pseudo)) == 4


def test_bgt_swaps_operands_bits():
    # bgt a0, a1, +8 -> blt a1, a0, +8 : rs1=a1(11), rs2=a0(10)
    w = word('bgt a0, a1, 8')
    assert (w >> 15) & 31 == 11 and (w >> 20) & 31 == 10
    assert (w >> 12) & 7 == 0b100


def test_call_is_one_word():
    r = asm('call f\nf: ret')
    assert r.text_size == 8
    assert r.word_at(0x10000) == 0x004000EF   # jal ra, +4


def test_pseudo_operand_count_errors():
    for src in ['mv a0', 'nop a0', 'ret a0', 'j', 'beqz a0', 'bgt a0, a1', 'csrr t0',
                'li t0', 'la t0', 'csrsi mstatus']:
        errors(src)
