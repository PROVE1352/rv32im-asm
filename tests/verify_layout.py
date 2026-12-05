"""검증 5: 배치. PDF 3쪽(메모리 배치), 14쪽(영역), 19쪽(bin = text ‖ 0패딩 ‖ data, bss 없음)."""

import pathlib
import shutil

import pytest

from verify_common import BASE, ROOT, asm_ok, parse_lst, run_cli, word_at

COUNTS = {}


def a16(x):
    return (x + 15) & ~15


def predefined_via_word(text_body, data_body, bss_body):
    """미리 정의 심볼 5개를 .word 로 data 에 써 넣고 bin 에서 읽는다."""
    src = ' .text\n' + text_body + ' .data\npre: .word TEXT_START, _data_start, _bss_start, _bss_end, _stack_top\n' + \
          data_body + ' .bss\n' + bss_body
    r = asm_ok(src)
    off = r.symbols['pre'].value - BASE
    vals = [int.from_bytes(r.bin[off + 4 * i: off + 4 * i + 4], 'little') for i in range(5)]
    return r, vals


def test_pdf14_text_data_bss_text():
    # PDF 14쪽 예제 그대로 (puts 의 ... 는 비워 둔다)
    src = '''        .text
_start: li    sp, _stack_top
        la    a0, msg
        call  puts
halt:   j     halt
        .data
msg:    .asciz "hello"
count:  .word 0
        .bss
buf:    .space 128
        .text            # 다시 text 로
puts:
        ret
'''
    r = asm_ok(src)
    S = {k: r.symbols[k].value for k in ('_start', 'halt', 'msg', 'count', 'buf', 'puts')}
    # text: li 8 + la 8 + call 4 + j 4 = 0x18, puts 0x10018, ret 1개 -> text 끝 0x1001C
    assert S == {'_start': 0x10000, 'halt': 0x10014, 'puts': 0x10018,
                 'msg': 0x10020, 'count': 0x10026, 'buf': 0x10030}, {k: hex(v) for k, v in S.items()}
    assert len(r.bin) == 0x2A                      # 파일 끝 = data 끝, bss 없음
    assert r.bin[0x1C:0x20] == b'\0' * 4           # text 와 data 사이 0 패딩
    assert r.bin[0x20:0x26] == b'hello\0'
    # call puts 는 0x10018 로 가야 한다
    w = word_at(r, 0x10010)
    off = ((w >> 31) << 20) | (((w >> 12) & 0xFF) << 12) | (((w >> 20) & 1) << 11) | (((w >> 21) & 0x3FF) << 1)
    off = off - (1 << 21) if off & (1 << 20) else off
    assert 0x10010 + off == 0x10018
    COUNTS['pdf14'] = 7


def test_predefined_symbols():
    r, v = predefined_via_word(' nop\n nop\n nop\n', 'x: .byte 1, 2, 3\n', 'b: .space 100\n')
    # text 12 -> data 0x10010, data = 20+3 = 23 -> bss 0x10030, bss_end 0x10030+100
    assert v == [0x10000, 0x10010, 0x10030, 0x10030 + 100, 0x40000], [hex(x) for x in v]
    assert len(r.bin) == 0x10 + 23
    COUNTS['predef'] = 5


def test_data_first_source():
    src = ''' .data
v:  .word 0x11223344
w:  .byte 7
 .text
_start: la a0, v
 lw a1, 0(a0)
 la a2, w
'''
    r = asm_ok(src)
    assert r.symbols['_start'].value == 0x10000
    assert r.symbols['v'].value == 0x10020                     # text 20바이트 -> 0x10020
    assert r.symbols['w'].value == 0x10024
    assert word_at(r, 0x10020) == 0x11223344
    assert len(r.bin) == 0x25
    COUNTS['data_first'] = 4


def test_predefined_in_li_la():
    # PDF 3쪽: 미리 정의 심볼 5개를 li / la 피연산자로. 값은 Pass 1 뒤에야 정해진다
    src = ('_start: li a0, _data_start\n la a1, _bss_start\n li a2, _bss_end\n la a3, TEXT_START\n'
           ' li a4, _stack_top\n la a5, _data_start\n .data\nd: .byte 1, 2, 3\n .bss\nz: .space 40\n')
    r = asm_ok(src)
    w = r.words(BASE, 12)
    s32 = lambda v: v - (1 << 32) if v & 0x80000000 else v  # noqa: E731
    val = lambda hi, lo, pc: (pc + (hi & 0xFFFFF000) + (s32(lo) >> 20)) & 0xFFFFFFFF  # noqa: E731
    # text = 6 x 8 = 0x30 -> data 0x10030, data 3바이트 -> bss 0x10040, bss_end 0x10068
    exp = [(0, 0x10030, False), (1, 0x10040, True), (2, 0x10068, False), (3, 0x10000, True),
           (4, 0x40000, False), (5, 0x10030, True)]
    for i, v, pcrel in exp:
        pc = BASE + 8 * i if pcrel else 0
        assert val(w[2 * i], w[2 * i + 1], pc) == v, (i, hex(val(w[2 * i], w[2 * i + 1], pc)))
    assert r.symbols['d'].value == 0x10030 and r.symbols['z'].value == 0x10040
    COUNTS['predef_li_la'] = len(exp)


def test_empty_data_ends_at_text():
    r = asm_ok('_start: nop\n nop\n nop\n .bss\nb: .space 64\n')
    assert len(r.bin) == 12                                     # 결정: data 가 비면 text 끝에서 끝
    assert r.symbols['b'].value == 0x10010


def test_bss_align_allowed_values_rejected():
    asm_ok(' .text\n nop\n .bss\n .align 4\nstk: .space 1024\n')
    r = asm_ok(' .data\nname: .asciz "ab"\n .align 2\nvalue: .word 42\n .bss\n .align 4\nstack: .space 1024\ntcb: .space 64\n')
    # PDF 16쪽 예: name 0x10000(text 없음)? text 가 비면 data 는 0x10000
    assert r.symbols['value'].value - r.symbols['name'].value == 4
    assert r.symbols['stack'].value % 16 == 0
    assert r.symbols['tcb'].value == r.symbols['stack'].value + 1024


def test_align_padding_formula():
    # PDF 16쪽: pad = (2^k - pc % 2^k) % 2^k, 0 으로 채움. text 가 비면 data 는 0x10000 에서 시작
    for k in range(0, 6):
        for pre in range(0, 9):
            r = asm_ok(' .data\n .byte %s\n .align %d\nX: .byte 9\n' % (', '.join(['5'] * pre) or '5', k)
                       if pre else ' .data\n .align %d\nX: .byte 9\n' % k)
            pad = (2 ** k - pre % 2 ** k) % 2 ** k
            assert r.symbols['X'].value == BASE + pre + pad, (k, pre, hex(r.symbols['X'].value))
            assert r.bin[pre:pre + pad] == b'\0' * pad and r.bin[pre + pad] == 9
    COUNTS['align'] = 6 * 9


EXAMPLES = sorted((ROOT / 'examples').glob('*.s'))


@pytest.mark.parametrize('ex', EXAMPLES, ids=[e.name for e in EXAMPLES])
def test_example_layout(tmp_path, ex):
    dst = tmp_path / ex.name
    shutil.copy(ex, dst)
    cp = run_cli(dst)
    assert cp.returncode == 0, cp.stderr
    b = dst.with_suffix('.bin').read_bytes()
    lst = dst.with_suffix('.lst').read_text()
    rows, syms = parse_lst(lst)
    # 1) .lst 모든 행의 바이트 = .bin 의 같은 위치 바이트
    for a, c, s in rows:
        assert b[a - BASE:a - BASE + len(c)] == c, (hex(a), c.hex(), s)
    # 2) text 끝 / data 시작 / data 끝 (.lst 에서 관찰한 주소로)
    import re
    lines = lst.split('\nSYMBOLS')[0].splitlines()
    di = next(i for i, ln in enumerate(lines) if re.match(r'\s+\.data\b', ln))
    before = [parse_lst(ln)[0] for ln in lines[:di]]
    after = [parse_lst(ln)[0] for ln in lines[di + 1:]]
    text_end = max(x[0][0] + len(x[0][1]) for x in before if x and x[0][1] and x[0][2] != '(패딩)')
    data_first = next(x[0][0] for x in after if x)                 # .data 다음 첫 주소 행
    data_end = max(a + len(c) for a, c, s in rows if c and s != '(패딩)')
    assert data_first == a16(text_end), (hex(data_first), hex(text_end))
    assert data_first == asm_ok(ex.read_text()).symbols['_data_start'].value
    assert len(b) == data_end - BASE, (hex(len(b)), hex(data_end))
    assert b[text_end - BASE:data_first - BASE] == b'\0' * (data_first - text_end)
    # 3) 심볼 주소 = 그 라벨이 붙은 .lst 행 주소
    # 라벨만 있는 줄은 .lst 에 주소 없이 찍히므로 다음 주소 행의 주소를 준다
    lab_addr, pending = {}, []
    for ln in lines:
        m0 = re.match(r'^([0-9A-F]{8})  [0-9A-F]*\s*(.*)$', ln)
        head = (m0.group(2) if m0 else ln).split('#')[0]
        names = []
        while True:
            m = re.match(r'\s*([A-Za-z_.][\w.]*):', head)
            if not m:
                break
            names.append(m.group(1))
            head = head[m.end():]
        if m0:
            for nm in pending + names:
                lab_addr[nm] = int(m0.group(1), 16)
            pending = []
        else:
            pending += names
    n_sym = 0
    for name, (v, f, g) in syms.items():
        if f in 'TD':
            assert name in lab_addr, name
            assert lab_addr[name] == v, (name, hex(v), hex(lab_addr[name]))
            n_sym += 1
    # 4) 저장소에 커밋된 .bin/.lst 와 같아야 한다
    assert ex.with_suffix('.bin').read_bytes() == b
    assert ex.with_suffix('.lst').read_text() == lst
    COUNTS[ex.name] = dict(rows=len(rows), syms_compared=n_sym, bin=hex(len(b)), data_start=hex(data_first),
                         data_end=hex(data_end))


def test_report_counts(capsys):
    with capsys.disabled():
        print('\n[verify_layout] counts:', COUNTS)
