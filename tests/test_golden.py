"""PDF 에 정답이 적혀 있는 값."""

import pytest

from helpers import asm, word, words, sym, data_bytes, BASE


def test_sw_pdf():
    # PDF 8쪽: sw t0, 8(sp) -> 0x00512423
    assert word('sw t0, 8(sp)') == 0x00512423


@pytest.mark.parametrize('src', ['beq a0, a1, +8', 'beq a0,a1,8'])
def test_beq_pdf(src):
    # PDF 8쪽: beq a0, a1, +8 -> 0x00B50463 (숫자는 PC 상대 오프셋)
    assert word(src) == 0x00B50463


def test_beq_label_same_as_pdf():
    # 같은 거리의 라벨로 써도 같은 값
    w = words('beq a0, a1, L\nnop\nL: nop')
    assert w[0] == 0x00B50463


@pytest.mark.parametrize('src,code', [
    ('nop', 0x00000013),
    ('ecall', 0x00000073),
    ('ebreak', 0x00100073),
    ('fence', 0x0FF0000F),
    ('mret', 0x30200073),
    ('wfi', 0x10500073),
    ('ret', 0x00008067),
])
def test_fixed_encodings(src, code):
    assert word(src) == code


def test_li_pdf_example():
    # PDF 12쪽: li t0, 0x12345FFF -> lui t0, 0x12346 ; addi t0, t0, -1
    w = words('li t0, 0x12345FFF')
    assert w == [0x123462B7, 0xFFF28293]
    assert w == words('lui t0, 0x12346\naddi t0, t0, -1')


def test_la_pdf_example():
    # PDF 12쪽: PC=0x10008, symbol=0x10400 -> auipc t0, 0 ; addi t0, t0, 0x3F8
    src = ('nop\nnop\n'
           'la t0, sym\n'                 # 0x10008
           '.space 0x10400 - 0x10010\n'
           'sym: nop\n')
    r = asm(src)
    assert sym(r, 'sym') == 0x10400
    assert r.words(0x10008, 2) == [0x00000297, 0x3F828293]
    assert r.words(0x10008, 2) == words('auipc t0, 0\naddi t0, t0, 0x3F8')


PDF_LST_SRC = """\
        .equ    LEDR, 0xFF200000
        .globl  _start
        .text
_start: li      sp, _stack_top
        li      t0, LEDR
        la      t1, count
loop:   lw      t2, 0(t1)
        addi    t2, t2, 1
        sw      t2, 0(t1)
        sw      t2, 0(t0)
        j       loop
        .data
count:  .word 0
"""

PDF_LST_WORDS = [0x00040137, 0x00010113, 0xFF2002B7, 0x00028293, 0x00000317, 0x02030313,
                 0x00032383, 0x00138393, 0x00732023, 0x0072A023, 0xFF1FF06F]


def test_pdf_lst_example_words():
    # PDF 19쪽 출력 형식 예시
    r = asm(PDF_LST_SRC)
    assert r.words(BASE, 11) == PDF_LST_WORDS
    assert r.word_at(0x1002C) == 0          # 패딩
    assert r.word_at(0x10030) == 0          # count: .word 0
    assert len(r.bin) == 0x34
    assert sym(r, 'count') == 0x00010030


def test_pdf_lst_example_symbols():
    r = asm(PDF_LST_SRC)
    s = r.symbols
    assert (s['_start'].value, s['_start'].flag, s['_start'].glob) == (0x10000, 'T', True)
    assert (s['loop'].value, s['loop'].flag, s['loop'].glob) == (0x10018, 'T', False)
    assert (s['count'].value, s['count'].flag, s['count'].glob) == (0x10030, 'D', False)
    assert (s['LEDR'].value, s['LEDR'].flag) == (0xFF200000, '=')


# PDF 16쪽 지시어③ 예제. 조각만으로는 안 돌아서 task_a/b/c 를 text 에 두고
# text 크기를 48바이트(0x30)로 맞춰 _data_start 가 0x10030 이 되게 했다.
DIR3_SRC = """\
        .text
task_a: nop
        nop
        nop
        nop
task_b: nop
        nop
        nop
        nop
task_c: nop
        nop
        nop
        nop
        .data
table:  .word task_a, task_b, task_c   # 12바이트
ntask:  .word 3
flags:  .byte 1, 0, 1
period: .half 100, 250
name:   .asciz "rtos"                  # 72 74 6F 73 00
"""


def test_directive3_example():
    r = asm(DIR3_SRC)
    assert sym(r, '_data_start') == 0x10030
    assert sym(r, 'table') == 0x10030
    assert sym(r, 'ntask') == 0x1003C
    assert sym(r, 'flags') == 0x10040
    assert sym(r, 'period') == 0x10043
    assert sym(r, 'name') == 0x10047
    assert data_bytes(r, 0x10030, 12) == bytes.fromhex('00000100 10000100 20000100')
    assert data_bytes(r, 0x1003C, 4) == bytes([0x03, 0x00, 0x00, 0x00])
    assert data_bytes(r, 0x10040, 3) == bytes([0x01, 0x00, 0x01])
    assert data_bytes(r, 0x10043, 4) == bytes([0x64, 0x00, 0xFA, 0x00])
    assert data_bytes(r, 0x10047, 5) == bytes([0x72, 0x74, 0x6F, 0x73, 0x00])
    assert len(r.bin) == 0x1004C - BASE


def test_directive3_odd_half_is_warning_only():
    # period 가 0x10043 (홀수) 에 놓인다. 경고만 내고 그대로 기록한다
    r = asm(DIR3_SRC)
    assert r.ok and r.bin is not None
    assert len(r.warnings) == 1
    assert r.warnings[0].startswith('t.s:18: 경고: ')
