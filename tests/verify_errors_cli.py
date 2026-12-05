"""검증 3: 오류가 나야 하는 입력 (CLI 로 실제 파일을 만들어 확인).

파일마다 오류 하나. 이전 실행에서 남은 .bin 을 미리 만들어 두고 지워지는지 본다.
같은 파일에서 오류 줄만 고친 대조군은 정상 어셈블되어야 한다.
"""

import pytest

from verify_common import run_cli

# (이름, 소스 줄 목록, 오류 줄 번호(1부터), 고친 줄)
CASES = [
    ('addi5000', ['_start: nop', ' addi t0, t0, 5000', ' nop'], 2, ' addi t0, t0, 2000'),
    ('andiFFF', ['_start: nop', ' andi t0, t0, 0xFFF', ' nop'], 2, ' andi t0, t0, 0x7FF'),
    ('lw4096', ['_start: nop', ' lw t0, 4096(sp)', ' nop'], 2, ' lw t0, 2044(sp)'),
    ('slli32', ['_start: nop', ' slli t0, t0, 32', ' nop'], 2, ' slli t0, t0, 31'),
    ('beq_odd', ['_start: beq a0, a1, L', ' .byte 1', 'L: nop'], 1, '_start: beq a0, a1, _start'),
    ('beq_far', ['_start: beq a0, a1, L', ' .space 4092', 'L: nop'], 1, '_start: beq a0, a1, _start'),
    ('beq_far_back', ['L: nop', ' .space 4094', ' beq a0, a1, L'], 3, ' beq a0, a1, _start2\n_start2: nop'),
    ('bne_numodd', ['_start: nop', ' bne a0, a1, 7', ' nop'], 2, ' bne a0, a1, 8'),
    ('x32', ['_start: nop', ' lw x32, 0(sp)', ' nop'], 2, ' lw x31, 0(sp)'),
    ('x32_add', ['_start: nop', ' add x32, t0, t1', ' nop'], 2, ' add x31, t0, t1'),
    ('add2ops', ['_start: nop', ' add t0, t1', ' nop'], 2, ' add t0, t1, t1'),
    ('undef', ['_start: nop', ' j nowhere', ' nop'], 2, ' j _start'),
    ('dup', ['loop: nop', ' nop', 'loop: nop'], 3, 'loop2: nop'),
    ('equ_redef', [' .equ A, 1', ' .equ A, 2', '_start: li t0, A'], 2, ' .equ B, 2'),
    ('fadd', ['_start: nop', ' fadd.s f0, f1, f2', ' nop'], 2, ' add t0, t1, t2'),
    ('section', [' .section .text', '_start: nop'], 1, ' .text'),
    ('bss_word', [' .text', '_start: nop', ' .bss', ' .word 1', ' .space 4'], 4, ' .space 4'),
    ('bss_byte', [' .text', '_start: nop', ' .bss', ' .byte 1'], 4, ' .space 1'),
    ('bss_asciz', [' .text', '_start: nop', ' .bss', ' .asciz "x"'], 4, ' .space 2'),
    ('li_33bit', ['_start: li t0, 0x100000000'], 1, '_start: li t0, 0xFFFFFFFF'),
]


@pytest.mark.parametrize('name,lines,bad_line,fix', CASES, ids=[c[0] for c in CASES])
def test_error_cli(tmp_path, name, lines, bad_line, fix):
    p = tmp_path / ('%s.s' % name)
    p.write_text('\n'.join(lines) + '\n')
    stale = tmp_path / ('%s.bin' % name)
    stale.write_bytes(b'STALE')
    cp = run_cli(p)
    assert cp.returncode == 1, (cp.returncode, cp.stderr)
    assert not stale.exists(), '이전 .bin 이 남아 있다'
    errs = [ln for ln in cp.stderr.splitlines() if '경고' not in ln]
    assert errs, cp.stderr
    assert any(ln.startswith('%s:%d:' % (p, bad_line)) for ln in errs), cp.stderr
    # 대조군: 그 줄만 고치면 통과
    fixed = list(lines)
    fixed[bad_line - 1] = fix
    q = tmp_path / ('%s_ok.s' % name)
    q.write_text('\n'.join(fixed) + '\n')
    cp2 = run_cli(q)
    assert cp2.returncode == 0, cp2.stderr
    assert (tmp_path / ('%s_ok.bin' % name)).exists()


def test_all_errors_reported(tmp_path):
    # 첫 오류에서 멈추지 않고 전부 찍는지
    lines = ['_start: addi t0, t0, 5000', ' lw t0, 4096(sp)', ' add t0, t1', ' j nowhere',
             ' fadd.s f0, f1, f2', ' .section .text', ' slli t0, t0, 32']
    p = tmp_path / 'many.s'
    p.write_text('\n'.join(lines) + '\n')
    cp = run_cli(p)
    assert cp.returncode == 1
    got = sorted({int(ln.split(':')[1]) for ln in cp.stderr.splitlines() if ln.startswith(str(p))})
    assert got == list(range(1, len(lines) + 1)), cp.stderr
