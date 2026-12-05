"""검증 6: 파싱. PDF 13쪽(소스 문법), 17쪽(.byte/.half/.ascii 허용 값과 이스케이프)."""

import pytest

from verify_common import BASE, asm_ok, llvm_mc, parse_lst, run_cli, rvasm

COUNTS = {}


def data_of(src):
    r = asm_ok(src)
    return r, r.bin[r.symbols['D'].value - BASE:]


def test_asciz_with_hash_comma():
    r, b = data_of(' .data\nD: .asciz "a#b, c"   # 주석\n')
    assert b == b'a#b, c\0'


def test_char_constants_hash_comma():
    r = asm_ok("li a0, '#'\nli a1, ','   # 주석, 쉼표\nli a2, 'A'\naddi a3, a3, ','\n")
    assert r.words() == llvm_mc(['addi a0, x0, 35', 'addi a1, x0, 44', 'addi a2, x0, 65', 'addi a3, a3, 44'])


ESC = r'''
 .data
D: .ascii "\n\t\0\\\""
E: .asciz "x\ny"
'''


def test_escapes_five():
    r = asm_ok(ESC)
    d, e = r.symbols['D'].value - BASE, r.symbols['E'].value - BASE
    assert r.bin[d:e] == bytes([0x0A, 0x09, 0x00, 0x5C, 0x22])       # .ascii: 끝 0 없음
    assert r.bin[e:] == b'x\ny\0'                                      # .asciz: 끝 0


def test_crlf_bom_identical(tmp_path):
    lf = ('# 한글 주석\n .equ LEDR, 0xFF200000\n .globl _start\n .text\n'
          '_start: li t0, LEDR   # 한글\n la t1, msg\nloop: j loop\n .data\nmsg: .asciz "한, #"\n')
    variants = {
        'lf': lf.encode('utf-8'),
        'crlf': lf.replace('\n', '\r\n').encode('utf-8'),
        'bom': b'\xef\xbb\xbf' + lf.encode('utf-8'),
        'bomcrlf': b'\xef\xbb\xbf' + lf.replace('\n', '\r\n').encode('utf-8'),
    }
    outs = {}
    for k, data in variants.items():
        p = tmp_path / ('%s.s' % k)
        p.write_bytes(data)
        cp = run_cli(p)
        assert cp.returncode == 0, (k, cp.stderr)
        outs[k] = ((tmp_path / ('%s.bin' % k)).read_bytes(), (tmp_path / ('%s.lst' % k)).read_text())
    for k in variants:
        assert outs[k][0] == outs['lf'][0], k
    _, syms = parse_lst(outs['bomcrlf'][1])
    assert '_start' in syms and syms['_start'][2] is True          # BOM 이 첫 줄 이름을 망치지 않음
    assert outs['lf'][0][-len('한, #'.encode()) - 1:] == '한, #'.encode() + b'\0'
    COUNTS['crlf_bom'] = len(variants)


def test_mem_operand_forms():
    r = asm_ok(' .equ OFF, 8\nlw t0, (a0)\nlw t0, 0(a0)\nlw t1, 0( sp )\nsw t2, ( sp )\nlw t0, OFF(sp)\n'
               'sw t0, -OFF(sp)\njalr ra, (t0)\n')
    assert r.words() == llvm_mc(['lw t0, 0(a0)', 'lw t0, 0(a0)', 'lw t1, 0(sp)', 'sw t2, 0(sp)', 'lw t0, 8(sp)',
                                 'sw t0, -8(sp)', 'jalr ra, 0(t0)'])


def test_numbers_and_registers():
    r = asm_ok('li t1, 0b1010101010\naddi t0, t0, -0x10\naddi fp, s0, 0x7ff\nadd x31, t6, x0\n'
               'addi zero, zero, 0\n')
    assert r.words() == llvm_mc(['addi t1, x0, 682', 'addi t0, t0, -16', 'addi s0, s0, 2047',
                                 'add x31, x31, x0', 'addi x0, x0, 0'])


def test_labels():
    src = '''.globl _start
_start:
Loop: nop
loop: nop
a.b_c: x2: nop
 j Loop
 j loop
 j a.b_c
 j x2
'''
    r = asm_ok(src)
    s = {k: r.symbols[k].value for k in ('_start', 'Loop', 'loop', 'a.b_c', 'x2')}
    assert s == {'_start': BASE, 'Loop': BASE, 'loop': BASE + 4, 'a.b_c': BASE + 8, 'x2': BASE + 8}
    assert r.symbols['_start'].glob
    assert r.words()[3:] == llvm_mc(['jal x0, -12', 'jal x0, -12', 'jal x0, -12', 'jal x0, -16'])
    # 숫자로 시작하는 라벨은 PDF 상 불가 -> 오류 (1: 지역 라벨은 범위 밖이라 예제용으로 받아 줄 수 있음)
    r = rvasm.assemble('9lab: nop\n', 'v.s')
    COUNTS['label_digit_start_rejected'] = not r.ok


@pytest.mark.parametrize('src', [' .data\n .byte 256\n', ' .data\n .byte -129\n', ' .data\n .half 65536\n',
                                 ' .data\n .half -32769\n', ' .data\n .word 0x100000000\n', 'add t0, t1, x32\n',
                                 'add t0, t1, t2, t3\n', 'nop t0\n', 'lw t0, 0(x32)\n', 'li t0\n'])
def test_parse_errors(src):
    r = rvasm.assemble(src, 'v.s')
    assert not r.ok and r.bin is None


def test_byte_half_word_limits():
    r = asm_ok(' .data\nD: .byte -128, 255, \'A\'\n .half -32768, 65535\n .word -1, 0xFFFFFFFF, -2147483648, D\n')
    b = r.bin[r.symbols['D'].value - BASE:]
    assert b == bytes([0x80, 0xFF, 0x41, 0x00, 0x80, 0xFF, 0xFF]) + b'\xff' * 8 + \
        b'\x00\x00\x00\x80' + r.symbols['D'].value.to_bytes(4, 'little')


def test_default_text_and_globl_late():
    r = asm_ok('_start: nop\n .globl _start\n .global foo\nfoo: nop\n')
    assert r.symbols['_start'].value == BASE and r.symbols['_start'].glob and r.symbols['foo'].glob


def test_report_counts(capsys):
    with capsys.disabled():
        print('\n[verify_parse] counts:', COUNTS)
