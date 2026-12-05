""".lst 형식. PDF 19쪽 예시가 고정하는 부분만 확인한다."""

import re

from helpers import asm
from test_golden import PDF_LST_SRC, PDF_LST_WORDS

ROW = re.compile(r'^([0-9A-F]{8})  ([0-9A-F]{2,8})(?:  (.*))?$')


def rows(lst):
    out = []
    for line in lst.split('\n'):
        m = ROW.match(line)
        if m:
            out.append((int(m.group(1), 16), m.group(2), m.group(3) or ''))
    return out


def test_pdf_lst_rows():
    r = asm(PDF_LST_SRC)
    rs = rows(r.lst)
    # 기계어 11개 + 패딩 1줄 + count 1줄
    assert [(a, c) for a, c, _ in rs] == \
        [(0x10000 + 4 * i, '%08X' % w) for i, w in enumerate(PDF_LST_WORDS)] + \
        [(0x1002C, '00000000'), (0x10030, '00000000')]


def test_pdf_lst_source_column():
    rs = rows(asm(PDF_LST_SRC).lst)
    src = {a: s for a, _, s in rs}
    assert src[0x10000].startswith('_start: li')
    assert src[0x10004] == ''                 # 가상 명령 둘째 줄은 주소·기계어만
    assert src[0x10008].strip().startswith('li')
    assert src[0x1000C] == ''
    assert src[0x10010].strip().startswith('la')
    assert src[0x10014] == ''
    assert src[0x10018].startswith('loop:')
    assert '(패딩)' in src[0x1002C]
    assert src[0x10030].startswith('count:')


def test_pdf_lst_symbol_table():
    lst = asm(PDF_LST_SRC).lst
    tail = lst.split('\nSYMBOLS\n', 1)[1]
    table = [line.split() for line in tail.strip().split('\n')]
    assert table == [['_start', '00010000', 'T', 'G'],
                     ['loop', '00010018', 'T'],
                     ['count', '00010030', 'D'],
                     ['LEDR', 'FF200000', '=']]


def test_lst_data_chunks_little_endian_partial():
    # 4바이트씩 리틀엔디안 워드로, 남는 바이트는 있는 만큼
    r = asm('.data\nname: .asciz "rtos"\nb: .byte 1, 2, 3')
    rs = rows(r.lst)
    assert [(a, c) for a, c, _ in rs] == [(0x10000, '736F7472'), (0x10004, '00'),
                                          (0x10005, '030201')]


def test_lst_bss_symbol_flag():
    lst = asm('nop\n.bss\nbuf: .space 4').lst
    assert re.search(r'^buf\s+00010010 B$', lst, re.M)


def test_lst_pseudo_expansion_two_rows():
    rs = rows(asm('la a0, x\nx: nop').lst)
    assert [a for a, _, _ in rs] == [0x10000, 0x10004, 0x10008]
    assert rs[1][2] == ''
