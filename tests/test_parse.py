"""소스 파싱: 주석, 쉼표, 라벨, 숫자, 레지스터, 문자열, 줄바꿈."""

import pytest

import rvasm
from helpers import asm, word, words, errors, sym, data_bytes


def test_string_with_hash_and_comma():
    r = asm('.data\ns: .asciz "a#b, c"   # 진짜 주석')
    assert data_bytes(r, 0x10000, 7) == b'a#b, c\0'
    assert r.data_size == 7


def test_string_with_colon_is_not_label():
    r = asm('.data\nmsg: .asciz "FAIL: too early!\\n"')
    assert list(r.symbols) .count('FAIL') == 0
    assert data_bytes(r, 0x10000, 18) == b'FAIL: too early!\n\0'


@pytest.mark.parametrize('ch,code', [("'#'", 35), ("','", 44), ("' '", 32), ("':'", 58),
                                     ("'A'", 65), ("'\\n'", 10), ("'\\''", 39),
                                     ("'\\r'", 13), ("'\\\\'", 92), ("'\"'", 34),
                                     ("'\\\"'", 34)])
def test_char_constants(ch, code):
    assert word('li a0, %s   # 주석' % ch) == word('addi a0, x0, %d' % code)


def test_double_quote_char_in_byte():
    assert asm(".data\n.byte '\"', 'a'").bin == b'"a'


def test_string_in_immediate_slot_error():
    assert '문자열' in errors('li a0, "a"')[0]
    assert '문자열' in errors('.data\n.word "ab"')[0]


def test_char_constant_in_expression():
    # 예제 4: addi a0, a0, -'0' / addi a0, a0, -'a' + 10
    assert word("addi a0, a0, -'0'") == word('addi a0, a0, -48')
    assert word("addi a0, a0, -'a' + 10") == word('addi a0, a0, -87')


@pytest.mark.parametrize('esc,b', [('\\n', 10), ('\\t', 9), ('\\0', 0), ('\\\\', 92),
                                   ('\\"', 34), ('\\r', 13), ('\\b', 8), ("\\'", 39)])
def test_string_escapes(esc, b):
    r = asm('.data\n.ascii "x%sy"' % esc)
    assert r.bin == bytes([ord('x'), b, ord('y')])


def test_ascii_vs_asciz():
    assert asm('.data\n.ascii "ab"').bin == b'ab'
    assert asm('.data\n.asciz "ab"').bin == b'ab\0'


def test_example4_backspace_string():
    assert asm('.data\n.asciz "\\b \\b"').bin == b'\x08 \x08\0'


def test_unknown_escape_error():
    assert '이스케이프' in errors('.data\n.asciz "a\\qb"')[0]


def test_unterminated_string_error():
    errors('.data\n.asciz "abc')


@pytest.mark.parametrize('text,val', [('10', 10), ('0x1F', 31), ('0X1f', 31), ('0b101', 5),
                                      ('-5', -5), ('-0x10', -16), ('+7', 7), ("'A'", 65),
                                      ('0', 0)])
def test_numbers(text, val):
    assert word('addi t0, x0, %s' % text) == word('addi t0, x0, %d' % val)


@pytest.mark.parametrize('bad', ['0x', '12abc', '0b102', '0xFG'])
def test_bad_numbers(bad):
    errors('addi t0, x0, %s' % bad)


def test_label_charset_and_case():
    r = asm('_a.b_1: nop\nLoop: nop\nloop: nop\n.L2: nop')
    assert [sym(r, n) for n in ('_a.b_1', 'Loop', 'loop', '.L2')] == \
        [0x10000, 0x10004, 0x10008, 0x1000C]


def test_label_starting_with_digit_error():
    # 지역 라벨 1: 은 지원하지 않는다
    errors('1abc: nop')
    errors('1: nop')


def test_label_only_line_and_multiple_labels():
    r = asm('a:\nb:   # 주석\nc: d: nop\ne:')
    assert {n: sym(r, n) for n in 'abcde'} == {'a': 0x10000, 'b': 0x10000, 'c': 0x10000,
                                               'd': 0x10000, 'e': 0x10004}


def test_label_then_instruction_and_comment():
    # 예제 3: "MOVE:   # ---- ..." / "X_MAX:  li t0, MAX_X"
    r = asm('MOVE:   # ---- 공 이동 ----\nX_MAX:  li t0, 152')
    assert sym(r, 'MOVE') == sym(r, 'X_MAX') == 0x10000


def test_mem_operand_forms():
    assert word('lw t0, (a0)') == word('lw t0, 0(a0)')
    assert word('lw t0, 0( sp )') == word('lw t0, 0(sp)')
    assert word('sw  t0 ,  8 ( sp )') == 0x00512423


def test_mem_operand_with_expression_offset():
    assert word('lw t0, (1 << 2)(sp)') == word('lw t0, 4(sp)')
    assert word('.equ O, 8\nsw t0, O(sp)') == 0x00512423


def test_mem_operand_needs_register():
    errors('lw t0, 8')
    errors('lw t0, 8(9)')


@pytest.mark.parametrize('i', range(32))
def test_xregs(i):
    assert word('add x%d, x0, x0' % i) == word('add x0, x0, x0') | (i << 7)


ABI = ['zero', 'ra', 'sp', 'gp', 'tp', 't0', 't1', 't2', 's0', 's1', 'a0', 'a1', 'a2', 'a3',
       'a4', 'a5', 'a6', 'a7', 's2', 's3', 's4', 's5', 's6', 's7', 's8', 's9', 's10', 's11',
       't3', 't4', 't5', 't6']


@pytest.mark.parametrize('i,name', list(enumerate(ABI)))
def test_abi_regs(i, name):
    assert word('add %s, x0, x0' % name) == word('add x%d, x0, x0' % i)


def test_fp_is_s0():
    assert word('mv fp, sp') == word('mv s0, sp')


@pytest.mark.parametrize('src', ['lw x32, 0(sp)', 'add t0, t1, x32', 'add t7, t0, t0',
                                 'add a8, t0, t0', 'add t0, t1, 5'])
def test_bad_registers(src):
    assert '레지스터' in errors(src)[0]


def test_crlf_bom_korean_comment_via_file(tmp_path):
    src = ('\ufeff# 한글 주석\r\n'
           '        .text\r\n'
           '_start: li  t0, 0x7FF   # 한글 주석 2\r\n'
           '        .data\r\n'
           'msg:    .asciz "가"\r\n')
    p = tmp_path / 'crlf.s'
    p.write_bytes(src.encode('utf-8'))
    assert rvasm.main([str(p)]) == 0
    b = (tmp_path / 'crlf.bin').read_bytes()
    assert b[:4] == (0x7FF00293).to_bytes(4, 'little')
    assert b[16:] == '가'.encode('utf-8') + b'\0'
    assert '_start' in (tmp_path / 'crlf.lst').read_text(encoding='utf-8')


def test_blank_and_comment_only_lines():
    assert asm('\n   \n# a\n\t# b\n').bin == b''


def test_tabs_as_separators():
    assert word('add\tt0,\ta0,\ta1') == 0x00B502B3


def test_empty_operand_error():
    errors('add t0, , t1')
    errors('add t0, t1, t2,')
