"""검증 2: PDF 에 적힌 정답값. 기대값은 PDF 쪽 그림에서 직접 옮겨 적었다."""

import shutil

from verify_common import BASE, asm_ok, word_at, parse_lst, run_cli

COUNTS = {}


def one(src):
    r = asm_ok(src + '\n')
    assert len(r.bin) == 4, len(r.bin)
    return word_at(r, BASE)


def test_pdf8_sw_beq():
    # PDF 8쪽
    assert one('sw t0, 8(sp)') == 0x00512423
    r = asm_ok('beq a0, a1, L\n nop\nL: nop\n')
    assert word_at(r, BASE) == 0x00B50463
    assert one('beq a0, a1, +8') == 0x00B50463


def test_pdf_fixed_encodings():
    # PDF 9쪽(ecall ebreak fence), 10쪽(mret wfi), 11쪽(nop), ret = jalr x0,0(ra)
    exp = {'nop': 0x00000013, 'ecall': 0x00000073, 'ebreak': 0x00100073, 'fence': 0x0FF0000F,
           'mret': 0x30200073, 'wfi': 0x10500073, 'ret': 0x00008067}
    for m, e in exp.items():
        assert one(m) == e, (m, '%08X' % one(m))
    COUNTS['fixed'] = len(exp)


PDF19_SRC = '''        .equ    LEDR, 0xFF200000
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
count:  .word   0
'''

PDF19_WORDS = [0x00040137, 0x00010113, 0xFF2002B7, 0x00028293, 0x00000317, 0x02030313,
               0x00032383, 0x00138393, 0x00732023, 0x0072A023, 0xFF1FF06F]


def test_pdf19_listing(tmp_path):
    # PDF 19쪽 출력 형식 예시 (CLI 로 실제 파일을 만들어 본다)
    p = tmp_path / 'prog.s'
    p.write_text(PDF19_SRC)
    cp = run_cli(p)
    assert cp.returncode == 0, cp.stderr
    b = (tmp_path / 'prog.bin').read_bytes()
    got = [int.from_bytes(b[4 * i:4 * i + 4], 'little') for i in range(11)]
    assert got == PDF19_WORDS, ['%08X' % x for x in got]
    assert b[0x2C:0x30] == b'\0\0\0\0'             # 0x1002C 0 패딩
    assert b[0x30:0x34] == b'\0\0\0\0'             # count: .word 0
    assert len(b) == 0x34                          # 파일 끝 = data 끝
    rows, syms = parse_lst((tmp_path / 'prog.lst').read_text())
    assert syms['_start'] == (0x10000, 'T', True)
    assert syms['loop'] == (0x10018, 'T', False)
    assert syms['count'] == (0x10030, 'D', False)
    assert syms['LEDR'] == (0xFF200000, '=', False)
    # .lst 행의 주소/기계어도 PDF 와 같아야 한다
    lst_words = [(a, int.from_bytes(c, 'little')) for a, c, _ in rows if len(c) == 4]
    exp_rows = [(BASE + 4 * i, w) for i, w in enumerate(PDF19_WORDS)] + [(0x1002C, 0), (0x10030, 0)]
    assert lst_words == exp_rows
    COUNTS['pdf19'] = len(PDF19_WORDS) + 2 + 4


def test_pdf17_directive3(tmp_path):
    # PDF 17쪽: _data_start = 0x10030 이 되도록 text 를 12개 명령(0x30바이트)으로 맞춘다
    text = ['task_a: nop', 'task_b: nop', 'task_c: nop'] + [' nop'] * 9
    src = '\n'.join([' .text'] + text + [
        ' .data',
        'table:  .word  task_a, task_b, task_c   # 12바이트',
        'ntask:  .word  3',
        'flags:  .byte  1, 0, 1',
        'period: .half  100, 250',
        'name:   .asciz "rtos"',
    ]) + '\n'
    p = tmp_path / 'd3.s'
    p.write_text(src)
    cp = run_cli(p)
    assert cp.returncode == 0, cp.stderr
    assert '경고' in cp.stderr and 'd3.s:18' in cp.stderr, cp.stderr   # 홀수 주소 .half 는 경고만
    b = (tmp_path / 'd3.bin').read_bytes()
    rows, syms = parse_lst((tmp_path / 'd3.lst').read_text())
    exp = {'table': 0x10030, 'ntask': 0x1003C, 'flags': 0x10040, 'period': 0x10043, 'name': 0x10047}
    for k, v in exp.items():
        assert syms[k][0] == v, (k, hex(syms[k][0]))
    o = lambda a: a - BASE  # noqa: E731
    assert b[o(0x10030):o(0x1003C)] == bytes.fromhex('00000100 04000100 08000100')
    assert b[o(0x1003C):o(0x10040)] == bytes.fromhex('03000000')
    assert b[o(0x10040):o(0x10043)] == bytes.fromhex('010001')
    assert b[o(0x10043):o(0x10047)] == bytes.fromhex('6400FA00')
    assert b[o(0x10047):] == bytes.fromhex('72746F7300')
    COUNTS['d3'] = len(exp) + 5


def test_pdf12_li_la():
    # PDF 12쪽 예
    r = asm_ok('li t0, 0x12345FFF\n')
    assert r.words() == [0x123462B7, 0xFFF28293]      # lui t0,0x12346 / addi t0,t0,-1 (llvm-mc 로 확인한 값)
    r = asm_ok('nop\nnop\nla t0, sym\n .space %d\nsym: nop\n' % (0x10400 - 0x10010))
    assert r.symbols['sym'].value == 0x10400
    assert word_at(r, 0x10008) == 0x00000297         # auipc t0, 0
    assert word_at(r, 0x1000C) == 0x3F828293         # addi t0, t0, 0x3F8


def test_report_counts(capsys):
    with capsys.disabled():
        print('\n[verify_pdf_golden] counts:', COUNTS)
