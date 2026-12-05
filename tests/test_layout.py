"""배치 규칙과 지시어."""

import pytest

from helpers import asm, words, errors, sym, data_bytes, BASE

# PDF 14쪽 지시어① 예제. puts 의 "..." 는 실제 명령(nop)으로 바꿨다.
PDF14_SRC = """\
        .text
_start: li    sp, _stack_top
        la    a0, msg
        call  puts
halt:   j     halt
        .data
msg:    .asciz "hello"
count:  .word  0
        .bss
buf:    .space 128
        .text                 # 다시 text 로
puts:   nop
        ret
"""


def test_text_data_bss_text_order():
    r = asm(PDF14_SRC)
    assert sym(r, '_start') == 0x10000
    assert sym(r, 'halt') == 0x10014
    assert sym(r, 'puts') == 0x10018          # 두 번째 .text 는 첫 text 뒤에 이어 붙는다
    assert r.text_size == 0x20
    assert sym(r, '_data_start') == 0x10020
    assert sym(r, 'msg') == 0x10020
    assert sym(r, 'count') == 0x10026
    assert sym(r, '_bss_start') == 0x10030    # data 끝(0x1002A)을 16바이트로 올림
    assert sym(r, 'buf') == 0x10030
    assert sym(r, '_bss_end') == 0x100B0
    assert r.symbols['buf'].flag == 'B'
    assert len(r.bin) == 0x2A                 # bss 는 파일에 없음
    assert data_bytes(r, 0x10020, 6) == b'hello\0'
    # call puts : 0x10010 -> 0x10018
    assert r.word_at(0x10010) == words('call L\nnop\nL: nop')[0]


def test_data_before_text():
    r = asm('.data\nv: .word 0x11223344\n.text\n_start: la t0, v\nnop\nnop\n')
    assert sym(r, '_start') == 0x10000
    assert sym(r, 'v') == 0x10010
    assert r.word_at(0x10010) == 0x11223344
    assert len(r.bin) == 0x14


def test_first_line_without_section_is_text():
    r = asm('nop\n.data\nx: .word 1')
    assert r.text_size == 4
    assert sym(r, 'x') == 0x10010


def test_empty_data_bin_ends_at_text_end():
    r = asm('nop\nnop\nnop')
    assert len(r.bin) == 12


def test_empty_data_with_bss():
    r = asm('nop\n.bss\nb: .space 16')
    assert len(r.bin) == 4
    assert sym(r, 'b') == 0x10010


def test_bin_layout_text_pad_data():
    r = asm('nop\n.data\nx: .byte 0xAB')
    assert r.bin == bytes.fromhex('13000000') + bytes(12) + b'\xab'


def test_predefined_symbols():
    r = asm('nop\nnop\nnop\n'
            '.data\n'
            'p: .word TEXT_START, _data_start, _bss_start, _bss_end, _stack_top\n'
            '.bss\n'
            '.space 40\n')
    # text 12 -> data 0x10010, data 20바이트 -> 끝 0x10024 -> bss 0x10030, 끝 0x10058
    vals = [r.word_at(0x10010 + 4 * i) for i in range(5)]
    assert vals == [0x10000, 0x10010, 0x10030, 0x10058, 0x40000]


def test_predefined_symbols_in_la_and_li():
    r = asm('la t0, _bss_start\nli t1, _data_start\n.data\n.word 1')
    assert r.text_size == 16
    assert sym(r, '_data_start') == 0x10010


def test_word_label_jump_table():
    r = asm('a: nop\nb: nop\n.data\ntbl: .word a, b, c\n.text\nc: nop')
    assert r.words(0x10010, 3) == [0x10000, 0x10004, 0x10008]


@pytest.mark.parametrize('d,vals,expect', [
    ('.byte', '-128, 255, 0, 127', bytes([0x80, 0xFF, 0x00, 0x7F])),
    ('.byte', "'A', 'z'", b'Az'),
    ('.half', '-32768, 65535, 0x1234', bytes.fromhex('0080 FFFF 3412')),
    ('.word', '0x12345678, -1, 0xFFFFFFFF, -2147483648',
     bytes.fromhex('78563412 FFFFFFFF FFFFFFFF 00000080')),
])
def test_value_directives_little_endian(d, vals, expect):
    r = asm('.data\nx: %s %s' % (d, vals))
    assert data_bytes(r, sym(r, 'x'), len(expect)) == expect


@pytest.mark.parametrize('src', ['.byte -129', '.byte 256', '.half -32769', '.half 65536',
                                 '.word 0x100000000', '.word -2147483649'])
def test_value_directive_range_errors(src):
    assert '범위' in errors('.data\n' + src)[0]


def test_align_padding_formula():
    # pad = (2^k - pc % 2^k) % 2^k
    r = asm('.data\na: .asciz "ab"\n.align 2\nv: .word 42\n.align 4\nw: .byte 1')
    assert sym(r, 'a') == 0x10000
    assert sym(r, 'v') == 0x10004
    assert sym(r, 'w') == 0x10010
    assert data_bytes(r, 0x10000, 8) == b'ab\0\0' + bytes([42, 0, 0, 0])


def test_align_already_aligned_adds_nothing():
    r = asm('.data\n.word 1\n.align 2\nv: .word 2')
    assert sym(r, 'v') == 0x10004


def test_align_in_text_pads_with_zero():
    r = asm('.byte 1\n.align 2\nL: nop')
    assert sym(r, 'L') == 0x10004
    assert r.bin[:8] == bytes([1, 0, 0, 0, 0x13, 0, 0, 0])


def test_pdf_align_example():
    # PDF 17쪽 지시어④ 예제 (.bss 안의 .align 4 포함)
    r = asm('.data\nname: .asciz "ab"\n.align 2\nvalue: .word 42\n'
            '.bss\n.align 4\nstack: .space 1024\ntcb: .space 64\n')
    assert sym(r, 'value') == 0x10004
    assert sym(r, 'stack') == 0x10010
    assert sym(r, 'tcb') == 0x10410
    assert sym(r, '_bss_end') == 0x10450
    assert len(r.bin) == 8


def test_space_fills_zero():
    r = asm('.data\n.byte 9\n.space 3\n.byte 7')
    assert r.bin == bytes([9, 0, 0, 0, 7])


def test_space_with_backward_equ():
    # 예제 4: LINE: .space LINE_MAX
    r = asm('.equ LINE_MAX, 64\n.data\nLINE: .space LINE_MAX\nafter: .byte 0')
    assert sym(r, 'after') == 0x10040


@pytest.mark.parametrize('src', ['.data\n.space N\n.equ N, 4',
                                 '.data\nL: .space L',
                                 '.data\n.align K\n.equ K, 2'])
def test_space_align_need_pass1_value(src):
    assert 'Pass 1' in errors(src)[0]


def test_bss_allows_space_and_align_only():
    asm('.bss\n.align 4\nx: .space 8')
    for d in ['.word 1', '.byte 1', '.half 1', '.ascii "a"', '.asciz "a"']:
        assert '.bss' in errors('.bss\n' + d)[0]
    assert '.bss' in errors('.bss\nnop')[0]


def test_equ_in_imm_and_mem_slots():
    w = words('.equ OFF, 12\n.equ K, -5\naddi t0, t0, K\nlw t1, OFF(sp)\nsw t1, OFF+4(sp)')
    assert w == words('addi t0, t0, -5\nlw t1, 12(sp)\nsw t1, 16(sp)')


def test_equ_forward_reference_in_word_and_imm():
    r = asm('addi t0, t0, LATER\n.data\nx: .word LATER\n.equ LATER, 7')
    assert r.word_at(0x10010) == 7
    assert r.word_at(0x10000) == words('addi t0, t0, 7')[0]


def test_equ_expression_and_label_value():
    r = asm('.equ SZ, 160 * 120 / 4\n.equ AFTER, L + 4\nL: nop\n.data\n.word SZ, AFTER')
    assert r.words(0x10010, 2) == [4800, 0x10004]


def test_equ_redefinition_error():
    assert '중복' in errors('.equ A, 1\n.equ A, 2')[0]


def test_equ_label_clash_error():
    errors('A: nop\n.equ A, 2')
    errors('.equ A, 2\nA: nop')


def test_predefined_redefinition_error():
    errors('_stack_top: nop')
    errors('.equ TEXT_START, 0')


def test_user_stack_top_equ_is_separate():
    # 예제의 STACK_TOP 은 미리 정의된 _stack_top 과 다른 이름
    r = asm('.equ STACK_TOP, 0x04000000\nli sp, STACK_TOP')
    assert sym(r, 'STACK_TOP') == 0x04000000


def test_equ_cycle_error():
    errors('.equ A, B\n.equ B, A')


def test_globl_before_label():
    r = asm('.globl _start\n.global other\n_start: nop\nother: nop')
    assert r.symbols['_start'].glob and r.symbols['other'].glob


def test_globl_undefined_error():
    errors('.globl nothing\nnop')


def test_label_address_section_relative():
    r = asm('.data\nd1: .word 1\n.text\nt1: nop\nnop\n.data\nd2: .word 2\n.text\nt2: nop')
    assert [sym(r, n) for n in ('t1', 't2', 'd1', 'd2')] == [0x10000, 0x10008, 0x10010,
                                                            0x10014]


def test_division_truncates_toward_zero():
    r = asm('.data\n.word -7 / 2, -7 % 2, 7 / -2, 7 % -2, 7 / 2')
    vals = [r.word_at(0x10000 + 4 * i) for i in range(5)]
    assert vals == [(-3) & 0xFFFFFFFF, (-1) & 0xFFFFFFFF, (-3) & 0xFFFFFFFF, 1, 3]


def test_expression_precedence():
    r = asm('.data\n.word 1 + 2 * 3, (1 + 2) * 3, 1 << 2 + 1, 6 & 3 | 8, ~0, -(2), 1 ^ 3')
    vals = [r.word_at(0x10000 + 4 * i) for i in range(7)]
    assert vals == [7, 9, 8, 10, 0xFFFFFFFF, 0xFFFFFFFE, 2]


def test_divide_by_zero_error():
    errors('.data\n.word 1 / 0')
